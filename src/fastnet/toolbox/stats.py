"""Statistiques élémentaires sur des séries de mesures."""

import math
import statistics
from collections.abc import Sequence
from itertools import accumulate

from fastnet.toolbox.registry import feature


def _ordered(values: Sequence[float]) -> list[float]:
    if not values:
        raise ValueError("série vide")
    return sorted(values)


@feature("Percentile d'une série (interpolation linéaire, p entre 0 et 100)")
def percentile(values: Sequence[float], p: float) -> float:
    if not 0 <= p <= 100:
        raise ValueError("le percentile doit être entre 0 et 100")
    ordered = _ordered(values)
    rank = (len(ordered) - 1) * p / 100
    low, high = math.floor(rank), math.ceil(rank)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


@feature("Résumé d'une série : nombre, minimum, maximum, moyenne, médiane, écart-type, p95")
def summarize(values: Sequence[float]) -> dict[str, float]:
    if not values:
        return {"count": 0}
    return {
        "count": len(values),
        "min": min(values),
        "max": max(values),
        "mean": statistics.fmean(values),
        "median": statistics.median(values),
        "stdev": statistics.stdev(values) if len(values) > 1 else 0.0,
        "p95": percentile(values, 95),
    }


@feature("Moyenne mobile sur une fenêtre glissante, à chaque point de la série")
def moving_average(values: Sequence[float], window: int) -> list[float]:
    if window < 1:
        raise ValueError("la fenêtre doit contenir au moins un point")
    return [statistics.fmean(values[max(0, index - window + 1) : index + 1]) for index in range(len(values))]


@feature("Lissage exponentiel : chaque point mélange la mesure et le lissage précédent (alpha entre 0 et 1)")
def exponential_smoothing(values: Sequence[float], alpha: float) -> list[float]:
    if not 0 < alpha <= 1:
        raise ValueError("alpha doit être dans ]0, 1]")
    result: list[float] = []
    smoothed: float | None = None
    for value in values:
        smoothed = value if smoothed is None else alpha * value + (1 - alpha) * smoothed
        result.append(smoothed)
    return result


@feature("Variation en pourcentage entre deux valeurs (None si l'ancienne vaut 0)")
def percent_change(old: float, new: float) -> float | None:
    if old == 0:
        return None
    return (new - old) / abs(old) * 100


@feature("Coefficient de variation en pourcentage : stabilité relative d'une série")
def coefficient_of_variation(values: Sequence[float]) -> float | None:
    if len(values) < 2:
        return None
    mean = statistics.fmean(values)
    if mean == 0:
        return None
    return statistics.stdev(values) / abs(mean) * 100


@feature("Valeurs aberrantes selon la règle de l'écart interquartile (k = 1,5 par défaut)")
def outliers_iqr(values: Sequence[float], k: float = 1.5) -> list[float]:
    if len(values) < 4:
        return []
    q1, q3 = percentile(values, 25), percentile(values, 75)
    spread = (q3 - q1) * k
    return [value for value in values if value < q1 - spread or value > q3 + spread]


@feature("Histogramme : compte les valeurs dans un nombre donné d'intervalles égaux")
def histogram(values: Sequence[float], bins: int) -> list[int]:
    if bins < 1:
        raise ValueError("il faut au moins un intervalle")
    counts = [0] * bins
    if not values:
        return counts
    low, high = min(values), max(values)
    if low == high:
        counts[0] = len(values)
        return counts
    width = (high - low) / bins
    for value in values:
        counts[min(int((value - low) / width), bins - 1)] += 1
    return counts


@feature("Sommes cumulées d'une série (utile pour suivre un total au fil du temps)")
def cumulative(values: Sequence[float]) -> list[float]:
    return list(accumulate(values))


@feature("Borne une valeur entre un minimum et un maximum")
def clamp(value: float, low: float, high: float) -> float:
    if low > high:
        raise ValueError("le minimum dépasse le maximum")
    return max(low, min(high, value))
