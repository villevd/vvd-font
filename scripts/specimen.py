"""Write an interactive HTML specimen next to the generated fonts."""
from __future__ import annotations

import os
from html import escape
from typing import Mapping, Sequence, Tuple

TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "specimen_template.html")

# The first sample is the text shown when the page opens.
SAMPLES = (
    "VILLE DE VAL-D’OR",
    "VVD",
    "AVAVA LVL TVT OVO",
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "PORTEZ CE VIEUX WHISKY AU JUGE BLOND QUI FUME",
    "Voix ambiguë d’un cœur qui, au zéphyr, préfère les jattes de kiwis",
    "THE QUICK BROWN FOX JUMPS OVER THE LAZY DOG",
)


def write_specimen(out_dir: str, families: Mapping[str, Sequence[Tuple[str, str]]]) -> str:
    """Write ``specimen.html`` in *out_dir* and return its path.

    *families* maps a family name to its ``(style, out_base)`` pairs, where
    ``<out_base>.ttf`` sits in *out_dir*.
    """
    faces, groups = [], []
    for family, styles in families.items():
        options = []
        for style, base in styles:
            # One CSS family per file: no weight matching, no synthesized bold or italic.
            faces.append(f'@font-face {{ font-family: "{base}"; src: url("{base}.ttf") format("truetype"); }}')
            options.append(
                f'<label><input type="radio" name="style" value="{escape(base)}">{escape(style)}</label>'
            )
        groups.append(
            f'<fieldset><legend>{escape(family)}</legend><div class="options">{"".join(options)}</div></fieldset>'
        )

    with open(TEMPLATE, encoding="utf-8") as f:
        page = f.read()
    page = page.replace("/*{{FONT_FACES}}*/", "\n".join(faces))
    page = page.replace("<!--{{STYLES}}-->", "\n".join(groups))
    page = page.replace(
        "<!--{{SAMPLES}}-->",
        "\n".join(f'<button type="button">{escape(s)}</button>' for s in SAMPLES),
    )

    path = os.path.join(out_dir, "specimen.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    return path
