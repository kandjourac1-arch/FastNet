#!/usr/bin/env python3

import sys
from pathlib import Path

from config import MAX_CONNECTIONS
from core.console import configure_console
from core.engine import FastNetEngine
from download.manager import DownloadManager


MODE_CHOICES = ("auto", "eco", "balanced", "performance")


class UsageError(Exception):
    pass


def banner():

    print("""
╔══════════════════════════════════════╗
║             FASTNET                  ║
║      Network Optimization Engine     ║
║        Mobile + PC Edition           ║
╚══════════════════════════════════════╝
""")


def diagnose():

    print("[FastNet] Analyse du réseau...\n")

    with FastNetEngine() as engine:
        result = engine.diagnose()

    network = result["network"]
    health = result["health"]

    print("=== RÉSEAU ===")
    print("En ligne   :", network["online"])
    print("Latence    :", network["latency"], "ms")
    print("Jitter     :", network["jitter"], "ms")
    print("Perte      :", network.get("packet_loss"), "%")
    print("Sonde      :", network.get("probe"))
    print("Optimisation :", network.get("optimization"))

    print("\n=== SANTÉ ===")
    print("État     :", health["status"])
    print("Score    :", health["score"], "/ 100")

    print("\n=== AUTOPILOT ===")
    print("Mode     :", result["mode"])


def download(url, filename, mode="auto", connections=None, expected_sha256=None):

    # En "auto", l'autopilote choisit le mode d'après la qualité réseau.
    if mode == "auto":

        with FastNetEngine() as engine:
            mode = engine.diagnose()["mode"]

        print(f"[FastNet] Mode choisi automatiquement : {mode}")

    try:

        with DownloadManager(mode, connections) as manager:

            output = manager.download(
                url,
                filename,
                expected_sha256=expected_sha256,
            )

    except Exception as error:

        print(
            f"\n[FastNet] ERREUR : {error}"
        )

        return 1

    print(f"[FastNet] Fichier enregistré : {Path(output)}")

    return 0


def help_menu():

    print(f"""
Commandes :

  python main.py diagnose

      Analyse la connexion (latence, jitter, perte, santé, mode).

  python main.py download URL FICHIER [MODE] [--connections N] [--sha256 HEX]

      Télécharge un fichier avec reprise et parallélisme adaptatif.
      MODE : auto (défaut), eco, balanced ou performance.
      --connections N : impose N connexions parallèles (1 à {MAX_CONNECTIONS}).
      --sha256 HEX : vérifie l'empreinte SHA-256 du fichier téléchargé.

  python daemon.py [--interval SECONDES] [--once]

      Surveillance continue du réseau (autopilote + journal JSONL).

  python main.py help

      Affiche cette aide.
""")


def extract_options(argv):
    """Retire --connections et --sha256 de argv et renvoie leurs valeurs."""

    connections = None
    expected_sha256 = None

    index = 1

    while index < len(argv):

        argument = argv[index]

        if argument == "--connections":

            if index + 1 >= len(argv):
                raise UsageError(
                    f"Utilisation : --connections N (entier de 1 à {MAX_CONNECTIONS})"
                )

            value = argv[index + 1]

            if not value.isdigit() or not 1 <= int(value) <= MAX_CONNECTIONS:
                raise UsageError(
                    f"Utilisation : --connections N (entier de 1 à {MAX_CONNECTIONS})"
                )

            connections = int(value)
            del argv[index:index + 2]
            continue

        if argument == "--sha256":

            if index + 1 >= len(argv):
                raise UsageError(
                    "Utilisation : --sha256 HEX (64 caractères hexadécimaux)"
                )

            value = argv[index + 1].lower()

            if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
                raise UsageError(
                    "Utilisation : --sha256 HEX (64 caractères hexadécimaux)"
                )

            expected_sha256 = value
            del argv[index:index + 2]
            continue

        index += 1

    return connections, expected_sha256


def main():

    configure_console()

    banner()

    try:
        connections, expected_sha256 = extract_options(sys.argv)
    except UsageError as error:
        print(error)
        return 2

    if len(sys.argv) < 2:

        help_menu()
        return 0

    command = sys.argv[1].lower()

    if command == "diagnose":

        diagnose()
        return 0

    elif command == "download":

        if len(sys.argv) < 4:

            print(
                "Utilisation : "
                "python main.py download URL FICHIER [MODE] "
                "[--connections N] [--sha256 HEX]"
            )

            return 2

        mode = sys.argv[4].lower() if len(sys.argv) > 4 else "auto"

        if mode not in MODE_CHOICES:

            print(
                f"Mode inconnu : {mode} "
                f"(choix : {', '.join(MODE_CHOICES)})"
            )

            return 2

        return download(
            sys.argv[2],
            sys.argv[3],
            mode,
            connections,
            expected_sha256,
        )

    elif command == "help":

        help_menu()
        return 0

    else:

        print(
            f"Commande inconnue : {command}"
        )

        help_menu()
        return 2


if __name__ == "__main__":
    sys.exit(main())
