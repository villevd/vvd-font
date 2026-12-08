# Interactive HTML font specimen
- **Agent:** claude (Opus 5.5)
- **Asked at:** 2026-12-07 19:21
- **Finished at:** 2026-12-07 19:35

## Asked
Add `--specimen` to `make_font.py`: write an interactive `specimen.html` beside the generated fonts (live text, size slider, style toggles, samples showing the V).

## Plan
- [x] generator, template and flag
- [x] tests
- [x] both READMEs and changelog line
- [x] browser check; Autobots commits and delivers

## Decisions
- The page lists only fonts built in the current run, so a failed style never shows a stale file.
- One CSS family per file, so the browser never synthesizes bold or italic.
- Style, size and text are kept in the URL hash.
- `run.bat` is unchanged and no `specimen.html` is committed: the flag is opt-in.

## Files touched
- `scripts/specimen.py`, `scripts/specimen_template.html`, `scripts/test_specimen.py`
- `scripts/make_font.py`, `README.md`, `README.en.md`, `CHANGELOG.md`

## Changelog line
`make_font.py --specimen` creates an interactive page to try the generated fonts: your own text, size and style.

## Retro
- **Duration:** about 14 minutes
- **Verified how:** `python -m unittest discover -s scripts`; headless Edge screenshots (desktop light and dark, 375 px dark), with scripted control changes
- **Wasted time on:** flaky tool: writing scratch files outside the worktree was denied
- **Faster next time:** put scratch files in `tmp/` from the start
- **Perfect?** yes
- **Follow-up:** none
