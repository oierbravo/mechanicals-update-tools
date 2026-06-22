#!/usr/bin/env python3
"""
neoforge_port_assess.py

Heuristic porting-impact assessor for NeoForge mods moving from
Minecraft 1.21.1 to 26.1.

It greps a mod's source / resources / build files for the API surfaces that
ChampionAsh5357's per-drop porting primers flag as changed, renamed, or
removed across 1.21.2 -> 26.1, then writes a Markdown report per repo:

  - detected current MC / NeoForge / Java versions
  - a summary table (severity, rule, hit count, target drop, primer link)
  - a rough effort estimate
  - per-rule file:line detail (capped), each linked to its primer section

This is an EFFORT MAP, not a compiler. Regex matching produces false
positives (matches in comments/strings, names that are fine to keep, etc.).
Treat hit counts as "how much of this surface the mod touches", and use the
linked primer section to decide what each occurrence actually needs.

Stdlib only. Python 3.8+.

Usage:
    # one or more repos explicitly
    python neoforge_port_assess.py /path/to/mod1 /path/to/mod2

    # scan every immediate subdirectory that looks like a repo
    python neoforge_port_assess.py --batch /path/to/mods-parent

    # choose where reports go (default: <repo>/PORTING_REPORT.md)
    python neoforge_port_assess.py --batch ~/mods --out ~/port-reports
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PRIMER_BASE = "https://github.com/neoforged/.github/blob/main/primers"
RELEASE_26_1 = "https://neoforged.net/news/26.1release/"

# Severity -> (rank for sorting, effort weight per distinct rule-hit-file)
SEVERITY = {
    "high": (0, 5),
    "medium": (1, 2),
    "low": (2, 1),
    "info": (3, 0),
}

# Extension groups a rule can target.
EXT_JAVA = {".java"}
EXT_JSON = {".json", ".mcmeta"}
EXT_SHADER = {".json", ".glsl", ".fsh", ".vsh"}
EXT_BUILD = {".gradle", ".kts", ".properties", ".toml"}

# Directories never worth scanning.
SKIP_DIRS = {
    ".git", ".gradle", ".idea", "build", "out", "run", "runs", "logs",
    "node_modules", ".github", "bin", ".settings",
}


@dataclass
class Rule:
    id: str
    title: str
    severity: str          # high | medium | low | info
    drop: str              # which MC drop introduces the change
    primer_path: str       # appended to PRIMER_BASE, or full URL if startswith http
    why: str               # one-line description of the change
    action: str            # what the modder should do
    patterns: List[str]    # regexes (OR'd)
    exts: set              # file extensions this rule scans
    volume: bool = False   # if True: report top files by count, not every line
    _compiled: List[re.Pattern] = field(default_factory=list, repr=False)

    def compile(self) -> "Rule":
        self._compiled = [re.compile(p) for p in self.patterns]
        return self

    @property
    def primer_url(self) -> str:
        if self.primer_path.startswith("http"):
            return self.primer_path
        return f"{PRIMER_BASE}/{self.primer_path}"

    def search_line(self, line: str) -> bool:
        return any(rx.search(line) for rx in self._compiled)


# ---------------------------------------------------------------------------
# Rule set: 1.21.2 -> 26.1, keyed to the primer that documents each change.
# ---------------------------------------------------------------------------
RULES: List[Rule] = [
    # ---- 1.21.2 ----
    Rule(
        id="ingredient_json_syntax",
        title="Recipe / ingredient JSON syntax",
        severity="medium", drop="1.21.2", primer_path="1.21.2/index.md",
        why="Ingredients moved to the HolderSet format; the neoforge compound "
            "ingredient type key changed.",
        action="Update recipe JSONs to the new holder-set ingredient form "
                "(\"#tag\" / \"item\") and `neoforge:ingredient_type`.",
        patterns=[
            r'"type"\s*:\s*"neoforge:compound"',
            r'\{\s*"tag"\s*:',
            r'\{\s*"item"\s*:',
        ],
        exts=EXT_JSON,
    ),
    Rule(
        id="equippable",
        title="Equippable became a data component",
        severity="medium", drop="1.21.2", primer_path="1.21.2/index.md",
        why="`Equippable` is no longer an interface; it is a data component "
            "built via Equippable#builder.",
        action="Replace Equippable interface implementations with the "
                "EQUIPPABLE data component.",
        patterns=[r"\bEquippable\b"],
        exts=EXT_JAVA,
    ),
    Rule(
        id="shader_samplers",
        title="Post/shader sampler renames",
        severity="low", drop="1.21.2", primer_path="1.21.2/index.md",
        why="DiffuseSampler / DiffuseDepthSampler renamed to "
            "InSampler / MainSampler / MainDepthSampler; post chains reworked.",
        action="Rename samplers and migrate post-effect JSON to PostChainConfig.",
        patterns=[r"\bDiffuseSampler\b", r"\bDiffuseDepthSampler\b"],
        exts=EXT_SHADER,
    ),

    # ---- 1.21.4 ----
    Rule(
        id="client_items",
        title="Item models -> Client Items",
        severity="medium", drop="1.21.4", primer_path="1.21.4/index.md",
        why="Item render definition moved to assets/<ns>/items/<path>.json "
            "(Client Items), separate from models/item.",
        action="Move item model linkage to the new items/ client-item JSONs; "
                "update item-model datagen.",
        patterns=[r'"parent"\s*:', r'"layer0"\s*:'],
        exts=EXT_JSON,
        volume=True,
    ),

    # ---- 1.21.5 ----
    Rule(
        id="tool_armor_classes",
        title="SwordItem / DiggerItem / ArmorItem removed",
        severity="high", drop="1.21.5", primer_path="1.21.5/index.md",
        why="Hardcoded tool/weapon/armor base classes were removed; behavior "
            "moved to WEAPON / TOOL / ARMOR / BLOCKS_ATTACKS data components.",
        action="Drop the base-class subclassing; set ATTRIBUTE_MODIFIERS, "
                "MAX_DAMAGE, ENCHANTABLE, and the relevant component instead.",
        patterns=[
            r"\b(SwordItem|DiggerItem|PickaxeItem|AxeItem|ShovelItem|"
            r"HoeItem|ArmorItem|TieredItem)\b",
        ],
        exts=EXT_JAVA,
    ),
    Rule(
        id="block_entity_removal",
        title="BlockEntity removal logic split",
        severity="medium", drop="1.21.5", primer_path="1.21.5/index.md",
        why="onRemove removal logic split into "
            "preRemoveSideEffects / affectNeighborsAfterRemoval.",
        action="Move drop logic to preRemoveSideEffects and neighbor updates "
                "to affectNeighborsAfterRemoval.",
        patterns=[r"\bonRemove\s*\("],
        exts=EXT_JAVA,
    ),
    Rule(
        id="dist_executor",
        title="Dist / sourceset split (client vs common)",
        severity="low", drop="1.21.5", primer_path="1.21.5/index.md",
        why="NeoForge split common/client sourcesets; some classes moved "
            "packages and client-only refs in common code break.",
        action="Confirm client-only references live in client sourcesets; "
                "review DistExecutor / @OnlyIn usage.",
        patterns=[r"\bDistExecutor\b", r"@OnlyIn\b"],
        exts=EXT_JAVA,
    ),

    # ---- 1.21.6 ----
    Rule(
        id="gui_rewrite",
        title="GUI rendering rewrite (prepare/render)",
        severity="medium", drop="1.21.6", primer_path="1.21.6/index.md",
        why="GUI rendering was split into 'prepare' and 'render' phases; "
            "blit/screen rendering call sites are affected.",
        action="Review Screen subclasses and blit/render calls against the "
                "new two-phase GUI pipeline.",
        patterns=[r"\bblit\s*\(", r"\bextends\s+Screen\b",
                  r"\bextends\s+AbstractContainerScreen\b"],
        exts=EXT_JAVA,
        volume=True,
    ),

    # ---- 1.21.11 ----
    Rule(
        id="resourcelocation_rename",
        title="ResourceLocation -> Identifier",
        severity="high", drop="1.21.11", primer_path="1.21.11/index.md",
        why="ResourceLocation was renamed to Identifier across method names, "
            "params, and classes. Mechanical but widespread.",
        action="Find-and-replace ResourceLocation -> Identifier and fix imports.",
        patterns=[r"\bResourceLocation\b"],
        exts=EXT_JAVA,
        volume=True,
    ),
    Rule(
        id="critereon_rename",
        title="advancements.critereon -> criterion",
        severity="medium", drop="1.21.11", primer_path="1.21.11/index.md",
        why="net.minecraft.advancements.critereon was renamed to .criterion.",
        action="Update imports from advancements.critereon to "
                "advancements.criterion.",
        patterns=[r"net\.minecraft\.advancements\.critereon"],
        exts=EXT_JAVA,
    ),
    Rule(
        id="util_move",
        title="Util / utility class moves",
        severity="low", drop="1.21.11", primer_path="1.21.11/index.md",
        why="Several utility classes (incl. Util) moved to net.minecraft.util.",
        action="Re-import moved utility classes per the primer's rename list.",
        patterns=[r"\bimport\s+net\.minecraft\.Util\b"],
        exts=EXT_JAVA,
    ),

    # ---- 26.1 ----
    Rule(
        id="jspecify_nullability",
        title="javax.annotation.Nullable -> JSpecify",
        severity="high", drop="26.1", primer_path="26.1/index.md",
        why="MC/NeoForge switched to JSpecify nullability annotations and "
            "@NullMarked packages.",
        action="Migrate javax.annotation.Nullable/Nonnull to "
                "org.jspecify.annotations.Nullable and review non-null "
                "assumptions.",
        patterns=[r"javax\.annotation\.(Nullable|Nonnull)",
                  r"\bedu\.umd\.cs\.findbugs\.annotations\b"],
        exts=EXT_JAVA,
    ),
    Rule(
        id="block_tint_source",
        title="BlockColor -> BlockTintSource",
        severity="medium", drop="26.1", primer_path="26.1/index.md",
        why="BlockColor was fully replaced by BlockTintSource; tint registry "
            "and indexing changed.",
        action="Replace BlockColor implementations with BlockTintSource and "
                "register via BlockColors with tint-source lists.",
        patterns=[r"\bBlockColor\b", r"\bBlockColors\b",
                  r"\bItemColor\b", r"\bItemColors\b"],
        exts=EXT_JAVA,
    ),
    Rule(
        id="renderers_removed",
        title="BlockRenderDispatcher / ItemRenderer removed",
        severity="high", drop="26.1", primer_path="26.1/index.md",
        why="Block/item models now go through their own submission pipeline; "
            "BlockRenderDispatcher and ItemRenderer were removed.",
        action="Migrate to the feature-submission render pipeline / "
                "BuiltInBlockModels; remove direct dispatcher/renderer calls.",
        patterns=[r"\bBlockRenderDispatcher\b", r"\bItemRenderer\b"],
        exts=EXT_JAVA,
    ),
    Rule(
        id="gui_render_state",
        title="GuiRenderState submit* -> add*",
        severity="low", drop="26.1", primer_path="26.1/index.md",
        why="GuiRenderState#submit* methods were renamed to add*.",
        action="Rename submit* GUI render-state calls to add*.",
        patterns=[r"\bGuiRenderState\b", r"\.submit[A-Z]\w*\s*\("],
        exts=EXT_JAVA,
    ),
    Rule(
        id="special_model_renderers",
        title="SpecialModelRenderers reshuffled",
        severity="low", drop="26.1", primer_path="26.1/index.md",
        why="Special model renderers gained $Unbaked variants and "
            "SpecialModelRenderers#createBlockRenderers moved to "
            "BuiltInBlockModels#createBlockModels (not 1:1).",
        action="Update custom special model renderers to the new "
                "Unbaked/BuiltInBlockModels structure.",
        patterns=[r"\bSpecialModelRenderers\b",
                  r"\bSpecialModelRenderer\b"],
        exts=EXT_JAVA,
    ),
]

for _r in RULES:
    _r.compile()


# ---------------------------------------------------------------------------
# Build-config detection
# ---------------------------------------------------------------------------
PROP_KEYS = {
    "minecraft_version": ["minecraft_version", "mc_version"],
    "neoforge_version": ["neo_version", "neoforge_version", "neoforge"],
    "loader_range": ["loader_version_range", "neo_version_range",
                     "neoforge_version_range"],
    "mod_version": ["mod_version", "version"],
    "parchment": ["parchment_minecraft", "parchment_minecraft_version"],
}
JAVA_TOOLCHAIN_RX = re.compile(r"JavaLanguageVersion\.of\(\s*(\d+)\s*\)")
JAVA_COMPAT_RX = re.compile(
    r"(?:source|target)Compatibility\s*=?\s*['\"]?(?:JavaVersion\.VERSION_)?(\d+)")


def detect_build_config(repo: Path) -> Dict[str, str]:
    cfg: Dict[str, str] = {}

    gp = repo / "gradle.properties"
    if gp.is_file():
        for raw in _read_lines(gp):
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key, val = key.strip().lower(), val.strip()
            for canonical, aliases in PROP_KEYS.items():
                if key in aliases and canonical not in cfg:
                    cfg[canonical] = val

    java_versions = set()
    for name in ("build.gradle", "build.gradle.kts"):
        bg = repo / name
        if bg.is_file():
            text = "\n".join(_read_lines(bg))
            java_versions.update(JAVA_TOOLCHAIN_RX.findall(text))
            java_versions.update(JAVA_COMPAT_RX.findall(text))
    if java_versions:
        cfg["java_toolchain"] = ", ".join(sorted(java_versions, key=int))

    # metadata file flavor
    if (repo / "src/main/resources/META-INF/neoforge.mods.toml").is_file():
        cfg["mods_metadata"] = "neoforge.mods.toml"
    elif (repo / "src/main/resources/META-INF/mods.toml").is_file():
        cfg["mods_metadata"] = "mods.toml (legacy - rename to neoforge.mods.toml)"

    return cfg


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------
def _read_lines(path: Path) -> List[str]:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    except (OSError, UnicodeError):
        return []


def iter_files(repo: Path):
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fname in files:
            yield Path(root) / fname


# hit = (relpath, lineno, text)
Hit = Tuple[str, int, str]


def scan_repo(repo: Path) -> Dict[str, List[Hit]]:
    results: Dict[str, List[Hit]] = {r.id: [] for r in RULES}
    # group rules by extension to read each file once
    by_ext: Dict[str, List[Rule]] = {}
    for rule in RULES:
        for ext in rule.exts:
            by_ext.setdefault(ext, []).append(rule)

    for path in iter_files(repo):
        ext = path.suffix.lower()
        # gradle.properties has no informative suffix beyond .properties
        rules_here = by_ext.get(ext, [])
        if not rules_here:
            continue
        lines = _read_lines(path)
        if not lines:
            continue
        rel = str(path.relative_to(repo))
        for i, line in enumerate(lines, 1):
            for rule in rules_here:
                if rule.search_line(line):
                    results[rule.id].append((rel, i, line.strip()))
    return results


def effort_score(results: Dict[str, List[Hit]]) -> Tuple[int, str]:
    score = 0
    for rule in RULES:
        hits = results[rule.id]
        if not hits:
            continue
        _, weight = SEVERITY[rule.severity]
        files = len({h[0] for h in hits})
        # weight per affected file, with a small bump for high-volume surfaces
        score += weight * files
        if rule.volume and len(hits) > 50:
            score += weight
    if score == 0:
        band = "None detected"
    elif score < 10:
        band = "Small"
    elif score < 30:
        band = "Medium"
    elif score < 70:
        band = "Large"
    else:
        band = "Very Large"
    return score, band


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def render_report(repo: Path, cfg: Dict[str, str],
                  results: Dict[str, List[Hit]], max_hits: int) -> str:
    out: List[str] = []
    total_hits = sum(len(v) for v in results.values())
    score, band = effort_score(results)

    out.append(f"# NeoForge porting report - `{repo.name}`")
    out.append("")
    out.append(f"_1.21.1 -> 26.1 - generated {datetime.now():%Y-%m-%d %H:%M}_")
    out.append("")
    out.append(f"**Estimated effort: {band}** (heuristic score {score}, "
               f"{total_hits} total matches)")
    out.append("")
    out.append("> Heuristic impact map, not a compiler. Matches can include "
               "comments/strings and names that are fine to keep. Compile "
               "against 26.1 for ground truth; use this to budget and to find "
               "the right primer section fast.")
    out.append("")

    # Build config
    out.append("## Detected build configuration")
    out.append("")
    if cfg:
        for k in ("minecraft_version", "neoforge_version", "loader_range",
                  "java_toolchain", "mod_version", "parchment",
                  "mods_metadata"):
            if k in cfg:
                out.append(f"- **{k}**: `{cfg[k]}`")
        if cfg.get("java_toolchain") and cfg["java_toolchain"] not in ("25",):
            out.append("- :warning: Java toolchain must move to **25** for 26.1.")
    else:
        out.append("- _Could not detect gradle.properties / build.gradle "
                   "values._")
    out.append("")

    # Summary table
    out.append("## Summary")
    out.append("")
    rows = []
    for rule in RULES:
        hits = results[rule.id]
        if not hits:
            continue
        files = len({h[0] for h in hits})
        rows.append((rule, len(hits), files))
    rows.sort(key=lambda r: (SEVERITY[r[0].severity][0], -r[1]))

    if not rows:
        out.append("No flagged surfaces detected. Still compile against 26.1 "
                   "and skim the [26.1 release notes]("
                   f"{RELEASE_26_1}).")
        out.append("")
    else:
        out.append("| Sev | Change | Hits | Files | Drop | Primer |")
        out.append("|-----|--------|-----:|------:|------|--------|")
        sev_label = {"high": "HIGH", "medium": "med", "low": "low",
                     "info": "info"}
        for rule, nhits, nfiles in rows:
            out.append(
                f"| {sev_label[rule.severity]} | {rule.title} | {nhits} | "
                f"{nfiles} | {rule.drop} | [link]({rule.primer_url}) |")
        out.append("")

    # Detail
    if rows:
        out.append("## Details")
        out.append("")
        for rule, _, _ in rows:
            hits = results[rule.id]
            out.append(f"### [{rule.severity.upper()}] {rule.title} "
                       f"({rule.drop})")
            out.append("")
            out.append(f"{rule.why}")
            out.append("")
            out.append(f"**Action:** {rule.action}  ")
            out.append(f"**Primer:** {rule.primer_url}")
            out.append("")
            if rule.volume:
                # summarize by file count
                per_file: Dict[str, int] = {}
                for rel, _ln, _txt in hits:
                    per_file[rel] = per_file.get(rel, 0) + 1
                top = sorted(per_file.items(), key=lambda x: -x[1])
                out.append(f"{len(hits)} matches across {len(per_file)} files "
                           f"(top files by count):")
                out.append("")
                for rel, cnt in top[:max_hits]:
                    out.append(f"- `{rel}` x{cnt}")
                if len(top) > max_hits:
                    out.append(f"- _... {len(top) - max_hits} more files_")
            else:
                shown = hits[:max_hits]
                for rel, ln, txt in shown:
                    snippet = txt if len(txt) <= 100 else txt[:97] + "..."
                    out.append(f"- `{rel}:{ln}` - {snippet}")
                if len(hits) > max_hits:
                    out.append(f"- _... {len(hits) - max_hits} more matches_")
            out.append("")

    # Reading order
    out.append("## Recommended primer reading order")
    out.append("")
    out.append("Primers are per-drop and cumulative. From 1.21.1, read in "
               "order, skipping any drop with no hits above:")
    out.append("")
    for ver in ("1.21.2", "1.21.4", "1.21.5", "1.21.6", "1.21.11", "26.1"):
        out.append(f"- [{ver}]({PRIMER_BASE}/{ver}/index.md)")
    out.append(f"- [26.1 release notes (NeoForge-side changes)]({RELEASE_26_1})")
    out.append("")

    return "\n".join(out)


def render_index(summaries: List[Tuple[str, int, str, int]]) -> str:
    out = ["# Porting batch index", "",
           f"_Generated {datetime.now():%Y-%m-%d %H:%M}_", "",
           "Repos sorted by estimated effort (largest first).", "",
           "| Repo | Effort | Score | Matches |",
           "|------|--------|------:|--------:|"]
    for name, score, band, hits in sorted(summaries, key=lambda x: -x[1]):
        out.append(f"| {name} | {band} | {score} | {hits} |")
    out.append("")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def looks_like_repo(p: Path) -> bool:
    if not p.is_dir():
        return False
    markers = ("settings.gradle", "settings.gradle.kts", "build.gradle",
               "build.gradle.kts", ".git", "gradle.properties")
    return any((p / m).exists() for m in markers)


def resolve_repos(args) -> List[Path]:
    repos: List[Path] = []
    if args.batch:
        parent = Path(args.batch).expanduser().resolve()
        if not parent.is_dir():
            sys.exit(f"--batch path is not a directory: {parent}")
        for child in sorted(parent.iterdir()):
            if looks_like_repo(child):
                repos.append(child)
        if not repos:
            sys.exit(f"No repo-like subdirectories found under {parent}")
    else:
        for raw in args.repos:
            p = Path(raw).expanduser().resolve()
            if not p.is_dir():
                print(f"skip (not a directory): {p}", file=sys.stderr)
                continue
            repos.append(p)
    return repos


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Assess NeoForge 1.21.1 -> 26.1 porting impact per repo.")
    ap.add_argument("repos", nargs="*", help="One or more repo directories.")
    ap.add_argument("--batch", metavar="DIR",
                    help="Scan every repo-like subdirectory of DIR.")
    ap.add_argument("--out", metavar="DIR",
                    help="Write reports here (default: <repo>/PORTING_REPORT.md). "
                         "An INDEX.md is also written here in batch mode.")
    ap.add_argument("--max-hits", type=int, default=25,
                    help="Max detail lines/files per rule (default 25).")
    ap.add_argument("--quiet", action="store_true",
                    help="Less console output.")
    args = ap.parse_args()

    if not args.repos and not args.batch:
        ap.error("provide repo path(s) or --batch DIR")

    repos = resolve_repos(args)
    out_dir = Path(args.out).expanduser().resolve() if args.out else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    summaries: List[Tuple[str, int, str, int]] = []

    for repo in repos:
        if not args.quiet:
            print(f"scanning {repo} ...", file=sys.stderr)
        cfg = detect_build_config(repo)
        results = scan_repo(repo)
        report = render_report(repo, cfg, results, args.max_hits)

        if out_dir:
            target = out_dir / f"{repo.name}_PORTING_REPORT.md"
        else:
            target = repo / "PORTING_REPORT.md"
        target.write_text(report, encoding="utf-8")

        score, band = effort_score(results)
        total_hits = sum(len(v) for v in results.values())
        summaries.append((repo.name, score, band, total_hits))
        if not args.quiet:
            print(f"  -> {target}  [{band}, score {score}, "
                  f"{total_hits} matches]", file=sys.stderr)

    if args.batch and out_dir and len(summaries) > 1:
        index = render_index(summaries)
        (out_dir / "INDEX.md").write_text(index, encoding="utf-8")
        if not args.quiet:
            print(f"index -> {out_dir / 'INDEX.md'}", file=sys.stderr)
    elif args.batch and len(summaries) > 1 and not out_dir:
        # drop index next to first repo's parent
        index = render_index(summaries)
        parent = Path(args.batch).expanduser().resolve()
        (parent / "PORTING_INDEX.md").write_text(index, encoding="utf-8")
        if not args.quiet:
            print(f"index -> {parent / 'PORTING_INDEX.md'}", file=sys.stderr)


if __name__ == "__main__":
    main()
