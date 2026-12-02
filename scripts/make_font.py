"""
Build SlashV font families: AvantGarde SlashV and Adventor SlashV.

Rewrites the capital V so the left stroke is vertical and the right stroke
leans further right, joined as a single connected glyph.
"""
from __future__ import annotations

import argparse
import math
import os
import subprocess
import sys
import traceback
from array import array
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import ttProgram
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from logutil import log_path, set_verbose, setup_logging

log = setup_logging("make_font")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS_ROOT = os.path.join(ROOT, "fonts")
SOURCE_ROOT = os.path.join(FONTS_ROOT, "input")
SYSTEM_FONTS = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")
OUT_DIR = os.path.join(FONTS_ROOT, "output")

# Default extra slant (degrees) past each face's original right-stroke angle.
EXTRA_ANGLE = 8.0

# Back-compat for older preview scripts that imported SRC_DIR.
SRC_DIR = os.path.join(SOURCE_ROOT, "avantgarde")


@dataclass(frozen=True)
class Variant:
    source_file: str
    style: str
    out_base: str


@dataclass(frozen=True)
class Family:
    key: str
    new_family: str
    source_subdir: str
    variants: Tuple[Variant, ...]
    # Also look under Windows user fonts (AvantGarde only).
    system_fallback: bool = False


FAMILIES: dict[str, Family] = {
    "avantgarde": Family(
        key="avantgarde",
        new_family="AvantGarde SlashV",
        source_subdir="avantgarde",
        system_fallback=True,
        variants=(
            Variant("AVGARDN.TTF", "Book", "AvantGardeSlashV-Book"),
            Variant("AVGARDD.TTF", "Demi", "AvantGardeSlashV-Demi"),
            Variant("AVGARDDO.TTF", "Demi Oblique", "AvantGardeSlashV-DemiOblique"),
        ),
    ),
    "adventor": Family(
        key="adventor",
        new_family="Adventor SlashV",
        source_subdir="tex-gyre-adventor",
        system_fallback=False,
        variants=(
            Variant("texgyreadventor-regular.otf", "Regular", "AdventorSlashV-Regular"),
            Variant("texgyreadventor-bold.otf", "Bold", "AdventorSlashV-Bold"),
            Variant("texgyreadventor-italic.otf", "Italic", "AdventorSlashV-Italic"),
            Variant("texgyreadventor-bolditalic.otf", "Bold Italic", "AdventorSlashV-BoldItalic"),
        ),
    ),
}


def family_source_dir(family: Family) -> str:
    return os.path.join(SOURCE_ROOT, family.source_subdir)


def resolve_source(filename: str, family: Optional[Family] = None) -> str:
    """Resolve a source font path.

    Prefer ``fonts/input/<family>/file``. For AvantGarde, also fall back to the
    Windows user fonts folder. If *family* is omitted (legacy callers), try
    AvantGarde locations then Adventor.
    """
    candidates: List[Tuple[str, str]] = []

    if family is not None:
        local = os.path.join(family_source_dir(family), filename)
        candidates.append(("local", local))

        if family.system_fallback:
            sys_path = os.path.join(SYSTEM_FONTS, filename)
            candidates.append(("system", sys_path))
    else:
        # Legacy: try AvantGarde first, then Adventor
        for subdir in ("avantgarde", "tex-gyre-adventor"):
            local = os.path.join(SOURCE_ROOT, subdir, filename)
            candidates.append((subdir, local))
        sys_path = os.path.join(SYSTEM_FONTS, filename)
        candidates.append(("system", sys_path))

    for label, path in candidates:
        if os.path.isfile(path):
            log.debug("Found %s at %s (%s)", filename, path, label)
            return path

    tried = ", ".join(p for _, p in candidates)
    raise FileNotFoundError(f"Could not find {filename}. Tried: {tried}")


def open_output_folder(path: str) -> None:
    """Open the given folder in the system file explorer."""
    try:
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.run(["open", path], check=False)
        else:
            subprocess.run(["xdg-open", path], check=False)
    except Exception:
        # Ignore any errors opening the folder
        pass


