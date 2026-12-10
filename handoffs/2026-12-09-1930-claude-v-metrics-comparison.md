# V metrics comparison in console

- **Agent:** claude (Opus 5.5)
- **Asked at:** 2026-12-09 19:30
- **Finished at:** 2026-12-09 19:37

## Asked
After rebuilding the V, print original vs modified advance width, bounding box, contour count and point count.

## Plan
- [x] `glyph_metrics` + `format_metrics_comparison` in `scripts/make_font.py`
- [x] snapshot before edit, log table after `hmtx` update in `rebuild_V`
- [x] changelog line
- [x] built Adventor Regular to a temp path and read the table

## Decisions
- Logged at info level so it shows without `-v`; one aligned line per metric with the delta.
- Composite glyphs counted via `getCoordinates` so the helper never crashes on them.

## Files touched
- `scripts/make_font.py`
- `CHANGELOG.md`

## Changelog line
The build now prints a before/after table of the V's metrics (advance width, bounding box, contours, points).

## Retro
- **Duration:** 7 min
- **Verified how:** ran `build()` for Adventor Regular into `tmp/`: advance 702 -> 615, bbox (10,0,692,739) -> (76,0,605,739), 1 contour, 7 points.
- **Wasted time on:** nothing
- **Faster next time:** n/a
- **Perfect?** yes; AvantGarde faces not run (source fonts not in repo).
- **Follow-up:** none
