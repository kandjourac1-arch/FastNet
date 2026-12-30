"""Transfert segmenté : écritures positionnelles, reprise, concurrence pilotée."""

import contextlib
import errno
import hashlib
import json
import os
import random
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import requests

from fastnet.config import CHUNK_SIZE

from .controller import AdaptiveController
from .errors import DiskError, DownloadError, Interrupted, RangeUnsupported, RemoteChanged
from .http import (
    CONGESTION_STATUS,
    MAX_RETRY_AFTER,
    RETRYABLE_STATUS,
    certificate_failure,
    is_strong,
    parse_content_range,
    retry_after,
    same_version,
)
from .plan import Interval, Segment, SegmentPlan, merge

if TYPE_CHECKING:
    from .manager import DownloadManager

META_VERSION = 4
STATE_VERSION = 2
STATE_SAVE_INTERVAL = 1.0

# Une requête vise au moins cette durée : le temps d'attente du premier
# octet devient alors négligeable, même avec un RTT élevé.
REQUEST_SECONDS = 3.0

FIRST_RETRY = 0.5

_DISK_ERRNOS = {errno.ENOSPC, errno.EDQUOT if hasattr(errno, "EDQUOT") else errno.ENOSPC, errno.EFBIG, errno.EROFS}


def disk_failure(error: OSError) -> bool:
    # 112 et 39 : ERROR_DISK_FULL et ERROR_HANDLE_DISK_FULL sous Windows.
    return error.errno in _DISK_ERRNOS or getattr(error, "winerror", None) in (39, 112)


def fatal(error: BaseException) -> bool:
    """Vrai si une nouvelle tentative ne peut pas aider."""
    if isinstance(error, requests.HTTPError):
        status = error.response.status_code if error.response is not None else 0
        delay = retry_after(error.response)
        return (400 <= status < 500 and status not in RETRYABLE_STATUS) or (
            delay is not None and delay > MAX_RETRY_AFTER
        )
    if isinstance(
        error,
        (requests.exceptions.InvalidURL, requests.exceptions.InvalidSchema, requests.TooManyRedirects, ValueError),
    ):
        return True
    return certificate_failure(error) or isinstance(error, (RemoteChanged, DiskError, Interrupted))


def url_key(url: str) -> str:
    """Empreinte de l'URL : une URL signée ne doit pas être écrite sur disque."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def write_json(path: Path, payload: object) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    replace(temporary, path)


def replace(source: Path, target: Path) -> None:
    """``os.replace`` tolérant aux verrous brefs (antivirus, indexation)."""
    for delay in (0.05, 0.1, 0.2, 0.4, None):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if delay is None:
                raise
            time.sleep(delay)


def flush(path: Path) -> None:
    """Force l'écriture sur le disque des données déjà confiées au système."""
    with open(path, "r+b") as handle:
        os.fsync(handle.fileno())


class PositionalFile:
    """Écriture à une position, sans verrou global.

    POSIX : ``os.pwrite``. Windows n'a pas d'équivalent en Python : chaque
    connexion garde son propre descripteur, donc sa propre position.
    """

    def __init__(self, path: Path):
        self._file = open(path, "r+b", buffering=0)  # noqa: SIM115

    def write(self, data: bytes, offset: int) -> None:
        view = memoryview(data)
        while view:
            if hasattr(os, "pwrite"):
                written = os.pwrite(self._file.fileno(), view, offset)
            else:
                self._file.seek(offset)
                written = self._file.write(view) or 0
            view = view[written:]
            offset += written

    def close(self) -> None:
        self._file.close()


def preallocate(path: Path, size: int) -> None:
    with open(path, "wb") as handle:
        if size and hasattr(os, "posix_fallocate"):
            try:
                os.posix_fallocate(handle.fileno(), 0, size)
                return
            except OSError as error:
                if disk_failure(error):
                    raise
        handle.truncate(size)


