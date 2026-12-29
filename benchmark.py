#!/usr/bin/env python3
"""Benchmark local de débit FastNet.

Lance un serveur HTTP local qui limite le débit par connexion, puis
télécharge un fichier avec chaque mode de FastNet et compare le débit
obtenu. Sert à vérifier objectivement le gain apporté par le
parallélisme/équilibrage de charge.

Exemple :
    python benchmark.py --size-mib 8 --rate-mib 2 --json docs/benchmarks/apres.json
"""

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from core.autopilot import AutoPilot
from core.console import configure_console
from core.health import HealthEngine
from download.manager import DownloadManager
from tests.http_server import LocalFileServer

MODES = ("eco", "balanced", "performance", "auto")


def resolve_auto():
    """Mode choisi par l'autopilote sur un réseau sain (latence 40 ms,
    jitter 5 ms, aucune perte) : performance. Le benchmark local isole
    le débit du serveur, pas la qualité du réseau réel."""
    health = HealthEngine().evaluate({
        "online": True,
        "latency": 40,
        "jitter": 5,
        "packet_loss": 0,
    })
    return AutoPilot().choose_mode(health)


def make_payload(size):
    pattern = bytes(range(256))
    return (pattern * (size // len(pattern) + 1))[:size]


def run_one(url, size, mode, connections, out_dir, verbose):
    resolved = resolve_auto() if mode == "auto" else mode
    output = os.path.join(out_dir, f"sortie_{mode}_{connections}.bin")
    manager = DownloadManager(resolved, connections)
    started = time.perf_counter()
    sink = None if verbose else io.StringIO()
    try:
        with contextlib.redirect_stdout(sink):
            manager.download(url, output)
    finally:
        close = getattr(manager, "close", None)
        if close:
            close()
    elapsed = max(time.perf_counter() - started, 1e-9)
    written = os.path.getsize(output) if os.path.exists(output) else 0
    try:
        os.remove(output)
    except OSError:
        pass
    return {
        "mode": mode,
        "resolved_mode": resolved,
        "connections": connections,
        "seconds": round(elapsed, 3),
        "bytes": written,
        "mib_per_s": round(written / elapsed / (1024 * 1024), 3),
    }


def main():
    configure_console()
    parser = argparse.ArgumentParser()
    parser.add_argument("--size-mib", type=float, default=8.0)
    parser.add_argument("--rate-mib", type=float, default=2.0,
                        help="débit maximal par connexion (MiB/s)")
    parser.add_argument("--modes", default=",".join(MODES))
    parser.add_argument("--json", help="écrit les résultats dans ce fichier")
    parser.add_argument("--label", default="")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    size = int(args.size_mib * 1024 * 1024)
    payload = make_payload(size)
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]

    results = []
    with LocalFileServer(data=payload, rate=int(args.rate_mib * 1024 * 1024)) as server:
        url = server.url("/file")
        with tempfile.TemporaryDirectory() as tmp:
            for mode in modes:
                result = run_one(url, size, mode, None, tmp, args.verbose)
                results.append(result)
                label = (
                    f"{mode}->{result['resolved_mode']}"
                    if mode == "auto" else mode
                )
                print(
                    f"{label:12s}  {result['seconds']:7.3f} s  "
                    f"{result['mib_per_s']:8.3f} MiB/s"
                )
            # Référence : une seule connexion forcée.
            ref = run_one(url, size, "performance", 1, tmp, args.verbose)
            results.append(ref)
            print(
                f"{'1 connexion':12s}  {ref['seconds']:7.3f} s  "
                f"{ref['mib_per_s']:8.3f} MiB/s"
            )
        max_active = server.state.max_active

    reference = ref["mib_per_s"]
    for result in results:
        result["gain_vs_1_conn_pct"] = round(
            (result["mib_per_s"] / reference - 1) * 100, 1
        ) if reference else None

    summary = {
        "label": args.label,
        "size_mib": args.size_mib,
        "per_connection_limit_mib_s": args.rate_mib,
        "server_max_parallel_requests": max_active,
        "results": results,
    }

    print()
    print("Gain par rapport à 1 connexion :")
    for result in results:
        print(f"  {result['mode']:12s} (connections={result['connections']}): "
              f"{result['gain_vs_1_conn_pct']:+.1f} %")

    if args.json:
        path = Path(args.json)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nRésultats écrits dans {path}")


if __name__ == "__main__":
    main()
