"""Ligne de commande FastNet."""

import argparse
import json
import re
import sys
from collections.abc import Callable
from typing import Any

from fastnet import __version__, daemon, paths
from fastnet.config import MAX_CONNECTIONS
from fastnet.core.console import configure_console
from fastnet.security import UnsafeInput, redact

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2
EXIT_INTEGRITY = 3
EXIT_DISK = 4
EXIT_PROBLEM = 5
EXIT_INTERRUPTED = 130

MODE_CHOICES = ("auto", "eco", "balanced", "performance")

HELP = f"""FastNet {__version__}

Commandes :

  fastnet ethernet  [--watch S] [--days N] [--json]
      Câble, vitesse négociée, duplex, coupures, et quoi faire.
      --watch S : suit le lien en direct pendant S secondes.

  fastnet diagnose  [--load] [--load-url URL] [--json]
      Lien, box, Internet, DNS, première requête, verdict.
      --load : mesure aussi la latence sous charge (consomme 5 Mo).

  fastnet download URL FICHIER [MODE] [options]
      MODE : auto (défaut, adaptatif), eco (2), balanced (4), performance (8).
      --connections N   nombre fixe de connexions (1 à {MAX_CONNECTIONS})
      --sha256 HEX      empreinte attendue
      --limit DEBIT     plafond, par exemple 500K ou 2M (octets/s)
      --interface NOM   fait partir le transfert par cette carte
      --header 'N: V'   en-tête privé, jamais envoyé à un autre hôte
      --discard-partial n'enregistre pas la progression après un échec
      --progress json   progression en JSON Lines

  fastnet tune      [--only CLE] [--apply] [--yes] [--json]
      Simulation par défaut. --apply demande confirmation et sauvegarde.

  fastnet restore   [--yes] [--json]
      Remet les valeurs d'origine sauvegardées par tune.

  fastnet monitor   [--interval S] [--once]
      Surveillance continue (équivalent : python daemon.py).

  fastnet info      [--json]
      Système, mémoire, dossier d'état, limites du moteur, proxys, version.

  fastnet fileinfo  FICHIER [--algo ALGO]... [--json]
      Taille, type réel (contenu, pas seulement nom), entropie, empreintes.
      ALGO : md5, sha1, sha256 (défaut), sha384, sha512, blake2b, sha3_256.

  fastnet urlinfo   URL [--json]
      Décompose une adresse, masque les secrets, signale les risques. Hors ligne.

  fastnet features  [--filter TEXTE] [--json]
      Catalogue des fonctionnalités de la boîte à outils.

Options générales : --version, --state-dir DOSSIER, help

Codes de sortie : 0 succès, 1 échec, 2 usage, 3 intégrité, 4 disque,
5 problème de liaison détecté, 130 interruption.
"""


def _connections(text: str) -> int:
    if not text.isdigit() or not 1 <= int(text) <= MAX_CONNECTIONS:
        raise argparse.ArgumentTypeError(f"entier de 1 à {MAX_CONNECTIONS} attendu")
    return int(text)


