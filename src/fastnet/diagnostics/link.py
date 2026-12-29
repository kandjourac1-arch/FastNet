"""Lien physique : quelle carte, quel débit négocié, quelle stabilité.

Un logiciel ne corrige pas un câble abîmé, mais il peut le prouver :
vitesse négociée inférieure à celle de la carte, half-duplex, coupures.
"""

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from importlib import resources
from pathlib import Path
from typing import Any

Adapter = dict[str, Any]
Facts = dict[str, Any]

UNSTABLE_DROPS_24H = 3
VIRTUAL_RE = re.compile(
    r"^(lo|docker|br-|veth|virbr|tun|tap|wg|utun|awdl|llw|bridge|gif|stf|dummy|rmnet|p2p|anpi|ap\d)"
)


def run_text(args: list[str], timeout: float = 15) -> str | None:
    """Exécute une commande sans shell ; ``None`` si elle échoue."""
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def empty_adapter(name: str, kind: str) -> Adapter:
    return {
        "name": name,
        "description": None,
        "kind": kind,
        "enabled": True,
        "up": False,
        "speed_mbps": None,
        "max_mbps": None,
        "duplex": None,
        "autoneg": None,
        "eee": None,
        "ip": "none",
        "default_route": False,
        "errors": None,
        "history": None,
        "wifi": None,
    }


# ---------------------------------------------------------------- Windows


def _windows_facts(days: int) -> Facts | None:
    script = resources.files("fastnet.data").joinpath("link.ps1")
    with resources.as_file(script) as path:
        output = run_text(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(path),
                "-Emit",
                "-Days",
                str(days),
            ],
            timeout=60,
        )
    if not output:
        return None
    try:
        facts = json.loads(output)
    except ValueError:
        return None
    return facts if isinstance(facts, dict) and isinstance(facts.get("adapters"), list) else None


# ------------------------------------------------------------------ Linux


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None


def _read_int(path: Path) -> int | None:
    text = _read(path)
    try:
        return int(text) if text is not None else None
    except ValueError:
        return None


def parse_ethtool(text: str) -> tuple[int | None, bool | None]:
    """Vitesse maximale supportée et état de l'autonégociation."""
    supported = re.search(r"Supported link modes:(.*?)(?:\n\s*Supported pause|\Z)", text, re.S)
    speeds = [int(v) for v in re.findall(r"(\d+)base", supported.group(1))] if supported else []
    auto = re.search(r"^\s*Auto-negotiation:\s*(on|off)", text, re.M)
    return (max(speeds) if speeds else None), (auto.group(1) == "on" if auto else None)


def parse_route(text: str) -> tuple[str | None, str | None]:
    """Interface et passerelle de la route par défaut (/proc/net/route)."""
    best: tuple[int, str, str] | None = None
    for line in text.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 8 or fields[1] != "00000000" or fields[7] != "00000000":
            continue
        raw = bytes.fromhex(fields[2])
        candidate = (int(fields[6]), fields[0], ".".join(str(b) for b in reversed(raw)))
        if best is None or candidate < best:
            best = candidate
    return (best[1], best[2]) if best else (None, None)


def linux_facts(root: Path = Path("/")) -> Facts:
    interface, gateway = parse_route(_read(root / "proc/net/route") or "")
    adapters = []
    base = root / "sys/class/net"
    for path in sorted(base.iterdir()) if base.is_dir() else []:
        if VIRTUAL_RE.match(path.name) or not (path / "device").exists():
            continue
        wifi = (path / "wireless").exists() or (path / "phy80211").exists()
        adapter = empty_adapter(path.name, "wifi" if wifi else "ethernet")
        adapter["up"] = _read_int(path / "carrier") == 1
        adapter["enabled"] = _read(path / "operstate") != "down" or adapter["up"] or not wifi
        speed = _read_int(path / "speed")
        if adapter["up"] and speed and speed > 0:
            adapter["speed_mbps"] = speed
        duplex = _read(path / "duplex")
        if adapter["up"] and duplex in ("full", "half"):
            adapter["duplex"] = duplex
        errors = [_read_int(path / "statistics" / f"{d}_errors") for d in ("rx", "tx")]
        if None not in errors:
            adapter["errors"] = sum(e for e in errors if e is not None)
        down = _read_int(path / "carrier_down_count")
        if down is not None:
            adapter["history"] = {"days": None, "down": down, "down_24h": None, "up": None}
        adapter["default_route"] = path.name == interface
        if not wifi and shutil.which("ethtool"):
            text = run_text(["ethtool", path.name], timeout=5)
            if text:
                adapter["max_mbps"], adapter["autoneg"] = parse_ethtool(text)
        adapters.append(adapter)
    resolv = _read(root / "etc/resolv.conf") or ""
    dns = re.findall(r"^\s*nameserver\s+(\d+(?:\.\d+){3})\s*$", resolv, re.M)
    return {"adapters": adapters, "gateway": gateway, "dns": dns}


