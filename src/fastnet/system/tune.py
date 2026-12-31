"""Réglages système : opt-in, simulés par défaut, sauvegardés, réversibles.

Chaque réglage annonce son effet réaliste. Rien n'est écrit sans sauvegarde
préalable de la valeur d'origine, et chaque écriture est relue.
"""

import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastnet.diagnostics.link import UNSTABLE_DROPS_24H, collect, run_text
from fastnet.download.transfer import write_json

BACKUP_VERSION = 1


class TuneError(Exception):
    """Réglage refusé ou non vérifié."""


@dataclass(frozen=True)
class Setting:
    key: str
    title: str
    effect: str
    wanted: str
    read: Callable[[], str | None]
    write: Callable[[str], None]
    # Renvoie la raison de proposer ce réglage, ou None s'il est inutile ici.
    reason: Callable[[dict[str, Any], str], str | None]
    # Réglage jamais proposé d'office : il faut le nommer avec --only.
    explicit: bool = False


def is_admin() -> bool:
    if sys.platform == "win32":
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    return os.geteuid() == 0


def _powershell(script: str, **variables: str) -> str | None:
    """Script constant ; les valeurs passent par l'environnement, jamais par le texte."""
    import subprocess

    environment = {**os.environ, **{f"FASTNET_{k.upper()}": v for k, v in variables.items()}}
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", "$ErrorActionPreference='Stop';" + script],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=60,
            env=environment,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def _require(output: str | None) -> None:
    if output is None:
        raise TuneError("La commande système a échoué.")


def _adapter_property(adapter: str, keyword: str) -> tuple[Callable[[], str | None], Callable[[str], None]]:
    def read() -> str | None:
        return (
            _powershell(
                "[string]@((Get-NetAdapterAdvancedProperty -Name $env:FASTNET_NAME "
                "-RegistryKeyword $env:FASTNET_KEYWORD).RegistryValue)[0]",
                name=adapter,
                keyword=keyword,
            )
            or None
        )

    def write(value: str) -> None:
        _require(
            _powershell(
                "Set-NetAdapterAdvancedProperty -Name $env:FASTNET_NAME "
                "-RegistryKeyword $env:FASTNET_KEYWORD -RegistryValue $env:FASTNET_VALUE",
                name=adapter,
                keyword=keyword,
                value=value,
            )
        )

    return read, write


def _ethernet(facts: dict[str, Any]) -> dict[str, Any] | None:
    adapters = [a for a in facts["adapters"] if a["kind"] == "ethernet" and a["enabled"]]
    return next((a for a in adapters if a["up"]), adapters[0] if adapters else None)


def _eee_reason(facts: dict[str, Any], _: str) -> str | None:
    adapter = _ethernet(facts)
    drops = ((adapter or {}).get("history") or {}).get("down_24h") or 0
    if drops >= UNSTABLE_DROPS_24H:
        return f"{drops} coupures en 24 h : à essayer après avoir changé le câble."
    return None


def windows_settings(facts: dict[str, Any]) -> list[Setting]:
    settings = [
        Setting(
            "tcp-autotuning",
            "Autotuning TCP sur « normal »",
            "Utile seulement s'il a été dégradé ; nul sinon.",
            "Normal",
            lambda: _powershell("[string](Get-NetTCPSetting -SettingName Internet).AutoTuningLevelLocal") or None,
            lambda value: _require(
                _powershell(
                    "Set-NetTCPSetting -SettingName Internet -AutoTuningLevelLocal $env:FASTNET_VALUE", value=value
                )
            ),
            lambda _, current: f"La valeur actuelle « {current} » bride la fenêtre de réception.",
        ),
        Setting(
            "rss",
            "Receive Side Scaling (RSS)",
            "Répartit la charge réseau sur plusieurs cœurs CPU.",
            "Enabled",
            lambda: _powershell("[string]@((Get-NetAdapterRss -Name $env:FASTNET_NAME).Enabled)[0]", name=_ethernet(facts or {})["name"] if _ethernet(facts or {}) else ""),
            lambda value: _require(_powershell("Enable-NetAdapterRss -Name $env:FASTNET_NAME", name=_ethernet(facts or {})["name"] if _ethernet(facts or {}) else "")),
            lambda *_: "RSS désactivé sur une carte capable de le gérer.",
        )
    ]
    adapter = _ethernet(facts)
    if adapter:
        name = adapter["name"]
        read, write = _adapter_property(name, "*SpeedDuplex")
        settings.append(
            Setting(
                "ethernet-autoneg",
                "Négociation Ethernet automatique",
                "Rétablit la vitesse et le duplex normaux si la carte était forcée ; nul sinon.",
                "0",
                read,
                write,
                lambda *_: "Vitesse forcée : risque de half-duplex ou de débit bridé.",
            )
        )
        keyword = _powershell(
            "[string]@(Get-NetAdapterAdvancedProperty -Name $env:FASTNET_NAME | Where-Object "
            "{ $_.RegistryKeyword -in '*EEE','EEELinkAdvertisement' })[0].RegistryKeyword",
            name=name,
        )
        if keyword:
            read, write = _adapter_property(name, keyword)
            settings.append(
                Setting(
                    "ethernet-eee",
                    "Désactiver l'Ethernet économe en énergie (EEE)",
                    "Peut supprimer des microcoupures avec certaines box. Aucun gain de débit.",
                    "0",
                    read,
                    write,
                    _eee_reason,
                )
            )
    return settings


