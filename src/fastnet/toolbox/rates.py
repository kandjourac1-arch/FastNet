"""Débits, plafonds par connexion, latence sous charge. Calculs purs, sans réseau.

Convention : 1 Mbit = 1 000 000 bits (celle des fournisseurs d'accès). Les formules donnent
des ordres de grandeur à comparer aux mesures, pas une mesure.
"""

import math
import re

from fastnet.toolbox.registry import feature

_BITS_PER_BYTE = 8
_BITS_PER_MBIT = 1_000_000
_BYTES_PER_MIB = 1024 * 1024
_IP_TCP_HEADERS = 40  # IPv4 (20) et TCP (20), sans options
_ETHERNET_OVERHEAD = 38  # en-tête 14, FCS 4, préambule 8, espace inter-trame 12
_MBPS_BY_UNIT = {
    "": 1.0,
    "mbit/s": 1.0,
    "mb/s": 1.0,
    "mbps": 1.0,
    "kbit/s": 0.001,
    "kb/s": 0.001,
    "kbps": 0.001,
    "gbit/s": 1000.0,
    "gb/s": 1000.0,
    "gbps": 1000.0,
}
_RATE_TEXT = re.compile(r"\s*([0-9]+(?:[.,][0-9]+)?)\s*([A-Za-z]+(?:/s)?)?\s*")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


@feature("Convertit des Mbit/s en octets par seconde (100 Mbit/s donne 12 500 000 o/s)")
def mbps_to_bytes_per_second(mbps: float) -> float:
    _require(mbps >= 0, "le débit ne peut pas être négatif")
    return mbps * _BITS_PER_MBIT / _BITS_PER_BYTE


@feature("Convertit des Mio/s (mébioctets par seconde) en Mbit/s")
def mibps_to_mbps(mibps: float) -> float:
    return mibps * _BYTES_PER_MIB * _BITS_PER_BYTE / _BITS_PER_MBIT


@feature("Convertit des Mbit/s en Mio/s (mébioctets par seconde)")
def mbps_to_mibps(mbps: float) -> float:
    return mbps * _BITS_PER_MBIT / _BITS_PER_BYTE / _BYTES_PER_MIB


@feature("Durée en secondes pour transférer une taille à un débit donné en Mbit/s")
def transfer_seconds(size_bytes: int, mbps: float) -> float:
    _require(size_bytes >= 0, "la taille ne peut pas être négative")
    _require(mbps > 0, "le débit doit être strictement positif")
    return size_bytes * _BITS_PER_BYTE / (mbps * _BITS_PER_MBIT)


@feature("Volume en octets transféré pendant une durée à un débit donné en Mbit/s")
def bytes_moved(mbps: float, seconds: float) -> int:
    _require(mbps >= 0 and seconds >= 0, "débit et durée ne peuvent pas être négatifs")
    return int(mbps * _BITS_PER_MBIT / _BITS_PER_BYTE * seconds)


@feature("Débit moyen en Mbit/s d'un volume transféré en une durée (None si la durée est nulle)")
def throughput_mbps(total_bytes: int, seconds: float) -> float | None:
    if seconds <= 0:
        return None
    return total_bytes * _BITS_PER_BYTE / seconds / _BITS_PER_MBIT


@feature("Part du forfait atteinte en pourcentage (None si la mesure ou le forfait manque)")
def plan_usage_percent(measured_mbps: float | None, plan_mbps: float) -> float | None:
    if measured_mbps is None or plan_mbps <= 0:
        return None
    return measured_mbps / plan_mbps * 100


@feature("Écart en Mbit/s entre le forfait et la mesure (positif = débit manquant)")
def plan_gap_mbps(measured_mbps: float | None, plan_mbps: float) -> float | None:
    if measured_mbps is None:
        return None
    return plan_mbps - measured_mbps


@feature("Taille maximale d'un segment TCP (MSS) : MTU moins 40 octets d'en-têtes IP et TCP")
def mss_bytes(mtu: int = 1500, tcp_options_bytes: int = 0) -> int:
    mss = mtu - _IP_TCP_HEADERS - tcp_options_bytes
    _require(mss > 0, "MTU trop petit pour les en-têtes TCP/IP")
    return mss