class ParallelTransfer:
    def __init__(
        self,
        manager: "DownloadManager",
        url: str,
        parts: Path,
        size: int,
        chunk: int,
        workers: int,
        etag: str | None,
        last_modified: str | None,
    ):
        self.manager = manager
        self.url = url
        self.parts = parts
        self.data = parts / "data"
        self.size = size
        self.chunk = chunk
        self.workers = workers
        self.etag = etag
        self.last_modified = last_modified
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.error: BaseException | None = None
        self._error_lock = threading.Lock()
        self._incoherent = 0
        self._alive = 0
        self._alive_lock = threading.Lock()
        self.plan = SegmentPlan(size, chunk, self._resume())
        start = workers if manager.connections or manager.mode != "auto" else min(manager.start, workers)
        self.controller = AdaptiveController(start, workers, explore=manager.mode == "auto")

    # ---------------------------------------------------------- reprise

    def _meta(self) -> dict[str, Any]:
        return {
            "version": META_VERSION,
            "url_sha256": url_key(self.manager.requested_url or self.url),
            "size": self.size,
            "etag": self.etag,
            "last_modified": self.last_modified,
        }

    def _compatible(self, meta: Any) -> bool:
        if not isinstance(meta, dict):
            return False
        if any(meta.get(k) != v for k, v in self._meta().items() if k in ("size", "etag", "last_modified")):
            return False
        if meta.get("version") == 3:
            # Reprise créée par une version antérieure (URL en clair).
            return meta.get("url") in (self.url, self.manager.requested_url)
        return meta.get("version") == META_VERSION and meta.get("url_sha256") == self._meta()["url_sha256"]

    def _resume(self) -> list[Interval]:
        done: list[Interval] = []
        meta = _load(self.parts / "meta.json")
        if self.parts.exists():
            if self._compatible(meta) and self.data.exists() and self.data.stat().st_size == self.size:
                done = load_state(_load(self.parts / "state.json"), meta, self.size)
            if not done:
                self.manager.say("Reprise impossible (autre version ou état illisible) : départ de zéro.")
                self.manager.discard(self.parts)
        self.parts.mkdir(parents=True, exist_ok=True)
        write_json(self.parts / "meta.json", self._meta())
        if not done:
            preallocate(self.data, self.size)
        already = sum(end - start for start, end in done)
        if already:
            self.manager.say(f"Reprise : {already / 1048576:.2f} MiB déjà téléchargés.")
        self.manager.progress_start(already, self.size)
        return done

    def save(self) -> None:
        """Enregistre l'état, une fois les octets annoncés réellement sur disque.

        Sans cet ordre, une coupure de courant laisserait un état qui promet
        des données restées en mémoire : la reprise garderait des zéros.
        """
        done = self.plan.done()
        flush(self.data)
        write_json(self.parts / "state.json", {"version": STATE_VERSION, "done": done})

    def _save_loop(self) -> None:
        # Dans son propre fil : un disque lent ne doit pas freiner le pilotage.
        try:
            while not self.stop.wait(STATE_SAVE_INTERVAL):
                self.save()
        except OSError as error:
            self._fail(DiskError("Disque plein pendant le téléchargement.") if disk_failure(error) else error)

    # ------------------------------------------------------- supervision

    def run(self) -> None:
        threads: list[threading.Thread] = []
        saver = threading.Thread(target=self._save_loop, daemon=True, name="fastnet-état")
        saver.start()
        try:
            while not self.stop.is_set() and not self.plan.finished:
                target = self.controller.tick()
                threads = [thread for thread in threads if thread.is_alive()]
                while self._join(target):
                    thread = threading.Thread(target=self._work, daemon=True, name="fastnet-connexion")
                    threads.append(thread)
                    thread.start()
                self.manager.connections_now = target
                self.wake.wait(0.05)
                self.wake.clear()
        except KeyboardInterrupt:
            self._fail(Interrupted("Arrêt demandé."))
            raise
        finally:
            self.stop.set()
            for thread in threads:
                # Une lecture réseau bloquée se terminera à son propre délai.
                thread.join(timeout=2.0)
            saver.join()
            # Inutile si tout est reçu : l'appelant synchronise puis renomme.
            if not self.plan.finished or self.error is not None:
                with contextlib.suppress(OSError):
                    self.save()
            self.manager.controller_history = list(self.controller.history)
        if self.error is not None:
            raise self.error
        if self.plan.done() != [(0, self.size)]:
            raise DownloadError("Des octets manquent à la fin du transfert.")

    def _fail(self, error: BaseException) -> None:
        with self._error_lock:
            if self.error is None:
                self.error = error
        self.stop.set()
        self.wake.set()

    # ------------------------------------------------------- travailleur

    def _join(self, target: int) -> bool:
        with self._alive_lock:
            if self._alive >= target:
                return False
            self._alive += 1
            return True

    def _leave(self, busy: bool = False) -> bool:
        """Vrai si cette connexion est en trop et doit s'arrêter.

        Une connexion qui reçoit (``busy``) garde sa place un moment : lors
        d'un refus, ce sont celles qui échouent qui partent, pas les autres.
        """
        with self._alive_lock:
            if self._alive <= self.controller.target or (busy and not self.controller.settled()):
                return False
            self._alive -= 1
            return True

    def _work(self) -> None:
        failures = 0
        rate = 0.0
        output: PositionalFile | None = None
        try:
            output = PositionalFile(self.data)
            while not self.stop.is_set():
                if self._leave():
                    return
                pause = self.controller.pause_remaining()
                if pause:
                    self.stop.wait(min(pause, 0.25))
                    continue
                if rate:
                    wanted = int(rate * max(REQUEST_SECONDS, 20 * self.controller.ttfb))
                    segment = self.plan.take(wanted, self.controller.target)
                else:
                    segment = self.plan.take(None, self.controller.maximum)
                if segment is None:
                    if self.plan.finished:
                        break
                    self.stop.wait(0.02)
                    continue
                started = time.perf_counter()
                before = segment.pos
                try:
                    if not self._fetch(segment, output):
                        return
                    failures = 0
                except (requests.RequestException, OSError, DownloadError) as error:
                    if segment.pos > before:
                        failures = 0
                    failures += 1
                    if not self._handle(error, failures):
                        return
                finally:
                    elapsed = time.perf_counter() - started
                    if elapsed > 0 and segment.pos > before:
                        rate = (segment.pos - before) / elapsed
                    self.plan.release(segment)
                    self.wake.set()
        except BaseException as error:
            self._fail(error)
        finally:
            if output is not None:
                output.close()

    def _handle(self, error: BaseException, failures: int) -> bool:
        """Abandonne, attend avant de réessayer, ou renvoie faux : connexion en trop."""
        if self.stop.is_set():
            return False
        if isinstance(error, OSError) and not isinstance(error, requests.RequestException):
            if disk_failure(error):
                raise DiskError("Disque plein pendant le téléchargement.") from error
        if isinstance(error, RangeUnsupported) or fatal(error):
            raise error
        response = getattr(error, "response", None)
        delay = retry_after(response)
        congestion = not isinstance(error, requests.HTTPError) or (
            response is not None and response.status_code in CONGESTION_STATUS
        )
        if congestion:
            self.controller.on_congestion(delay)
        self.manager.metrics.error()
        if congestion and self._leave():
            return False
        if failures > self.manager.retries:
            raise error
        self.manager.metrics.retry()
        if delay is None:
            # Un premier échec est souvent passager : on revient vite. Ensuite,
            # l'attente double, pour laisser passer une vraie coupure.
            base = self.manager.retry_base_delay
            delay = min(FIRST_RETRY, base) if failures == 1 else min(base * 2 ** (failures - 1), 15)
            delay *= random.uniform(0.75, 1.0)
        self.manager.say(f"Nouvelle tentative dans {delay:.1f} s ({type(error).__name__}).")
        self.stop.wait(delay)
        return True

    def _fetch(self, segment: Segment, output: PositionalFile) -> bool:
        """Télécharge le segment ; faux si la connexion doit s'arrêter."""
        while segment.pos < segment.end and not self.stop.is_set():
            begin, end = segment.pos, segment.end - 1
            headers = {"Range": f"bytes={begin}-{end}"}
            if is_strong(self.etag):
                # Si le fichier a changé, le serveur répond 200 et non un
                # morceau de la nouvelle version.
                headers["If-Range"] = str(self.etag)
            started = time.perf_counter()
            with self.manager.request("GET", self.url, headers=headers, stream=True) as response:
                self._check(response, begin, end)
                self.controller.on_first_byte(time.perf_counter() - started)
                outcome = self._store(response, segment, output)
            if outcome is not None:
                return outcome
            if segment.pos == begin and not self.stop.is_set():
                raise DownloadError(f"Réponse vide à la position {begin}.")
        return not self.stop.is_set()

    def _check(self, response: requests.Response, begin: int, end: int) -> None:
        if response.status_code != 206:
            response.raise_for_status()
        if not same_version(response.headers, self.etag, self.last_modified):
            raise RemoteChanged("Le fichier distant a changé pendant le téléchargement.")
        if response.status_code == 200:
            length = response.headers.get("Content-Length", "")
            if length.isdigit() and int(length) != self.size:
                raise RemoteChanged("La taille du fichier distant a changé.")
            raise RangeUnsupported("Le serveur ignore Range.")
        if response.status_code != 206:
            raise RangeUnsupported(f"HTTP {response.status_code} au lieu de 206.")
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise RangeUnsupported("Le serveur compresse les morceaux.")
        parsed = parse_content_range(response.headers.get("Content-Range"))
        if parsed and parsed[2] is not None and parsed[2] != self.size:
            raise RemoteChanged("La taille du fichier distant a changé.")
        if parsed is None or parsed[0] != begin or parsed[1] is None or parsed[1] > end:
            # Un écart isolé est rejoué ; répété, le serveur n'est pas fiable.
            with self._error_lock:
                self._incoherent += 1
                repeated = self._incoherent > 1
            kind = RangeUnsupported if repeated or self.manager.retries < 1 else DownloadError
            raise kind(f"Content-Range incohérent : {response.headers.get('Content-Range')!r}.")

    def _store(self, response: requests.Response, segment: Segment, output: PositionalFile) -> bool | None:
        """Écrit le corps. Vrai : segment fini ; faux : arrêt ; ``None`` : corps épuisé."""
        for block in response.iter_content(CHUNK_SIZE):
            if self.stop.is_set():
                return False
            allowed = self.plan.reserve(segment, len(block))
            if not allowed:
                return True
            output.write(block[:allowed], segment.pos)
            self.plan.commit(segment, allowed)
            self.controller.on_bytes(allowed)
            self.manager.progress(allowed)
            if self.manager.limiter:
                self.manager.limiter.consume(allowed)
            if self._leave(busy=True):
                return False
        return None


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _integers(values: Any, count: int) -> bool:
    return isinstance(values, list) and len(values) == count and all(type(v) is int and v >= 0 for v in values)


def load_state(state: Any, meta: Any, size: int) -> list[Interval]:
    """Intervalles déjà reçus. Un état douteux est ignoré en entier."""
    if not isinstance(state, dict):
        return []
    if state.get("version") == STATE_VERSION and isinstance(state.get("done"), list):
        done = state["done"]
        if all(_integers(i, 2) and i[0] < i[1] <= size for i in done):
            return merge([(i[0], i[1]) for i in done])
        return []
    if state.get("version") == 1 and isinstance(meta, dict):
        # Ancien format : octets reçus par morceau de taille fixe.
        chunk, chunks = meta.get("chunk_size"), meta.get("chunks")
        progress = state.get("progress")
        if type(chunk) is int and chunk > 0 and type(chunks) is int and _integers(progress, chunks):
            assert isinstance(progress, list)  # noqa: S101 (vérifié par _integers)
            if all(value <= min(chunk, size - i * chunk) for i, value in enumerate(progress)):
                return merge([(i * chunk, i * chunk + value) for i, value in enumerate(progress)])
    return []
