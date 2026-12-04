"""
Build SlashV font families: AvantGarde SlashV and Adventor SlashV.

Rewrites the capital V so the left stroke is vertical and the right stroke
leans further right, joined as a single connected glyph.
"""
from __future__ import annotations

import argparse
import math
import os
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


def validate_source_fonts(keys: list[str]) -> list[str]:
    """Check that all required source fonts for the given families are present.

    Returns a list of missing file descriptions (empty if all found).
    """
    missing = []
    for key in keys:
        family = FAMILIES[key]
        src_dir = family_source_dir(family)
        for variant in family.variants:
            path = os.path.join(src_dir, variant.source_file)
            if not os.path.isfile(path):
                if family.key == "adventor":
                    missing.append(
                        f"  {variant.source_file} (TeX Gyre Adventor)\n"
                        f"    Expected at: {path}\n"
                        f"    Download from: https://github.com/gust-project/tex-gyre-adventor"
                    )
                else:
                    missing.append(
                        f"  {variant.source_file} (AvantGarde)\n"
                        f"    Expected at: {path}\n"
                        f"    Place your licensed AvantGarde font files in: {src_dir}"
                    )
    return missing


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
        if family.system_fallback and SYSTEM_FONTS:
            candidates.append(("system", os.path.join(SYSTEM_FONTS, filename)))
    else:
        # Legacy / convenience: search known folders.
        for key in ("avantgarde", "adventor"):
            fam = FAMILIES[key]
            candidates.append((f"local:{key}", os.path.join(family_source_dir(fam), filename)))
        if SYSTEM_FONTS:
            candidates.append(("system", os.path.join(SYSTEM_FONTS, filename)))

    log.debug("Looking for source font %r (family=%s).", filename, getattr(family, "key", None))
    for label, path in candidates:
        exists = os.path.isfile(path)
        log.debug("  Checking %s: %s (%s)", label, path, "found" if exists else "not found")
        if exists:
            if label.startswith("system"):
                log.warning(
                    "Couldn't find %s in fonts/input/, "
                    "so I'm using the copy installed on Windows: %s",
                    filename,
                    path,
                )
            else:
                log.info("Using source file %s from %s.", filename, path)
            return path

    log.error("I couldn't find the source font %s anywhere.", filename)
    for label, path in candidates:
        log.error("  Looked in [%s]: %s", label, path)
    raise FileNotFoundError(
        f"Source font not found: {filename}\n"
        + "\n".join(f"  tried: {p}" for _, p in candidates)
    )


def ensure_truetype(font: TTFont) -> None:
    """Convert a CFF/OTF font in-place to a TrueType (glyf) font if needed.

    Follows fontTools' official otf2ttf recipe so Windows accepts the result
    (proper maxp v1.0, post table, glyf.compile, hmtx xMin sync).
    """
    if "glyf" in font and "CFF " not in font:
        log.debug("This font is already TrueType - no conversion needed.")
        return
    if "CFF " not in font and "CFF2" not in font:
        log.error(
            "This font doesn't have outlines I know how to edit "
            "(need TrueType glyf or CFF). Tables present: %s",
            sorted(font.keys()),
        )
        raise ValueError("Unsupported font format")

    log.info("Converting CFF -> TrueType (glyf)...")
    # 1. Decompile CFF to get glyph order and widths
    cff_table = font["CFF "]
    cff = cff_table.cff
    top_dict = cff.topDictIndex[0]
    char_strings = top_dict.CharStrings
    glyph_order = list(char_strings.keys())

    # 2. Build glyf table from CFF outlines
    glyf_table = newTable("glyf")
    glyf_table.glyphs = {}
    glyf_table.glyphOrder = glyph_order

    hmtx_table = font["hmtx"]
    hmtx_metrics = hmtx_table.metrics

    # We'll use a TTGlyphPen to draw each glyph
    from fontTools.pens.boundsPen import BoundsPen

    for gname in glyph_order:
        if gname not in char_strings:
            # Missing glyph - create empty
            glyf_table.glyphs[gname] = newTable("glyf").glyphs.get(gname, None)
            continue

        pen = TTGlyphPen(glyf_table.glyphs)
        char_strings[gname].draw(pen)
        glyph = pen.glyph()
        glyf_table.glyphs[gname] = glyph

    # 3. Rebuild hmtx from glyf bounds + original advance widths
    new_hmtx = {}
    for gname in glyph_order:
        glyph = glyf_table.glyphs.get(gname)
        if glyph is not None and glyph.numberOfContours > 0:
            bounds_pen = BoundsPen(glyf_table.glyphs)
            glyph.draw(bounds_pen)
            xMin, yMin, xMax, yMax = bounds_pen.bounds
        else:
            xMin = yMin = xMax = yMax = 0

        # Get advance width from original hmtx
        advance, lsb = hmtx_metrics.get(gname, (0, 0))
        new_hmtx[gname] = (advance, xMin)

    hmtx_table.metrics = new_hmtx

    # 4. Fix maxp table for TrueType (version 1.0)
    maxp = font["maxp"]
    maxp.tableVersion = 0x00010000
    maxp.maxZones = 1
    maxp.maxTwilightPoints = 0
    maxp.maxStorage = 0
    maxp.maxFunctionDefs = 0
    maxp.maxInstructionDefs = 0
    maxp.maxStackElements = 0
    maxp.maxSizeOfInstructions = 0
    maxp.maxComponentElements = max(glyph.numberOfContours for glyph in glyf_table.glyphs.values() if glyph is not None)
    maxp.maxComponentDepth = 0

    # 5. Ensure post table is format 3.0 (no glyph names)
    post = font["post"]
    post.formatType = 3.0
    post.extraNames = []
    post.mapping = {}

    # 6. Remove CFF table
    del font["CFF "]

    # 7. Add glyf and loca tables
    font["glyf"] = glyf_table
    loca = newTable("loca")
    font["loca"] = loca

    log.debug("CFF -> TrueType conversion complete.")


