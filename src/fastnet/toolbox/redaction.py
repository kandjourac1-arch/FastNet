"""Protection des secrets et valeurs sûres pour les journaux et le JSON."""

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import PurePath
from typing import Any

from fastnet.toolbox.registry import feature

MASK = "***"
_SENSITIVE_KEY = re.compile(
    r"token|secret|pass(word|wd)?|pwd|authori[sz]ation|cookie|api[_-]?key|signature|session|credential",
    re.IGNORECASE,
)
_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_HOST_LABEL = re.compile(r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)")


@feature("Dit si une clé désigne une donnée sensible (token, mot de passe, cookie, signature...)")
def is_sensitive_key(key: str) -> bool:
    return bool(_SENSITIVE_KEY.search(str(key)))


@feature("Copie récursive d'un dictionnaire dont les valeurs sensibles sont masquées")
def redact_mapping(data: Any, mask: str = MASK) -> Any:
    if isinstance(data, Mapping):
        return {key: mask if is_sensitive_key(str(key)) else redact_mapping(value, mask) for key, value in data.items()}
    if isinstance(data, (list, tuple)):
        return [redact_mapping(item, mask) for item in data]
    return data


@feature("Masque les en-têtes HTTP sensibles (Authorization, Cookie, en-têtes à clé d'API...)")
def mask_headers(headers: Mapping[str, str]) -> dict[str, str]:
    return {name: MASK if is_sensitive_key(name) else value for name, value in headers.items()}


@feature("Remplace chaque secret connu d'un texte par un masque (ignore les chaînes vides)")
def redact_text(text: str, secrets: Iterable[str]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, MASK)
    return text


@feature("Dit si un nom d'en-tête HTTP respecte la syntaxe RFC 7230 (pas d'espace ni de deux-points)")
def is_safe_header_name(name: str) -> bool:
    return bool(_HEADER_NAME.fullmatch(name))


@feature("Dit si une valeur d'en-tête est sans retour à la ligne ni octet nul (anti-injection)")
def is_safe_header_value(value: str) -> bool:
    return not any(char in value for char in "\r\n\x00")


@feature("Convertit des valeurs Python en types JSON sûrs (chemins, ensembles, octets)")
def json_safe(data: Any) -> Any:
    if data is None or isinstance(data, (str, int, float, bool)):
        return data
    if isinstance(data, Mapping):
        return {str(key): json_safe(value) for key, value in data.items()}
    if isinstance(data, (set, frozenset)):
        return sorted((json_safe(item) for item in data), key=repr)
    if isinstance(data, (list, tuple)):
        return [json_safe(item) for item in data]
    if isinstance(data, bytes):
        return data.decode("utf-8", "replace")
    if isinstance(data, PurePath):
        return str(data)
    return str(data)


@feature("JSON compact, clés triées, reproductible d'une exécution à l'autre")
def canonical_json(data: Any) -> str:
    return json.dumps(json_safe(data), sort_keys=True, ensure_ascii=False, separators=(",", ":"))


@feature("Valide un numéro de port (1 à 65535) et le renvoie en entier")
def validate_port(value: int | str) -> int:
    if isinstance(value, str):
        if not value.isdigit():
            raise ValueError(f"port invalide : {value!r}")
        value = int(value)
    if not 1 <= value <= 65535:
        raise ValueError("le port doit être entre 1 et 65535")
    return value


@feature("Dit si un nom d'hôte respecte les règles DNS (labels de 63 caractères au plus, 253 au total)")
def is_valid_hostname(host: str) -> bool:
    if not host or len(host) > 253:
        return False
    labels = host.rstrip(".").split(".")
    return all(_HOST_LABEL.fullmatch(label) for label in labels)
