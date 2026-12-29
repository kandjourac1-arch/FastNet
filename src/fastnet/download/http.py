"""Règles HTTP : sessions, Range, validateurs, Retry-After, redirections."""

import re
import socket
import threading
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin

import requests
from requests.adapters import HTTPAdapter

from fastnet import __version__
from fastnet.config import MAX_REDIRECTS
from fastnet.security import origin, validate_url

RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}

# Codes qui demandent de ralentir (et pas seulement de réessayer).
CONGESTION_STATUS = {429, 503}

# Attente maximale acceptée. Au-delà, on échoue clairement au lieu de
# réessayer plus tôt que ce que le serveur demande.
MAX_RETRY_AFTER = 120.0

_CONTENT_RANGE_RE = re.compile(r"bytes\s+(?:(\d+)-(\d+)|\*)/(\d+|\*)$")


def parse_content_range(value: str | None) -> tuple[int | None, int | None, int | None] | None:
    """(début, fin, total) ou ``None`` si l'en-tête est absent ou invalide."""
    match = _CONTENT_RANGE_RE.match(value.strip()) if value else None
    if not match:
        return None
    start = int(match[1]) if match[1] is not None else None
    end = int(match[2]) if match[2] is not None else None
    total = None if match[3] == "*" else int(match[3])
    if start is not None and end is not None and (end < start or (total is not None and end >= total)):
        return None
    return start, end, total


def retry_after(response: requests.Response | None) -> float | None:
    """Délai demandé en secondes (forme entière ou date HTTP), non plafonné."""
    value = response.headers.get("Retry-After", "").strip() if response is not None else ""
    if not value:
        return None
    if value.isdigit():
        return float(value)
    try:
        moment = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return max(0.0, (moment - datetime.now(timezone.utc)).total_seconds())


def is_strong(etag: str | None) -> bool:
    return bool(etag) and not str(etag).startswith("W/")


def same_version(headers: Any, etag: str | None, last_modified: str | None) -> bool:
    """Faux si la réponse décrit une autre version que celle attendue."""
    found = headers.get("ETag")
    if etag and found:
        return bool(found.removeprefix("W/") == etag.removeprefix("W/"))
    modified = headers.get("Last-Modified")
    return not (last_modified and modified and modified != last_modified)


def certificate_failure(error: BaseException) -> bool:
    text = str(error)
    return isinstance(error, requests.exceptions.SSLError) and (
        "CERTIFICATE_VERIFY_FAILED" in text or "doesn't match" in text or "certificate" in text.lower()
    )


class _BoundAdapter(HTTPAdapter):
    """Adaptateur dont les sockets partent d'une adresse locale choisie."""

    def __init__(self, source: str | None, pool: int):
        self._source = source
        super().__init__(pool_connections=pool, pool_maxsize=pool, max_retries=0)

    def init_poolmanager(self, *args: Any, **kwargs: Any) -> None:
        if self._source:
            kwargs["source_address"] = (self._source, 0)
        super().init_poolmanager(*args, **kwargs)


class SafeSession(requests.Session):
    """Redirections bornées, sans perte de TLS ni fuite d'en-têtes privés."""

    def __init__(self, private_headers: dict[str, str] | None = None, source: str | None = None, pool: int = 2):
        super().__init__()
        self.max_redirects = MAX_REDIRECTS
        self.private_headers = dict(private_headers or {})
        self.headers.update(
            {
                "User-Agent": f"FastNet/{__version__}",
                # Les octets de Range doivent être ceux du fichier brut.
                "Accept-Encoding": "identity",
            }
        )
        adapter = _BoundAdapter(source, max(1, pool))
        self.mount("http://", adapter)
        self.mount("https://", adapter)

    def get_redirect_target(self, resp: requests.Response) -> str | None:
        target: str | None = super().get_redirect_target(resp)
        if target is not None and resp.url:
            absolute = validate_url(urljoin(resp.url, target))
            if resp.url.lower().startswith("https://") and absolute.lower().startswith("http://"):
                raise requests.exceptions.InvalidURL("Redirection refusée : passage de https à http.")
        return target

    def rebuild_auth(self, prepared_request: requests.PreparedRequest, response: requests.Response) -> None:
        super().rebuild_auth(prepared_request, response)
        previous, current = response.request.url or "", prepared_request.url or ""
        if origin(previous) != origin(current):
            for name in (*self.private_headers, "Authorization", "Cookie"):
                prepared_request.headers.pop(name, None)


class SessionPool:
    """Une session par thread : connexions gardées en vie, aucun partage."""

    def __init__(self, private_headers: dict[str, str] | None = None, source: str | None = None):
        self._args = (private_headers, source)
        self._local = threading.local()
        self._lock = threading.Lock()
        self._all: list[SafeSession] = []

    def get(self) -> SafeSession:
        session: SafeSession | None = getattr(self._local, "session", None)
        if session is None:
            session = SafeSession(*self._args)
            self._local.session = session
            with self._lock:
                self._all.append(session)
        return session

    def close(self) -> None:
        with self._lock:
            for session in self._all:
                session.close()
            self._all.clear()


def interface_address(name: str) -> str:
    """Adresse IPv4 d'une carte, pour faire partir le trafic par elle."""
    import psutil

    addresses = psutil.net_if_addrs()
    if name not in addresses:
        raise ValueError(f"Carte inconnue : {name} (disponibles : {', '.join(sorted(addresses))})")
    stats = psutil.net_if_stats().get(name)
    if stats is not None and not stats.isup:
        raise ValueError(f"La carte « {name} » n'a pas de lien actif : vérifiez le câble (fastnet ethernet).")
    for address in addresses[name]:
        if address.family == socket.AF_INET and not address.address.startswith("169.254."):
            return str(address.address)
    raise ValueError(f"La carte « {name} » n'a pas d'adresse IPv4 utilisable.")
