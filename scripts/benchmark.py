#!/usr/bin/env python3
"""Banc local reproductible : FastNet contre un serveur aux limites connues.

    python scripts/benchmark.py --list
    python scripts/benchmark.py par-connexion-8m --json docs/benchmarks/x.json

Le serveur tourne dans un autre processus. Les variantes alternent dans un
ordre tiré au sort à chaque répétition, pour qu'une dérive de la machine ne
favorise personne. ``--legacy DOSSIER`` mesure un ancien moteur (avant).
"""

import argparse
import contextlib
import importlib
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIB = 1024 * 1024
SCHEMA = "fastnet.benchmark/1"

VARIANTS = {
    "1 connexion": ("performance", 1),
    "eco": ("eco", None),
    "balanced": ("balanced", None),
    "performance": ("performance", None),
    "auto": ("auto", None),
}

SCENARIOS = {
    "par-connexion-8m": {
        "title": "8 Mio, plafond de 2 Mio/s par connexion",
        "size": 8 * MIB,
        "server": {"rate": 2 * MIB},
        "variants": ["1 connexion", "eco", "balanced", "performance", "auto"],
    },
    "par-connexion-64m": {
        "title": "64 Mio, plafond de 4 Mio/s par connexion",
        "size": 64 * MIB,
        "server": {"rate": 4 * MIB},
        "variants": ["1 connexion", "performance", "auto"],
    },
    "plafond-global": {
        "title": "16 Mio, plafond de 8 Mio/s partagé (ligne saturée)",
        "size": 16 * MIB,
        "server": {"global_rate": 8 * MIB},
        "variants": ["1 connexion", "performance", "auto"],
    },
    "latence-300ms": {
        "title": "8 Mio, 2 Mio/s par connexion, 300 à 400 ms avant le premier octet",
        "size": 8 * MIB,
        "server": {"rate": 2 * MIB, "latency": 0.3, "jitter": 0.1},
        "variants": ["1 connexion", "performance", "auto"],
    },
    "ligne-lente": {
        "title": "1,5 Mio, ligne mobile dégradée (160 Ko/s partagés, 0,8 à 1,6 s de latence)",
        "size": 3 * MIB // 2,
        "server": {"global_rate": 160_000, "latency": 0.8, "jitter": 0.8},
        "variants": ["1 connexion", "performance", "auto"],
    },
    "limite-429": {
        "title": "8 Mio, 2 Mio/s par connexion, refus 429 au-delà de 4 connexions",
        "size": 8 * MIB,
        "server": {"rate": 2 * MIB, "max_parallel": 4, "fail_status": 429, "retry_after": None},
        "variants": ["1 connexion", "performance", "auto"],
    },
    "sans-plafond": {
        "title": "64 Mio, sans plafond (coût propre de FastNet en local)",
        "size": 64 * MIB,
        "server": {},
        "variants": ["1 connexion", "performance", "auto"],
    },
}


class Server:
    def __init__(self, size, options):
        self.process = subprocess.Popen(
            [sys.executable, str(ROOT / "tests" / "http_server.py"), str(size), json.dumps(options)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            encoding="utf-8",
            env={**os.environ, "PYTHONPATH": str(ROOT)},
        )
        self.url = self.process.stdout.readline().split()[1]

    def counters(self):
        self.process.stdin.write("\n")
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline())

    def close(self):
        self.process.stdin.close()
        self.process.wait(10)


def load_engine(legacy):
    if legacy:
        sys.path.insert(0, str(Path(legacy).resolve()))
        return importlib.import_module("download.manager").DownloadManager, "avant"
    sys.path.insert(0, str(ROOT / "src"))
    return importlib.import_module("fastnet.download.manager").DownloadManager, "après"


def run_once(engine, server, variant, size, directory):
    mode, connections = VARIANTS[variant]
    output = Path(directory) / f"{time.monotonic_ns()}.bin"
    error = None
    started = time.perf_counter()
    try:
        with engine(mode, connections, verbose=False) as manager:
            manager.download(server.url, output)
    except Exception as failure:
        error = type(failure).__name__
    seconds = time.perf_counter() - started
    counters = server.counters()
    complete = output.exists() and output.stat().st_size == size
    with contextlib.suppress(OSError):
        output.unlink()
    if error is None and not complete:
        error = "incomplet"
    return {"seconds": round(seconds, 4), "error": error, **counters}


def summarize(size, runs):
    good = [r for r in runs if r["error"] is None]
    speeds = [size / MIB / r["seconds"] for r in good]
    result = {"errors": len(runs) - len(good), "runs": runs}
    if speeds:
        result["mib_per_s"] = {
            "median": round(statistics.median(speeds), 3),
            "min": round(min(speeds), 3),
            "max": round(max(speeds), 3),
            "stdev": round(statistics.stdev(speeds), 3) if len(speeds) > 1 else None,
        }
        result["requests_median"] = statistics.median(r["get_requests"] for r in good)
        result["max_active"] = max(r["max_active"] for r in good)
    return result


def environment(engine_label):
    import requests

    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    # Ni nom d'hôte, ni adresse, ni nom d'utilisateur.
    return {
        "engine": engine_label,
        "commit": commit.stdout.strip() or None,
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "cpu": platform.processor(),
        "cores": os.cpu_count(),
        "python": platform.python_version(),
        "requests": requests.__version__,
        "link": "boucle locale (127.0.0.1)",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scenario", nargs="?", choices=SCENARIOS)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--legacy", help="dossier d'un ancien moteur FastNet")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if args.list or not args.scenario:
        for name, scenario in SCENARIOS.items():
            print(f"{name:20s} {scenario['title']}")
        return 0

    scenario = SCENARIOS[args.scenario]
    engine, label = load_engine(args.legacy)
    # L'ancien moteur n'a pas de mode adaptatif.
    variants = [v for v in scenario["variants"] if not (args.legacy and v == "auto")]
    runs = {name: [] for name in variants}
    server = Server(scenario["size"], scenario["server"])
    try:
        with tempfile.TemporaryDirectory() as directory:
            run_once(engine, server, "performance", scenario["size"], directory)  # échauffement
            for _ in range(args.repeat):
                for name in random.sample(variants, len(variants)):
                    runs[name].append(run_once(engine, server, name, scenario["size"], directory))
    finally:
        server.close()

    report = {
        "schema": SCHEMA,
        "scenario": args.scenario,
        "title": scenario["title"],
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": f"python scripts/benchmark.py {args.scenario} --repeat {args.repeat}",
        "environment": environment(label),
        "size_bytes": scenario["size"],
        "server": scenario["server"],
        "repeat": args.repeat,
        "results": {name: summarize(scenario["size"], values) for name, values in runs.items()},
    }
    reference = report["results"]["1 connexion"].get("mib_per_s", {}).get("median")
    print(f"{scenario['title']} [{label}]")
    for name, result in report["results"].items():
        speed = result.get("mib_per_s")
        if speed and reference:
            result["gain_pct"] = round((speed["median"] / reference - 1) * 100, 1)
            print(
                f"  {name:12s} {speed['median']:8.2f} MiB/s [{speed['min']:.2f} - {speed['max']:.2f}] "
                f"{result['gain_pct']:+7.1f} %  {result['requests_median']:g} requêtes, {result['errors']} erreur(s)"
            )
        else:
            print(f"  {name:12s} échec ({result['errors']} erreur(s))")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
