#!/usr/bin/env python3
"""Contrôles du dépôt : YAML, liens internes, version, fichiers suivis.

``--release v1.2.3 --notes FICHIER`` vérifie aussi l'étiquette et extrait
les notes de version du CHANGELOG.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = re.compile(r"(^|/)(logs|storage|__pycache__|\.venv[^/]*)/|\.(pyc|part|pid|pem|key|log|jsonl)$|(^|/)\.env")
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


def tracked():
    result = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True)
    return [name for name in result.stdout.decode("utf-8").split("\0") if name and (ROOT / name).exists()]


def version():
    text = (ROOT / "src/fastnet/__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__ = "([^"]+)"', text)[1]


def notes(number):
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    found = re.search(rf"^## \[{re.escape(number)}\][^\n]*\n(.*?)(?=^## \[|^\[[^\]]+\]:|\Z)", text, re.M | re.S)
    return found[1].strip() if found else None


def slug(title):
    title = re.sub(r"[^\w\- ]", "", re.sub(r"\[([^\]]*)\]\([^)]*\)|`", r"\1", title).strip().lower())
    return title.replace(" ", "-")


def broken_links(names):
    for name in names:
        # Le cahier des charges cite des fichiers à créer, pas des liens.
        if not name.endswith(".md") or name.startswith("PROMPT"):
            continue
        path = ROOT / name
        text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)
        for target in re.findall(r"\]\(([^)\s]+)\)", text):
            if re.match(r"[a-z]+:", target):
                continue
            file, _, anchor = target.partition("#")
            linked = (path.parent / file).resolve() if file else path
            if not linked.exists():
                yield f"{name} : lien cassé {target}"
            elif anchor and linked.suffix == ".md":
                titles = re.findall(r"^#+ +(.+)$", linked.read_text(encoding="utf-8"), re.M)
                if anchor not in {slug(title) for title in titles}:
                    yield f"{name} : ancre absente {target}"


def bad_yaml(names):
    try:
        import yaml
    except ModuleNotFoundError as error:
        if error.name != "yaml":
            raise
        yield 'vérification YAML indisponible : lancez « python -m pip install -e ".[dev]" »'
        return

    for name in names:
        if not name.endswith((".yml", ".yaml", ".cff")) or name == "mkdocs.yml":
            continue
        try:
            data = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))
        except yaml.YAMLError as error:
            yield f"{name} : {error}"
            continue
        if "/workflows/" not in name:
            continue
        # « on: » est lu comme le booléen True en YAML 1.1.
        if not {"name", "jobs", "permissions"} <= set(data) or not {"on", True} & set(data):
            yield f"{name} : name, on, permissions ou jobs absent"
        for job, body in data["jobs"].items():
            if "timeout-minutes" not in body:
                yield f"{name} : {job} sans timeout-minutes"
            for step in body["steps"]:
                if "uses" in step and not PINNED.match(step["uses"]):
                    yield f"{name} : action non épinglée {step['uses']}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", metavar="TAG")
    parser.add_argument("--notes", type=Path)
    args = parser.parse_args()
    names = tracked()
    problems = [f"fichier à ne pas suivre : {name}" for name in names if FORBIDDEN.search(name)]
    problems += [*broken_links(names), *bad_yaml(names)]
    number = version()
    text = notes(number)
    if text is None:
        problems.append(f"CHANGELOG.md n'a pas de section {number}")
    if f"version: {number}\n" not in (ROOT / "CITATION.cff").read_text(encoding="utf-8"):
        problems.append(f"CITATION.cff n'annonce pas {number}")
    if args.release and args.release != f"v{number}":
        problems.append(f"étiquette {args.release}, version {number}")
    for problem in problems:
        print(problem)
    if not problems and args.notes and text:
        args.notes.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"{len(names)} fichiers, {len(problems)} problème(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
