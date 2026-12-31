"""Noms de fichiers sûrs, uniques et lisibles."""

import codecs
import re
import unicodedata
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from fastnet.toolbox.registry import feature

_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
)
_COMPOUND = (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst")
_MAX_BYTES = 255
_DISPOSITION_STAR = re.compile(r"filename\*\s*=\s*([^']*)'[^']*'([^;]+)", re.IGNORECASE)
_DISPOSITION = re.compile(r'filename\s*=\s*"?([^";]+)"?', re.IGNORECASE)


@feature("Dit si un nom est réservé par Windows (CON, NUL, COM1...), avec ou sans extension")
def is_reserved_windows_name(name: str) -> bool:
    return name.split(".")[0].rstrip(" ").upper() in _RESERVED


@feature("Sépare le nom et l'extension, en reconnaissant « .tar.gz » comme une seule extension")
def split_extension(name: str) -> tuple[str, str]:
    lower = name.lower()
    for compound in _COMPOUND:
        if lower.endswith(compound) and len(name) > len(compound):
            return name[: -len(compound)], name[-len(compound) :]
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem:
        return name, ""
    return stem, f".{ext}"


@feature("Rend un nom utilisable sous Windows et Linux (caractères interdits, noms réservés, longueur)")
def sanitize_filename(name: str, replacement: str = "_") -> str:
    cleaned = _INVALID.sub(replacement, name).strip().rstrip(". ")
    if not cleaned:
        cleaned = "fichier"
    if is_reserved_windows_name(cleaned):
        cleaned = f"_{cleaned}"
    return truncate_filename(cleaned)


@feature("Raccourcit un nom à une taille maximale en octets, en gardant l'extension")
def truncate_filename(name: str, max_bytes: int = _MAX_BYTES) -> str:
    if len(name.encode("utf-8")) <= max_bytes:
        return name
    stem, ext = split_extension(name)
    budget = max_bytes - len(ext.encode("utf-8"))
    if budget < 1:
        return name.encode("utf-8")[:max_bytes].decode("utf-8", "ignore")
    return stem.encode("utf-8")[:budget].decode("utf-8", "ignore") + ext


@feature("Extrait le nom de fichier d'un en-tête Content-Disposition (RFC 6266, avec filename*)")
def filename_from_content_disposition(value: str) -> str | None:
    star = _DISPOSITION_STAR.search(value)
    if star:
        charset = star[1] or "utf-8"
        try:
            codecs.lookup(charset)
        except LookupError:
            charset = "utf-8"
        return sanitize_filename(unquote(star[2].strip(), encoding=charset, errors="replace"))
    plain = _DISPOSITION.search(value)
    if plain:
        return sanitize_filename(plain[1].strip())
    return None


@feature("Devine le nom de fichier d'une adresse web (dernier segment du chemin, décodé)")
def filename_from_url(url: str, default: str = "fichier") -> str:
    name = unquote(PurePosixPath(urlsplit(url).path).name)
    return sanitize_filename(name) if name else default


@feature("Transforme un texte en identifiant ASCII (« Mon Fichier é » devient « mon-fichier-e »)")
def slugify(text: str, max_length: int = 60) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", strip_accents(text).lower()).strip("-")
    return base[:max_length].rstrip("-") or "sans-nom"


@feature("Supprime les accents d'un texte (é devient e, ç devient c)")
def strip_accents(text: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKD", text) if not unicodedata.combining(char))


@feature("Trouve un chemin libre en ajoutant « (2) », « (3)... » avant l'extension")
def unique_path(path: str | Path) -> Path:
    candidate = Path(path)
    if not candidate.exists():
        return candidate
    stem, ext = split_extension(candidate.name)
    for number in range(2, 10_000):
        option = candidate.with_name(f"{stem} ({number}){ext}")
        if not option.exists():
            return option
    raise FileExistsError(f"aucun nom libre pour {candidate}")


@feature("Compare deux noms comme Windows le fait (sans tenir compte de la casse ni de la forme Unicode)")
def same_name_ignoring_case(first: str, second: str) -> bool:
    def fold(text: str) -> str:
        return unicodedata.normalize("NFC", text).casefold()

    return fold(first) == fold(second)
