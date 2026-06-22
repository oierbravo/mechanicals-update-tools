# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A single-file, stdlib-only Python tool (`generate-report.py`, Python 3.8+) that produces a heuristic **porting-impact report** for NeoForge Minecraft mods migrating from MC **1.21.1 → 26.1**. It regex-scans a mod's source/resources/build files for API surfaces that ChampionAsh5357's per-drop porting primers flag as changed/renamed/removed, then writes a Markdown report per repo.

It is an **effort map, not a compiler**. Regex matching yields false positives (matches in comments/strings, names that are fine to keep). Hit counts mean "how much of this surface the mod touches".

Note: the module docstring refers to `neoforge_port_assess.py`, but the actual file is `generate-report.py`.

## Commands

No build, no deps, no tests. Run directly:

```bash
# one or more mod repos explicitly -> writes <repo>/PORTING_REPORT.md each
python generate-report.py /path/to/mod1 /path/to/mod2

# scan every repo-like immediate subdirectory of a parent dir
python generate-report.py --batch /path/to/mods-parent

# redirect output (also writes INDEX.md in batch mode)
python generate-report.py --batch ~/mods --out ~/port-reports

# cap detail lines/files per rule (default 25); quieter console
python generate-report.py /path/to/mod --max-hits 50 --quiet
```

A directory "looks like a repo" if it contains any of: `settings.gradle(.kts)`, `build.gradle(.kts)`, `.git`, `gradle.properties`.

## Architecture

Linear pipeline in one file: `resolve_repos` → per repo `detect_build_config` + `scan_repo` → `effort_score` → `render_report`; batch runs also emit `render_index`.

- **`Rule` dataclass + `RULES` list** — the heart of the tool. Each rule = one documented API change, tagged with `severity` (high/medium/low/info), the `drop` that introduced it (1.21.2, 1.21.4, 1.21.5, 1.21.6, 1.21.11, 26.1), a primer link, `why`/`action` prose, OR'd regex `patterns`, and the file `exts` it scans. `volume=True` rules report top files by count instead of every line (for widespread mechanical changes like `ResourceLocation`). All rules are pre-compiled once at import via the `for _r in RULES` loop.
- **Extension groups** (`EXT_JAVA`, `EXT_JSON`, `EXT_SHADER`, `EXT_BUILD`) decide which files each rule touches. `scan_repo` inverts rules into a `by_ext` map so each file is read once and matched only against rules for its extension.
- **`SEVERITY`** maps each level to `(sort_rank, effort_weight)`. `effort_score` sums `weight × affected-file-count` per rule (+1 bump for high-volume surfaces over 50 hits) and bands the total: Small <10, Medium <30, Large <70, else Very Large.
- **`detect_build_config`** parses `gradle.properties` (via `PROP_KEYS` alias map), Java toolchain/compat from `build.gradle(.kts)`, and the metadata file flavor (`neoforge.mods.toml` vs legacy `mods.toml`). Flags Java toolchain ≠ 25 since 26.1 requires Java 25.
- **`SKIP_DIRS`** are never walked (build/, .git, .gradle, run/, etc.).

## Extending

To track a new API change: add a `Rule` to `RULES` (it auto-compiles at import). Set `exts` to the right extension group, write tight `patterns`, choose `severity` deliberately (it drives both sort order and the effort score), and set `volume=True` for high-frequency mechanical renames so the report summarizes by file instead of dumping every line. Keep the tool stdlib-only.
