"""Texte : listes en français, casse, découpe, distances entre chaînes, export CSV sûr."""

import difflib
import html
import re
import unicodedata
from collections.abc import Sequence

from fastnet.toolbox.names import strip_accents
from fastnet.toolbox.registry import feature


def _join(items: Sequence[object], word: str) -> str:
    parts = [str(item) for item in items]
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + f" {word} " + parts[-1]


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


@feature("Assemble une liste en français : « a, b et c »")
def join_fr(items: Sequence[object]) -> str:
    return _join(items, "et")


@feature("Assemble une liste en français avec « ou » : « a, b ou c »")
def join_or_fr(items: Sequence[object]) -> str:
    return _join(items, "ou")


@feature("Initiales en majuscules sans accents (« Élodie Martin » donne « EM ») ; limitées à max_letters")
def initials(name: str, max_letters: int = 3) -> str:
    words = [word for word in re.split(r"[\s'\-]+", strip_accents(name)) if word]
    return "".join(word[0].upper() for word in words)[:max_letters]


@feature("Convertit un identifiant CamelCase en snake_case (« myHTTPValue » donne « my_http_value »)")
def camel_to_snake(text: str) -> str:
    step = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", text)
    step = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", step)
    return step.lower()


@feature("Transforme un identifiant (« mon_fichier-v2 ») en texte lisible (« mon fichier v2 »)")
def snake_to_words(text: str) -> str:
    return collapse_spaces(re.sub(r"[_\-]+", " ", text))


@feature("Met seulement la première lettre en majuscule, sans toucher au reste")
def sentence_case(text: str) -> str:
    stripped = text.strip()
    return stripped[:1].upper() + stripped[1:]


@feature("Remplace toute suite d'espaces, tabulations et retours à la ligne par un seul espace")
def collapse_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


@feature("Supprime les caractères de contrôle invisibles, en gardant les retours à la ligne et tabulations")
def strip_control_chars(text: str) -> str:
    return "".join(char for char in text if char in "\n\t" or unicodedata.category(char) != "Cc")


@feature("Découpe un texte en morceaux de taille fixe (le dernier peut être plus court)")
def chunk_text(text: str, size: int) -> list[str]:
    if size < 1:
        raise ValueError("la taille doit être au moins 1")
    return [text[start : start + size] for start in range(0, len(text), size)]


@feature("Distance de Levenshtein : nombre minimal de modifications pour passer d'un texte à l'autre")
def levenshtein(first: str, second: str) -> int:
    if len(first) < len(second):
        first, second = second, first
    previous = list(range(len(second) + 1))
    for row, char_a in enumerate(first, start=1):
        current = [row]
        for column, char_b in enumerate(second, start=1):
            cost = 0 if char_a == char_b else 1
            current.append(min(previous[column] + 1, current[column - 1] + 1, previous[column - 1] + cost))
        previous = current
    return previous[-1]


@feature("Ressemblance de deux textes entre 0 (aucune) et 1 (identiques), selon difflib")
def similarity_ratio(first: str, second: str) -> float:
    return difflib.SequenceMatcher(None, first, second).ratio()


@feature("Préfixe commun à plusieurs textes (« ['route', 'routeur'] » donne « route »)")
def common_prefix(values: Sequence[str]) -> str:
    items = list(values)
    if not items:
        return ""
    shortest = min(items, key=len)
    for index, char in enumerate(shortest):
        if any(item[index] != char for item in items):
            return shortest[:index]
    return shortest


@feature("Masque une adresse e-mail pour l'affichage (« jean@exemple.fr » donne « j***@exemple.fr »)")
def mask_email(address: str) -> str:
    local, separator, domain = address.strip().rpartition("@")
    if not separator or not local or not domain:
        raise ValueError("adresse e-mail attendue")
    return f"{local[0]}***@{domain}"


@feature("Échappe les caractères spéciaux HTML (<, >, &, guillemets) avant affichage")
def html_escape_text(text: str) -> str:
    return html.escape(text, quote=True)


@feature("Prépare une cellule CSV : guillemets si besoin, et neutralise les formules (=, +, -, @)")
def csv_field(value: object) -> str:
    text = str(value)
    if text[:1] in ("=", "+", "-", "@") and not _is_number(text):
        text = "'" + text
    if any(char in text for char in ',"\r\n'):
        return '"' + text.replace('"', '""') + '"'
    return text


@feature("Première ligne non vide d'un texte, sans espaces autour (chaîne vide si aucune)")
def first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


@feature("Dit si un texte est un palindrome, sans tenir compte des accents, de la casse ni de la ponctuation")
def is_palindrome(text: str) -> bool:
    folded = re.sub(r"[^0-9a-z]", "", strip_accents(text).lower())
    return folded != "" and folded == folded[::-1]


@feature("Compte les occurrences d'un fragment sans tenir compte de la casse (sans chevauchement)")
def count_occurrences(text: str, fragment: str) -> int:
    if not fragment:
        raise ValueError("le fragment ne peut pas être vide")
    return text.casefold().count(fragment.casefold())


@feature("Raccourcit un texte à un nombre de caractères sans couper un mot, avec « … »")
def shorten_words(text: str, max_chars: int) -> str:
    if max_chars < 2:
        raise ValueError("la longueur maximale doit être au moins 2")
    clean = collapse_spaces(text)
    if len(clean) <= max_chars:
        return clean
    cut = clean[: max_chars - 1]
    space = cut.rfind(" ")
    if space > 0:
        cut = cut[:space]
    return cut.rstrip(" ,;:.-") + "…"


@feature("Nombre ordinal français : 1 donne « 1er », 2 donne « 2e », 21 donne « 21e »")
def ordinal_fr(number: int) -> str:
    if number < 0:
        raise ValueError("le nombre ne peut pas être négatif")
    return "1er" if number == 1 else f"{number}e"
