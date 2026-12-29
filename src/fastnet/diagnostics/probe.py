"""Sondes actives bornées dans le temps : latence, DNS, première requête."""

import math
import secrets
import socket
import ssl
import statistics
import struct
import threading
import time
from collections.abc import Callable
from itertools import pairwise
from typing import Any
from urllib.parse import urlsplit

from . import icmp

Probe = Callable[[], float | None]


def percentile(values: list[float], fraction: float) -> float:
    """Percentile par rang le plus proche (pas d'interpolation inventée)."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def summarize(values: list[float], sent: int) -> dict[str, Any]:
    """Statistiques d'une série ; la gigue est l'écart absolu moyen successif."""
    received = len(values)
    result: dict[str, Any] = {
        "sent": sent,
        "received": received,
        "loss_pct": round((sent - received) / sent * 100, 1) if sent else None,
        "p50_ms": None,
        "p95_ms": None,
        "mean_ms": None,
        "min_ms": None,
        "max_ms": None,
        "jitter_ms": None,
    }
    if values:
        result.update(
            p50_ms=round(statistics.median(values), 2),
            p95_ms=round(percentile(values, 0.95), 2),
            mean_ms=round(statistics.fmean(values), 2),
            min_ms=round(min(values), 2),
            max_ms=round(max(values), 2),
        )
    if received >= 2:
        gaps = [abs(b - a) for a, b in pairwise(values)]
        result["jitter_ms"] = round(statistics.fmean(gaps), 2)
    return result


def tcp_probe(address: str, port: int, timeout: float) -> float | None:
    started = time.perf_counter()
    try:
        with socket.create_connection((address, port), timeout=timeout):
            return (time.perf_counter() - started) * 1000
    except ConnectionRefusedError:
        # Un refus prouve que la cible a répondu.
        return (time.perf_counter() - started) * 1000
    except OSError:
        return None


def sample(
    probe: Probe, samples: int = 20, warmup: int = 2, interval: float = 0.05, budget: float = 12.0
) -> dict[str, Any]:
    """Série de mesures ; s'arrête au budget ou après 4 silences au départ."""
    deadline = time.monotonic() + budget
    for _ in range(warmup):
        if probe() is None:
            break
    values: list[float] = []
    sent = 0
    while sent < samples and time.monotonic() < deadline:
        value = probe()
        sent += 1
        if value is not None:
            values.append(value)
        elif not values and sent >= 4:
            break
        time.sleep(interval)
    result = summarize(values, sent)
    result["complete"] = sent >= samples
    return result


def latency(
    address: str, tcp_port: int | None = 443, samples: int = 20, timeout: float = 2.5, budget: float = 12.0
) -> dict[str, Any]:
    """ICMP d'abord ; repli TCP si l'ICMP est filtré ou interdit.

    Le délai de 2,5 s évite de compter comme perdue une réponse 4G lente.
    """
    counter = iter(range(1, 1 << 16))
    result: dict[str, Any] | None = None
    try:
        result = sample(lambda: icmp.echo(address, timeout, next(counter)), samples=samples, budget=budget)
        result["method"] = "icmp"
    except icmp.IcmpUnavailable:
        result = None
    if tcp_port and (result is None or result["received"] == 0):
        fallback = sample(lambda: tcp_probe(address, tcp_port, timeout), samples=samples, budget=budget)
        fallback["method"] = "tcp"
        if result is None or fallback["received"]:
            return fallback
    if result is None:
        result = {**summarize([], 0), "method": "none", "complete": False}
    return result


# -------------------------------------------------------------------- DNS


def dns_query(server: str, name: str, timeout: float = 2.0, port: int = 53) -> float | None:
    """Requête A directe en UDP, sans passer par le cache du système."""
    identifier = secrets.randbits(16)
    question = b"".join(bytes([len(p)]) + p for p in name.encode("ascii").split(b".")) + b"\0"
    packet = struct.pack("!6H", identifier, 0x0100, 1, 0, 0, 0) + question + struct.pack("!2H", 1, 1)
    started = time.perf_counter()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.connect((server, port))
            sock.send(packet)
            reply = sock.recv(1024)
    except OSError:
        return None
    if len(reply) < 12 or struct.unpack("!H", reply[:2])[0] != identifier or reply[3] & 0x0F != 0:
        return None
    return (time.perf_counter() - started) * 1000


