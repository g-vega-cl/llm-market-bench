#!/usr/bin/env python3
"""Deterministic /ship preflight and Green/Red blast-radius router."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
ENGINE_DIR = REPO_ROOT / "apps" / "engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from gate_policies import evaluate_file_edit  # noqa: E402

HIGH_RISK_PREFIXES = (
    "db/migrations/",
    "apps/engine/execution/",
    "apps/engine/trading/",
    "apps/engine/autoresearch/",
    "packages/config/",
    "apps/web/src/routes/",
    ".github/workflows/",
)
MINIPC_DEPLOY_PREFIXES = (
    "db/migrations/",
    "apps/free_llm_proxy/",
    "apps/engine/trading/",
    "apps/engine/execution/",
    "apps/engine/core/llm/",
    "docker/archive/",
)
RSYNC_DEPLOY_PREFIXES = (
    "apps/engine/",
    "apps/free_llm_proxy/",
    "docker/archive/",
    "packages/config/",
)
DOCS_ONLY_PREFIXES = ("wiki/", ".agents/", ".pi/", ".grok/", "specs/")


def _is_test_or_doc_path(path: str) -> bool:
    lower = path.lower()
    name = Path(path).name.lower()
    return (
        lower.endswith(".md")
        or path.startswith(DOCS_ONLY_PREFIXES)
        or "/tests/" in f"/{path}"
        or "/test/" in f"/{path}"
        or name.startswith("test_")
        or ".test." in name
        or ".spec." in name
    )


def classify_blast_radius(
    paths: list[str], redline_paths: list[str]
) -> tuple[str, list[str]]:
    """Classify changed paths into 'green' (low blast radius) or 'red' (mandatory human review)."""
    reasons: list[str] = []
    if redline_paths:
        reasons.append(f"red-line paths ({len(redline_paths)})")

    risky = [p for p in paths if p.startswith(HIGH_RISK_PREFIXES)]
    if risky:
        prefixes = sorted({"/".join(p.split("/")[:2]) for p in risky})
        reasons.append(f"high-risk areas ({', '.join(prefixes)})")

    prod_files = [p for p in paths if not _is_test_or_doc_path(p)]
    if len(prod_files) > 2:
        reasons.append(f"{len(prod_files)} production files (>2)")

    if reasons:
        return "red", reasons
    return "green", ["low-risk isolated scope"]


def needs_minipc_deploy(paths: list[str]) -> tuple[bool, list[str]]:
    """Return whether MiniPC deploy_secondary.sh is required and which paths triggered it."""
    triggers = [p for p in paths if p.startswith(MINIPC_DEPLOY_PREFIXES)]
    return bool(triggers), triggers


def needs_postgrest_probe(paths: list[str]) -> bool:
    """Return True when SQL migrations require PostgREST PGRST205 parity verification."""
    return any(p.startswith("db/migrations/") and p.endswith(".sql") for p in paths)


def detect_dirty_rsync_collisions(unstaged_paths: list[str]) -> list[str]:
    """Identify unstaged/untracked paths that deploy_secondary.sh would rsync accidentally."""
    return sorted(p for p in unstaged_paths if p.startswith(RSYNC_DEPLOY_PREFIXES))


def recommend_verify_command(paths: list[str]) -> str:
    """Choose the tightest verify.sh target matching the changed files."""
    if not paths:
        return "./.agents/skills/verify/scripts/verify.sh --fast"
    has_migration = any(p.startswith("db/migrations/") for p in paths)
    has_engine = any(
        p.startswith(("apps/engine/", "apps/free_llm_proxy/", "packages/config/"))
        for p in paths
    )
    has_web = any(
        p.startswith(("apps/web/", "packages/ui-design-system/")) for p in paths
    )
    only_docs = all(
        p.endswith(".md") or p.startswith(DOCS_ONLY_PREFIXES) for p in paths
    )
    if only_docs:
        return "./.agents/skills/verify/scripts/verify.sh --fast"
    if has_migration or (has_engine and has_web):
        return "./.agents/skills/verify/scripts/verify.sh"
    if has_engine:
        return "./.agents/skills/verify/scripts/verify.sh --engine"
    if has_web:
        return "./.agents/skills/verify/scripts/verify.sh --web"
    return "./.agents/skills/verify/scripts/verify.sh --fast"


def _git(cwd: Path, *args: str) -> tuple[bool, str]:
    res = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0, res.stdout.strip()


def _parse_porcelain(porcelain: str) -> tuple[list[str], list[str]]:
    staged: list[str] = []
    unstaged: list[str] = []
    for raw in porcelain.splitlines():
        if len(raw) < 4:
            continue
        x, y = raw[0], raw[1]
        path = raw[3:].split(" -> ")[-1].strip()
        if x not in (" ", "?"):
            staged.append(path)
        if y != " " or x == "?":
            unstaged.append(path)
    return sorted(set(staged)), sorted(set(unstaged))


def inspect_repo(cwd: Path, base_ref: str = "origin/main") -> dict[str, Any]:
    """Collect deterministic /ship preflight facts for a checkout or worktree."""
    _, branch = _git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    ok_div, div_raw = _git(
        cwd, "rev-list", "--left-right", "--count", f"{base_ref}...HEAD"
    )
    behind, ahead = (0, 0)
    if ok_div and len(div_raw.split()) == 2:
        behind, ahead = (int(tok) for tok in div_raw.split())

    _, porcelain = _git(cwd, "status", "--porcelain")
    staged, unstaged = _parse_porcelain(porcelain)

    ok_committed, committed_raw = _git(cwd, "diff", "--name-only", f"{base_ref}...HEAD")
    committed = (
        [line.strip() for line in committed_raw.splitlines() if line.strip()]
        if ok_committed
        else []
    )

    ship_paths = sorted(set(committed) | set(staged))
    if not ship_paths:
        ship_paths = sorted(set(unstaged))

    redline_paths = [p for p in ship_paths if evaluate_file_edit(p)[0] != "allow"]
    lane, lane_reasons = classify_blast_radius(ship_paths, redline_paths)
    minipc_needed, minipc_triggers = needs_minipc_deploy(ship_paths)
    postgrest_probe = needs_postgrest_probe(ship_paths)
    dirty_collisions = detect_dirty_rsync_collisions(unstaged) if minipc_needed else []
    verify_cmd = recommend_verify_command(ship_paths)

    return {
        "branch": branch or "unknown",
        "base_ref": base_ref,
        "behind_base": behind,
        "ahead_base": ahead,
        "staged": staged,
        "unstaged": unstaged,
        "committed_since_base": committed,
        "ship_paths": ship_paths,
        "redline_paths": redline_paths,
        "blast_radius": lane,
        "blast_radius_reasons": lane_reasons,
        "verify_command": verify_cmd,
        "needs_minipc_deploy": minipc_needed,
        "minipc_triggers": minipc_triggers,
        "needs_postgrest_probe": postgrest_probe,
        "dirty_rsync_collisions": dirty_collisions,
    }


def format_report(info: dict[str, Any]) -> str:
    """Format a compact multi-line human summary for /ship."""
    lane_label = (
        f"{info['blast_radius'].upper()} ({'; '.join(info['blast_radius_reasons'])})"
    )
    redline_str = ", ".join(info["redline_paths"]) if info["redline_paths"] else "none"
    minipc_str = (
        f"REQUIRED ({len(info['minipc_triggers'])} path(s))"
        if info["needs_minipc_deploy"]
        else "skip (not affected)"
    )
    lines = [
        f"Branch:   {info['branch']} (behind {info['base_ref']}: {info['behind_base']}, ahead: {info['ahead_base']})",
        f"Scope:    {len(info['ship_paths'])} ship path(s) | staged: {len(info['staged'])} | unstaged: {len(info['unstaged'])}",
        f"Lane:     {lane_label}",
        f"Red-Line: {redline_str}",
        f"Verify:   {info['verify_command']}",
        f"MiniPC:   {minipc_str} | PostgREST probe: {'yes' if info['needs_postgrest_probe'] else 'no'}",
    ]
    if info["dirty_rsync_collisions"]:
        lines.append(
            f"WARN:     Dirty rsync paths on checkout: {', '.join(info['dirty_rsync_collisions'])}"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Deterministic /ship preflight and blast-radius classifier."
    )
    parser.add_argument(
        "--cwd", type=Path, default=Path.cwd(), help="Repository or worktree directory"
    )
    parser.add_argument(
        "--base", default="origin/main", help="Base ref to compare against"
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    info = inspect_repo(args.cwd.resolve(), base_ref=args.base)
    if args.json:
        print(json.dumps(info, indent=2))
    else:
        print(format_report(info))


if __name__ == "__main__":
    main()
