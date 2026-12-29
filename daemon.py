#!/usr/bin/env python3

import argparse
import json
import os
import time
from datetime import datetime

from config import DAEMON_INTERVAL, LOG_FILE, PID_FILE
from core.console import clear_screen, configure_console
from core.engine import FastNetEngine


def clear():
    clear_screen()


def bar(score, width=20):

    score = max(0, min(100, score))
    filled = int(score / 100 * width)

    return "█" * filled + "░" * (width - filled)


def adaptation(result):
    """Traduit l'état de santé en action (mêmes seuils que l'autopilote)."""

    network = result["network"]
    health = result["health"]
    status = health["status"]

    if not network["online"]:
        return (
            "RESEAU COUPE",
            "Attente + reconnexion"
        )

    if status == "excellent":
        return (
            "PERFORMANCE",
            "Débit maximal / parallélisme élevé"
        )

    if status == "good":
        return (
            "EQUILIBRAGE",
            "Parallélisme modéré / stabilité"
        )

    return (
        "PROTECTION",
        "Réduction des workers / économie réseau"
    )


def log_result(result, log_file=None):
    """Ajoute une ligne JSON au journal (logs/fastnet.jsonl)."""

    target = log_file or LOG_FILE

    entry = {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "network": result["network"],
        "health": result["health"],
        "mode": result["mode"],
    }

    with open(target, "a", encoding="utf-8") as journal:
        journal.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _write_pid(pid_file, pid):
    pid_file.write_text(str(pid), encoding="utf-8")


def _remove_pid(pid_file, pid):
    try:
        if pid_file.exists() and pid_file.read_text(encoding="utf-8").strip() == str(pid):
            pid_file.unlink()
    except OSError:
        pass


def run(interval=DAEMON_INTERVAL, cycles=None, screen=True, log=True, manage_pid=True):

    configure_console()

    pid = os.getpid()
    pid_written = False

    if manage_pid:
        try:
            _write_pid(PID_FILE, pid)
            pid_written = True
        except OSError:
            pass

    try:

        with FastNetEngine() as engine:

            completed = 0

            while cycles is None or completed < cycles:

                result = engine.diagnose()

                if log:
                    try:
                        log_result(result)
                    except OSError:
                        pass

                network = result["network"]
                health = result["health"]
                mode = result["mode"]

                action, description = adaptation(result)

                if screen:
                    clear()

                print("""
╔══════════════════════════════════════════════╗
║              FASTNET MOBILE                  ║
║          NETWORK AUTOPILOT ENGINE             ║
╚══════════════════════════════════════════════╝
""")

                print(
                    " Heure :",
                    datetime.now().strftime("%H:%M:%S")
                )

                print()

                print("┌──────────── RÉSEAU ────────────┐")

                if network["online"]:
                    status = "ONLINE"
                else:
                    status = "OFFLINE"

                print(f"│ Etat       : {status}")
                print(
                    f"│ Latence    : "
                    f"{network['latency']} ms"
                )
                print(
                    f"│ Jitter     : "
                    f"{network['jitter']} ms"
                )
                print(
                    f"│ Perte      : "
                    f"{network.get('packet_loss')} %"
                )

                print("└────────────────────────────────┘")

                print()

                print("┌──────────── SANTÉ ─────────────┐")

                print(
                    f"│ Qualité    : "
                    f"{health['status'].upper()}"
                )

                print(
                    f"│ Score      : "
                    f"{health['score']}/100"
                )

                print(
                    f"│ [{bar(health['score'])}]"
                )

                print("└────────────────────────────────┘")

                print()

                print("┌────────── AUTOPILOT ───────────┐")

                print(
                    f"│ Mode       : "
                    f"{mode.upper()}"
                )

                print(
                    f"│ Adaptation : "
                    f"{action}"
                )

                print(
                    f"│ Action     : "
                    f"{description}"
                )

                print("└────────────────────────────────┘")

                print()

                print(
                    " FastNet surveille le réseau "
                    "en continu..."
                )

                print(
                    f" Actualisation : {interval:g} secondes"
                )

                print()

                print(
                    " CTRL+C = arrêter FastNet"
                )

                completed += 1

                if cycles is not None and completed >= cycles:
                    break

                time.sleep(interval)

    except KeyboardInterrupt:

        if screen:
            clear()
            print("""
╔══════════════════════════════════════════════╗
║          FASTNET ARRÊTÉ                      ║
╚══════════════════════════════════════════════╝
""")

    finally:

        if pid_written:
            _remove_pid(PID_FILE, pid)


def parse_arguments(argv=None):

    parser = argparse.ArgumentParser(
        description="FastNet — surveillance réseau continue"
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=DAEMON_INTERVAL,
        help="délai entre deux mesures en secondes (défaut : 5)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="effectue une seule mesure puis quitte",
    )

    args = parser.parse_args(argv)

    if args.interval < 0:
        parser.error("--interval doit être positif ou nul")

    return args


if __name__ == "__main__":

    arguments = parse_arguments()

    run(
        interval=arguments.interval,
        cycles=1 if arguments.once else None,
    )