# ----------------------------------------------------------- repli psutil


def _psutil_facts() -> Facts:
    """macOS, Termux et repli : état, vitesse et duplex uniquement."""
    import psutil

    adapters = []
    try:
        stats = psutil.net_if_stats()
    except OSError:
        stats = {}
    wifi_names: set[str] = set()
    if sys.platform == "darwin":
        ports = run_text(["networksetup", "-listallhardwareports"], timeout=5) or ""
        wifi_names = set(re.findall(r"Hardware Port: Wi-Fi\s+Device: (\S+)", ports))
    for name, stat in stats.items():
        if VIRTUAL_RE.match(name):
            continue
        wifi = name in wifi_names or bool(re.match(r"(?i)wl|wi-?fi", name))
        adapter = empty_adapter(name, "wifi" if wifi else "ethernet")
        adapter["up"] = stat.isup
        adapter["speed_mbps"] = stat.speed or None
        adapter["duplex"] = {2: "full", 1: "half"}.get(int(stat.duplex))
        adapters.append(adapter)
    gateway = None
    if sys.platform == "darwin":
        route = run_text(["route", "-n", "get", "default"], timeout=5) or ""
        found = re.search(r"gateway: (\d+(?:\.\d+){3})", route)
        gateway = found.group(1) if found else None
        device = re.search(r"interface: (\S+)", route)
        for adapter in adapters:
            adapter["default_route"] = bool(device) and adapter["name"] == device.group(1)  # type: ignore[union-attr]
    return {"adapters": adapters, "gateway": gateway, "dns": []}


def _fill_ip(facts: Facts) -> None:
    import psutil

    with contextlib.suppress(OSError):
        addresses = psutil.net_if_addrs()
        for adapter in facts["adapters"]:
            ips = [a.address for a in addresses.get(adapter["name"], []) if a.family.name == "AF_INET"]
            if any(not ip.startswith("169.254.") for ip in ips):
                adapter["ip"] = "ok"
            elif ips:
                adapter["ip"] = "apipa"


def collect(days: int = 30) -> Facts:
    """Faits bruts sur les cartes physiques (lecture seule)."""
    if os.name == "nt":
        facts = _windows_facts(days)
        if facts is not None:
            return facts
    if sys.platform.startswith("linux"):
        facts = linux_facts()
        if facts["adapters"]:
            _fill_ip(facts)
            return facts
    facts = _psutil_facts()
    _fill_ip(facts)
    return facts


# ---------------------------------------------------------------- analyse


def finding(code: str, severity: str, title: str, action: str) -> dict[str, str]:
    return {"code": code, "severity": severity, "title": title, "action": action}


def _speed(mbps: float) -> str:
    return f"{mbps / 1000:g} Gb/s" if mbps >= 1000 else f"{mbps:g} Mb/s"


