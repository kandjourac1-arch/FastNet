"""Reconnaissance du type réel d'un fichier d'après son contenu, pas seulement son nom."""

import math
import mimetypes
from collections import Counter
from pathlib import PurePath

from fastnet.toolbox.registry import feature

_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"%PDF-", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpeg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"PK\x03\x04", "zip"),
    (b"\x1f\x8b", "gzip"),
    (b"7z\xbc\xaf\x27\x1c", "7z"),
    (b"Rar!\x1a\x07", "rar"),
    (b"BZh", "bzip2"),
    (b"\xfd7zXZ\x00", "xz"),
    (b"\x7fELF", "elf"),
    (b"MZ", "exe"),
    (b"ID3", "mp3"),
    (b"OggS", "ogg"),
    (b"fLaC", "flac"),
)
_CATEGORIES = {
    "archive": {".zip", ".7z", ".rar", ".gz", ".tgz", ".bz2", ".xz", ".tar", ".zst"},
    "image": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".ico", ".tif", ".tiff", ".heic"},
    "video": {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv"},
    "audio": {".mp3", ".flac", ".wav", ".ogg", ".m4a", ".aac", ".opus"},
    "document": {".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".xls", ".xlsx", ".ppt", ".pptx", ".epub"},
    "code": {".py", ".js", ".ts", ".html", ".htm", ".css", ".json", ".xml", ".yml", ".yaml", ".toml", ".ps1", ".sh"},
    "program": {".exe", ".msi", ".dll", ".apk", ".dmg", ".deb", ".rpm", ".bat"},
}
_EXPECTED_EXTENSIONS = {
    "pdf": {".pdf"},
    "png": {".png"},
    "jpeg": {".jpg", ".jpeg"},
    "gif": {".gif"},
    "7z": {".7z"},
    "rar": {".rar"},
    "bzip2": {".bz2", ".tbz2"},
    "xz": {".xz", ".txz"},
    "gzip": {".gz", ".tgz"},
    "zip": {".zip", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".epub", ".jar", ".apk"},
    "exe": {".exe", ".dll", ".msi", ".sys", ".scr"},
    "mp3": {".mp3"},
    "ogg": {".ogg", ".oga", ".ogv", ".opus"},
    "flac": {".flac"},
}
_PAGE_EXTENSIONS = {".html", ".htm", ".xhtml", ".php", ".asp", ".aspx"}


@feature("Dit si le début d'un fichier ressemble à une page HTML")
def looks_like_html(head: bytes) -> bool:
    start = head.lstrip()[:64].lower()
    return start.startswith((b"<!doctype", b"<html", b"<head"))


@feature("Dit si des octets ressemblent à du texte (pas de NUL, presque tous imprimables)")
def is_probably_text(data: bytes) -> bool:
    if not data:
        return True
    if b"\x00" in data:
        return False
    printable = sum(1 for byte in data if byte >= 32 or byte in (9, 10, 13))
    return printable / len(data) >= 0.95


@feature("Type réel d'un fichier d'après ses premiers octets : pdf, zip, png, html, text, unknown...")
def sniff_kind(head: bytes) -> str:
    for signature, kind in _SIGNATURES:
        if head.startswith(signature):
            return kind
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "mp4"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if looks_like_html(head):
        return "html"
    if is_probably_text(head):
        return "text"
    return "unknown"


@feature("Type MIME déduit de l'extension du nom (application/octet-stream si inconnu)")
def mime_for_name(name: str) -> str:
    guessed, _ = mimetypes.guess_type(name)
    return guessed or "application/octet-stream"


@feature("Catégorie d'un fichier d'après son extension : archive, image, video, audio, document, code...")
def file_category(name: str) -> str:
    suffix = PurePath(name).suffix.lower()
    for category, extensions in _CATEGORIES.items():
        if suffix in extensions:
            return category
    return "other"


@feature("Dit si le nom désigne une archive compressée (zip, 7z, rar, tar.gz...)")
def is_archive_name(name: str) -> bool:
    return file_category(name) == "archive"


@feature("Dit si un type détecté est un programme exécutable (exe ou elf)")
def is_executable_kind(kind: str) -> bool:
    return kind in ("exe", "elf")


@feature("Entropie de Shannon en bits par octet (0 à 8) : proche de 8 pour du compressé ou chiffré")
def entropy(data: bytes) -> float:
    if not data:
        return 0.0
    total = len(data)
    value = -sum(count / total * math.log2(count / total) for count in Counter(data).values())
    return value + 0.0


@feature("Dit si l'extension ne correspond pas au contenu réel (None si le type n'est pas connu)")
def extension_mismatch(name: str, head: bytes) -> bool | None:
    expected = _EXPECTED_EXTENSIONS.get(sniff_kind(head))
    if expected is None:
        return None
    return PurePath(name).suffix.lower() not in expected


@feature("Détecte un téléchargement qui a renvoyé une page HTML au lieu du fichier attendu")
def download_looks_failed(name: str, head: bytes) -> str | None:
    if sniff_kind(head) == "html" and PurePath(name).suffix.lower() not in _PAGE_EXTENSIONS:
        return "le serveur a renvoyé une page HTML au lieu du fichier (lien expiré ou page d'erreur ?)"
    return None