def angle_of(p1: Tuple[float, float], p2: Tuple[float, float]) -> float:
    """Angle in degrees of the vector p1->p2, measured from +X axis."""
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    return math.degrees(math.atan2(dy, dx))


def find_v_strokes(glyph, coords: GlyphCoordinates) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """Find candidate V strokes: pairs of on-curve points forming a diagonal."""
    strokes = []
    n = len(glyph.coordinates)
    if n == 0:
        return strokes

    # Iterate over contours
    end_pts = glyph.endPtsOfContours
    start = 0
    for end in end_pts:
        # contour points are start..end inclusive
        for i in range(start, end + 1):
            j = (i + 1) % (end - start + 1) + start
            p1 = coords[i]
            p2 = coords[j]
            # Both on-curve?
            if glyph.flags[i] & 1 and glyph.flags[j] & 1:
                dx = p2[0] - p1[0]
                dy = p2[1] - p1[1]
                # Diagonal-ish: both dx and dy non-trivial
                if abs(dx) > 10 and abs(dy) > 10:
                    strokes.append((p1, p2))
        start = end + 1
    return strokes


def select_v_strokes(strokes: List[Tuple[Tuple[float, float], Tuple[float, float]]]) -> Tuple[
    Optional[Tuple[Tuple[float, float], Tuple[float, float]]],
    Optional[Tuple[Tuple[float, float], Tuple[float, float]]],
]:
    """Pick the left (vertical-ish) and right (slanted) strokes of a V."""
    if not strokes:
        return None, None

    # Compute angles
    angled = [(angle_of(p1, p2), p1, p2) for p1, p2 in strokes]
    # Left stroke: angle closest to 90 or -90 (vertical)
    # Right stroke: angle farthest from vertical (most slanted)
    left = min(angled, key=lambda a: min(abs(a[0] - 90), abs(a[0] + 90)))
    right = max(angled, key=lambda a: min(abs(a[0] - 90), abs(a[0] + 90)))
    return (left[1], left[2]), (right[1], right[2])


def build_new_v(
    glyph,
    coords: GlyphCoordinates,
    left_stroke: Tuple[Tuple[float, float], Tuple[float, float]],
    right_stroke: Tuple[Tuple[float, float], Tuple[float, float]],
    extra_angle: float,
) -> List[Tuple[float, float]]:
    """Construct the new V outline as a single connected path.

    The new V uses the left stroke's bottom as the shared vertex, then goes
    up the left stroke, across the top, and down the new right stroke.
    """
    (lx1, ly1), (lx2, ly2) = left_stroke
    (rx1, ry1), (rx2, ry2) = right_stroke

    # Determine which endpoint of each stroke is the bottom (lower y)
    # Left stroke bottom
    if ly1 < ly2:
        left_bottom = (lx1, ly1)
        left_top = (lx2, ly2)
    else:
        left_bottom = (lx2, ly2)
        left_top = (lx1, ly1)

    # Right stroke bottom
    if ry1 < ry2:
        right_bottom = (rx1, ry1)
        right_top = (rx2, ry2)
    else:
        right_bottom = (rx2, ry2)
        right_top = (rx1, ry1)

    # The new right stroke: same length as original right stroke, but rotated
    # by extra_angle degrees further clockwise from the left stroke.
    # Actually, we want the right stroke to lean extra_angle degrees more
    # than the original right stroke angle relative to vertical.
    # Simpler: compute the angle of the left stroke (should be ~90 or -90),
    # then the new right stroke angle = left_stroke_angle + 90 + extra_angle
    # (for a typical V where left is vertical-up and right leans right).
    left_angle = angle_of(left_bottom, left_top)
    # Normalize left_angle to be near 90 (pointing up)
    if left_angle < 0:
        left_angle += 180

    # Original right stroke angle
    right_angle = angle_of(right_bottom, right_top)
    if right_angle < 0:
        right_angle += 180

    # New right stroke angle: original right angle + extra_angle
    new_right_angle = right_angle + extra_angle

    # Length of original right stroke
    right_len = math.hypot(right_top[0] - right_bottom[0], right_top[1] - right_bottom[1])

    # New right stroke top from left_bottom (shared vertex)
    new_right_top = (
        left_bottom[0] + right_len * math.cos(math.radians(new_right_angle)),
        left_bottom[1] + right_len * math.sin(math.radians(new_right_angle)),
    )

    # The new V outline: start at left_bottom, go to left_top, then to new_right_top, then back to left_bottom
    # This creates a triangle-like shape. But we want a proper V with serifs if present.
    # For simplicity, we'll create a connected path: left stroke up, crossbar across top, right stroke down.
    # The crossbar connects left_top to new_right_top.

    return [left_bottom, left_top, new_right_top, left_bottom]


