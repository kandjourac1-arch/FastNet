import contextlib
import os
import sys


def configure_console():
    """Force l'affichage UTF-8 : sans cela, les consoles Windows en cp1252
    plantent sur les caractères encadrés et les accents."""

    for stream in (sys.stdout, sys.stderr):
        # Un flux remplacé (test, IDE) n'a pas toujours « reconfigure ».
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            with contextlib.suppress(ValueError):
                reconfigure(encoding="utf-8", errors="replace")


def clear_screen():

    # Ne rien faire si la sortie est redirigée (fichier, pipe, test) :
    # « clear »/« cls » échouerait ou polluerait le rendu.
    try:
        if not sys.stdout.isatty():
            return
    except (AttributeError, ValueError):
        return

    # Sous Windows, la commande s'appelle "cls" et non "clear".
    os.system("cls" if os.name == "nt" else "clear")  # noqa: S605 (commande constante)