def assess_ethernet(adapter: Adapter) -> list[dict[str, str]]:
    """Constats ordonnés, du plus bloquant au moins grave.

    L'interface NetBoost applique les mêmes règles ; les deux versions sont
    vérifiées par les cas communs ``tests/contracts/ethernet_cases.json``.
    """
    found: list[dict[str, str]] = []
    history = adapter.get("history") or {}
    best = history.get("best_mbps")
    maximum = adapter.get("max_mbps")
    speed = adapter.get("speed_mbps")
    up = adapter.get("up")

    if not adapter.get("enabled"):
        return [finding("disabled", "error", "La carte Ethernet est désactivée.", "Activez-la dans le système.")]

    if not up:
        found.append(
            finding(
                "no_link",
                "error",
                "Aucun lien physique : la carte ne détecte rien au bout du câble.",
                "Rebranchez les deux bouts jusqu'au clic, puis essayez un autre port de la box et un autre câble.",
            )
        )
    if up and adapter.get("ip") == "apipa":
        found.append(
            finding(
                "no_dhcp",
                "error",
                "Le câble est actif mais la box n'a pas donné d'adresse IP.",
                "Redémarrez la box, puis débranchez et rebranchez le câble.",
            )
        )
    if up and adapter.get("duplex") == "half":
        found.append(
            finding(
                "half_duplex",
                "error",
                "Le lien est en half-duplex : collisions et débit effondré sous charge.",
                "Remettez la négociation automatique des deux côtés ; si elle l'est déjà, changez de câble ou de port.",
            )
        )
    drops = history.get("down_24h")
    if drops is not None and drops >= UNSTABLE_DROPS_24H:
        found.append(
            finding(
                "unstable",
                "error" if up else "warn",
                f"Lien instable : {drops} coupures en 24 h.",
                "Remplacez le câble en premier (Cat 5e ou mieux), puis testez un autre port de la box.",
            )
        )
    if adapter.get("autoneg") is False:
        found.append(
            finding(
                "forced_speed",
                "warn",
                "La vitesse de la carte est forcée au lieu d'être négociée.",
                "Remettez « Négociation automatique » (fastnet tune --only ethernet-autoneg).",
            )
        )
    reference = speed if up else best
    if maximum and reference and maximum >= 1000 and reference < 1000:
        verb = "Le lien est négocié" if up else "Le lien n'a jamais dépassé"
        joiner = " à " if up else " "
        found.append(
            finding(
                "below_capability",
                "warn",
                f"{verb}{joiner}{_speed(reference)} alors que la carte gère {_speed(maximum)}.",
                "Vérifiez si le port de la box est gigabit. Si oui, le câble n'a que 4 fils utilisables : "
                "remplacez-le par un Cat 5e ou mieux.",
            )
        )
    if up and (adapter.get("errors") or 0) > 0:
        found.append(
            finding(
                "errors",
                "warn",
                f"{adapter['errors']} trames en erreur depuis le démarrage.",
                "Si ce nombre augmente pendant un transfert, le câble ou un connecteur est en cause.",
            )
        )
    if up and adapter.get("ip") == "ok" and not adapter.get("default_route"):
        found.append(
            finding(
                "not_used",
                "warn",
                "Le câble fonctionne mais Internet passe par une autre carte.",
                "Coupez le Wi-Fi, ou forcez un transfert avec --interface.",
            )
        )
    if not found:
        found.append(finding("ok", "ok", "La liaison Ethernet est saine.", "Rien à faire."))
    return found


def ethernet_report(facts: Facts) -> dict[str, Any]:
    adapters = [a for a in facts["adapters"] if a["kind"] == "ethernet"]
    return {
        "schema": "fastnet.ethernet/1",
        "adapters": [{**a, "findings": assess_ethernet(a)} for a in adapters],
        "active": next((a["kind"] for a in facts["adapters"] if a["default_route"]), None),
    }


# ----------------------------------------------------------------- suivi


def snapshot(name: str) -> tuple[bool, int, str | None]:
    import psutil

    stat = psutil.net_if_stats().get(name)
    if stat is None:
        return False, 0, None
    duplex = {2: "full", 1: "half"}.get(int(stat.duplex))
    return stat.isup, stat.speed if stat.isup else 0, duplex if stat.isup else None


def watch(
    name: str,
    seconds: float,
    report: Callable[[str], None],
    read: Callable[[str], tuple[bool, int, str | None]] = snapshot,
    interval: float = 0.25,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Signale chaque changement de lien ; renvoie le nombre de coupures.

    Sert à bouger le câble ou changer de port en voyant l'effet aussitôt.
    """
    drops = 0
    previous: tuple[bool, int, str | None] | None = None
    deadline = clock() + seconds
    while True:
        current = read(name)
        if current != previous:
            up, speed, duplex = current
            if up:
                report(f"lien ACTIF à {_speed(speed)}, {duplex or 'duplex inconnu'}")
            else:
                report("lien COUPÉ")
                drops += previous is not None and previous[0]
            previous = current
        if clock() >= deadline:
            return drops
        sleep(interval)
