"""Emplacements d'exécution, toujours hors du dossier du code.

Aucun dossier n'est créé à l'import : les appelants créent ce qu'ils
utilisent, au moment où ils l'utilisent.
"""

import os
import sys
from pathlib import Path

ENV_STATE_DIR = "FASTNET_STATE_DIR"

_override: Path | None = None


def set_state_dir(path: str | os.PathLike[str] | None) -> None:
    """Impose le dossier d'état (option ``--state-dir``)."""
    global _override
    _override = Path(path).expanduser() if path else None


def state_dir() -> Path:
    if _override is not None:
        return _override
    configured = os.environ.get(ENV_STATE_DIR)
    if configured:
        return Path(configured).expanduser()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Local") / "FastNet"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "FastNet"
    base = os.environ.get("XDG_STATE_HOME")
    return (Path(base) if base else Path.home() / ".local" / "state") / "fastnet"


def log_file() -> Path:
    return state_dir() / "logs" / "fastnet.jsonl"


def pid_file() -> Path:
    return state_dir() / "fastnet.pid"


def tune_backup_file() -> Path:
    return state_dir() / "tune-backup.json"