def find_v_strokes(glyph, glyphs) -> List[Tuple[float, float, float, float]]:
    """Find the two main diagonal strokes of a capital V.

    Returns a list of (x1, y1, x2, y2) for each stroke segment that looks
    like a V diagonal. We look for line segments in the glyph that go from
    top to bottom with significant horizontal span.
    """
    strokes = []

    def walk_contour(contour):
        pts = contour.points
        n = len(pts)
        if n < 2:
            return
        for i in range(n):
            p1 = pts[i]
            p2 = pts[(i + 1) % n]
            if p1.onCurve and p2.onCurve:
                dx = p2.x - p1.x
                dy = p2.y - p1.y
                length = math.hypot(dx, dy)
                if length < 50:  # ignore tiny segments
                    continue
                angle = math.degrees(math.atan2(dy, dx))
                # V strokes are roughly vertical-ish (|angle| > 45 and < 135)
                # and have significant horizontal component
                if 45 < abs(angle) < 135 and abs(dx) > 20:
                    strokes.append((p1.x, p1.y, p2.x, p2.y))

    if glyph.numberOfContours > 0:
        for i in range(glyph.numberOfContours):
            contour = glyph.glyphs[glyph.glyphOrder[i]] if hasattr(glyph, 'glyphs') else None
        # Simple glyph - iterate contours directly
        from fontTools.ttLib.tables._g_l_y_f import Glyph
        if isinstance(glyph, Glyph):
            for contour in glyph.contours:
                walk_contour(contour)
    elif glyph.numberOfContours < 0:
        # Composite glyph - not handling for now
        pass

    return strokes


def angle_of_segment(x1: float, y1: float, x2: float, y2: float) -> float:
    """Return angle in degrees of line segment (0 = horizontal right, 90 = up)."""
    dx = x2 - x1
    dy = y2 - y1
    return math.degrees(math.atan2(dy, dx))


def is_left_stroke(x1: float, y1: float, x2: float, y2: float, glyph_center_x: float) -> bool:
    """Determine if a stroke is the left (more vertical) or right (more slanted) stroke of V."""
    mid_x = (x1 + x2) / 2
    return mid_x < glyph_center_x


