"""Rapports d'information : installation, fichier local et adresse web. Aucune donnée n'est envoyée."""

import os
import platform
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import psutil

from fastnet import __version__, config, paths
from fastnet.toolbox import filetypes, hashing, names, netinfo, redaction, sizes, space, urls
from fastnet.toolbox.registry import catalogue

SCHEMA = "fastnet.info/1"
_PREVIEW_BYTES = 4096


def collect() -> dict[str, Any]:
    """Informations sur FastNet, la machine, le dossier d'état et les limites du moteur."""
    state = paths.state_dir()
    log = paths.log_file()
    memory = psutil.virtual_memory()
    return {
        "schema": SCHEMA,
        "fastnet": __version__,
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
        },
        "system": {
            "os": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "cpus": os.cpu_count() or 0,
        },
        "memory": {
            "total": memory.total,
            "available": memory.available,
            "used_percent": round(memory.percent, 1),
        },
        "state": {
            "dir": str(state),
            "free": space.free_space(state),
            "log_file": str(log),
            "log_size": log.stat().st_size if log.exists() else 0,
            "tune_backup": paths.tune_backup_file().exists(),
        },
        "limits": {
            "max_connections": config.MAX_CONNECTIONS,
            "chunk_size": config.CHUNK_SIZE,
            "min_parallel_size": config.MIN_PARALLEL_SIZE,
            "max_chunks": config.MAX_CHUNKS,
            "connect_timeout": config.CONNECT_TIMEOUT,
            "ping_samples": config.PING_SAMPLES,
            "max_redirects": config.MAX_REDIRECTS,
            "daemon_interval": config.DAEMON_INTERVAL,
        },
        "modes": config.MODES,
        "environment": {
            "state_dir_overridden": bool(os.environ.get(paths.ENV_STATE_DIR)),
            "proxy": netinfo.proxy_from_env(),
            "user_agent": netinfo.user_agent(),
        },
        "features": len(catalogue()),
    }


def file_report(path: str | Path, algorithms: Sequence[str] = ("sha256",)) -> dict[str, Any]:
    """Taille, type réel, entropie, avertissements et empreintes d'un fichier local."""
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"fichier introuvable : {target}")
    size = target.stat().st_size
    with target.open("rb") as file:
        head = file.read(_PREVIEW_BYTES)
    return {
        "name": target.name,
        "size": size,
        "size_human": sizes.format_bytes(size),
        "mime": filetypes.mime_for_name(target.name),
        "category": filetypes.file_category(target.name),
        "detected": filetypes.sniff_kind(head),
        "entropy_head": round(filetypes.entropy(head), 3),
        "extension_mismatch": filetypes.extension_mismatch(target.name, head),
        "warning": filetypes.download_looks_failed(target.name, head),
        "hashes": hashing.hash_file(target, algorithms),
        "free_space_here": space.free_space(target.parent),
    }


def url_report(url: str) -> dict[str, Any]:
    """Décomposition d'une URL, version sans secrets et avertissements. Aucune requête réseau."""
    info = urls.parse_url_info(url)
    host = str(info["host"])
    warnings: list[str] = []
    if not info["is_https"]:
        warnings.append("connexion non chiffrée (http)")
    if urls.has_embedded_credentials(url):
        warnings.append("identifiants dans l'adresse : ils ne doivent pas figurer dans un lien")
    if urls.is_private_host(host):
        warnings.append("adresse locale ou privée")
    kind = netinfo.ip_class(host)
    if kind == "not-ip" and not redaction.is_valid_hostname(host):
        warnings.append("nom d'hôte invalide")
    return {
        "url": urls.redact_url(url),
        "normalized": urls.redact_url(urls.normalize_url(url)),
        "scheme": info["scheme"],
        "host": host,
        "port": info["port"],
        "path": info["path"],
        "query_keys": info["query_keys"],
        "host_kind": "name" if kind == "not-ip" else kind,
        "suggested_filename": names.filename_from_url(url),
        "warnings": warnings,
    }
