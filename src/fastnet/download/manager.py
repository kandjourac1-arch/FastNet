"""Téléchargement vérifié : analyse, choix de la stratégie, finalisation."""

import contextlib
import os
import random
import shutil
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import requests

from fastnet.config import (
    CHUNK_SIZE,
    CONNECT_TIMEOUT,
    MAX_CHUNKS,
    MAX_CONNECTIONS,
    MIN_PARALLEL_SIZE,
    MODES,
    PARALLEL_CHUNK_PROFILES,
)
from fastnet.core.metrics import Metrics
from fastnet.pc.disk import disk_info
from fastnet.security import origin, redact, resolve_output, validate_url

from .errors import (
    DiskError,
    DownloadError,
    IntegrityError,
    Interrupted,
    RangeUnsupported,
    RemoteChanged,
)
from .http import SessionPool, is_strong, parse_content_range, retry_after, same_version
from .ratelimit import RateLimiter
from .resume import existing_size
from .transfer import ParallelTransfer, _load, disk_failure, fatal, replace, url_key, write_json
from .verifier import sha256_file

__all__ = ["DiskError", "DownloadError", "DownloadManager", "IntegrityError", "RangeUnsupported", "RemoteChanged"]

EventCallback = Callable[[dict[str, Any]], None]

# Redémarrages acceptés si le fichier distant change en cours de route.
MAX_RESTARTS = 2


