import json
import os
import random
import re
import shutil
import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter

from config import (
    CHUNK_SIZE,
    CONNECT_TIMEOUT,
    MAX_CHUNKS,
    MAX_CONNECTIONS,
    MIN_PARALLEL_SIZE,
    MODES,
    PARALLEL_CHUNK_PROFILES,
)
from core.metrics import Metrics
from download.parallel import ParallelDownloader
from download.resume import existing_size
from download.verifier import sha256_file, verify
from pc.disk import disk_info


class DownloadError(Exception):
    """Erreur d'intégrité ou de téléchargement (réessayable)."""


class RangeUnsupported(DownloadError):
    """Le serveur ignore les en-têtes Range : pas de parallélisme possible."""


class IntegrityError(DownloadError):
    """Le fichier téléchargé ne correspond pas à l'empreinte attendue."""


# Codes HTTP pour lesquels une nouvelle tentative a un sens.
RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}

# Délai maximal imposé par un en-tête Retry-After (secondes).
MAX_RETRY_AFTER = 30

CONTENT_RANGE_RE = re.compile(r"bytes\s+(?:(\d+)-(\d+)|\*)/(\d+|\*)$")

META_VERSION = 3
STATE_VERSION = 1

# Fréquence d'enregistrement de la progression d'un morceau (octets).
STATE_SAVE_BYTES = 1024 * 1024

# Intervalle minimal entre deux écritures du journal de progression
# (secondes) : sur Windows, remplacer state.json à chaque morceau
# terminé coûte plusieurs centaines de millisecondes.
STATE_SAVE_INTERVAL = 0.5


