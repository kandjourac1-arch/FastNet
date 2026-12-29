from pathlib import Path


def existing_size(path: str | Path) -> int:

    path = Path(path)

    if not path.exists():
        return 0

    try:
        return path.stat().st_size
    except OSError:
        return 0
