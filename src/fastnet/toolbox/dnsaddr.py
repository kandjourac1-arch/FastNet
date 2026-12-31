"""Adresses DNS et sous-réseaux IPv4 : validation stricte, calculs de plage, meilleur résolveur.

Aucune requête réseau. Les règles de validation suivent celles de NetBoost (server.ps1) :
forme pointée stricte, sans zéros de tête, sans 0.0.0.0, sans diffusion ni multidiffusion.
"""

import ipaddress
import re
from collections.abc import Iterable, Mapping

from fastnet.toolbox.registry import feature

MAX_DNS_SERVERS = 2
AUTOMATIC_LABEL = "automatique (fourni par la box)"
_BROADCAST = ipaddress.IPv4Address("255.255.255.255")
_OCTET = r"(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])"
_IPV4_SHAPE = re.compile(rf"{_OCTET}(\.{_OCTET}){{3}}")
_SEPARATORS = re.compile(r"[,;\s]+")
_INVALID_DNS = "Adresse DNS invalide : indiquez une adresse IPv4 comme 9.9.9.9."
_NOT_HOST = "Adresse DNS invalide : ni 0.0.0.0, ni diffusion, ni multidiffusion."


def _ipv4(text: str) -> ipaddress.IPv4Address | None:
    """L'adresse IPv4 si le texte a la forme pointée stricte, sinon None."""
    candidate = text.strip()
    if _IPV4_SHAPE.fullmatch(candidate) is None:
        return None
    return ipaddress.IPv4Address(candidate)


def _network(address: str, prefix: int) -> ipaddress.IPv4Network:
    found = _ipv4(address)
    if found is None:
        raise ValueError(_INVALID_DNS)
    return ipaddress.IPv4Network(f"{found}/{prefix}", strict=False)


@feature("Dit si une adresse IPv4 peut désigner un hôte : ni 0.0.0.0, ni diffusion, ni multidiffusion")
def is_host_ipv4(text: str) -> bool:
    address = _ipv4(text)
    return address is not None and not (address.is_unspecified or address.is_multicast or address == _BROADCAST)


@feature("Dit si un texte est une adresse IPv4 utilisable comme serveur DNS (forme stricte, adresse d'hôte)")
def is_dns_ipv4(text: str) -> bool:
    return is_host_ipv4(text)


@feature("Valide une adresse DNS IPv4 et renvoie sa forme normale ; lève une erreur claire sinon")
def parse_dns_address(text: str) -> str:
    address = _ipv4(text)
    if address is None:
        raise ValueError(_INVALID_DNS)
    if not is_host_ipv4(text):
        raise ValueError(_NOT_HOST)
    return str(address)


@feature("Valide une paire de serveurs DNS (principal et secondaire facultatif), sans doublon")
def dns_pair(primary: str, secondary: str = "") -> list[str]:
    servers = [parse_dns_address(primary)]
    if secondary.strip():
        second = parse_dns_address(secondary)
        if second != servers[0]:
            servers.append(second)
    return servers


@feature("Lit une liste d'adresses DNS séparées par des virgules, points-virgules ou espaces (au plus 2)")
def parse_dns_list(text: str) -> list[str]:
    tokens = [token for token in _SEPARATORS.split(text.strip()) if token]
    if len(tokens) > MAX_DNS_SERVERS:
        raise ValueError(f"au plus {MAX_DNS_SERVERS} serveurs DNS")
    return dns_pair(*tokens) if tokens else []


@feature("Présente des serveurs DNS (« 9.9.9.9, 149.112.112.112 »), ou « automatique » si la liste est vide")
def format_dns_list(servers: Iterable[str]) -> str:
    items = [item.strip() for item in servers if item and item.strip()]
    return ", ".join(items) if items else AUTOMATIC_LABEL


@feature("Dit si une adresse IPv4 est de multidiffusion (224.0.0.0 à 239.255.255.255)")
def is_multicast_ipv4(text: str) -> bool:
    address = _ipv4(text)
    return address is not None and address.is_multicast