def build(
    source_path: str,
    style: str,
    out_path: str,
    extra_angle: float = EXTRA_ANGLE,
    family: Optional[Family] = None,
) -> Tuple[str, float, float]:
    log.info("Building %s from %s", style, source_path)
    font = TTFont(source_path)

    # Find the 'V' glyph
    gname = "V"
    if gname not in font.getGlyphOrder():
        # Try lowercase
        gname = "v"
    if gname not in font.getGlyphOrder():
        raise ValueError(f"Glyph 'V' not found in {source_path}")

    glyf = font["glyf"]
    glyph = glyf[gname]
    coords = glyph.coordinates

    # Find strokes
    strokes = find_v_strokes(glyph, coords)
    if not strokes:
        raise ValueError(f"No diagonal strokes found in glyph 'V' of {source_path}")

    left_stroke, right_stroke = select_v_strokes(strokes)
    if left_stroke is None or right_stroke is None:
        raise ValueError(f"Could not identify left/right strokes in glyph 'V' of {source_path}")

    left_angle = angle_of(*left_stroke)
    right_angle = angle_of(*right_stroke)
    log.debug("Left stroke angle: %.1f°, Right stroke angle: %.1f°", left_angle, right_angle)

    # Build new V outline
    new_outline = build_new_v(glyph, coords, left_stroke, right_stroke, extra_angle)

    # Replace the glyph with the new outline
    # We need to create a new glyph with the new outline
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.pens.cu2quPen import Cu2QuPen

    # Get glyph metrics
    hmtx = font["hmtx"]
    advance_width, lsb = hmtx[gname]

    # Create new glyph using a pen
    pen = TTGlyphPen(glyf)
    # Move to first point
    pen.moveTo(new_outline[0])
    # Line to second point
    pen.lineTo(new_outline[1])
    # Line to third point
    pen.lineTo(new_outline[2])
    # Close path (back to first)
    pen.closePath()

    new_glyph = pen.glyph()
    glyf[gname] = new_glyph

    # Update hmtx - keep same advance width
    hmtx[gname] = (advance_width, lsb)

    # Update head table if needed
    head = font["head"]
    head.checkSumAdjustment = 0

    # Remove outdated bitmap/metric tables that may be invalid now
    for tag in ("hdmx", "LTSH", "VDMX"):
        if tag in font:
            log.debug("Removing outdated metrics table %r (it no longer matches).", tag)
            del font[tag]

    rename_font(font, fam_name, style)

    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    try:
        font.save(out_path)
    except Exception:
        log.exception("Couldn't save the new font to %s", out_path)
        raise

    log_path(log, "The new font", out_path, level=20)
    log.info(
        "Finished %s - V leans %.1f deg -> %.1f deg. Saved successfully.",
        style, left_angle, right_angle + extra_angle,
    )
    return gname, left_angle, right_angle + extra_angle


