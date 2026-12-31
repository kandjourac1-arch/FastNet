"""Adresses IP, CIDR, MAC et proxys. Aucune requête réseau."""

import ipaddress
import os
import re
from collections.abc import Mapping
from urllib.parse import urlsplit

from fastnet import __version__
from fastnet.toolbox.registry import feature

_MAC_SEPARATORS = re.compile(r"[:\-.\s]")
_PROXY_KEYS = ("http_proxy", "https_proxy", "all_proxy", "no_proxy")


@feature("Sépare un hôte et un port (« 192.0.2.1:8080 », « [2001:db8::1]:443 », « example.com »)")
def split_host_port(text: str) -> tuple[str, int | None]:
    value = text.strip()
    if not value:
        raise ValueError("hôte vide")
    if value.startswith("["):
        host, closing, rest = value[1:].partition("]")
        if not closing or (rest and not rest.startswith(":")):
            raise ValueError(f"adresse invalide : {text!r}")
        port_text = rest[1:]
    elif value.count(":") == 1:
        host, port_text = value.split(":")
    else:
        host, port_text = value, ""
    if not host:
        raise ValueError(f"hôte vide : {text!r}")
    if not port_text:
        return host, None
    if not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
        raise ValueError(f"port invalide : {port_text!r}")
    return host, int(port_text)


@feature("Dit si un texte est une adresse IPv4 valide")
def is_ipv4(text: str) -> bool:
    try:
        ipaddress.IPv4Address(text.strip())
    except ValueError:
        return False
    return True


@feature("Dit si un texte est une adresse IPv6 valide (crochets acceptés)")
def is_ipv6(text: str) -> bool:
    try:
        ipaddress.IPv6Address(text.strip().strip("[]"))
    except ValueError:
        return False
    return True


@feature("Classe une adresse : public, private, loopback, link-local, multicast, unspecified ou not-ip")
def ip_class(text: str) -> str:
    try:
        address = ipaddress.ip_address(text.strip().strip("[]"))
    except ValueError:
        return "not-ip"
    if address.is_unspecified:
        return "unspecified"
    if address.is_loopback:
        return "loopback"
    if address.is_link_local:
        return "link-local"
    if address.is_multicast:
        return "multicast"
    if address.is_private:
        return "private"
    return "public"


@feature("Convertit une adresse IPv4 en entier non signé")
def ipv4_to_int(text: str) -> int:
    return int(ipaddress.IPv4Address(text.strip()))


@feature("Convertit un entier non signé en adresse IPv4")
def int_to_ipv4(number: int) -> str:
    return str(ipaddress.IPv4Address(number))


@feature("Dit si une adresse appartient à un réseau CIDR (ex. 192.168.0.0/16)")
def in_cidr(address: str, cidr: str) -> bool:
    network = ipaddress.ip_network(cidr.strip(), strict=False)
    return ipaddress.ip_address(address.strip()) in network


@feature("Normalise une adresse MAC en minuscules séparées par « : » (accepte « - », « . » ou rien)")
def normalize_mac(text: str) -> str:
    cleaned = _MAC_SEPARATORS.sub("", text).lower()
    if not re.fullmatch(r"[0-9a-f]{12}", cleaned):
        raise ValueError(f"adresse MAC invalide : {text!r}")
    return ":".join(cleaned[index : index + 2] for index in range(0, 12, 2))


def _mask_credentials(value: str) -> str:
    scheme, separator, rest = value.partition("://")
    if not separator or "@" not in rest:
        return value
    return f"{scheme}://***@{rest.rpartition('@')[2]}"


@feature("Lit les proxys configurés par l'environnement, identifiants masqués")
def proxy_from_env(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    env = os.environ if environ is None else environ
    found: dict[str, str] = {}
    for key in _PROXY_KEYS:
        value = env.get(key) or env.get(key.upper())
        if value:
            found[key] = _mask_credentials(value)
    return found


@feature("Dit si un hôte est exclu du proxy par une liste no_proxy (« *.exemple.fr, localhost »)")
def no_proxy_matches(host: str, rules: str) -> bool:
    target = host.strip().lower().strip("[]")
    for raw in rules.split(","):
        rule = raw.strip().lower()
        if rule == "*":
            return True
        rule = rule.lstrip("*.")
        if rule and (target == rule or target.endswith(f".{rule}")):
            return True
    return False


@feature("Chaîne d'agent utilisateur de FastNet (« FastNet/x.y.z »), sans aucune donnée personnelle")
def user_agent(version: str = __version__) -> str:
    return f"FastNet/{version}"


@feature("Vérifie qu'une URL passe par un schéma connu avant de l'utiliser comme proxy")
def is_known_proxy_scheme(url: str) -> bool:
    return urlsplit(url).scheme.lower() in ("http", "https", "socks4", "socks5", "socks5h")
