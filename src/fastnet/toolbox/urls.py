"""Analyse et nettoyage d'adresses web. Aucune requête réseau."""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastnet.toolbox.netinfo import ip_class
from fastnet.toolbox.registry import feature

_DEFAULT_PORTS = {"http": 80, "https": 443}
_SENSITIVE_PARAM = re.compile(r"token|secret|pass|pwd|signature|^sig$|auth|session|api[_-]?key", re.IGNORECASE)
_URL_IN_TEXT = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_LOCAL_NAMES = ("localhost",)
_LOCAL_SUFFIXES = (".local", ".localhost", ".lan", ".internal")
_LOCAL_CLASSES = frozenset({"loopback", "private", "link-local", "unspecified"})


@feature("Décompose une URL http(s) : schéma, hôte, port, chemin, noms des paramètres")
def parse_url_info(url: str) -> dict[str, object]:
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if scheme not in _DEFAULT_PORTS:
        raise ValueError("seuls les schémas http:// et https:// sont acceptés")
    host = parts.hostname
    if not host:
        raise ValueError("hôte absent dans l'adresse")
    port = parts.port or _DEFAULT_PORTS[scheme]
    return {
        "scheme": scheme,
        "host": host,
        "port": port,
        "path": parts.path or "/",
        "query_keys": sorted({key for key, _ in parse_qsl(parts.query, keep_blank_values=True)}),
        "is_https": scheme == "https",
        "default_port": port == _DEFAULT_PORTS[scheme],
    }


@feature("Dit si un texte est une adresse http(s) exploitable")
def is_http_url(text: str) -> bool:
    try:
        parse_url_info(text)
    except ValueError:
        return False
    return True


@feature("Port par défaut d'un schéma (80 pour http, 443 pour https)")
def default_port(scheme: str) -> int | None:
    return _DEFAULT_PORTS.get(scheme.lower())


@feature("Version d'une URL sans identifiants ni valeurs de paramètres sensibles (token, signature...)")
def redact_url(url: str) -> str:
    parts = urlsplit(url.strip())
    netloc = parts.netloc.rpartition("@")[2]
    pairs = [
        (key, "***" if _SENSITIVE_PARAM.search(key) else value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit((parts.scheme, netloc, parts.path, urlencode(pairs, safe="*"), ""))


@feature("Dit si une URL contient un utilisateur ou un mot de passe dans l'adresse")
def has_embedded_credentials(url: str) -> bool:
    parts = urlsplit(url.strip())
    return bool(parts.username or parts.password)


@feature("Dit si deux URL ont le même schéma, hôte et port (même origine)")
def same_origin(first: str, second: str) -> bool:
    try:
        left, right = parse_url_info(first), parse_url_info(second)
    except ValueError:
        return False
    return all(left[key] == right[key] for key in ("scheme", "host", "port"))


@feature("Ajoute ou remplace un paramètre de requête dans une URL")
def add_query_param(url: str, key: str, value: str) -> str:
    parts = urlsplit(url.strip())
    pairs = [(name, val) for name, val in parse_qsl(parts.query, keep_blank_values=True) if name != key]
    pairs.append((key, value))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(pairs), parts.fragment))


@feature("Forme canonique d'une URL : schéma et hôte en minuscules, port par défaut retiré, fragment supprimé")
def normalize_url(url: str) -> str:
    info = parse_url_info(url)
    host = str(info["host"])
    netloc = f"[{host}]" if ":" in host else host
    if not info["default_port"]:
        netloc += f":{info['port']}"
    parts = urlsplit(url.strip())
    return urlunsplit((str(info["scheme"]), netloc, str(info["path"]), parts.query, ""))


@feature("Extrait toutes les URL http(s) d'un texte, sans doublons et dans l'ordre d'apparition")
def extract_urls(text: str) -> list[str]:
    found = (match.rstrip(".,;:)]") for match in _URL_IN_TEXT.findall(text))
    return list(dict.fromkeys(found))


@feature("Dit si un hôte est local ou privé (localhost, .local, 10.x, 192.168.x, 127.x...)")
def is_private_host(host: str) -> bool:
    name = host.strip().strip("[]").lower()
    if name in _LOCAL_NAMES or name.endswith(_LOCAL_SUFFIXES):
        return True
    return ip_class(name) in _LOCAL_CLASSES
