"""Boîte à outils : petites fonctions pures, toutes recensées dans le registre.

Importer ce paquet charge tous les modules, donc toutes les fonctionnalités.
"""

from fastnet.toolbox import (
    calc,
    dates,
    dnsaddr,
    filetypes,
    hashing,
    names,
    netinfo,
    rates,
    redaction,
    sizes,
    space,
    stats,
    text,
    timing,
    urls,
    wording,
)
from fastnet.toolbox.registry import FEATURES, Feature, catalogue, feature

__all__ = [
    "FEATURES",
    "Feature",
    "calc",
    "catalogue",
    "dates",
    "dnsaddr",
    "feature",
    "filetypes",
    "hashing",
    "names",
    "netinfo",
    "rates",
    "redaction",
    "sizes",
    "space",
    "stats",
    "text",
    "timing",
    "urls",
    "wording",
]