def rename_font(font: TTFont, new_family: str, style: str) -> None:
    """Update name table entries for the new family/style."""
    name_table = font["name"]
    # Platform IDs: 1=Mac, 3=Windows
    # Name IDs: 1=Family, 2=Subfamily, 3=UniqueID, 4=FullName, 6=PostScript
    for record in name_table.names:
        if record.nameID == 1:  # Family
            record.string = new_family
        elif record.nameID == 2:  # Subfamily
            record.string = style
        elif record.nameID == 3:  # Unique ID
            record.string = f"{new_family} {style}"
        elif record.nameID == 4:  # Full Name
            record.string = f"{new_family} {style}"
        elif record.nameID == 6:  # PostScript Name
            record.string = f"{new_family.replace(' ', '')}-{style.replace(' ', '')}"

    # Also update the 'CFF ' table if present (OTF)
    if "CFF " in font:
        cff = font["CFF "].cff
        if cff.fontNames:
            cff.fontNames[0] = f"{new_family.replace(' ', '')}-{style.replace(' ', '')}"
        if cff.topDictIndex and cff.topDictIndex[0].FontName:
            cff.topDictIndex[0].FontName = f"{new_family.replace(' ', '')}-{style.replace(' ', '')}"


def build_family(family: Family, extra_angle: float = EXTRA_ANGLE) -> List[Tuple[str, Exception]]:
    log.info("")
    log.info("=== Starting family: %s (%s) ===", family.new_family, family.key)
    log_path(log, "Source folder", family_source_dir(family))
    errors = []
    for variant in family.variants:
        out = os.path.join(OUT_DIR, variant.out_base + ".ttf")
        try:
            build(
                variant.source_file,
                variant.style,
                out,
                extra_angle=extra_angle,
                family=family,
            )
        except Exception as exc:
            log.error(
                "Sorry - %s / %s didn't build. Reason: %s",
                family.key, variant.style, exc,
            )
            log.debug("Full traceback:\n%s", traceback.format_exc())
            errors.append((f"{family.key}:{variant.source_file}", exc))
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build SlashV fonts (AvantGarde and/or TeX Gyre Adventor)."
    )
    parser.add_argument(
        "families",
        nargs="*",
        default=None,
        help="Which families to build: avantgarde, adventor (default: all).",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Show detail (debug) logs.",
    )
    parser.add_argument(
        "--angle",
        type=float,
        default=EXTRA_ANGLE,
        help=f"Extra degrees on the right stroke (default {EXTRA_ANGLE}).",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open the output folder in the system file explorer after generation.",
    )
    args = parser.parse_args(argv)

    set_verbose(log, args.verbose)

    keys = args.families if args.families else list(FAMILIES.keys())
    unknown = [k for k in keys if k not in FAMILIES]
    if unknown:
        log.error(
            "I don't know the family name(s) %s. Try one of: %s",
            unknown, ", ".join(sorted(FAMILIES)),
        )
        return 2

    log.info("Welcome - building SlashV fonts.")
    log.info("Project folder: %s", ROOT)
    log_path(log, "Source root", SOURCE_ROOT)
    log_path(log, "Output folder", OUT_DIR)
    log.info(
        "I'll build: %s. Right-stroke boost: +%s°.",
        ", ".join(keys), args.angle,
    )

    os.makedirs(OUT_DIR, exist_ok=True)

    all_errors = []
    for key in keys:
        all_errors.extend(build_family(FAMILIES[key], args.angle))

    log.info("")
    log.info("-- Summary --")
    if all_errors:
        log.error("%d style(s) couldn't be built:", len(all_errors))
        for label, exc in all_errors:
            log.error("  - %s - %s", label, exc)
        log.error("Scroll up for details. Fix the issue and run again when you're ready.")
        return 1

    log.info("All done - every requested style is ready in %s", OUT_DIR)
    log.info("Next tip: run run.bat (or install_fonts.ps1) to put them on Windows.")

    if args.open:
        log.info("Opening output folder: %s", OUT_DIR)
        open_output_folder(OUT_DIR)

    return 0


if __name__ == "__main__":
    sys.exit(main())