#!/usr/bin/env python3
"""Vérifie les JSON de mesure et en tire les tableaux et le graphique.

python scripts/render_benchmarks.py           écrit
python scripts/render_benchmarks.py --check   échoue si un fichier n'est pas à jour
"""

import argparse
import json
import statistics
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs" / "benchmarks" / "v1"
MIB = 1024 * 1024

ORDER = [
    "par-connexion-8m",
    "par-connexion-64m",
    "latence-300ms",
    "limite-429",
    "plafond-global",
    "ligne-lente",
    "sans-plafond",
]
TITLES = {
    "par-connexion-8m": ("8 MiB, 2 MiB/s cap per connection", "8 Mio, 2 Mio/s par connexion"),
    "par-connexion-64m": ("64 MiB, 4 MiB/s cap per connection", "64 Mio, 4 Mio/s par connexion"),
    "latence-300ms": ("8 MiB, same cap, 300–400 ms latency", "8 Mio, même plafond, latence de 300 à 400 ms"),
    "limite-429": ("8 MiB, same cap, 429 above 4 connections", "8 Mio, même plafond, 429 au-delà de 4 connexions"),
    "plafond-global": ("16 MiB, saturated line (8 MiB/s shared)", "16 Mio, ligne saturée (8 Mio/s partagés)"),
    "ligne-lente": ("1.5 MiB, poor mobile line (0.16 MB/s)", "1,5 Mio, ligne mobile dégradée (0,16 Mo/s)"),
    "sans-plafond": ("64 MiB, no cap, local loop", "64 Mio, sans plafond, boucle locale"),
}
VARIANTS = ["1 connexion", "eco", "balanced", "performance", "auto"]


def validate(report, name):
    """Refuse un fichier incomplet ou dont le résumé ne suit pas des essais."""

    def need(condition, message):
        if not condition:
            raise ValueError(f"{name} : {message}")

    need(report.get("schema") == "fastnet.benchmark/1", "schéma inconnu")
    for key in ("scenario", "date", "command", "environment", "size_bytes", "server", "repeat", "results"):
        need(key in report, f"champ manquant : {key}")
    need(report["scenario"] in ORDER, "scénario inconnu")
    need(report["repeat"] >= 5, "moins de 5 répétitions")
    need(not {"hostname", "ip", "mac", "user"} & set(report["environment"]), "donnée personnelle")
    need("1 connexion" in report["results"], "référence absente")
    for variant, result in report["results"].items():
        need(variant in VARIANTS, f"variante inconnue : {variant}")
        need(len(result["runs"]) == report["repeat"], f"{variant} : nombre d'essais")
        speeds = [report["size_bytes"] / MIB / r["seconds"] for r in result["runs"] if r["error"] is None]
        if speeds:
            need(abs(statistics.median(speeds) - result["mib_per_s"]["median"]) < 0.01, f"{variant} : médiane fausse")


def load():
    current, before = {}, {}
    for path in sorted(DATA.glob("*.json")):
        report = json.loads(path.read_text(encoding="utf-8"))
        validate(report, path.name)
        (before if path.name.endswith(".avant.json") else current)[report["scenario"]] = report
    missing = [name for name in ORDER if name not in current or name not in before]
    if missing:
        raise ValueError(f"Mesures manquantes : {', '.join(missing)}")
    return current, before


def number(value, french, digits=1):
    text = f"{value:.{digits}f}"
    return text.replace(".", ",") if french else text


def median(report, variant):
    result = report["results"].get(variant) or {}
    return (result.get("mib_per_s") or {}).get("median")


def cell(report, variant, french):
    result = report["results"].get(variant)
    if result is None:
        return "–"
    speed = result.get("mib_per_s")
    if speed is None:
        return "échec" if french else "failed"
    digits = 2 if speed["median"] < 1 else 1
    middle, low, high = (number(speed[key], french, digits) for key in ("median", "min", "max"))
    text = f"**{middle}** ({low}–{high})"
    if result["errors"]:
        text += f", {result['errors']} " + ("échec(s)" if french else "failed")
    return text


def ratio(report, variant, french):
    value, reference = median(report, variant), median(report, "1 connexion")
    return f"×{number(value / reference, french)}" if value and reference else "–"


def summary_table(current, french):
    unit = "Mio/s" if french else "MiB/s"
    head = (
        ["Scénario", "1 connexion", "`performance` (8)", "`auto`", "Gain d'`auto`"]
        if french
        else ["Scenario", "1 connection", "`performance` (8)", "`auto`", "`auto` gain"]
    )
    lines = ["| " + " | ".join(head) + " |", "|---|---|---|---|---|"]
    for name in ORDER:
        report = current[name]
        cells = [cell(report, v, french) for v in ("1 connexion", "performance", "auto")]
        lines.append("| " + " | ".join([TITLES[name][french], *cells, ratio(report, "auto", french)]) + " |")
    environment = current[ORDER[0]]["environment"]
    system = environment["os"].split(" (")[0]
    note = (
        f"Médiane en {unit} (minimum–maximum), {current[ORDER[0]]['repeat']} essais, {system}, "
        f"Python {environment['python']}, serveur local."
        if french
        else f"Median in {unit} (min–max), {current[ORDER[0]]['repeat']} runs, {system}, "
        f"Python {environment['python']}, local server."
    )
    return "\n".join([*lines, "", note])


