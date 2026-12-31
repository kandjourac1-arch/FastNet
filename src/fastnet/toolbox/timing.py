"""Temps, débits, plages horaires et jours. Aucune horloge réelle imposée : on passe les valeurs."""

import re
from datetime import date, datetime, timezone

from fastnet.toolbox.registry import feature

_CLOCK = re.compile(r"(\d{1,2}):(\d{2})")
_DAY_MINUTES = 24 * 60


class RateMeter:
    """Débit lissé (moyenne mobile exponentielle) calculé à partir de compteurs d'octets."""

    def __init__(self, alpha: float = 0.3) -> None:
        if not 0 < alpha <= 1:
            raise ValueError("alpha doit être dans ]0, 1]")
        self.alpha = alpha
        self._last: tuple[float, int] | None = None
        self._rate: float | None = None

    def update(self, total_bytes: int, now: float) -> float | None:
        if self._last is None:
            self._last = (now, total_bytes)
            return None
        last_time, last_bytes = self._last
        elapsed = now - last_time
        if elapsed <= 0:
            return self._rate
        sample = max(0, total_bytes - last_bytes) / elapsed
        self._rate = sample if self._rate is None else self.alpha * sample + (1 - self.alpha) * self._rate
        self._last = (now, total_bytes)
        return self._rate

    @property
    def rate(self) -> float | None:
        return self._rate


@feature("Temps restant estimé en secondes, à partir d'un débit (None si le débit est inconnu)")
def eta_seconds(remaining_bytes: int, rate: float | None) -> float | None:
    if remaining_bytes < 0:
        raise ValueError("les octets restants ne peuvent pas être négatifs")
    if not rate or rate <= 0:
        return None
    return remaining_bytes / rate


@feature("Débit moyen (octets / secondes), None si la durée n'est pas positive")
def average_rate(byte_count: int, seconds: float) -> float | None:
    if seconds <= 0:
        return None
    return byte_count / seconds


@feature("Délai d'attente exponentiel plafonné entre deux nouvelles tentatives")
def backoff_delay(attempt: int, base: float = 1.0, cap: float = 60.0) -> float:
    if attempt < 0 or base <= 0 or cap <= 0:
        raise ValueError("paramètres de temporisation invalides")
    return min(cap, base * 2 ** min(attempt, 60))


@feature("Lit une heure « HH:MM » et la convertit en minutes depuis minuit")
def parse_clock(text: str) -> int:
    match = _CLOCK.fullmatch(text.strip())
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        raise ValueError(f"heure invalide : {text!r} (format HH:MM)")
    return int(match[1]) * 60 + int(match[2])


@feature("Formate des minutes depuis minuit en « HH:MM »")
def format_clock(minutes: int) -> str:
    if not 0 <= minutes < _DAY_MINUTES:
        raise ValueError("les minutes doivent être entre 0 et 1439")
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


@feature("Dit si une heure est dans une plage horaire, plages qui passent minuit comprises (22:00-06:00)")
def in_time_window(now: int, start: int, end: int) -> bool:
    if start == end:
        return True
    if start < end:
        return start <= now < end
    return now >= start or now < end


@feature("Minutes restantes avant une heure cible, en tenant compte du passage à minuit")
def minutes_until(now: int, target: int) -> int:
    return (target - now) % _DAY_MINUTES


@feature("Horodatage UTC au format ISO 8601 se terminant par Z")
def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@feature("Clé de jour « AAAA-MM-JJ » (heure locale), pour regrouper des compteurs par jour")
def day_key(moment: datetime | None = None) -> str:
    return (moment or datetime.now()).strftime("%Y-%m-%d")


@feature("Dit si une date tombe un samedi ou un dimanche")
def is_weekend(day: date) -> bool:
    return day.weekday() >= 5