class DownloadManager:

    # Taille minimale pour envisager la segmentation (alias conservé
    # pour compatibilité avec l'ancien nom).
    MIN_SEGMENT_SIZE = MIN_PARALLEL_SIZE

    def __init__(self, mode="balanced", connections=None, verbose=True):

        if mode not in MODES:
            mode = "balanced"

        settings = MODES[mode]

        self.mode = mode
        self.timeout = settings["timeout"]
        self.retries = settings["retries"]
        self.verbose = verbose

        # Nombre de connexions imposé par l'utilisateur (sinon : mode).
        if connections is not None:
            if (
                isinstance(connections, bool)
                or not isinstance(connections, int)
                or not 1 <= connections <= MAX_CONNECTIONS
            ):
                raise ValueError(
                    f"connections doit être un entier de 1 à {MAX_CONNECTIONS}"
                )
            self.workers = connections
        else:
            self.workers = settings["workers"]

        self.connections = connections

        # Délai de base du backoff exponentiel (les tests peuvent le réduire).
        self.retry_base_delay = 2.0

        self.metrics = Metrics()
        self._progress_last = 0.0

        # Sessions HTTP : une session principale (HEAD/sonde/fallback) et
        # une session par thread de téléchargement. Chaque session garde
        # ses connexions TCP/TLS en vie (keep-alive), sans partager un
        # pool unique entre threads.
        self._sessions_lock = threading.Lock()
        self._worker_sessions = []
        self._closed = False
        self._local = threading.local()

        self.session = self._build_session(self.workers + 1)

    # ------------------------------------------------------------------
    # Sessions / cycle de vie
    # ------------------------------------------------------------------

    def _build_session(self, pool_size):

        session = requests.Session()
        session.headers.update({
            # Les octets de Range doivent correspondre au fichier brut.
            "Accept-Encoding": "identity",
        })

        adapter = HTTPAdapter(
            pool_connections=max(1, pool_size),
            pool_maxsize=max(1, pool_size),
            max_retries=0,
        )
        session.mount("http://", adapter)
        session.mount("https://", adapter)

        return session

    def _worker_session(self):

        session = getattr(self._local, "session", None)

        if session is None:
            session = self._build_session(2)
            with self._sessions_lock:
                self._worker_sessions.append(session)
            self._local.session = session

        return session

    def close(self):
        if self._closed:
            return
        self._closed = True

        try:
            self.session.close()
        except Exception:
            pass

        for session in self._worker_sessions:
            try:
                session.close()
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------------
    # Outils réseau
    # ------------------------------------------------------------------

    def _print(self, *args, **kwargs):
        if self.verbose:
            print(*args, **kwargs)

    def _timeout(self):
        return (
            min(CONNECT_TIMEOUT, max(5, self.timeout)),
            self.timeout,
        )

    def _get(self, url, start=0, end=None, session=None):

        headers = {}

        if start or end is not None:
            last = "" if end is None else end
            headers["Range"] = f"bytes={start}-{last}"

        client = session or self.session

        return client.get(
            url,
            headers=headers,
            stream=True,
            timeout=self._timeout(),
        )

    @staticmethod
    def _parse_content_range(value):
        """Renvoie (début, fin, total) ou None si l'en-tête est absent/invalide."""
        if not value:
            return None
        match = CONTENT_RANGE_RE.match(value.strip())
        if not match:
            return None
        start = int(match.group(1)) if match.group(1) is not None else None
        end = int(match.group(2)) if match.group(2) is not None else None
        total = None if match.group(3) == "*" else int(match.group(3))
        return start, end, total

    @staticmethod
    def _retry_after(response):
        if response is None:
            return None
        value = response.headers.get("Retry-After")
        if not value:
            return None
        value = value.strip()
        if value.isdigit():
            return float(min(int(value), MAX_RETRY_AFTER))
        try:
            moment = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        if moment is None:
            return None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        delay = (moment - datetime.now(timezone.utc)).total_seconds()
        return max(0.0, min(delay, MAX_RETRY_AFTER))

    def _with_retries(self, action, label):

        attempts = self.retries + 1
        last_error = None

        for attempt in range(1, attempts + 1):

            wait = None

            try:
                return action()

            except (RangeUnsupported, IntegrityError):
                raise

            except requests.HTTPError as error:
                response = error.response
                status = response.status_code if response is not None else 0

                # Erreur définitive (404, 403...) : inutile de réessayer.
                if 400 <= status < 500 and status not in RETRYABLE_STATUS:
                    raise

                last_error = error
                wait = self._retry_after(response)

            except (requests.RequestException, OSError, DownloadError) as error:
                last_error = error

            self.metrics.error()

            if attempt < attempts:

                if wait is None:
                    wait = min(
                        self.retry_base_delay * (2 ** (attempt - 1)),
                        15,
                    )
                    # Étale les relances des workers : sans jitter, tous
                    # les morceaux en échec se reconnectent en même temps
                    # et reproduisent le pic de congestion.
                    wait *= random.uniform(0.75, 1.0)

                self.metrics.retry()

                self._print(
                    f"\n[FastNet] {label} : erreur ({last_error}). "
                    f"Nouvelle tentative {attempt + 1}/{attempts} dans {wait:g}s..."
                )

                if wait > 0:
                    time.sleep(wait)

        raise last_error

    # ------------------------------------------------------------------
    # Analyse
    # ------------------------------------------------------------------

    def get_file_info(self, url):

        info = {
            "size": None,
            "ranges": False,
            "url": url,
            "etag": None,
            "last_modified": None,
        }

        try:
            response = self.session.head(
                url,
                allow_redirects=True,
                timeout=self._timeout(),
            )

            try:
                if response.status_code < 400:

                    info["url"] = response.url
                    info["etag"] = response.headers.get("ETag")
                    info["last_modified"] = response.headers.get("Last-Modified")

                    size = response.headers.get("Content-Length", "")

                    if size.isdigit():
                        info["size"] = int(size)

                    accept = response.headers.get("Accept-Ranges", "")
                    info["ranges"] = "bytes" in accept.lower()

            finally:
                response.close()

        except requests.RequestException:
            pass

        # Certains serveurs refusent HEAD ou n'annoncent pas Range :
        # on vérifie directement avec une petite requête Range.
        if info["size"] is None or not info["ranges"]:
            info = self._probe(info)

        return info

    def _probe(self, info):

        try:
            response = self._get(info["url"], 0, 0)

            with response:

                if response.status_code == 416:
                    # Fichier vide : « bytes */0 ».
                    parsed = self._parse_content_range(
                        response.headers.get("Content-Range")
                    )
                    if parsed and parsed[2] is not None:
                        info["size"] = parsed[2]
                        info["ranges"] = True
                    return info

                response.raise_for_status()

                if response.url:
                    info["url"] = response.url

                if info["etag"] is None:
                    info["etag"] = response.headers.get("ETag")
                if info["last_modified"] is None:
                    info["last_modified"] = response.headers.get("Last-Modified")

                if response.status_code == 206:

                    parsed = self._parse_content_range(
                        response.headers.get("Content-Range")
                    )

                    if parsed and parsed[2] is not None:
                        info["size"] = parsed[2]

                    info["ranges"] = True

                else:

                    info["ranges"] = False

                    size = response.headers.get("Content-Length", "")

                    if size.isdigit():
                        info["size"] = int(size)

        except requests.RequestException:
            pass

        return info

    # ------------------------------------------------------------------
    # Choix du découpage
    # ------------------------------------------------------------------

    @staticmethod
    def choose_chunk_size(size):
        """Taille d'un morceau, ou None si un seul flux suffit.

        Ne dépend que de la taille du fichier : le même fichier garde le
        même découpage même si le mode ou --connections change.
        """

        if not size or size < MIN_PARALLEL_SIZE:
            return None

        chunk = PARALLEL_CHUNK_PROFILES[-1][1]

        for limit, candidate in PARALLEL_CHUNK_PROFILES:
            if limit is None or size <= limit:
                chunk = candidate
                break

        # Garde-fou pour les fichiers gigantesques : pas plus de
        # MAX_CHUNKS morceaux.
        chunks = (size + chunk - 1) // chunk
        if chunks > MAX_CHUNKS:
            per_chunk = (size + MAX_CHUNKS - 1) // MAX_CHUNKS
            chunk = ((per_chunk + 4095) // 4096) * 4096

        return chunk

    def choose_segments(self, size):
        """Nombre de connexions parallèles utiles pour ce fichier."""

        if not size:
            return 1

        chunk = self.choose_chunk_size(size)

        if chunk is None:
            return 1

        chunks = (size + chunk - 1) // chunk

        return max(1, min(self.workers, chunks))

    # ------------------------------------------------------------------
    # Téléchargement
    # ------------------------------------------------------------------

    def download(self, url, output, expected_sha256=None):

        output = Path(output)
        output.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.metrics = Metrics()
        self._progress_last = 0.0

        self._print(f"[FastNet] Mode : {self.mode}")
        self._print("[FastNet] Analyse du fichier...")

        info = self.get_file_info(url)

        size = info["size"]
        ranges = info["ranges"]
        url = info["url"]

        if size is not None:
            self._print(
                f"[FastNet] Taille : "
                f"{size / 1024 / 1024:.2f} MiB"
            )
        else:
            self._print(
                "[FastNet] Taille inconnue."
            )

        # Vérification de l'espace disque avant de commencer (évite de
        # remplir le disque ou d'échouer après des heures).
        if size:
            free = disk_info(output.parent)["free"]
            needed = int(size * 1.05) + 16 * 1024 * 1024
            if free < needed:
                raise DownloadError(
                    f"Espace disque insuffisant : "
                    f"{free / 1024 / 1024:.1f} MiB libres, "
                    f"{needed / 1024 / 1024:.1f} MiB nécessaires."
                )

        # Le serveur ne permet pas les Range, taille inconnue ou vide.
        if not ranges or size is None or size == 0:

            if size is None or size == 0:
                self._print("[FastNet] Téléchargement en un seul flux.")
            else:
                self._print(
                    "[FastNet] Segmentation indisponible."
                )

            result = self.download_normal(
                url,
                output,
                size
            )

        else:

            segments = self.choose_segments(size)

            if segments <= 1:

                self._print(
                    "[FastNet] Fichier trop petit "
                    "pour la segmentation."
                )

                result = self.download_normal(
                    url,
                    output,
                    size
                )

            else:

                chunk = self.choose_chunk_size(size)
                chunks = (size + chunk - 1) // chunk

                self._print(
                    f"[FastNet] Segmentation : {chunks} morceaux, "
                    f"{segments} connexions parallèles"
                )

                try:

                    result = self._download_parallel_resilient(
                        url,
                        output,
                        size,
                        segments,
                        etag=info["etag"],
                        last_modified=info["last_modified"],
                    )

                except RangeUnsupported:

                    self._print(
                        "[FastNet] Le serveur refuse le parallélisme, "
                        "téléchargement normal."
                    )

                    shutil.rmtree(
                        str(output) + ".parts",
                        ignore_errors=True
                    )

                    result = self.download_normal(
                        url,
                        output,
                        size
                    )

        # Vérification optionnelle de l'empreinte SHA-256.
        if expected_sha256:
            actual = sha256_file(result)
            if not verify(result, expected_sha256):
                Path(result).unlink(missing_ok=True)
                raise IntegrityError(
                    f"SHA-256 incorrect : {actual} "
                    f"(attendu : {expected_sha256.lower()})"
                )
            self._print(f"[FastNet] SHA-256 vérifié : {actual}")

        if self.verbose:
            snapshot = self.metrics.snapshot()
            self._print(
                f"[FastNet] Débit moyen : "
                f"{snapshot['average_speed'] / 1024 / 1024:.2f} MiB/s "
                f"({snapshot['downloaded'] / 1024 / 1024:.2f} MiB en "
                f"{snapshot['uptime']:.2f} s, "
                f"{snapshot['retries']} nouvelle(s) tentative(s))"
            )

        return result

    def _single_progress(self, downloaded, size):

        if not self.verbose:
            return

        now = time.perf_counter()

        if now - self._progress_last < 0.2 and not (size and downloaded >= size):
            return

        self._progress_last = now

        if size:
            print(
                f"\r[FastNet] {downloaded / 1024 / 1024:.2f} / "
                f"{size / 1024 / 1024:.2f} MiB "
                f"({downloaded / size * 100:5.1f} %)",
                end="",
                flush=True,
            )
        else:
            print(
                f"\r[FastNet] {downloaded / 1024 / 1024:.2f} MiB",
                end="",
                flush=True,
            )

    def download_normal(self, url, output, size=None):

        output = Path(output)
        temp = Path(str(output) + ".part")

        def attempt():

            existing = existing_size(temp)

            # Déjà entièrement téléchargé lors d'une tentative précédente.
            if size and existing == size:
                return

            if size and existing > size:
                temp.unlink(missing_ok=True)
                existing = 0

            response = self._get(url, existing) if existing else self._get(url)

            with response:

                if response.status_code == 416 and existing:

                    # Fichier partiel incohérent : on repart de zéro
                    temp.unlink(missing_ok=True)

                    raise DownloadError(
                        "reprise impossible, redémarrage"
                    )

                response.raise_for_status()

                append = False

                if existing and response.status_code == 206:

                    parsed = self._parse_content_range(
                        response.headers.get("Content-Range")
                    )

                    coherent = (
                        parsed is not None
                        and parsed[0] == existing
                        and (
                            parsed[2] is None
                            or size is None
                            or parsed[2] == size
                        )
                    )

                    if not coherent:
                        # Ne jamais recoller des octets qui ne commencent
                        # pas exactement à la position demandée.
                        temp.unlink(missing_ok=True)
                        raise DownloadError(
                            "réponse Range incohérente, redémarrage"
                        )

                    append = True

                # Sinon (200, ou pas de fichier partiel) : le serveur
                # ignore Range ou on démarre de zéro -> écrasement.
                mode = "ab" if append else "wb"

                downloaded = existing if append else 0

                with open(temp, mode) as file:

                    for chunk in response.iter_content(
                        chunk_size=CHUNK_SIZE
                    ):

                        if not chunk:
                            continue

                        file.write(chunk)

                        downloaded += len(chunk)
                        self.metrics.add_download(len(chunk))
                        self._single_progress(downloaded, size)

            if size is not None and existing_size(temp) != size:

                raise DownloadError(
                    f"Taille incorrecte : "
                    f"{existing_size(temp)} / {size}"
                )

        self._with_retries(attempt, "Téléchargement")

        os.replace(temp, output)

        if self.verbose:
            print("\n[FastNet] Téléchargement terminé.")

        return output

    # ------------------------------------------------------------------
    # Téléchargement parallèle : un seul fichier temporaire préalloué,
    # écrit à des positions distinctes par les workers (pas d'assemblage
    # final ni de dizaines de fichiers de morceaux).
    # ------------------------------------------------------------------

    def _download_parallel_resilient(
        self,
        url,
        output,
        size,
        segments,
        etag=None,
        last_modified=None,
    ):
        """Télécharge en parallèle, en réduisant la concurrence en cas d'échec.

        Sur une liaison saturée ou instable, plusieurs connexions
        simultanées peuvent expirer ensemble. Comme l'état est enregistré
        dans ``.parts``, on reprend alors avec la moitié des connexions
        (jusqu'à 1) sans retélécharger les morceaux déjà complets.
        """

        workers = segments

        while True:

            try:
                return self.download_parallel(
                    url,
                    output,
                    size,
                    workers,
                    etag=etag,
                    last_modified=last_modified,
                )

            except RangeUnsupported:
                raise

            except (requests.RequestException, DownloadError) as error:

                if workers <= 1:
                    raise

                next_workers = max(1, workers // 2)

                self._print(
                    f"\n[FastNet] Échec avec {workers} connexions "
                    f"({error}). Reprise avec {next_workers} connexion(s) "
                    f"à partir de la progression enregistrée..."
                )

                workers = next_workers

    @staticmethod
    def _load_progress(state_file, data_file, chunks, chunk_size, size):
        """Charge le journal de progression, ou renvoie des zéros."""

        def empty():
            return [0] * chunks

        if not data_file.exists() or existing_size(data_file) != size:
            return empty()

        try:
            payload = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return empty()

        if not isinstance(payload, dict) or payload.get("version") != STATE_VERSION:
            return empty()

        values = payload.get("progress")

        if not isinstance(values, list) or len(values) != chunks:
            return empty()

        progress = []

        for index, value in enumerate(values):
            expected = min(chunk_size, size - index * chunk_size)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 0
                or value > expected
            ):
                return empty()
            progress.append(value)

        return progress

    def download_chunk(
        self,
        url,
        data_file,
        io_lock,
        index,
        start,
        end,
        size,
        initial=0,
        on_progress=None,
        on_state=None,
    ):
        """Télécharge (ou reprend) [start, end] dans data_file à l'offset start."""

        expected = end - start + 1
        session = self._worker_session()

        if not isinstance(initial, int) or initial < 0 or initial > expected:
            initial = 0

        state_box = {"current": initial, "persisted": initial}

        def attempt():

            current = state_box["current"]

            if current == expected:
                if on_state is not None:
                    on_state(index, current)
                return

            # Boucle interne : si le serveur tronque proprement un Range
            # (ou si une connexion se ferme avant la fin sans erreur), on
            # redemande simplement la suite sans consommer une retry.
            while current < expected:

                real_start = start + current
                before = current

                response = self._get(
                    url, real_start, end, session=session
                )

                with response:

                    if response.status_code == 200:
                        raise RangeUnsupported(
                            f"Morceau {index + 1} : le serveur ignore Range"
                        )

                    if response.status_code != 206:
                        response.raise_for_status()
                        raise RangeUnsupported(
                            f"Morceau {index + 1} : "
                            f"HTTP {response.status_code} au lieu de 206"
                        )

                    parsed = self._parse_content_range(
                        response.headers.get("Content-Range")
                    )

                    coherent = (
                        parsed is not None
                        and parsed[0] == real_start
                        and (parsed[2] is None or parsed[2] == size)
                    )

                    if not coherent:

                        if current > 0:
                            # Reprise incohérente : on repart du début
                            # du morceau au lieu d'empiler des octets faux.
                            current = 0
                            state_box["current"] = 0
                            state_box["persisted"] = 0
                            if on_state is not None:
                                on_state(index, 0)
                            continue

                        # Réponse incohérente dès le début d'un morceau :
                        # le serveur ne respecte pas Range, on bascule sur
                        # le téléchargement en un seul flux.
                        raise RangeUnsupported(
                            f"Morceau {index + 1} : Content-Range incohérent "
                            f"({response.headers.get('Content-Range')!r}, "
                            f"attendu {real_start}-{end}/{size})"
                        )

                    if parsed[1] is not None and parsed[1] > end:
                        raise RangeUnsupported(
                            f"Morceau {index + 1} : le serveur ignore "
                            f"la borne de fin du Range"
                        )

                    for chunk in response.iter_content(
                        chunk_size=CHUNK_SIZE
                    ):

                        if not chunk:
                            continue

                        remaining = expected - current
                        if len(chunk) > remaining:
                            chunk = chunk[:remaining]

                        offset = start + current

                        with io_lock:
                            data_file.seek(offset)
                            data_file.write(chunk)

                        current += len(chunk)
                        state_box["current"] = current

                        if on_progress is not None:
                            on_progress(len(chunk))

                        if (
                            on_state is not None
                            and current - state_box["persisted"] >= STATE_SAVE_BYTES
                        ):
                            on_state(index, current)
                            state_box["persisted"] = current

                if current == before:
                    raise DownloadError(
                        f"Morceau {index + 1} incomplet : "
                        f"{current} / {expected}"
                    )

                if on_state is not None and current > state_box["persisted"]:
                    on_state(index, current)
                    state_box["persisted"] = current

            if on_state is not None:
                on_state(index, current)

        self._with_retries(attempt, f"Morceau {index + 1}")

        return index

    def download_parallel(
        self,
        url,
        output,
        size,
        workers,
        etag=None,
        last_modified=None,
    ):

        output = Path(output)
        parts_dir = Path(str(output) + ".parts")

        chunk_size = self.choose_chunk_size(size)
        if chunk_size is None:
            raise DownloadError("Fichier trop petit pour le découpage.")

        chunks = (size + chunk_size - 1) // chunk_size
        workers = max(1, min(workers, self.workers, chunks))

        # Les données déjà téléchargées ne sont réutilisables que si le
        # découpage ET la version distante du fichier sont identiques.
        meta = {
            "version": META_VERSION,
            "url": url,
            "size": size,
            "etag": etag,
            "last_modified": last_modified,
            "chunk_size": chunk_size,
            "chunks": chunks,
        }

        meta_file = parts_dir / "meta.json"
        state_file = parts_dir / "state.json"
        data_file = parts_dir / "data"

        if parts_dir.exists():

            try:
                previous = json.loads(
                    meta_file.read_text(encoding="utf-8")
                )
            except (OSError, ValueError):
                previous = None

            if previous != meta:

                self._print(
                    "[FastNet] Découpage ou version du fichier différente, "
                    "les morceaux précédents sont ignorés."
                )

                shutil.rmtree(parts_dir, ignore_errors=True)

        parts_dir.mkdir(parents=True, exist_ok=True)

        temporary_meta = meta_file.with_suffix(".json.tmp")
        temporary_meta.write_text(
            json.dumps(meta, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(temporary_meta, meta_file)

        progress = self._load_progress(
            state_file, data_file, chunks, chunk_size, size
        )

        already = sum(progress)

        if already:
            self._print(
                f"[FastNet] Reprise : "
                f"{already / 1024 / 1024:.2f} MiB déjà téléchargés."
            )

        if existing_size(data_file) != size:
            # Fichier temporaire unique préalloué : chaque worker écrit
            # directement à sa position, sans étape d'assemblage.
            with open(data_file, "wb") as handle:
                handle.truncate(size)

        initial_progress = list(progress)
        state_lock = threading.Lock()
        io_lock = threading.Lock()
        stop_event = threading.Event()
        progress_lock = threading.Lock()
        progress_ui = {"done": already, "last": 0.0}

        last_save = {"time": 0.0}

        def write_state():
            temporary = state_file.with_suffix(".json.tmp")
            temporary.write_text(
                json.dumps(
                    {"version": STATE_VERSION, "progress": progress}
                ),
                encoding="utf-8",
            )
            os.replace(temporary, state_file)
            last_save["time"] = time.perf_counter()

        def save_state(index, value, force=False):
            with state_lock:
                progress[index] = value
                now = time.perf_counter()
                if not force and now - last_save["time"] < STATE_SAVE_INTERVAL:
                    return
                write_state()

        def flush_state():
            with state_lock:
                write_state()

        def on_progress(amount):
            with progress_lock:
                self.metrics.add_download(amount)
                progress_ui["done"] += amount
                now = time.perf_counter()
                if self.verbose and (
                    now - progress_ui["last"] >= 0.2
                    or progress_ui["done"] >= size
                ):
                    progress_ui["last"] = now
                    pct = progress_ui["done"] / size * 100
                    print(
                        f"\r[FastNet] {progress_ui['done'] / 1024 / 1024:.2f} / "
                        f"{size / 1024 / 1024:.2f} MiB "
                        f"({pct:5.1f} %) — {workers} connexions",
                        end="",
                        flush=True,
                    )

        self._print(
            f"[FastNet] Téléchargement parallèle "
            f"avec {workers} connexions..."
        )

        downloader = ParallelDownloader(workers)

        handle = open(data_file, "r+b", buffering=0)

        try:

            def task(index):

                if stop_event.is_set():
                    return index

                start = index * chunk_size
                end = min(size, start + chunk_size) - 1

                return self.download_chunk(
                    url,
                    handle,
                    io_lock,
                    index,
                    start,
                    end,
                    size,
                    initial=initial_progress[index],
                    on_progress=on_progress,
                    on_state=save_state,
                )

            try:
                downloader.run(
                    range(chunks),
                    task,
                    stop_event=stop_event,
                )
            except Exception:
                stop_event.set()
                try:
                    flush_state()
                except OSError:
                    pass
                raise

        finally:
            handle.close()

        if self.verbose:
            print()

        self._print("[FastNet] Finalisation...")

        # Vérification finale : toutes les tranches sont complètes.
        for index, value in enumerate(progress):
            expected = min(chunk_size, size - index * chunk_size)
            if value != expected:
                raise DownloadError(
                    f"Morceau {index + 1} manquant ou incomplet."
                )

        final_size = existing_size(data_file)

        if final_size != size:

            raise DownloadError(
                f"Taille incorrecte : "
                f"{final_size} / {size}"
            )

        os.replace(data_file, output)

        # Nettoyage des métadonnées de reprise.
        shutil.rmtree(parts_dir, ignore_errors=True)

        if self.verbose:
            print(
                "[FastNet] Téléchargement terminé."
            )

        return output