@feature("Dit si une adresse IPv4 est privée ou réservée au réseau local (RFC 1918, lien local, etc.)")
def is_private_ipv4(text: str) -> bool:
    address = _ipv4(text)
    return address is not None and address.is_private


@feature("Dit si une adresse IPv4 est de bouclage (127.0.0.0/8, la machine elle-même)")
def is_loopback_ipv4(text: str) -> bool:
    address = _ipv4(text)
    return address is not None and address.is_loopback


@feature("Calcule le réseau d'une adresse IPv4 et de son préfixe (192.168.1.7/24 donne 192.168.1.0/24)")
def ipv4_network_of(address: str, prefix: int) -> str:
    return str(_network(address, prefix))


@feature("Calcule l'adresse de diffusion d'un sous-réseau IPv4 (192.168.1.0/24 donne 192.168.1.255)")
def ipv4_broadcast_of(address: str, prefix: int) -> str:
    return str(_network(address, prefix).broadcast_address)


@feature("Nombre d'adresses d'hôtes utilisables pour un préfixe donné (/24 donne 254)")
def ipv4_usable_hosts(prefix: int) -> int:
    if not 0 <= prefix <= 32:
        raise ValueError("le préfixe doit être entre 0 et 32")
    if prefix >= 31:
        return 2 ** (32 - prefix)
    return 2 ** (32 - prefix) - 2


@feature("Convertit un préfixe en masque décimal (24 donne 255.255.255.0)")
def ipv4_mask_from_prefix(prefix: int) -> str:
    return str(ipaddress.IPv4Network(f"0.0.0.0/{prefix}").netmask)


@feature("Convertit un masque décimal contigu en préfixe (255.255.255.0 donne 24) ; refuse les masques troués")
def ipv4_prefix_from_mask(mask: str) -> int:
    return ipaddress.IPv4Network(f"0.0.0.0/{mask.strip()}").prefixlen


@feature("Dit si deux adresses IPv4 appartiennent au même sous-réseau pour un préfixe donné")
def same_ipv4_subnet(first: str, second: str, prefix: int) -> bool:
    other = _ipv4(second)
    if other is None:
        raise ValueError(_INVALID_DNS)
    return other in _network(first, prefix)


@feature("Nom de recherche inverse d'une adresse IPv4 (1.2.3.4 donne 4.3.2.1.in-addr.arpa)")
def ipv4_reverse_name(address: str) -> str:
    found = _ipv4(address)
    if found is None:
        raise ValueError(_INVALID_DNS)
    return found.reverse_pointer


@feature("Adresse IPv4 suivante (192.168.1.255 donne 192.168.2.0) ; refuse 255.255.255.255")
def ipv4_next_address(address: str) -> str:
    found = _ipv4(address)
    if found is None:
        raise ValueError(_INVALID_DNS)
    if found == ipaddress.IPv4Address("255.255.255.255"):
        raise ValueError("pas d'adresse IPv4 après 255.255.255.255")
    return str(found + 1)


@feature("Nombre d'adresses IPv4 entre deux adresses, bornes comprises")
def ipv4_span(first: str, last: str) -> int:
    start, end = _ipv4(first), _ipv4(last)
    if start is None or end is None:
        raise ValueError(_INVALID_DNS)
    if end < start:
        raise ValueError("la dernière adresse précède la première")
    return int(end) - int(start) + 1


@feature("Nom du résolveur le plus rapide d'après ses médianes en ms (ignore les échecs, None si aucun)")
def fastest_resolver(medians: Mapping[str, float | None]) -> str | None:
    measured = [(value, name) for name, value in medians.items() if value is not None]
    return min(measured)[1] if measured else None


@feature("Gain en ms d'un résolveur candidat face au résolveur actuel (positif = candidat plus rapide)")
def resolver_gain_ms(current: float | None, candidate: float | None) -> float | None:
    if current is None or candidate is None:
        return None
    return current - candidate