def modify_v_glyph(font: TTFont, extra_angle: float) -> Tuple[str, float, float]:
    """Modify the capital V glyph in the font.

    Returns (glyph_name, old_right_angle, new_right_angle).
    """
    glyf = font["glyf"]
    gname = "V"
    if gname not in glyf.glyphs:
        # Try lowercase
        gname = "v"
    if gname not in glyf.glyphs:
        raise ValueError(f"Glyph 'V' not found in font. Available: {list(glyf.glyphs.keys())[:20]}...")

    glyph = glyf.glyphs[gname]
    if glyph.numberOfContours <= 0:
        raise ValueError(f"Glyph '{gname}' is composite or empty - not supported yet")

    # Collect all on-curve line segments
    segments = []
    for contour in glyph.contours:
        pts = contour.points
        n = len(pts)
        for i in range(n):
            p1 = pts[i]
            p2 = pts[(i + 1) % n]
            if p1.onCurve and p2.onCurve:
                dx = p2.x - p1.x
                dy = p2.y - p1.y
                length = math.hypot(dx, dy)
                if length < 30:
                    continue
                angle = math.degrees(math.atan2(dy, dx))
                # V strokes: roughly vertical, significant horizontal span
                if 40 < abs(angle) < 140 and abs(dx) > 15:
                    segments.append((p1.x, p1.y, p2.x, p2.y, angle, length, i, contour))

    if len(segments) < 2:
        raise ValueError(f"Couldn't find two diagonal strokes in V (found {len(segments)})")

    # Find glyph center X
    all_x = []
    for contour in glyph.contours:
        for pt in contour.points:
            all_x.append(pt.x)
    center_x = sum(all_x) / len(all_x) if all_x else 0

    # Separate left and right strokes
    left_strokes = [s for s in segments if is_left_stroke(s[0], s[1], s[2], s[3], center_x)]
    right_strokes = [s for s in segments if not is_left_stroke(s[0], s[1], s[2], s[3], center_x)]

    if not left_strokes or not right_strokes:
        raise ValueError("Couldn't identify left/right strokes of V")

    # Pick the longest segment from each side as the main stroke
    left_main = max(left_strokes, key=lambda s: s[5])
    right_main = max(right_strokes, key=lambda s: s[5])

    left_angle = left_main[4]
    right_angle = right_main[4]

    log.debug("V strokes: left angle=%.1f°, right angle=%.1f°", left_angle, right_angle)

    # Target: left stroke vertical (90° or -90° depending on direction), right stroke more slanted
    # Determine direction (upward or downward)
    left_dy = left_main[3] - left_main[1]
    right_dy = right_main[3] - right_main[1]

    # Left stroke should be vertical (90° if going up, -90° if going down)
    target_left_angle = 90.0 if left_dy > 0 else -90.0

    # Right stroke: add extra_angle to its current slant (more slanted)
    # If right stroke goes up, it leans right (angle < 90), so we decrease angle
    # If right stroke goes down, it leans right (angle > -90), so we increase angle
    if right_dy > 0:
        target_right_angle = right_angle - extra_angle
    else:
        target_right_angle = right_angle + extra_angle

    log.info("V modification: left %.1f° -> %.1f°, right %.1f° -> %.1f°",
             left_angle, target_left_angle, right_angle, target_right_angle)

    # Now we need to actually modify the glyph coordinates
    # We'll rebuild the glyph using a pen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    pen = TTGlyphPen(glyf.glyphs)

    # We need to transform the coordinates of the strokes
    # For each contour, we'll map points that belong to left/right strokes
    # This is complex - instead, let's use a simpler approach:
    # Apply an affine transform to the relevant points

    # First, let's get all points and classify them
    # We'll use a coordinate-based approach: points near the left stroke get vertical transform,
    # points near the right stroke get slanted transform

    # Simpler: just rebuild the V from scratch using the existing outline as reference
    # Get the bounds of the original V
    from fontTools.pens.boundsPen import BoundsPen
    bounds_pen = BoundsPen(glyf.glyphs)
    glyph.draw(bounds_pen)
    xMin, yMin, xMax, yMax = bounds_pen.bounds
    width = xMax - xMin
    height = yMax - yMin

    # Get advance width
    hmtx = font["hmtx"]
    advance, lsb = hmtx.metrics.get(gname, (width, 0))

    # Draw new V: left stroke vertical, right stroke at target_right_angle
    # Left stroke: from (xMin, yMin) to (xMin, yMax) - vertical
    # Right stroke: from (xMax, yMin) to (xMax - height * tan(angle), yMax)
    # But we need to match the original stroke weight...

    # Actually, let's use a more robust approach: modify the existing points
    # by applying a shear transform to each stroke region

    # Classify each point as left, right, or middle (serifs/crossbar)
    left_points = set()
    right_points = set()

    # Use the main stroke segments to define regions
    left_x1, left_y1, left_x2, left_y2 = left_main[0], left_main[1], left_main[2], left_main[3]
    right_x1, right_y1, right_x2, right_y2 = right_main[0], right_main[1], right_main[2], right_main[3]

    # For each point in the glyph, determine which stroke it belongs to
    for contour in glyph.contours:
        for i, pt in enumerate(contour.points):
            # Distance to left stroke line
            # Line equation: (y - y1) = m * (x - x1) where m = dy/dx
            left_dx = left_x2 - left_x1
            left_dy = left_y2 - left_y1
            right_dx = right_x2 - right_x1
            right_dy = right_y2 - right_y1

            # Distance from point to left line
            if abs(left_dx) > 0.001:
                left_m = left_dy / left_dx
                left_dist = abs(pt.y - left_y1 - left_m * (pt.x - left_x1)) / math.hypot(1, left_m)
            else:
                left_dist = abs(pt.x - left_x1)

            if abs(right_dx) > 0.001:
                right_m = right_dy / right_dx
                right_dist = abs(pt.y - right_y1 - right_m * (pt.x - right_x1)) / math.hypot(1, right_m)
            else:
                right_dist = abs(pt.x - right_x1)

            # Assign to closest stroke if close enough
            threshold = width * 0.15
            if left_dist < threshold and left_dist < right_dist:
                left_points.add((contour, i))
            elif right_dist < threshold and right_dist < left_dist:
                right_points.add((contour, i))

    # Now rebuild glyph with transformed points
    for contour in glyph.contours:
        pen.moveTo((contour.points[0].x, contour.points[0].y))
        for i in range(1, len(contour.points)):
            pt = contour.points[i]
            x, y = pt.x, pt.y
            if (contour, i) in left_points:
                # Make vertical: x = left_x1 (or average x of left stroke)
                x = (left_x1 + left_x2) / 2
            elif (contour, i) in right_points:
                # Apply shear to achieve target angle
                # Current angle -> target angle
                # Shear factor: tan(target) - tan(current)
                curr_angle = right_angle
                targ_angle = target_right_angle
                shear = math.tan(math.radians(targ_angle)) - math.tan(math.radians(curr_angle))
                # Apply shear relative to bottom of stroke
                y_ref = min(right_y1, right_y2)
                x = x + shear * (y - y_ref)
            pen.lineTo((x, y))
        pen.closePath()

    new_glyph = pen.glyph()
    glyf.glyphs[gname] = new_glyph

    # Update hmtx - keep same advance width, update LSB to match new xMin
    bounds_pen2 = BoundsPen(glyf.glyphs)
    new_glyph.draw(bounds_pen2)
    new_xMin, _, _, _ = bounds_pen2.bounds
    hmtx.metrics[gname] = (advance, new_xMin)

    return gname, right_angle, target_right_angle


