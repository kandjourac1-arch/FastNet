"""Validation des entrées et expurgation des secrets."""

import os
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

_URL_RE = re.compile(r"(?P<scheme>https?://)(?:[^/\s@'\"]*@)?(?P<rest>[^\s?#'\"<>)]*)(?P<query>[?#][^\s'\"<>)]*)?")
_BARE_QUERY_RE = re.compile(r"(?<=[\w/.%-])\?[^\s'\"<>)]+=[^\s'\"<>)]*")
_WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10))}


class UnsafeInput(ValueError):
    """URL ou chemin refusé."""


def redact(value: object) -> str:
    """Retire identifiants et paramètres de requête (jetons, signatures)."""

    def replace(match: "re.Match[str]") -> str:
        return match["scheme"] + match["rest"] + ("?[masqué]" if match["query"] else "")

    return _BARE_QUERY_RE.sub("?[masqué]", _URL_RE.sub(replace, str(value)))


def validate_url(url: str) -> str:
    """N'accepte que des URL http(s) complètes."""
    url = url.strip()
    if any(ord(c) < 32 for c in url):
        raise UnsafeInput("URL refusée : caractère de contrôle.")
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as error:
        raise UnsafeInput(f"URL invalide : {error}") from None
    if parts.scheme.lower() not in ("http", "https"):
        raise UnsafeInput("URL refusée : seuls http:// et https:// sont acceptés.")
    if not parts.hostname:
        raise UnsafeInput("URL refusée : nom d'hôte absent.")
    return url


def origin(url: str) -> tuple[str, str, int]:
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    return scheme, (parts.hostname or "").lower(), parts.port or (443 if scheme == "https" else 80)


def filename_from_url(url: str) -> str:
    """Nom de fichier local sûr, déduit du chemin de l'URL."""
    name = unquote(urlsplit(url).path).replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r'[\x00-\x1f<>:"|?*]', "_", name).strip(" .")
    if not name or name.split(".")[0].lower() in _WINDOWS_RESERVED:
        name = "telechargement.bin"
    return name[:200]


def resolve_output(output: str | os.PathLike[str], url: str) -> Path:
    """Valide le chemin de sortie ; un dossier reçoit le nom tiré de l'URL."""
    text = os.fspath(output)
    if not text or "\0" in text:
        raise UnsafeInput("Chemin de sortie invalide.")
    path = Path(text)
    if path.is_dir() or text.endswith(("/", "\\")):
        path = path / filename_from_url(url)
    if os.name == "nt":
        if path.name.split(".")[0].lower() in _WINDOWS_RESERVED:
            raise UnsafeInput(f"Nom réservé par Windows : {path.name}")
        if ":" in path.name:
            raise UnsafeInput("Le nom de fichier ne peut pas contenir « : ».")
    if path.exists() and not path.is_file():
        raise UnsafeInput("La sortie existe et n'est pas un fichier ordinaire.")
    return path
