#!/usr/bin/env python3
"""Dessine la bannière et la source de l'image sociale (docs/assets).

L'image PNG attendue par GitHub se tire de social.svg avec un navigateur :
    msedge --headless --window-size=1280,640 --screenshot=social.png social.svg
"""

from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "docs" / "assets"
FONT = "font-family=\"system-ui, -apple-system, 'Segoe UI', sans-serif\""


def chain(x, y, step, radius, size):
    """PC, câble, box, Internet, serveur : le premier maillon est en cause."""
    names = ["PC", "Router", "Internet", "Server"]
    out = []
    for index in range(3):
        x1, x2 = x + index * step + radius, x + (index + 1) * step - radius
        if index:
            out.append(f'<path d="M{x1} {y}H{x2}" stroke="#338ced" stroke-width="5"/>')
        else:
            out.append(f'<path d="M{x1} {y}H{x2}" stroke="#e76624" stroke-width="5" stroke-dasharray="14 9"/>')
            middle = (x1 + x2) / 2
            out.append(
                f'<text x="{middle}" y="{y - radius - 6}" text-anchor="middle" fill="#efefef" '
                f'font-size="{size}">cable</text>'
            )
    for index, name in enumerate(names):
        cx = x + index * step
        out.append(f'<circle cx="{cx}" cy="{y}" r="{radius}" fill="#191919" stroke="#9c9c9c" stroke-width="3"/>')
        out.append(
            f'<text x="{cx}" y="{y + radius + size + 8}" text-anchor="middle" fill="#9c9c9c" '
            f'font-size="{size}">{name}</text>'
        )
    return out


def draw(width, height, title, subtitle, x, title_y, chain_args):
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
            f'height="{height}" role="img" aria-label="FastNet: find the weak link, then download safely" {FONT}>',
            f'<rect width="{width}" height="{height}" fill="#191919"/>',
            f'<text x="{x}" y="{title_y}" fill="#efefef" font-size="{title}" font-weight="700">FastNet</text>',
            f'<text x="{x}" y="{title_y + subtitle * 1.7:.0f}" fill="#9c9c9c" font-size="{subtitle}">'
            "Find the weak link, then download safely.</text>",
            *chain(*chain_args),
            "</svg>",
            "",
        ]
    )


if __name__ == "__main__":
    ASSETS.mkdir(parents=True, exist_ok=True)
    images = {
        "banner.svg": draw(1200, 240, 72, 24, 60, 118, (690, 112, 145, 20, 17)),
        "social.svg": draw(1280, 640, 132, 42, 90, 240, (150, 440, 326, 34, 30)),
    }
    for name, text in images.items():
        (ASSETS / name).write_text(text, encoding="utf-8", newline="\n")
