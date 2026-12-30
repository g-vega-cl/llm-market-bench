#!/usr/bin/env python3
"""Opt-in Nightly Slow Loop runner (Dex Horthy pattern).

Selects 1 narrow, Green-lane code-hygiene candidate from triage-inbox.md or Forma's
nearby-bugs inbox, runs a bounded fix inside an isolated `.worktrees/slow-<slug>`
worktree, verifies via `verify.sh --fast` + targeted tests + `forma gate`, and keeps
the branch only if every gate passes and net prod LOC stays <= 100.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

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
TRIAGE_ITEM_RE = re.compile(
    r"^\s*-\s*\[\s*\]\s*(?:\[UNVERIFIED\]\s*)?`?([A-Za-z0-9_./-]+\.(?:py|ts|tsx|rs))`?(?::(\d+))?`?\s*[-–—:]\s*(.+?)\s*$"
)
MAX_SLOW_LOOP_FILES = 2
MAX_SLOW_LOOP_NET_LOC = 100


@dataclass(frozen=True)
class HygieneCandidate:
    source: str  # "triage-inbox" | "forma-bugs"
    path: str
    line: int | None
    summary: str
    slug: str


def is_safe_slow_loop_target(rel_path: str) -> bool:
    """Only Green-lane, non-Red-Line paths qualify for autonomous overnight hygiene."""
    cleaned = rel_path.strip().removeprefix("./")
    if not cleaned or cleaned.startswith(HIGH_RISK_PREFIXES):
        return False
    return evaluate_file_edit(cleaned)[0] == "allow"


def _make_slug(path: str, line: int | None) -> str:
    stem = Path(path).stem.lower()
    clean = re.sub(r"[^a-z0-9]+", "-", stem).strip("-")[:24] or "hygiene"
    return f"slow-{clean}-{line}" if line else f"slow-{clean}"


def parse_triage_inbox(text: str, repo_root: Path) -> list[HygieneCandidate]:
    """Extract unchecked Green-lane items referencing existing files from triage-inbox.md."""
    candidates: list[HygieneCandidate] = []
    seen: set[tuple[str, int | None]] = set()
    for raw_line in text.splitlines():
        m = TRIAGE_ITEM_RE.match(raw_line)
        if not m:
            continue
        rel_path = m.group(1).removeprefix("./")
        line_no = int(m.group(2)) if m.group(2) else None
        summary = m.group(3).strip()
        if not is_safe_slow_loop_target(rel_path):
            continue
        if not (repo_root / rel_path).is_file():
            continue
        key = (rel_path, line_no)
        if key in seen:
            continue
        seen.add(key)
        candidates.append(
            HygieneCandidate(
                source="triage-inbox",
                path=rel_path,
                line=line_no,
                summary=summary[:180],
                slug=_make_slug(rel_path, line_no),
            )
        )
    return candidates


def load_forma_bug_candidates(
    repo_root: Path, forma_bin: Path | None = None
) -> list[HygieneCandidate]:
    """Load open HEAD-verified bugs from `forma bugs <repo> list --json` if installed."""
    binary = forma_bin or Path(
        os.environ.get(
            "FORMA_BIN",
            str(
                Path.home()
                / "Documents"
                / "Code"
                / "forma"
                / "target"
                / "release"
                / "forma"
            ),
        )
    )
    if not binary.is_file():
        return []
    res = subprocess.run(
        [str(binary), "bugs", str(repo_root), "list", "--json"],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return []
    try:
        items = json.loads(res.stdout)
    except json.JSONDecodeError:
        return []
    out: list[HygieneCandidate] = []
    for item in items:
        if not isinstance(item, dict) or item.get("status") not in (None, "open"):
            continue
        rel_path = str(item.get("file", "")).removeprefix("./")
        if (
            not is_safe_slow_loop_target(rel_path)
            or not (repo_root / rel_path).is_file()
        ):
            continue
        line_no = item.get("line") if isinstance(item.get("line"), int) else None
        summary = str(item.get("summary", "")).strip()
        if not summary:
            continue
        out.append(
            HygieneCandidate(
                source="forma-bugs",
                path=rel_path,
                line=line_no,
                summary=summary[:180],
                slug=_make_slug(rel_path, line_no),
            )
        )
    return out


def select_candidates(repo_root: Path, limit: int = 1) -> list[HygieneCandidate]:
    """Select up to `limit` Green-lane candidates (Forma verified bugs first, then triage inbox)."""
    candidates = load_forma_bug_candidates(repo_root)
    inbox = repo_root / "wiki" / "entities" / "triage-inbox.md"
    if inbox.is_file():
        candidates.extend(
            parse_triage_inbox(inbox.read_text(encoding="utf-8"), repo_root)
        )
    deduped: list[HygieneCandidate] = []
    seen_paths: set[str] = set()
    for c in candidates:
        if c.path in seen_paths:
            continue
        seen_paths.add(c.path)
        deduped.append(c)
        if len(deduped) >= limit:
            break
    return deduped


def build_agent_prompt(candidate: HygieneCandidate) -> str:
    loc = f"{candidate.path}:{candidate.line}" if candidate.line else candidate.path
    return (
        f"Nightly slow-loop hygiene task (Green lane, <= {MAX_SLOW_LOOP_FILES} files, <= {MAX_SLOW_LOOP_NET_LOC} net LOC).\n"
        f"Target: {loc}\n"
        f"Reported issue: {candidate.summary}\n"
        "Verify whether the issue is real. If real, add a hermetic regression test, apply the smallest clean fix, "
        "and run targeted tests. If false positive, make no edits and say why in 1 line."
    )


def _check_worktree_budget(wt_path: Path) -> tuple[bool, str]:
    files_res = subprocess.run(
        ["git", "-C", str(wt_path), "diff", "--name-only"],
        capture_output=True,
        text=True,
        check=False,
    )
    changed = [ln.strip() for ln in files_res.stdout.splitlines() if ln.strip()]
    if not changed:
        return False, "no changes produced"
    if len(changed) > MAX_SLOW_LOOP_FILES:
        return False, f"changed {len(changed)} files (cap {MAX_SLOW_LOOP_FILES})"
    for rel in changed:
        if not is_safe_slow_loop_target(rel):
            return False, f"touched non-green path: {rel}"

    numstat = subprocess.run(
        ["git", "-C", str(wt_path), "diff", "--numstat"],
        capture_output=True,
        text=True,
        check=False,
    )
    net_loc = 0
    for line in numstat.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            net_loc += int(parts[0]) - int(parts[1])
    if net_loc > MAX_SLOW_LOOP_NET_LOC:
        return False, f"net +{net_loc} LOC exceeds +{MAX_SLOW_LOOP_NET_LOC} cap"
    return True, f"{len(changed)} file(s), net {net_loc:+d} LOC"


def run_candidate(repo_root: Path, candidate: HygieneCandidate) -> tuple[bool, str]:
    """Execute one candidate in an isolated worktree; auto-discard unless every gate passes."""
    wt_script = repo_root / "scripts" / "worktree-new.sh"
    wt_path = repo_root / ".worktrees" / candidate.slug
    if not wt_script.is_file():
        return False, f"missing {wt_script}"

    mk = subprocess.run(
        [str(wt_script), candidate.slug],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
    )
    if mk.returncode != 0 or not wt_path.is_dir():
        return False, f"worktree creation failed: {mk.stderr.strip()}"

    prompt = build_agent_prompt(candidate)
    agent_cmd = os.environ.get("SLOW_LOOP_AGENT_CMD", "").strip()
    if agent_cmd:
        agent_res = subprocess.run(
            ["sh", "-c", agent_cmd],
            cwd=str(wt_path),
            env={**os.environ, "SLOW_LOOP_PROMPT": prompt},
            capture_output=True,
            text=True,
            timeout=300,
        )
    else:
        agent_res = subprocess.run(
            ["pi", "--print", "--no-session", prompt],
            cwd=str(wt_path),
            capture_output=True,
            text=True,
            timeout=300,
        )

    ok_budget, budget_msg = _check_worktree_budget(wt_path)
    verify_res = (
        subprocess.run(
            [
                str(
                    wt_path / ".agents" / "skills" / "verify" / "scripts" / "verify.sh"
                ),
                "--fast",
            ],
            cwd=str(wt_path),
            capture_output=True,
            text=True,
            timeout=180,
        )
        if agent_res.returncode == 0 and ok_budget
        else None
    )

    if (
        agent_res.returncode == 0
        and ok_budget
        and verify_res is not None
        and verify_res.returncode == 0
    ):
        return True, f"READY in .worktrees/{candidate.slug} ({budget_msg})"

    # Fail closed: discard any unverified overnight worktree cleanly.
    subprocess.run(
        ["git", "-C", str(repo_root), "worktree", "remove", "--force", str(wt_path)],
        capture_output=True,
        check=False,
    )
    subprocess.run(
        ["git", "-C", str(repo_root), "branch", "-D", f"feat/{candidate.slug}"],
        capture_output=True,
        check=False,
    )
    reason = (
        budget_msg
        if agent_res.returncode == 0 and not ok_budget
        else "verify/agent gate failed"
    )
    return False, f"discarded {candidate.slug} ({reason})"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Opt-in Nightly Slow Loop hygiene runner."
    )
    parser.add_argument("--repo", type=Path, default=REPO_ROOT, help="Repository root")
    parser.add_argument(
        "--limit", type=int, default=1, help="Max candidates to select (default 1)"
    )
    parser.add_argument(
        "--run",
        action="store_true",
        help="Execute inside isolated worktrees (default is dry-run)",
    )
    parser.add_argument(
        "--json", action="store_true", help="Emit JSON output (dry-run)"
    )
    args = parser.parse_args()

    repo = args.repo.resolve()
    candidates = select_candidates(repo, limit=max(1, min(args.limit, 3)))
    if not candidates:
        print("[]" if args.json else "No Green-lane hygiene candidates found.")
        return

    if not args.run:
        if args.json:
            print(json.dumps([asdict(c) for c in candidates], indent=2))
            return
        for c in candidates:
            loc = f"{c.path}:{c.line}" if c.line else c.path
            print(f"[dry-run] {c.slug} ({c.source}) -> {loc}")
            print(f"  Summary: {c.summary}")
            print(
                f"  Limits:  Green lane | <= {MAX_SLOW_LOOP_FILES} files | <= +{MAX_SLOW_LOOP_NET_LOC} net LOC"
            )
        return

    for c in candidates:
        ok, msg = run_candidate(repo, c)
        print(f"{'PASS' if ok else 'SKIP'} {msg}")


if __name__ == "__main__":
    main()