class DownloadManager:
    MIN_SEGMENT_SIZE = MIN_PARALLEL_SIZE

    def __init__(
        self,
        mode: str = "balanced",
        connections: int | None = None,
        verbose: bool = True,
        *,
        limit: float | None = None,
        headers: dict[str, str] | None = None,
        source: str | None = None,
        on_event: EventCallback | None = None,
        keep_partial: bool = True,
    ):
        if mode not in MODES:
            mode = "balanced"
        settings = MODES[mode]
        self.mode = mode
        self.timeout = settings["timeout"]
        self.retries = settings["retries"]
        self.verbose = verbose
        if connections is not None and (
            isinstance(connections, bool) or not isinstance(connections, int) or not 1 <= connections <= MAX_CONNECTIONS
        ):
            raise ValueError(f"connections doit être un entier de 1 à {MAX_CONNECTIONS}")
        self.workers: int = connections if connections is not None else settings["workers"]
        self.start: int = settings.get("start", self.workers)
        self.connections = connections
        self.keep_partial = keep_partial
        self.limiter = RateLimiter(limit) if limit else None
        self.on_event = on_event
        # Délai de base du backoff exponentiel (les tests le réduisent).
        self.retry_base_delay = 2.0

        self.metrics = Metrics()
        self.requested_url: str | None = None
        self.connections_now = 1
        self.controller_history: list[tuple[int, str]] = []
        self._expected_sha256: str | None = None
        self._private = dict(headers or {})
        self._sessions = SessionPool(self._private, source)
        self._progress_lock = threading.Lock()
        self._done = 0
        self._total: int | None = None
        self._progress_last = 0.0
        self._line_open = False
        self._closed = False

    # ------------------------------------------------- cycle de vie, sorties

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._sessions.close()

    def __enter__(self) -> "DownloadManager":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _emit(self, event: str, **values: Any) -> None:
        if self.on_event:
            self.on_event({"event": event, **values})

    def say(self, message: str) -> None:
        message = redact(message)
        if self.verbose:
            with self._progress_lock:
                prefix = "\n" if self._line_open else ""
                self._line_open = False
                print(f"{prefix}[FastNet] {message}", flush=True)
        self._emit("message", text=message)

    def progress_start(self, done: int, total: int | None) -> None:
        with self._progress_lock:
            self._done, self._total, self._progress_last = done, total, 0.0

    def progress(self, amount: int) -> None:
        self.metrics.add_download(amount)
        with self._progress_lock:
            self._done += amount
            now = time.perf_counter()
            if now - self._progress_last < 0.2 and self._done != self._total:
                return
            self._progress_last = now
            done, total = self._done, self._total
            if self.verbose:
                suffix = f" / {total / 1048576:.2f} MiB ({done / total * 100:5.1f} %)" if total else " MiB"
                print(
                    f"\r[FastNet] {done / 1048576:.2f}{suffix} - {self.connections_now} connexion(s)  ",
                    end="",
                    flush=True,
                )
                self._line_open = True
            self._emit("progress", downloaded=done, total=total, connections=self.connections_now)

    # --------------------------------------------------------------- requêtes

    def _timeout(self) -> tuple[float, float]:
        return min(CONNECT_TIMEOUT, max(5, self.timeout)), self.timeout

    def request(
        self, method: str, url: str, headers: dict[str, str] | None = None, stream: bool = False
    ) -> requests.Response:
        """Requête unique ; les en-têtes privés restent sur l'hôte demandé."""
        merged = dict(headers or {})
        if self._private and origin(url) == origin(self.requested_url or url):
            merged = {**self._private, **merged}
        return self._sessions.get().request(
            method, url, headers=merged, stream=stream, timeout=self._timeout(), allow_redirects=True
        )

    def _with_retries(self, action: Callable[[], None], label: str) -> None:
        for attempt in range(1, self.retries + 2):
            try:
                return action()
            except (requests.RequestException, OSError, DownloadError) as error:
                if isinstance(error, OSError) and not isinstance(error, requests.RequestException):
                    if disk_failure(error):
                        raise DiskError("Disque plein pendant le téléchargement.") from error
                if fatal(error):
                    raise
                self.metrics.error()
                if attempt > self.retries:
                    raise
                wait = retry_after(getattr(error, "response", None))
                if wait is None:
                    wait = min(self.retry_base_delay * 2 ** (attempt - 1), 15) * random.uniform(0.75, 1.0)
                self.metrics.retry()
                self.say(f"{label} : {error}. Tentative {attempt + 1}/{self.retries + 1} dans {wait:.1f} s.")
                time.sleep(wait)
        return None

    # ---------------------------------------------------------------- analyse

    def get_file_info(self, url: str) -> dict[str, Any]:
        info: dict[str, Any] = {"size": None, "ranges": False, "url": url, "etag": None, "last_modified": None}
        with contextlib.suppress(requests.ConnectionError, requests.Timeout):
            with self.request("HEAD", url) as response:
                if response.status_code < 400:
                    self._read_info(info, response)
                    length = response.headers.get("Content-Length", "")
                    if length.isdigit():
                        info["size"] = int(length)
                    info["ranges"] = "bytes" in response.headers.get("Accept-Ranges", "").lower()
        # HEAD refusé, ou Range non annoncé : une requête d'un octet tranche.
        if info["size"] is None or not info["ranges"]:
            self._probe(info)
        return info

    @staticmethod
    def _read_info(info: dict[str, Any], response: requests.Response) -> None:
        info["url"] = response.url or info["url"]
        info["etag"] = response.headers.get("ETag") or info["etag"]
        info["last_modified"] = response.headers.get("Last-Modified") or info["last_modified"]

    def _probe(self, info: dict[str, Any]) -> None:
        with contextlib.suppress(requests.ConnectionError, requests.Timeout):
            with self.request("GET", info["url"], headers={"Range": "bytes=0-0"}, stream=True) as response:
                parsed = parse_content_range(response.headers.get("Content-Range"))
                total = parsed[2] if parsed else None
                if response.status_code == 416:
                    if total is not None:
                        info["size"], info["ranges"] = total, True
                    return
                if response.status_code >= 400:
                    return
                self._read_info(info, response)
                info["ranges"] = response.status_code == 206
                length = response.headers.get("Content-Length", "")
                if response.status_code == 206:
                    info["size"] = total if total is not None else info["size"]
                elif length.isdigit():
                    info["size"] = int(length)

    # ------------------------------------------------------------- découpage

    @staticmethod
    def choose_chunk_size(size: int | None) -> int | None:
        """Plus petite requête utile, ou ``None`` si un seul flux suffit."""
        if not size or size < MIN_PARALLEL_SIZE:
            return None
        chunk = next(c for limit, c in PARALLEL_CHUNK_PROFILES if limit is None or size <= limit)
        if -(-size // chunk) > MAX_CHUNKS:
            chunk = (size // MAX_CHUNKS // 4096 + 1) * 4096
        return chunk

    def choose_segments(self, size: int | None) -> int:
        """Nombre maximal de connexions utiles pour ce fichier."""
        chunk = self.choose_chunk_size(size)
        return 1 if not size or chunk is None else max(1, min(self.workers, -(-size // chunk)))

    # --------------------------------------------------------- téléchargement

    def download(self, url: str, output: str | os.PathLike[str], expected_sha256: str | None = None) -> Path:
        url = validate_url(url)
        path = resolve_output(output, url)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.metrics = Metrics()
        self.requested_url = url
        self._expected_sha256 = expected_sha256.lower() if expected_sha256 else None
        try:
            for restart in range(MAX_RESTARTS + 1):
                try:
                    result = self._download_once(url, path)
                    break
                except RemoteChanged as error:
                    # Ne jamais mélanger deux versions du fichier.
                    self._discard_all(path)
                    if restart == MAX_RESTARTS:
                        raise
                    self.say(f"{error} Redémarrage propre.")
        except (KeyboardInterrupt, Interrupted):
            if not self.keep_partial:
                self._discard_all(path)
            raise
        except (requests.RequestException, DownloadError, OSError) as error:
            # Échec définitif : rien à reprendre. Coupure : progression gardée.
            if not self.keep_partial or (fatal(error) and not isinstance(error, DiskError)):
                self._discard_all(path)
            raise
        snapshot = self.metrics.snapshot()
        speed = snapshot["average_speed"] / 1048576
        self.say(
            f"Terminé : {snapshot['downloaded'] / 1048576:.2f} MiB reçus en {snapshot['uptime']:.2f} s "
            f"({speed:.2f} MiB/s, {speed * 8.388608:.1f} Mb/s, {snapshot['retries']} nouvelle(s) tentative(s))."
        )
        self._emit("done", path=str(result), **snapshot)
        return result

    def _download_once(self, url: str, output: Path) -> Path:
        self.say(f"Mode : {self.mode}")
        info = self.get_file_info(url)
        size = info["size"]
        self.say(f"Taille : {size / 1048576:.2f} MiB" if size is not None else "Taille inconnue.")
        if size:
            self._check_space(output, size)
        segments = self.choose_segments(size) if info["ranges"] else 1
        if size and segments > 1:
            try:
                return self._download_parallel_resilient(
                    info["url"], output, size, segments, etag=info["etag"], last_modified=info["last_modified"]
                )
            except RangeUnsupported as error:
                self.say(f"{error} Passage en un seul flux.")
                self.discard(Path(f"{output}.parts"))
        return self.download_normal(info["url"], output, size, etag=info["etag"], last_modified=info["last_modified"])

    def _check_space(self, output: Path, size: int) -> None:
        # Les octets déjà préalloués par une reprise sont déjà comptés.
        reserved = existing_size(Path(f"{output}.parts") / "data")
        free = disk_info(output.parent)["free"]
        needed = max(0, size - reserved) + size // 20 + 16 * 1048576
        if free < needed:
            raise DiskError(
                f"Espace disque insuffisant : {free / 1048576:.1f} MiB libres, {needed / 1048576:.1f} MiB nécessaires."
            )

    # ------------------------------------------------------------ flux unique

    def download_normal(
        self,
        url: str,
        output: str | os.PathLike[str],
        size: int | None = None,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> Path:
        output = Path(output)
        temp = Path(f"{output}.part")
        meta_file = Path(f"{output}.part.json")
        meta = {
            "version": 1,
            "url_sha256": url_key(self.requested_url or url),
            "size": size,
            "etag": etag,
            "last_modified": last_modified,
        }
        self.connections_now = 1
        # Sans preuve qu'il s'agit du même fichier, on ne recolle rien.
        if size is None or _load(meta_file) != meta:
            temp.unlink(missing_ok=True)
        write_json(meta_file, meta)

        def attempt() -> None:
            existing = existing_size(temp)
            if size is not None and existing > size:
                temp.unlink(missing_ok=True)
                existing = 0
            if size and existing == size:
                return
            headers = {}
            if existing:
                headers["Range"] = f"bytes={existing}-"
                if is_strong(etag):
                    headers["If-Range"] = str(etag)
            with self.request("GET", url, headers=headers, stream=True) as response:
                if response.status_code == 416 and existing:
                    temp.unlink(missing_ok=True)
                    raise DownloadError("Reprise refusée par le serveur, départ de zéro.")
                response.raise_for_status()
                if not same_version(response.headers, etag, last_modified):
                    raise RemoteChanged("Le fichier distant a changé pendant le téléchargement.")
                append = False
                if existing and response.status_code == 206:
                    parsed = parse_content_range(response.headers.get("Content-Range"))
                    if parsed is None or parsed[0] != existing or parsed[2] not in (None, size):
                        temp.unlink(missing_ok=True)
                        raise DownloadError("Content-Range incohérent, départ de zéro.")
                    append = True
                encoded = response.headers.get("Content-Encoding", "identity").lower() != "identity"
                self.progress_start(existing if append else 0, None if encoded else size)
                with open(temp, "ab" if append else "wb") as file:
                    for block in response.iter_content(CHUNK_SIZE):
                        file.write(block)
                        self.progress(len(block))
                        if self.limiter:
                            self.limiter.consume(len(block))
            # Un corps compressé d'office n'a pas la taille annoncée.
            if size is not None and not encoded and existing_size(temp) != size:
                raise DownloadError(f"Taille incorrecte : {existing_size(temp)} / {size}.")

        self._with_retries(attempt, "Téléchargement")
        self._finalize(temp, output)
        meta_file.unlink(missing_ok=True)
        return output

    # -------------------------------------------------------------- parallèle

    def _download_parallel_resilient(
        self,
        url: str,
        output: Path,
        size: int,
        segments: int,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> Path:
        """Après échec de toutes les tentatives, reprend avec moitié moins de connexions."""
        workers = segments
        while True:
            try:
                return self.download_parallel(url, output, size, workers, etag=etag, last_modified=last_modified)
            except (requests.RequestException, DownloadError) as error:
                if isinstance(error, (RangeUnsupported, IntegrityError)) or fatal(error) or workers <= 1:
                    raise
                workers = max(1, workers // 2)
                self.say(f"Échec ({error}). Reprise avec {workers} connexion(s) depuis la progression enregistrée.")

    def download_parallel(
        self,
        url: str,
        output: str | os.PathLike[str],
        size: int,
        workers: int,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> Path:
        output = Path(output)
        parts = Path(f"{output}.parts")
        chunk = self.choose_chunk_size(size)
        if chunk is None:
            raise DownloadError("Fichier trop petit pour le découpage.")
        workers = max(1, min(workers, self.workers, -(-size // chunk)))
        try:
            transfer = ParallelTransfer(self, url, parts, size, chunk, workers, etag, last_modified)
            transfer.run()
        except OSError as error:
            if not isinstance(error, requests.RequestException) and disk_failure(error):
                raise DiskError("Disque plein pendant le téléchargement.") from error
            raise
        if existing_size(transfer.data) != size:
            raise DownloadError(f"Taille incorrecte : {existing_size(transfer.data)} / {size}.")
        self._finalize(transfer.data, output)
        self.discard(parts)
        return output

    # ----------------------------------------------------------- finalisation

    def _finalize(self, temp: Path, output: Path) -> None:
        """Vérifie, force l'écriture sur disque, puis renomme. Dans cet ordre."""
        if self._expected_sha256:
            actual = sha256_file(temp)
            if actual != self._expected_sha256:
                self._discard_all(output)
                raise IntegrityError(f"SHA-256 incorrect : {actual} (attendu : {self._expected_sha256}).")
            self.say(f"SHA-256 vérifié : {actual}")
        with open(temp, "r+b") as file:
            os.fsync(file.fileno())
        replace(temp, output)

    def discard(self, parts: Path) -> None:
        shutil.rmtree(parts, ignore_errors=True)

    def _discard_all(self, output: Path) -> None:
        self.discard(Path(f"{output}.parts"))
        for suffix in (".part", ".part.json"):
            with contextlib.suppress(OSError):
                Path(f"{output}{suffix}").unlink(missing_ok=True)


def print_event(event: dict[str, Any]) -> None:
    """Sortie JSON Lines (``--progress json``)."""
    import json

    sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")
    sys.stdout.flush()
