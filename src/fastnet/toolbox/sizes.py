"""Tailles, débits et durées lisibles."""

import re

from fastnet.toolbox.registry import feature

_UNITS = ("o", "Kio", "Mio", "Gio", "Tio", "Pio")
_SIZE = re.compile(r"(\d+(?:[.,]\d+)?)\s*([kmgtp]?)\s*(?:i?[bo])?", re.IGNORECASE)
_MULTIPLIER = {"": 1, "k": 1024, "m": 1024**2, "g": 1024**3, "t": 1024**4, "p": 1024**5}
_DURATION_UNIT = {"h": 3600, "m": 60, "s": 1, "": 1}


@feature("Formate un nombre d'octets en unités binaires lisibles (Kio, Mio, Gio...)")
def format_bytes(count: float) -> str:
    if count < 0:
        raise ValueError("une taille ne peut pas être négative")
    value, index = float(count), 0
    while value >= 1024 and index < len(_UNITS) - 1:
        value /= 1024
        index += 1
    return f"{int(value)} o" if index == 0 else f"{value:.1f} {_UNITS[index]}"


@feature("Lit une taille écrite par un humain (« 500k », « 2 GiB », « 1.5G ») et la donne en octets")
def parse_size(text: str) -> int:
    match = _SIZE.fullmatch(text.strip())
    if not match:
        raise ValueError(f"taille invalide : {text!r}")
    return int(float(match[1].replace(",", ".")) * _MULTIPLIER[match[2].lower()])


@feature("Formate un débit en octets par seconde (ex. « 2.1 Mio/s »)")
def format_rate(bytes_per_second: float) -> str:
    return f"{format_bytes(bytes_per_second)}/s"


@feature("Formate une durée en secondes (« 1 h 02 min 05 s »)")
def format_duration(seconds: float) -> str:
    if seconds < 0:
        raise ValueError("une durée ne peut pas être négative")
    hours, rest = divmod(round(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} h {minutes:02d} min {secs:02d} s"
    if minutes:
        return f"{minutes} min {secs:02d} s"
    return f"{secs} s"


@feature("Lit une durée (« 90 », « 1m30s », « 1h 30m ») et la donne en secondes")
def parse_duration(text: str) -> float:
    cleaned = text.strip().lower()
    if not cleaned or not re.fullmatch(r"(?:\d+(?:\.\d+)?\s*[hms]?\s*)+", cleaned):
        raise ValueError(f"durée invalide : {text!r}")
    return sum(
        float(amount) * _DURATION_UNIT[unit] for amount, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([hms]?)", cleaned)
    )


@feature("Pourcentage de a par rapport à b, borné entre 0 et 100")
def percent(part: float, total: float) -> float:
    if total <= 0:
        return 0.0
    return max(0.0, min(100.0, part * 100 / total))


@feature("Barre de progression textuelle (« [#####..........] »)")
def progress_bar(fraction: float, width: int = 20) -> str:
    if width < 1:
        raise ValueError("la largeur doit être au moins 1")
    filled = round(min(1.0, max(0.0, fraction)) * width)
    return f"[{'#' * filled}{'.' * (width - filled)}]"


@feature("Rapport « 3/10 (30 %) » entre une quantité faite et le total")
def ratio_text(done: int, total: int) -> str:
    return f"{done}/{total} ({percent(done, total):.0f} %)"


@feature("Sépare les milliers par des espaces, à la française (1 234 567)")
def group_digits(number: int) -> str:
    return f"{number:,}".replace(",", " ")


@feature("Convertit des octets par seconde en mégabits par seconde (unité des fournisseurs d'accès)")
def megabits_per_second(bytes_per_second: float) -> float:
    return bytes_per_second * 8 / 1_000_000