@feature("Part utile d'une trame Ethernet : données TCP sur l'ensemble des octets envoyés sur le câble")
def goodput_fraction(mtu: int = 1500, tcp_options_bytes: int = 0) -> float:
    return mss_bytes(mtu, tcp_options_bytes) / (mtu + _ETHERNET_OVERHEAD)


@feature("Débit utile TCP estimé sur un lien Ethernet (150 Mbit/s donne environ 142,4 Mbit/s à MTU 1500)")
def tcp_goodput_mbps(link_mbps: float, mtu: int = 1500, tcp_options_bytes: int = 0) -> float:
    return link_mbps * goodput_fraction(mtu, tcp_options_bytes)


@feature("Produit débit × délai (en octets) : fenêtre TCP nécessaire pour remplir le lien")
def bdp_bytes(mbps: float, rtt_ms: float) -> int:
    _require(mbps >= 0 and rtt_ms >= 0, "débit et délai ne peuvent pas être négatifs")
    return int(mbps * _BITS_PER_MBIT / _BITS_PER_BYTE * rtt_ms / 1000)


@feature("Débit maximal d'une connexion limitée par sa fenêtre : fenêtre ÷ délai aller-retour")
def window_limited_mbps(window_bytes: int, rtt_ms: float) -> float:
    _require(rtt_ms > 0, "le délai aller-retour doit être strictement positif")
    return window_bytes * _BITS_PER_BYTE / (rtt_ms / 1000) / _BITS_PER_MBIT


@feature("Nombre de connexions parallèles nécessaires pour atteindre un débit cible (au moins 1)")
def connections_needed(target_mbps: float, per_connection_mbps: float) -> int:
    _require(per_connection_mbps > 0, "le débit par connexion doit être strictement positif")
    return max(1, math.ceil(target_mbps / per_connection_mbps))


@feature("Débit agrégé de plusieurs connexions, plafonné par le lien s'il est connu (0 = inconnu)")
def aggregate_mbps(per_connection_mbps: float, connections: int, link_mbps: float = 0) -> float:
    _require(connections >= 1, "il faut au moins une connexion")
    total = per_connection_mbps * connections
    return min(total, link_mbps) if link_mbps > 0 else total


@feature("Latence ajoutée par la charge en ms (latence sous charge moins latence au repos)")
def latency_added_ms(idle_ms: float, loaded_ms: float) -> float:
    return loaded_ms - idle_ms


@feature("Note de bufferbloat de A (excellent) à F d'après la latence ajoutée sous charge")
def bufferbloat_grade(added_ms: float) -> str:
    if added_ms < 5:
        return "A"
    if added_ms < 30:
        return "B"
    if added_ms < 60:
        return "C"
    if added_ms < 200:
        return "D"
    if added_ms < 400:
        return "E"
    return "F"


@feature("Taux de perte de paquets en pourcentage (None si aucun envoi)")
def packet_loss_percent(sent: int, received: int) -> float | None:
    _require(received <= sent, "plus de paquets reçus qu'envoyés")
    if sent <= 0:
        return None
    return (sent - received) / sent * 100


@feature("Présente un débit en français : « 142,4 Mbit/s » ; « non mesuré » si la valeur manque")
def format_mbps(value: float | None, decimals: int = 1) -> str:
    if value is None:
        return "non mesuré"
    return f"{value:.{decimals}f}".replace(".", ",") + " Mbit/s"


@feature("Lit un débit écrit par un humain (« 150 », « 150 Mbit/s », « 1,2 Gbps ») et le donne en Mbit/s")
def mbps_from_text(text: str) -> float:
    found = _RATE_TEXT.fullmatch(text)
    if found is None:
        raise ValueError("débit attendu, par exemple 150 ou 150 Mbit/s")
    number, written = found.group(1), found.group(2) or ""
    unit = written.lower()
    _require(unit in _MBPS_BY_UNIT, f"unité inconnue : {written}")
    return float(number.replace(",", ".")) * _MBPS_BY_UNIT[unit]
