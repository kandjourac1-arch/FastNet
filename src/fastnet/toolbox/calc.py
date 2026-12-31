"""Calculs numériques : arrondis, chiffres romains, bases, nombres premiers, moyennes sûres."""

import math
import re
import statistics
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from fastnet.toolbox.registry import feature

_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_ROMAN_PAIRS = (
    (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
    (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
)  # fmt: skip
_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_NON_BREAKING_SPACE = "\u00a0"


@feature("Arrondi commercial (la moitié monte) à un nombre de décimales ; 2,5 donne 3")
def round_half_up(value: float, digits: int = 0) -> float:
    quantum = Decimal(1).scaleb(-digits)
    return float(Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP))


@feature("Nombre en français, « 1 234,5 » (espace insécable pour les milliers, virgule décimale)")
def format_fr_number(value: float, decimals: int = 0) -> str:
    text = f"{round_half_up(value, decimals):,.{decimals}f}"
    return text.replace(",", _NON_BREAKING_SPACE).replace(".", ",")


@feature("Pourcentage en français, « 12,5 % » ; « non mesuré » si la valeur manque")
def format_percent_fr(value: float | None, decimals: int = 1) -> str:
    if value is None:
        return "non mesuré"
    return format_fr_number(value, decimals) + _NON_BREAKING_SPACE + "%"


@feature("Écrit un nombre entre 1 et 3999 en chiffres romains (2026 donne MMXXVI)")
def to_roman(number: int) -> str:
    if not 1 <= number <= 3999:
        raise ValueError("nombre romain entre 1 et 3999 seulement")
    parts = []
    remaining = number
    for value, symbol in _ROMAN_PAIRS:
        count, remaining = divmod(remaining, value)
        parts.append(symbol * count)
    return "".join(parts)


@feature("Lit un chiffre romain canonique (MMXXVI donne 2026) ; refuse les écritures non standard")
def from_roman(text: str) -> int:
    roman = text.strip().upper()
    if not roman or any(char not in _ROMAN_VALUES for char in roman):
        raise ValueError("chiffre romain attendu")
    total = 0
    for index, char in enumerate(roman):
        value = _ROMAN_VALUES[char]
        following = _ROMAN_VALUES[roman[index + 1]] if index + 1 < len(roman) else 0
        total += -value if value < following else value
    if to_roman(total) != roman:
        raise ValueError("chiffre romain non canonique")
    return total


@feature("Écrit un entier dans une base de 2 à 36 (255 en base 16 donne FF)")
def to_base(number: int, base: int) -> str:
    if not 2 <= base <= 36:
        raise ValueError("la base doit être entre 2 et 36")
    if number == 0:
        return "0"
    sign = "-" if number < 0 else ""
    remaining = abs(number)
    digits: list[str] = []
    while remaining:
        remaining, digit = divmod(remaining, base)
        digits.append(_DIGITS[digit])
    return sign + "".join(reversed(digits))


@feature("Lit un entier écrit dans une base de 2 à 36 (FF en base 16 donne 255)")
def from_base(text: str, base: int) -> int:
    if not 2 <= base <= 36:
        raise ValueError("la base doit être entre 2 et 36")
    cleaned = text.strip()
    if re.fullmatch(r"-?[0-9A-Za-z]+", cleaned) is None:
        raise ValueError("nombre attendu, sans espaces ni séparateurs")
    return int(cleaned, base)


@feature("Plus petit commun multiple de deux entiers (0 si l'un est nul)")
def least_common_multiple(first: int, second: int) -> int:
    if first == 0 or second == 0:
        return 0
    return abs(first * second) // math.gcd(first, second)


@feature("Dit si un entier est premier, par divisions d'essai jusqu'à sa racine")
def is_prime(number: int) -> bool:
    if number < 2:
        return False
    if number % 2 == 0:
        return number == 2
    divisor = 3
    while divisor * divisor <= number:
        if number % divisor == 0:
            return False
        divisor += 2
    return True


@feature("Liste des nombres premiers jusqu'à une limite incluse (crible d'Ératosthène)")
def primes_up_to(limit: int) -> list[int]:
    if limit < 2:
        return []
    flags = bytearray([1]) * (limit + 1)
    flags[0] = flags[1] = 0
    for candidate in range(2, math.isqrt(limit) + 1):
        if flags[candidate]:
            flags[candidate * candidate :: candidate] = bytearray(
                len(range(candidate * candidate, limit + 1, candidate))
            )
    return [number for number, flag in enumerate(flags) if flag]


@feature("Somme des chiffres d'un entier (1234 donne 10)")
def digit_sum(number: int) -> int:
    return sum(int(digit) for digit in str(abs(number)))


@feature("Interpolation linéaire entre deux valeurs (t = 0 donne start, t = 1 donne end, sans bornage)")
def lerp(start: float, end: float, t: float) -> float:
    return start + (end - start) * t


@feature("Projette une valeur d'un intervalle dans un autre (5 de 0 à 10 vers 0 à 100 donne 50)")
def map_range(value: float, in_low: float, in_high: float, out_low: float, out_high: float) -> float:
    if in_high == in_low:
        raise ValueError("l'intervalle d'entrée ne peut pas être vide")
    ratio = (value - in_low) / (in_high - in_low)
    return out_low + ratio * (out_high - out_low)


@feature("Division qui renvoie une valeur par défaut au lieu de planter quand le diviseur est nul")
def safe_divide(numerator: float, denominator: float, default: float | None = None) -> float | None:
    if denominator == 0:
        return default
    return numerator / denominator


@feature("Moyenne d'une série, ou None si elle est vide")
def mean_or_none(values: Sequence[float]) -> float | None:
    return statistics.fmean(values) if values else None


@feature("Moyenne pondérée de valeurs par des poids (refuse les longueurs différentes et les poids nuls)")
def weighted_mean(values: Sequence[float], weights: Sequence[float]) -> float:
    if not values or len(values) != len(weights):
        raise ValueError("valeurs et poids doivent être de même longueur et non vides")
    total = sum(weights)
    if total == 0:
        raise ValueError("la somme des poids ne peut pas être nulle")
    return sum(value * weight for value, weight in zip(values, weights, strict=True)) / total


@feature("Moyenne géométrique de valeurs strictement positives (utile pour des rapports ou des gains)")
def geometric_mean(values: Sequence[float]) -> float:
    if not values or any(value <= 0 for value in values):
        raise ValueError("valeurs strictement positives et non vides attendues")
    return math.exp(sum(math.log(value) for value in values) / len(values))


@feature("Arrondit à un multiple d'un pas (7 au pas de 5 donne 5 ; 8 donne 10)")
def round_to_step(value: float, step: float) -> float:
    if step <= 0:
        raise ValueError("le pas doit être strictement positif")
    return round(math.floor(value / step + 0.5) * step, 10)


@feature("Division entière arrondie vers le haut (7 divisé par 2 donne 4)")
def ceil_div(numerator: int, denominator: int) -> int:
    if denominator <= 0:
        raise ValueError("le diviseur doit être strictement positif")
    return -(-numerator // denominator)


@feature("Abrège un grand nombre en français (1 234 donne « 1,2 k », 3 400 000 donne « 3,4 M »)")
def humanize_count(number: int) -> str:
    if number < 0:
        raise ValueError("le nombre ne peut pas être négatif")
    for limit, suffix in ((1_000_000_000, " G"), (1_000_000, " M"), (1_000, " k")):
        if number >= limit:
            value = number / limit
            return format_fr_number(value, 1 if value < 10 else 0) + suffix
    return str(number)
