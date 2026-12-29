"""Limitation de débit partagée entre connexions."""

import re
import threading
import time
from collections.abc import Callable


class RateLimiter:
    """Seau à jetons ; la lecture ralentit et TCP freine l'émetteur."""

    def __init__(
        self,
        bytes_per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], object] = time.sleep,
    ):
        if bytes_per_second <= 0:
            raise ValueError("la limite doit être positive")
        self.rate = float(bytes_per_second)
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next = clock()

    def consume(self, amount: int) -> None:
        with self._lock:
            now = self._clock()
            # Au plus 100 ms d'avance accumulée : pas de rafale après une pause.
            self._next = max(self._next, now - 0.1) + amount / self.rate
            wait = self._next - now
        if wait > 0:
            self._sleep(wait)


def parse_rate(text: str) -> float:
    """« 500K », « 2M » ou « 1.5G » octets par seconde (base 1024)."""
    match = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*([kmg]?)(?:i?[bo])?(?:/s)?", text.strip().lower())
    value = float(match[1].replace(",", ".")) * 1024 ** " kmg".index(match[2] or " ") if match else 0
    if value < 1024:
        raise ValueError(f"Limite invalide : {text!r} (exemples : 500K, 2M ; minimum 1K).")
    return value