DNS_NAMES = ("google.com", "wikipedia.org", "facebook.com", "youtube.com", "microsoft.com")


def dns_server(server: str) -> dict[str, Any]:
    values = [dns_query(server, name) for name in DNS_NAMES]
    good = [v for v in values if v is not None]
    return {
        "median_ms": round(statistics.median(good), 2) if good else None,
        "failures": len(values) - len(good),
        "queries": len(values),
    }


# -------------------------------------------------------- première requête


def first_request(url: str, timeout: float = 5.0) -> dict[str, Any]:
    """Durées DNS, TCP, TLS et TTFB d'une requête HEAD neuve."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    result: dict[str, Any] = {"dns_ms": None, "tcp_ms": None, "tls_ms": None, "ttfb_ms": None, "failed_at": None}
    stage = "dns"
    sock: socket.socket | None = None
    try:
        mark = time.perf_counter()
        family, kind, proto, _, address = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)[0]
        now = time.perf_counter()
        result["dns_ms"], mark, stage = round((now - mark) * 1000, 2), now, "tcp"
        sock = socket.socket(family, kind, proto)
        sock.settimeout(timeout)
        sock.connect(address)
        now = time.perf_counter()
        result["tcp_ms"], mark = round((now - mark) * 1000, 2), now
        if parts.scheme == "https":
            stage = "tls"
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
            now = time.perf_counter()
            result["tls_ms"], mark = round((now - mark) * 1000, 2), now
        stage = "ttfb"
        path = parts.path or "/"
        sock.sendall(f"HEAD {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode("ascii"))
        if not sock.recv(1):
            raise OSError("réponse vide")
        result["ttfb_ms"] = round((time.perf_counter() - mark) * 1000, 2)
    except (OSError, UnicodeError):
        result["failed_at"] = stage
    finally:
        if sock is not None:
            sock.close()
    return result


# -------------------------------------------------------------- bufferbloat


def bufferbloat(address: str, url: str, idle_ms: float | None, max_bytes: int, seconds: float = 8.0) -> dict[str, Any]:
    """Latence pendant un téléchargement réel, borné en octets et en durée."""
    import requests

    state: dict[str, Any] = {"bytes": 0, "started": None, "elapsed": 0.0, "error": None}
    stop = threading.Event()

    def pull() -> None:
        try:
            with requests.get(url, stream=True, timeout=(5, 5), headers={"Accept-Encoding": "identity"}) as response:
                response.raise_for_status()
                state["started"] = time.monotonic()
                for block in response.iter_content(16 * 1024):
                    state["bytes"] += len(block)
                    state["elapsed"] = time.monotonic() - state["started"]
                    if stop.is_set() or state["bytes"] >= max_bytes:
                        break
        except requests.RequestException as error:
            state["error"] = type(error).__name__

    thread = threading.Thread(target=pull, daemon=True)
    thread.start()
    values: list[float] = []
    sent = 0
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and thread.is_alive():
        if state["bytes"]:
            try:
                value = icmp.echo(address, 2.0, 1000 + sent)
            except icmp.IcmpUnavailable:
                value = tcp_probe(address, 443, 2.0)
            sent += 1
            if value is not None:
                values.append(value)
        time.sleep(0.05)
    stop.set()
    thread.join(timeout=6)
    loaded = summarize(values, sent)
    increase = None
    if idle_ms is not None and loaded["p50_ms"] is not None and len(values) >= 5:
        increase = round(max(0.0, loaded["p50_ms"] - idle_ms), 2)
    mbps = round(state["bytes"] * 8 / state["elapsed"] / 1e6, 2) if state["elapsed"] > 0 else None
    return {
        "idle_p50_ms": idle_ms,
        "loaded": loaded,
        "increase_ms": increase,
        "grade": grade_bufferbloat(increase),
        "bytes": state["bytes"],
        "download_mbps": mbps,
        "error": state["error"],
    }


def grade_bufferbloat(increase: float | None) -> str:
    if increase is None:
        return "unknown"
    if increase < 30:
        return "good"
    return "moderate" if increase < 100 else "severe"