def linux_settings() -> list[Setting]:
    def sysctl(name: str) -> tuple[Callable[[], str | None], Callable[[str], None]]:
        path = Path("/proc/sys") / name.replace(".", "/")

        def read() -> str | None:
            try:
                return path.read_text(encoding="ascii").strip()
            except OSError:
                return None

        return read, lambda value: _require(run_text(["sysctl", "-w", f"{name}={value}"]))

    available = sysctl("net.ipv4.tcp_available_congestion_control")[0]() or ""
    if "bbr" not in available.split():
        return []
    effect = "Peut aider l'ENVOI sur un lien long avec pertes. Aucun effet sur vos téléchargements."
    return [
        Setting(key, title, effect, wanted, *sysctl(name), lambda *_: "Demandé explicitement.", explicit=True)
        for key, title, wanted, name in (
            ("bbr", "Contrôle de congestion BBR", "bbr", "net.ipv4.tcp_congestion_control"),
            ("fq", "File d'attente fq", "fq", "net.core.default_qdisc"),
        )
    ]


def available_settings(facts: dict[str, Any] | None = None) -> list[Setting]:
    if os.name == "nt":
        return windows_settings(facts or collect(1))
    return linux_settings() if sys.platform.startswith("linux") else []


# ---------------------------------------------------------------- moteur


def load_backup(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"version": BACKUP_VERSION, "values": {}}
    try:
        backup = json.loads(path.read_text(encoding="utf-8"))
        if backup["version"] != BACKUP_VERSION or not isinstance(backup["values"], dict):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise TuneError(f"Sauvegarde illisible, aucune écriture effectuée : {path}") from None
    return dict(backup)


def plan(settings: list[Setting], facts: dict[str, Any], only: list[str] | None = None) -> list[dict[str, Any]]:
    """État de chaque réglage, sans rien modifier."""
    unknown = set(only or []) - {s.key for s in settings}
    if unknown:
        known = ", ".join(s.key for s in settings) or "aucun sur ce système"
        raise TuneError(f"Réglage inconnu : {', '.join(sorted(unknown))} (disponibles : {known}).")
    rows = []
    for setting in settings:
        if only and setting.key not in only:
            continue
        current = setting.read()
        chosen = bool(only)
        reason = None
        if current is None:
            status = "illisible"
        elif current.lower() == setting.wanted.lower():
            status = "déjà bon"
        else:
            reason = setting.reason(facts, current)
            wanted = chosen or (reason is not None and not setting.explicit)
            status = "à modifier" if wanted else "non utile ici"
        rows.append(
            {
                "key": setting.key,
                "title": setting.title,
                "effect": setting.effect,
                "current": current,
                "wanted": setting.wanted,
                "status": status,
                "reason": reason,
            }
        )
    return rows


def apply(settings: list[Setting], rows: list[dict[str, Any]], backup_path: Path) -> list[dict[str, Any]]:
    """Applique les lignes « à modifier » : sauvegarde, écriture, relecture."""
    by_key = {s.key: s for s in settings}
    backup = load_backup(backup_path)
    results = []
    for row in (r for r in rows if r["status"] == "à modifier"):
        setting = by_key[row["key"]]
        # La toute première valeur d'origine n'est jamais écrasée.
        backup["values"].setdefault(setting.key, row["current"])
        backup["saved_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(backup_path, backup)
        results.append(_write_and_check(setting, setting.wanted))
    return results


def restore(settings: list[Setting], backup_path: Path) -> list[dict[str, Any]]:
    """Remet chaque valeur d'origine ; seules celles relues correctes sont oubliées."""
    by_key = {s.key: s for s in settings}
    backup = load_backup(backup_path)
    results = []
    for key, original in list(backup["values"].items()):
        if key not in by_key:
            results.append({"key": key, "expected": original, "actual": None, "ok": False})
            continue
        result = _write_and_check(by_key[key], original)
        results.append(result)
        if result["ok"]:
            del backup["values"][key]
    if backup["values"]:
        write_json(backup_path, backup)
    else:
        backup_path.unlink(missing_ok=True)
    return results


def _write_and_check(setting: Setting, value: str) -> dict[str, Any]:
    error = None
    try:
        if (setting.read() or "").lower() != value.lower():
            setting.write(value)
    except TuneError as failure:
        error = str(failure)
    actual = setting.read()
    ok = actual is not None and actual.lower() == value.lower()
    return {"key": setting.key, "expected": value, "actual": actual, "ok": ok, **({"error": error} if error else {})}