def full_tables(current, before):
    lines = []
    for name in ORDER:
        report = current[name]
        lines += [
            f"### {TITLES[name][0]}",
            "",
            "| Mode | Before | 1.0.0 | Gain over 1 connection | Requests | Most connections |",
            "|---|---|---|---|---|---|",
        ]
        for variant in VARIANTS:
            if variant not in report["results"]:
                continue
            result = report["results"][variant]
            label = "1 connection" if variant == "1 connexion" else f"`{variant}`"
            lines.append(
                f"| {label} | {cell(before[name], variant, False)} | {cell(report, variant, False)} "
                f"| {ratio(report, variant, False)} | {result.get('requests_median', '–'):g} "
                f"| {result.get('max_active', '–')} |"
            )
        lines += [
            "",
            f"Median MiB/s (min–max). Data: [{name}.json](benchmarks/v1/{name}.json), "
            f"[before](benchmarks/v1/{name}.avant.json).",
            "",
        ]
    return "\n".join(lines).rstrip()


def chart(current):
    """Barres : débit rapporté à une seule connexion, une seule échelle."""
    series = [("performance", "performance (8 fixed)", "#257de0"), ("auto", "auto (adaptive)", "#f47230")]
    left, width, row, top = 310, 760, 58, 92
    values = {(n, v): median(current[n], v) / median(current[n], "1 connexion") for n in ORDER for v, _, _ in series}
    limit = int(max(values.values())) + 1
    scale = (width - left - 60) / limit
    height = top + row * len(ORDER) + 48
    font = "font-family=\"system-ui, -apple-system, 'Segoe UI', sans-serif\""
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-labelledby="t d" {font} font-size="13">',
        '<title id="t">Speed compared with one connection</title>',
        '<desc id="d">'
        + escape(
            "; ".join(
                f"{TITLES[n][0]}: performance {values[n, 'performance']:.1f} times, auto {values[n, 'auto']:.1f} times"
                for n in ORDER
            )
        )
        + "</desc>",
        f'<rect width="{width}" height="{height}" rx="8" fill="#ffffff"/>',
        '<text x="20" y="30" font-size="16" font-weight="600" fill="#191919">Speed compared with one connection</text>',
        '<text x="20" y="50" fill="#666666">Median of 5 runs against a local server. 1 = no gain.</text>',
    ]
    x = 20
    for _, label, color in series:
        out.append(f'<rect x="{x}" y="64" width="12" height="12" rx="2" fill="{color}"/>')
        out.append(f'<text x="{x + 18}" y="74" fill="#666666">{label}</text>')
        x += 180
    bottom = top + row * len(ORDER)
    for tick in range(limit + 1):
        px = left + tick * scale
        color = "#c2c2c2" if tick == 0 else "#e7e7e7"
        out.append(f'<line x1="{px:.1f}" y1="{top}" x2="{px:.1f}" y2="{bottom}" stroke="{color}"/>')
        out.append(f'<text x="{px:.1f}" y="{bottom + 18}" text-anchor="middle" fill="#666666">×{tick}</text>')
    for index, name in enumerate(ORDER):
        y = top + index * row + 10
        out.append(f'<text x="{left - 12}" y="{y + 22}" text-anchor="end" fill="#191919">{TITLES[name][0]}</text>')
        for offset, (variant, _, color) in enumerate(series):
            value = values[name, variant]
            end, by = left + value * scale, y + offset * 19
            out.append(f'<path d="M{left} {by}H{end - 4:.1f}a4 4 0 0 1 4 4v9a4 4 0 0 1 -4 4H{left}z" fill="{color}"/>')
            # Une étiquette posée sur le repère ×1 passe à sa droite.
            label = left + scale + 7 if end - 2 < left + scale < end + 42 else end + 7
            out.append(f'<text x="{label:.1f}" y="{by + 13}" fill="#191919">×{value:.1f}</text>')
    reference = left + scale
    out.append(
        f'<line x1="{reference:.1f}" y1="{top}" x2="{reference:.1f}" y2="{bottom}" '
        'stroke="#191919" stroke-dasharray="4 3"/>'
    )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def insert(path, marker, content):
    text = path.read_text(encoding="utf-8")
    start, end = f"<!-- {marker}:start -->", f"<!-- {marker}:end -->"
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError(f"{path.name} : repères {marker} absents")
    head, rest = text.split(start)
    return head + start + "\n\n" + content + "\n\n" + end + rest.split(end)[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    current, before = load()
    outputs = {
        ROOT / "README.md": insert(ROOT / "README.md", "benchmarks", summary_table(current, False)),
        ROOT / "README.fr.md": insert(ROOT / "README.fr.md", "benchmarks", summary_table(current, True)),
        ROOT / "docs/benchmarks.md": insert(ROOT / "docs/benchmarks.md", "tables", full_tables(current, before)),
        ROOT / "docs/assets/benchmarks.svg": chart(current),
    }
    stale = [
        path.relative_to(ROOT).as_posix()
        for path, text in outputs.items()
        if not path.exists() or path.read_text(encoding="utf-8") != text
    ]
    if args.check:
        if stale:
            print("Pas à jour, lancez scripts/render_benchmarks.py : " + ", ".join(stale))
        return 1 if stale else 0
    for path, text in outputs.items():
        path.write_text(text, encoding="utf-8", newline="\n")
    print("Écrit : " + (", ".join(stale) or "rien à changer"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
