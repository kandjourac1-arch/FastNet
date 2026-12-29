import hashlib
from pathlib import Path


def sha256_file(path: str | Path) -> str:

    digest = hashlib.sha256()

    with open(path, "rb") as file:
        while True:
            data = file.read(1024 * 1024)

            if not data:
                break

            digest.update(data)

    return digest.hexdigest()


def verify(path: str | Path, expected: str) -> bool:

    return sha256_file(path).lower() == expected.lower()