def _digest(text: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{64}", text):
        raise argparse.ArgumentTypeError("64 caractères hexadécimaux attendus")
    return text.lower()


def _rate(text: str) -> float:
    from fastnet.download.ratelimit import parse_rate

    try:
        return parse_rate(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def _header(text: str) -> tuple[str, str]:
    name, separator, value = text.partition(":")
    if not separator or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name.strip()) or "\n" in value:
        raise argparse.ArgumentTypeError("format attendu : « Nom: valeur »")
    return name.strip(), value.strip()


def _positive(text: str) -> int:
    if not text.isdigit() or not 1 <= int(text) <= 86400:
        raise argparse.ArgumentTypeError("entier positif attendu")
    return int(text)


def build_parser(command: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=f"fastnet {command}")
    add = parser.add_argument
    if command in ("diagnose", "ethernet", "tune", "restore", "info", "fileinfo", "urlinfo", "features"):
        add("--json", action="store_true", help="sortie JSON")
    if command == "ethernet":
        add("--watch", type=_positive, metavar="S", help="suit le lien pendant S secondes")
    if command in ("diagnose", "ethernet"):
        add("--days", type=_positive, default=30, help="historique des coupures, en jours")
    if command == "diagnose":
        add("--load", action="store_true", help="mesure la latence sous charge")
        add("--load-url", help="fichier à télécharger pour --load")
    elif command == "download":
        add("url")
        add("output")
        add("mode", nargs="?", default="auto", choices=MODE_CHOICES, type=str.lower)
        add("--connections", type=_connections, metavar="N")
        add("--sha256", type=_digest, metavar="HEX")
        add("--limit", type=_rate, metavar="DEBIT")
        add("--interface", metavar="NOM")
        add("--header", type=_header, action="append", default=[], metavar="'N: V'")
        add("--discard-partial", action="store_true")
        add("--progress", choices=("text", "json", "none"), default="text")
    elif command == "tune":
        add("--only", action="append", metavar="CLE")
        add("--apply", action="store_true")
        add("--yes", action="store_true", help="ne demande pas confirmation")
    elif command == "restore":
        add("--yes", action="store_true", help="ne demande pas confirmation")
    elif command == "fileinfo":
        from fastnet.toolbox.hashing import supported_algorithms

        add("fichier")
        add("--algo", action="append", choices=supported_algorithms(), metavar="ALGO")
    elif command == "urlinfo":
        add("url")
    elif command == "features":
        add("--filter", metavar="TEXTE", help="ne garde que les fonctions contenant ce texte")
    return parser


def _dump(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _value(value: Any, unit: str = "") -> str:
    return "non mesuré" if value is None else f"{value:g}{unit}" if isinstance(value, float) else f"{value}{unit}"


SEVERITY = {"error": "[!!]", "warn": "[ !]", "info": "[ i]", "ok": "[ok]"}


def _print_findings(items: list[dict[str, str]]) -> None:
    for item in items:
        print(f"  {SEVERITY[item['severity']]} {item['title']}\n       -> {item['action']}")


def _print_adapter(adapter: dict[str, Any]) -> None:
    state = "lien actif" if adapter["up"] else "PAS DE LIEN"
    print(f"\n{adapter['name']}" + (f" - {adapter['description']}" if adapter["description"] else ""))
    print(f"  État       : {state}{' (utilisée pour Internet)' if adapter['default_route'] else ''}")
    if adapter["up"]:
        print(f"  Vitesse    : {_value(adapter['speed_mbps'], ' Mb/s')}, duplex {adapter['duplex'] or 'inconnu'}")
    if adapter["max_mbps"]:
        print(f"  Maximum    : {adapter['max_mbps']} Mb/s")
    history = adapter["history"]
    if history and history.get("days"):
        print(
            f"  {history['days']} jours   : {history['down']} coupures (dont {history['down_24h']} en 24 h), "
            f"meilleure vitesse {_value(history['best_mbps'], ' Mb/s')}, {history['half_duplex']} fois en half-duplex"
        )
        if history["last_down"]:
            print(f"  Dernière coupure : {history['last_down'].replace('T', ' ')}")
        print("  (les mises en veille et débranchements volontaires comptent aussi)")


def cmd_ethernet(args: argparse.Namespace) -> int:
    from fastnet.diagnostics import link

    report = link.ethernet_report(link.collect(args.days))
    adapters = report["adapters"]
    if args.json:
        _dump(report)
    elif not adapters:
        print("Aucune carte Ethernet physique détectée.")
    else:
        for adapter in adapters:
            _print_adapter(adapter)
            print()
            _print_findings(adapter["findings"])
        if report["active"] == "wifi":
            print("\nInternet passe actuellement par le Wi-Fi.")
    if args.watch and adapters:
        from datetime import datetime

        out = sys.stderr if args.json else sys.stdout
        print(f"\nSuivi pendant {args.watch} s : bougez le câble, changez de port. Ctrl+C pour arrêter.", file=out)
        drops = link.watch(
            adapters[0]["name"],
            args.watch,
            lambda text: print(f"  {datetime.now():%H:%M:%S}  {text}", file=out, flush=True),
        )
        print(f"Coupures pendant le suivi : {drops}", file=out)
    bad = any(f["severity"] in ("error", "warn") for a in adapters for f in a["findings"])
    return EXIT_PROBLEM if bad else EXIT_OK


def _series(label: str, series: dict[str, Any] | None) -> None:
    if not series or not series["received"]:
        print(f"  {label:<22}: pas de réponse")
        return
    print(
        f"  {label:<22}: p50 {series['p50_ms']:g} ms, p95 {series['p95_ms']:g} ms, gigue "
        f"{_value(series['jitter_ms'], ' ms')}, perte {series['loss_pct']:g} % ({series['method']}, n={series['sent']})"
    )


def cmd_diagnose(args: argparse.Namespace) -> int:
    from fastnet.diagnostics import diagnose
    from fastnet.security import validate_url

    if args.load_url:
        validate_url(args.load_url)
    if not args.json:
        print("Analyse en cours (45 s au maximum)...")
    report = diagnose.run(load=args.load or bool(args.load_url), load_url=args.load_url, days=args.days)
    if args.json:
        _dump(report)
        return EXIT_OK
    for adapter in report["link"]["adapters"]:
        _print_adapter(adapter)
    print("\nMesures")
    _series("Box", report["gateway"])
    for target in report["internet"]:
        _series(f"Internet ({target['target']})", target)
    for name, result in report["dns"].items():
        print(f"  {'DNS ' + name:<22}: {_value(result['median_ms'], ' ms')}, {result['failures']} échec(s) sur 5")
    first = report["first_request"]
    if first:
        steps = ", ".join(f"{n.upper()} {_value(first[f'{n}_ms'], ' ms')}" for n in ("dns", "tcp", "tls", "ttfb"))
        print(f"  {'Première requête':<22}: {steps}")
    bloat = report["bufferbloat"]
    if bloat:
        print(
            f"  {'Latence sous charge':<22}: {_value(bloat['idle_p50_ms'], ' ms')} -> "
            f"{_value(bloat['loaded']['p50_ms'], ' ms')} ({bloat['grade']}), "
            f"débit {_value(bloat['download_mbps'], ' Mb/s')}"
        )
    print(f"\nSanté : {report['health']['status']} ({report['health']['score']}/100)")
    if report["causes"]:
        print("\nÀ traiter, dans cet ordre")
        _print_findings(report["causes"])
    else:
        print("\n  [ok] Aucun problème mesuré.")
    for error in report["errors"]:
        print(f"  Mesure incomplète : {error}")
    print(f"\n{diagnose.DISCLAIMER}")
    return EXIT_OK


def cmd_download(args: argparse.Namespace) -> int:
    import requests

    from fastnet.download.http import interface_address
    from fastnet.download.manager import DiskError, DownloadError, DownloadManager, IntegrityError, print_event

    as_json = args.progress == "json"

    def fail(error: object, code: int) -> int:
        if as_json:
            print_event({"event": "error", "code": code, "message": redact(error)})
        else:
            print(f"\n[FastNet] ERREUR : {redact(error)}", file=sys.stderr)
        return code

    try:
        source = interface_address(args.interface) if args.interface else None
        with DownloadManager(
            args.mode,
            args.connections,
            verbose=args.progress == "text",
            limit=args.limit,
            headers=dict(args.header),
            source=source,
            on_event=print_event if as_json else None,
            keep_partial=not args.discard_partial,
        ) as manager:
            output = manager.download(args.url, args.output, expected_sha256=args.sha256)
    except KeyboardInterrupt:
        kept = "" if args.discard_partial else " Relancez la même commande pour reprendre."
        return fail(f"Interrompu.{kept}", EXIT_INTERRUPTED)
    except IntegrityError as error:
        return fail(error, EXIT_INTEGRITY)
    except DiskError as error:
        return fail(error, EXIT_DISK)
    except UnsafeInput as error:
        return fail(error, EXIT_USAGE)
    except (requests.RequestException, DownloadError, OSError, ValueError) as error:
        return fail(error, EXIT_FAILURE)
    if args.progress == "text":
        print(f"[FastNet] Fichier enregistré : {output}")
    return EXIT_OK


def _confirm(question: str) -> bool:
    if not sys.stdin.isatty():
        print("Confirmation impossible sans terminal : ajoutez --yes.", file=sys.stderr)
        return False
    return input(f"{question} [o/N] ").strip().lower() in ("o", "oui", "y", "yes")


def cmd_tune(args: argparse.Namespace) -> int:
    from fastnet.diagnostics import link
    from fastnet.system import tune

    try:
        facts = link.collect(1)
        settings = tune.available_settings(facts)
        rows = tune.plan(settings, facts, args.only)
        todo = [r for r in rows if r["status"] == "à modifier"]
        if not args.json:
            for row in rows:
                print(f"\n{row['title']} ({row['key']})\n  {row['current']} -> {row['wanted']} : {row['status']}")
                print(f"  Effet : {row['effect']}" + (f"\n  Pourquoi : {row['reason']}" if row["reason"] else ""))
        results = None
        if todo and args.apply:
            if not tune.is_admin():
                print("Droits administrateur nécessaires : relancez dans un terminal administrateur.", file=sys.stderr)
                return EXIT_FAILURE
            if not args.yes and not _confirm(f"Appliquer {len(todo)} réglage(s) ? Le réseau peut se couper 5 s."):
                return EXIT_FAILURE
            results = tune.apply(settings, rows, paths.tune_backup_file())
    except tune.TuneError as error:
        print(error, file=sys.stderr)
        return EXIT_FAILURE
    if args.json:
        _dump({"schema": "fastnet.tune/1", "settings": rows, "applied": results})
    elif results is not None:
        _print_checks(results)
    elif todo:
        print("\nSimulation : rien n'a été modifié. Ajoutez --apply pour appliquer.")
    else:
        print("\nRien à modifier.")
    return EXIT_FAILURE if results and not all(r["ok"] for r in results) else EXIT_OK


def _print_checks(results: list[dict[str, Any]]) -> None:
    for result in results:
        state = "vérifié" if result["ok"] else "ÉCHEC"
        print(f"  {result['key']} : attendu {result['expected']}, relu {result['actual']} ({state})")


def cmd_restore(args: argparse.Namespace) -> int:
    from fastnet.system import tune

    try:
        backup = tune.load_backup(paths.tune_backup_file())
        if not backup["values"]:
            print("Aucune sauvegarde : rien à restaurer." if not args.json else "[]")
            return EXIT_OK
        if not tune.is_admin():
            print("Droits administrateur nécessaires : relancez dans un terminal administrateur.", file=sys.stderr)
            return EXIT_FAILURE
        if not args.yes and not _confirm(f"Restaurer {len(backup['values'])} réglage(s) ?"):
            return EXIT_FAILURE
        results = tune.restore(tune.available_settings(), paths.tune_backup_file())
    except tune.TuneError as error:
        print(error, file=sys.stderr)
        return EXIT_FAILURE
    if args.json:
        _dump(results)
    else:
        _print_checks(results)
    return EXIT_OK if all(r["ok"] for r in results) else EXIT_FAILURE


def cmd_info(args: argparse.Namespace) -> int:
    from fastnet import sysinfo
    from fastnet.toolbox import sizes

    data = sysinfo.collect()
    if args.json:
        _dump(data)
        return EXIT_OK
    system, state, memory = data["system"], data["state"], data["memory"]
    python = data["python"]
    print(f"FastNet {data['fastnet']} sur Python {python['version']} ({python['implementation']})")
    print(f"Système     : {system['os']} {system['release']} ({system['machine']}), {system['cpus']} processeurs")
    print(
        f"Mémoire     : {sizes.format_bytes(memory['available'])} libres sur {sizes.format_bytes(memory['total'])}"
        f" ({memory['used_percent']} % utilisé)"
    )
    print(f"Dossier     : {state['dir']} ({sizes.format_bytes(state['free'])} libres)")
    print(f"Journal     : {state['log_file']} ({sizes.format_bytes(state['log_size'])})")
    print(f"Réglages    : sauvegarde {'présente' if state['tune_backup'] else 'absente'}")
    print("\nLimites du moteur")
    for key, value in data["limits"].items():
        print(f"  {key:<18}: {value}")
    print("\nModes")
    for mode, values in data["modes"].items():
        details = ", ".join(f"{key}={value}" for key, value in values.items())
        print(f"  {mode:<12}: {details}")
    environment = data["environment"]
    proxies = ", ".join(f"{key}={value}" for key, value in environment["proxy"].items()) or "aucun"
    print(f"\nProxys      : {proxies}")
    print(f"Agent       : {environment['user_agent']}")
    print(f"Fonctions   : {data['features']} (détail : fastnet features)")
    return EXIT_OK


def cmd_fileinfo(args: argparse.Namespace) -> int:
    from fastnet import sysinfo
    from fastnet.toolbox import sizes
    from fastnet.toolbox.text import status_label

    try:
        report = sysinfo.file_report(args.fichier, tuple(args.algo or ["sha256"]))
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return EXIT_FAILURE
    if args.json:
        _dump(report)
        return EXIT_OK
    print(f"Nom          : {report['name']}")
    print(f"Taille       : {report['size_human']} ({sizes.group_digits(report['size'])} octets)")
    print(f"Type MIME    : {report['mime']} ({report['category']})")
    print(f"Type détecté : {report['detected']}")
    print(f"Entropie     : {report['entropy_head']} bits/octet sur le début du fichier")
    if report["extension_mismatch"]:
        print(f"{status_label('warn')} L'extension ne correspond pas au contenu réel.")
    if report["warning"]:
        print(f"{status_label('error')} {report['warning']}")
    print(f"Espace libre : {sizes.format_bytes(report['free_space_here'])} sur ce volume")
    print("Empreintes   :")
    for name, digest in report["hashes"].items():
        print(f"  {name:<9}: {digest}")
    return EXIT_OK


def cmd_urlinfo(args: argparse.Namespace) -> int:
    from fastnet import sysinfo
    from fastnet.toolbox.text import status_label

    try:
        report = sysinfo.url_report(args.url)
    except ValueError as error:
        print(error, file=sys.stderr)
        return EXIT_USAGE
    if args.json:
        _dump(report)
        return EXIT_OK
    rows = (
        ("Adresse", report["url"]),
        ("Normalisée", report["normalized"]),
        ("Schéma", report["scheme"]),
        ("Hôte", report["host"]),
        ("Type d'hôte", report["host_kind"]),
        ("Port", report["port"]),
        ("Chemin", report["path"]),
        ("Paramètres", ", ".join(report["query_keys"]) or "aucun"),
        ("Nom suggéré", report["suggested_filename"]),
    )
    for label, value in rows:
        print(f"{label:<13}: {value}")
    if report["warnings"]:
        for warning in report["warnings"]:
            print(f"{status_label('warn')} {warning}")
    else:
        print(f"{status_label('ok')} Aucun avertissement.")
    return EXIT_OK


def cmd_features(args: argparse.Namespace) -> int:
    from fastnet.toolbox import registry, text

    needle = (args.filter or "").lower()
    items = [item for item in registry.catalogue() if needle in f"{item.name} {item.summary}".lower()]
    if args.json:
        _dump([{"name": item.name, "summary": item.summary} for item in items])
        return EXIT_OK
    print(text.table(["Fonction", "Description"], [(item.name, item.summary) for item in items]))
    print(f"\n{text.pluralize_fr(len(items), 'fonctionnalité', 'fonctionnalités')} dans la boîte à outils.")
    return EXIT_OK


COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "ethernet": cmd_ethernet,
    "diagnose": cmd_diagnose,
    "download": cmd_download,
    "tune": cmd_tune,
    "restore": cmd_restore,
    "info": cmd_info,
    "fileinfo": cmd_fileinfo,
    "urlinfo": cmd_urlinfo,
    "features": cmd_features,
}


def main(argv: list[str] | None = None) -> int:
    configure_console()
    args = list(sys.argv[1:] if argv is None else argv)

    if args[:1] == ["--state-dir"]:
        if len(args) < 2:
            print("--state-dir attend un dossier.", file=sys.stderr)
            return EXIT_USAGE
        paths.set_state_dir(args[1])
        args = args[2:]
    if args[:1] == ["--version"]:
        print(f"fastnet {__version__}")
        return EXIT_OK
    if not args or args[0].lower() in ("help", "--help", "-h"):
        print(HELP)
        return EXIT_OK

    command = args[0].lower()
    try:
        if command == "monitor":
            daemon.main(args[1:])
            return EXIT_OK
        if command not in COMMANDS:
            print(f"Commande inconnue : {args[0]}\n\n{HELP}", file=sys.stderr)
            return EXIT_USAGE
        # Les options peuvent être placées avant ou après MODE.
        return COMMANDS[command](build_parser(command).parse_intermixed_args(args[1:]))
    except SystemExit as stop:
        return stop.code if isinstance(stop.code, int) else EXIT_USAGE
    except UnsafeInput as error:
        print(error, file=sys.stderr)
        return EXIT_USAGE
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED


if __name__ == "__main__":
    sys.exit(main())
