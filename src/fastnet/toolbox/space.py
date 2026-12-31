"""Espace disque, dossiers accessibles et chemins confinés."""

import os
import shutil
import tempfile
from pathlib import Path

from fastnet.toolbox.registry import feature

_DEFAULT_RESERVE = 64 * 1024 * 1024


@feature("Premier dossier existant au-dessus d'un chemin, pour mesurer l'espace avant la création")
def nearest_existing(path: str | os.PathLike[str]) -> Path:
    current = Path(path).expanduser().resolve()
    while not current.exists() and current != current.parent:
        current = current.parent
    return current


@feature("Espace libre, en octets, sur le volume qui contiendra un chemin")
def free_space(path: str | os.PathLike[str]) -> int:
    return shutil.disk_usage(nearest_existing(path)).free


@feature("Taille totale, en octets, du volume qui contiendra un chemin")
def total_space(path: str | os.PathLike[str]) -> int:
    return shutil.disk_usage(nearest_existing(path)).total


@feature("Pourcentage utilisé du volume qui contiendra un chemin")
def used_percent(path: str | os.PathLike[str]) -> float:
    usage = shutil.disk_usage(nearest_existing(path))
    return usage.used * 100 / usage.total if usage.total else 0.0


@feature("Espace à prévoir pour un fichier, avec une marge de sécurité (5 % par défaut)")
def required_space(size: int, margin: float = 0.05) -> int:
    if size < 0 or margin < 0:
        raise ValueError("taille et marge doivent être positives")
    return size + int(size * margin)


@feature("Dit s'il reste assez de place pour un fichier, en gardant une réserve (64 Mio par défaut)")
def has_room_for(path: str | os.PathLike[str], size: int, reserve: int = _DEFAULT_RESERVE) -> bool:
    return free_space(path) >= size + reserve


@feature("Dit si un dossier (ou le premier existant au-dessus) accepte l'écriture de fichiers")
def is_writable_dir(path: str | os.PathLike[str]) -> bool:
    target = nearest_existing(path)
    if not target.is_dir():
        return False
    try:
        with tempfile.TemporaryFile(dir=target):
            pass
    except OSError:
        return False
    return True


@feature("Joint un nom à un dossier en refusant tout chemin qui sortirait du dossier (../ compris)")
def safe_join(base: str | os.PathLike[str], name: str) -> Path:
    root = Path(base).expanduser().resolve()
    target = (root / name).resolve()
    if target != root and root not in target.parents:
        raise ValueError(f"chemin hors du dossier : {name!r}")
    return target


@feature("Dit si deux chemins sont sur le même volume (même périphérique de stockage)")
def same_volume(first: str | os.PathLike[str], second: str | os.PathLike[str]) -> bool:
    return os.stat(nearest_existing(first)).st_dev == os.stat(nearest_existing(second)).st_dev


@feature("Racine d'un chemin (« C:\\ » sous Windows, « / » sous Linux)")
def drive_root(path: str | os.PathLike[str]) -> str:
    return nearest_existing(path).anchor
