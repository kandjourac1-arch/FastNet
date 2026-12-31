"""Empreintes, sommes de contrôle et vérifications d'intégrité."""

import hashlib
import hmac
import re
import zlib
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from fastnet.toolbox.registry import feature

ALGORITHMS = ("md5", "sha1", "sha256", "sha384", "sha512", "blake2b", "sha3_256")
_CHUNK = 1024 * 1024
_LENGTH_TO_ALGORITHM = {32: "md5", 40: "sha1", 64: "sha256", 96: "sha384", 128: "sha512"}
_HEX = re.compile(r"[0-9a-fA-F]+")
_LINE = re.compile(r"([0-9a-fA-F]+)\s[ *](.+)")
_BSD_LINE = re.compile(r"(\w+)\s*\((.+)\)\s*=\s*([0-9a-fA-F]+)")


def _new_hasher(algorithm: str) -> Any:
    if algorithm not in ALGORITHMS:
        raise ValueError(f"algorithme inconnu : {algorithm}")
    if algorithm == "md5":
        # Usage non cryptographique : sommes de contrôle historiques uniquement.
        return hashlib.md5(usedforsecurity=False)
    return hashlib.new(algorithm)


@feature("Empreinte hexadécimale d'octets en mémoire (algorithme au choix)")
def hash_bytes(data: bytes, algorithm: str = "sha256") -> str:
    hasher = _new_hasher(algorithm)
    hasher.update(data)
    return str(hasher.hexdigest())


@feature("Calcule plusieurs empreintes d'un fichier en une seule lecture")
def hash_file(path: str | Path, algorithms: Iterable[str] = ("sha256",)) -> dict[str, str]:
    hashers = {name: _new_hasher(name) for name in algorithms}
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(_CHUNK), b""):
            for hasher in hashers.values():
                hasher.update(block)
    return {name: str(hasher.hexdigest()) for name, hasher in hashers.items()}


@feature("Somme CRC-32 d'un fichier, en hexadécimal sur 8 caractères")
def crc32_file(path: str | Path) -> str:
    value = 0
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(_CHUNK), b""):
            value = zlib.crc32(block, value)
    return f"{value & 0xFFFFFFFF:08x}"


@feature("Liste des algorithmes d'empreinte proposés")
def supported_algorithms() -> tuple[str, ...]:
    return ALGORITHMS


@feature("Devine l'algorithme d'une empreinte d'après sa longueur (32 = md5, 64 = sha256...)")
def guess_algorithm(digest: str) -> str | None:
    cleaned = digest.strip()
    if not _HEX.fullmatch(cleaned):
        return None
    return _LENGTH_TO_ALGORITHM.get(len(cleaned))


@feature("Vérifie qu'un texte est une suite hexadécimale, éventuellement d'une longueur donnée")
def is_hex_digest(text: str, length: int | None = None) -> bool:
    return bool(_HEX.fullmatch(text)) and (length is None or len(text) == length)


@feature("Normalise une empreinte (espaces retirés, minuscules) et refuse les valeurs invalides")
def normalize_digest(text: str) -> str:
    cleaned = text.strip().lower()
    if not _HEX.fullmatch(cleaned) or len(cleaned) not in _LENGTH_TO_ALGORITHM:
        raise ValueError(f"empreinte invalide : {text!r}")
    return cleaned


@feature("Compare deux empreintes en temps constant, sans tenir compte de la casse")
def digests_match(actual: str, expected: str) -> bool:
    left, right = actual.strip().lower(), expected.strip().lower()
    if not (_HEX.fullmatch(left) and _HEX.fullmatch(right)):
        return False
    return hmac.compare_digest(left, right)


@feature("Lit une ligne de somme de contrôle (« hash  fichier », « hash *fichier », format BSD)")
def parse_checksum_line(line: str) -> tuple[str, str] | None:
    stripped = line.strip()
    bsd = _BSD_LINE.fullmatch(stripped)
    if bsd:
        return bsd[3].lower(), bsd[2]
    match = _LINE.fullmatch(stripped)
    if match:
        return match[1].lower(), match[2]
    return None


@feature("Lit un fichier SHA256SUMS complet et renvoie {nom de fichier: empreinte}")
def parse_checksum_file(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parsed = parse_checksum_line(line)
        if parsed:
            digest, name = parsed
            result[name] = digest
    return result


@feature("Empreinte SHA-256 d'un texte (encodé en UTF-8), pour repérer un changement")
def fingerprint_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
