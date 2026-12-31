"""Mise en forme de texte pour la console et les rapports."""

import re
import textwrap
from collections.abc import Sequence

from fastnet.toolbox.registry import feature

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_MARKS = {"error": "[!!]", "warn": "[ !]", "info": "[ i]", "ok": "[ok]"}


@feature("Aligne un tableau de texte en colonnes, avec les en-têtes")
def table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    columns = len(headers)
    body: list[list[str]] = [[str(header) for header in headers]]
    for row in rows:
        cells = [str(cell) for cell in list(row)[:columns]]
        body.append(cells + [""] * (columns - len(cells)))
    widths = [max(len(line[index]) for line in body) for index in range(columns)]
    return "\n".join("  ".join(cell.ljust(widths[index]) for index, cell in enumerate(line)).rstrip() for line in body)


@feature("Raccourcit un texte au milieu : « début…fin » (utile pour les longs chemins)")
def truncate_middle(text: str, width: int) -> str:
    if width < 1:
        raise ValueError("la largeur doit être au moins 1")
    if len(text) <= width:
        return text
    keep = width - 1
    left = keep - keep // 2
    right = keep // 2
    return text[:left] + "…" + (text[len(text) - right :] if right else "")


@feature("Coupe un texte en lignes de largeur maximale, sans couper les mots")
def wrap_text(text: str, width: int = 80) -> str:
    if width < 10:
        raise ValueError("largeur minimale : 10")
    return textwrap.fill(text, width=width)


@feature("Accorde un nom au singulier ou au pluriel : « 1 fichier », « 2 fichiers »")
def pluralize_fr(count: int, singular: str, plural: str | None = None) -> str:
    word = singular if abs(count) <= 1 else (plural or f"{singular}s")
    return f"{count} {word}"


@feature("Décale chaque ligne d'un texte d'un préfixe (indentation)")
def indent_block(text: str, prefix: str = "  ") -> str:
    return textwrap.indent(text, prefix)


@feature("Supprime les séquences de couleur ANSI d'un texte")
def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


@feature("Masque un secret en ne gardant que ses premiers caractères (« abcd**** »)")
def mask_secret(value: str, keep: int = 4) -> str:
    return f"{value[:keep]}****" if len(value) > keep else "****"


@feature("Étiquette courte pour un niveau de gravité : [ok], [ i], [ !] ou [!!]")
def status_label(severity: str) -> str:
    return _MARKS.get(severity, "[ ?]")


@feature("Nombre de mots d'un texte")
def count_words(text: str) -> int:
    return len(text.split())


@feature("Remplace les caractères non ASCII par « ? » (pour les consoles anciennes)")
def ascii_safe(text: str) -> str:
    return text.encode("ascii", "replace").decode("ascii")