def build(source_file: str, style: str, out_path: str, extra_angle: float = EXTRA_ANGLE, family: Optional[Family] = None) -> Tuple[str, float, float]:
    src_path = resolve_source(source_file, family)
    log.info("Building %s (%s) from %s", family.new_family if family else "font", style, src_path)

    font = TTFont(src_path)

    # Ensure we have a TrueType (glyf) font for editing
    ensure_truetype(font)

    # Modify the V glyph
    gname, old_deg, new_deg = modify_v_glyph(font, extra_angle)

    # Rename the font family
    new_family_name = family.new_family if family else "SlashV"
    rename_font(font, new_family_name, style)

    # Clean up tables that may be invalid after glyph changes
    for tag in ("hdmx", "LTSH", "VDMX"):
        if tag in font:
            log.debug("Removing outdated metrics table %r (it no longer matches).", tag)
            del font[tag]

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
        style, old_deg, new_deg,
    )
    return gname, old_deg, new_deg


def rename_font(font: TTFont, new_family: str, style: str) -> None:
    """Update name table for the new family/style."""
    name_table = font["name"]
    # Remove existing name records for family, subfamily, full, postscript
    # We'll rebuild the essential ones
    new_records = []

    # Platform IDs: 3 = Windows, 1 = Mac
    # Encoding IDs: 1 = Unicode (Windows), 0 = Roman (Mac)
    # Language IDs: 0x0409 = English (Windows), 0 = English (Mac)

    # Family name (nameID 1)
    new_records.append((1, 3, 1, 0x0409, new_family))
    new_records.append((1, 1, 0, 0, new_family))

    # Subfamily name (nameID 2)
    new_records.append((2, 3, 1, 0x0409, style))
    new_records.append((2, 1, 0, 0, style))

    # Full name (nameID 4)
    full_name = f"{new_family} {style}"
    new_records.append((4, 3, 1, 0x0409, full_name))
    new_records.append((4, 1, 0, 0, full_name))

    # PostScript name (nameID 6) - no spaces
    ps_name = f"{new_family.replace(' ', '')}-{style.replace(' ', '')}"
    new_records.append((6, 3, 1, 0x0409, ps_name))
    new_records.append((6, 1, 0, 0, ps_name))

    # Preferred Family (nameID 16)
    new_records.append((16, 3, 1, 0x0409, new_family))
    new_records.append((16, 1, 0, 0, new_family))

    # Preferred Subfamily (nameID 17)
    new_records.append((17, 3, 1, 0x0409, style))
    new_records.append((17, 1, 0, 0, style))

    # Clear and rebuild
    name_table.names = []
    for nameID, platformID, platEncID, langID, string in new_records:
        name_table.setName(string, nameID, platformID, platEncID, langID)

    # Update font revision
    head = font["head"]
    head.fontRevision = round(head.fontRevision + 0.001, 3)

    log.debug("Renamed font to family=%r, style=%r, PS=%r", new_family, style, ps_name)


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

    # Validate required source fonts before starting
    missing = validate_source_fonts(keys)
    if missing:
        log.error("Missing required source font files:")
        for m in missing:
            log.error(m)
        log.error("")
        log.error("Please add the missing files and run again.")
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
    return 0


if __name__ == "__main__":
    sys.exit(main())