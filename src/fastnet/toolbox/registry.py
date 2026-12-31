"""Registre des fonctionnalités de la boîte à outils.

Chaque fonction publique décorée par :func:`feature` est recensée sous le nom
``module.fonction``. La commande ``fastnet features`` affiche ce catalogue.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

_F = TypeVar("_F", bound=Callable[..., Any])


@dataclass(frozen=True)
class Feature:
    name: str
    summary: str
    func: Callable[..., Any]


FEATURES: dict[str, Feature] = {}


def feature(summary: str) -> Callable[[_F], _F]:
    """Enregistre la fonction décorée sous ``module.nom`` avec sa description."""

    def register(func: _F) -> _F:
        name = f"{func.__module__.rsplit('.', 1)[-1]}.{func.__name__}"
        if name in FEATURES:
            raise RuntimeError(f"fonctionnalité en double : {name}")
        FEATURES[name] = Feature(name, summary, func)
        return func

    return register


def catalogue() -> list[Feature]:
    """Toutes les fonctionnalités, triées par nom."""
    return [FEATURES[name] for name in sorted(FEATURES)]
