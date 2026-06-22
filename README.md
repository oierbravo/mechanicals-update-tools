# mechanicals-update-tools

Heuristic porting-impact assessor for NeoForge Minecraft mods moving from **1.21.1 → 26.1**.

Regex-scans a mod's source/resources/build files for API surfaces the per-drop porting primers flag as changed, renamed, or removed, then writes a Markdown `PORTING_REPORT.md` per repo: detected versions, a severity summary table, an effort estimate, and per-rule `file:line` detail linked to the right primer section.

> Effort map, not a compiler. Matches can include comments/strings and names that are fine to keep. Compile against 26.1 for ground truth.

## Disclaimer

This code was written with AI assistance. Review before relying on its output.

## Run it (no install)

```bash
curl -fsSL https://raw.githubusercontent.com/oierbravo/mechanicals-update-tools/main/generate-report.py | python3 - /path/to/mod
```

Args after `python3 -` pass straight to the script. Nothing is installed; the report lands at `/path/to/mod/PORTING_REPORT.md`.

Scan several mods at once:

```bash
curl -fsSL https://raw.githubusercontent.com/oierbravo/mechanicals-update-tools/main/generate-report.py | python3 - /path/to/mod1 /path/to/mod2
```

Scan every mod under a parent dir (writes an `INDEX.md` too):

```bash
curl -fsSL https://raw.githubusercontent.com/oierbravo/mechanicals-update-tools/main/generate-report.py | python3 - --batch /path/to/mods-parent
```

## Or clone

```bash
python3 generate-report.py /path/to/mod
```

Requires Python 3.8+. Stdlib only — no dependencies.

## Options

| Flag | Default | What |
|------|---------|------|
| `--batch DIR` | — | Scan every repo-like subdirectory of `DIR`. |
| `--out DIR` | `<repo>/PORTING_REPORT.md` | Write reports here (also `INDEX.md` in batch mode). |
| `--max-hits N` | `25` | Max detail lines/files per rule. |
| `--quiet` | — | Less console output. |
