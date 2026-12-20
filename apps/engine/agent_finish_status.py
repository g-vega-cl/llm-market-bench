#!/usr/bin/env python3
"""Deterministic turn-finish status checker for Pi, Hermes, and Antigravity."""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

GIT_TIMEOUT_SECONDS = 3
MAIN_BRANCHES = frozenset({"main", "master"})

STATE_LINE_RE = re.compile(r"^\s*(?:\*\*|`)?State(?:\*\*|`)?\s*:\s*`?([A-Z_]+)`?\s*$", re.MULTILINE)
NEXT_LINE_RE = re.compile(r"^\s*(?:\*\*|`)?Next(?:\*\*|`)?\s*:\s*(.+?)\s*$", re.MULTILINE)
READY_TO_SHIP_GATE_RE = re.compile(r"Ready\s+to\s+/ship\s*:\s*YES\b", re.IGNORECASE)


class TurnState(StrEnum):
    """Closed finite state machine for end-of-turn coding workflow visibility."""

    ALIGNING = "ALIGNING"
    PLAN_READY = "PLAN_READY"
    CODING = "CODING"
    VERIFYING = "VERIFYING"
    BLOCKED = "BLOCKED"
    READY_TO_SHIP = "READY_TO_SHIP"
    SHIPPED = "SHIPPED"


VALID_STATES = frozenset(state.value for state in TurnState)
STATES_SUMMARY = "|".join(state.value for state in TurnState)


@dataclass(frozen=True)
class ParsedFooter:
    state: TurnState | None
    next_action: str | None
    claims_ready_to_ship: bool


@dataclass(frozen=True)
class GitState:
    in_git_repo: bool
    branch: str = ""
    dirty_count: int = 0
    uses_worktree_workflow: bool = False
    is_main_branch: bool = False


@dataclass(frozen=True)
class CheckOutcome:
    ok: bool
    status_line: str
    nudge_reason: str


def parse_footer(text: str) -> ParsedFooter:
    """Extract the last valid State/Next footer and detect Ready-to-Ship claims."""
    state_matches = STATE_LINE_RE.findall(text or "")
    raw_state = state_matches[-1] if state_matches else None
    parsed_state = TurnState(raw_state) if raw_state in VALID_STATES else None

    next_matches = NEXT_LINE_RE.findall(text or "")
    next_action = next_matches[-1].strip() if next_matches and next_matches[-1].strip() else None

    claims_ready = parsed_state is TurnState.READY_TO_SHIP or bool(READY_TO_SHIP_GATE_RE.search(text or ""))
    return ParsedFooter(state=parsed_state, next_action=next_action, claims_ready_to_ship=claims_ready)


def _run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        logger.exception("Git command failed in agent_finish_status: git %s", " ".join(args))
        return None


def inspect_git_state(cwd: Path) -> GitState:
    """Inspect real git branch and working tree state without side effects."""
    if not cwd.exists():
        return GitState(in_git_repo=False)

    top_res = _run_git(cwd, "rev-parse", "--show-toplevel")
    if top_res is None or top_res.returncode != 0 or not top_res.stdout.strip():
        return GitState(in_git_repo=False)

    repo_root = Path(top_res.stdout.strip())
    branch_res = _run_git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    branch = branch_res.stdout.strip() if branch_res and branch_res.returncode == 0 else "HEAD"

    status_res = _run_git(cwd, "status", "--porcelain")
    dirty_lines = [ln for ln in (status_res.stdout.splitlines() if status_res else []) if ln.strip()]
    uses_worktree = (repo_root / "scripts" / "worktree-new.sh").is_file() or (repo_root / ".worktrees").is_dir()

    return GitState(
        in_git_repo=True,
        branch=branch,
        dirty_count=len(dirty_lines),
        uses_worktree_workflow=uses_worktree,
        is_main_branch=branch in MAIN_BRANCHES,
    )


def format_status_line(git_state: GitState, *, verify_passed: bool = False) -> str:
    """Build a compact single-line status string for Pi TUI and nudges."""
    if not git_state.in_git_repo:
        return "non-git"
    tree = "clean" if git_state.dirty_count == 0 else f"{git_state.dirty_count} dirty"
    suffix = " | VERIFIED" if verify_passed else ""
    return f"{git_state.branch} | {tree}{suffix}"


def _ready_to_ship_blocker(
    git_state: GitState,
    *,
    edited: bool,
    verify_passed: bool,
    require_verify_on_ready: bool,
) -> str | None:
    if git_state.dirty_count > 0 and not verify_passed:
        # A verified-but-uncommitted branch is READY_TO_SHIP: the remaining step is the
        # user's go-ahead (this repo commits only when asked). The veto is for work that
        # has not been verified since the last edit — saying VERIFYING there is a lie in
        # the other direction, because nothing is running.
        return (
            f"Cannot report READY_TO_SHIP: git branch `{git_state.branch}` has "
            f"{git_state.dirty_count} uncommitted file(s) and no passing verification after the edits. "
            "Run verification, or end with `State: CODING` / `State: VERIFYING` while a check is in flight."
        )
    if git_state.uses_worktree_workflow and git_state.is_main_branch:
        return (
            f"Cannot report READY_TO_SHIP directly on `{git_state.branch}` in a worktree repo. "
            "Use an isolated `.worktrees/<slug>` branch or report `State: BLOCKED` / `State: CODING`."
        )
    if require_verify_on_ready and edited and not verify_passed:
        return (
            "Cannot report READY_TO_SHIP: files were edited in this turn without a passing "
            "verification run afterward. Run verification first, or end with `State: CODING` / `State: VERIFYING`."
        )
    return None


def evaluate_turn(
    git_state: GitState,
    text: str,
    *,
    edited: bool,
    verify_passed: bool = False,
    require_verify_on_ready: bool = False,
) -> CheckOutcome:
    """Validate an assistant reply against real git state and the 2-line turn footer contract."""
    status_line = format_status_line(git_state, verify_passed=verify_passed)
    if not git_state.in_git_repo:
        return CheckOutcome(ok=True, status_line=status_line, nudge_reason="")

    footer = parse_footer(text)
    if footer.claims_ready_to_ship:
        blocker = _ready_to_ship_blocker(
            git_state,
            edited=edited,
            verify_passed=verify_passed,
            require_verify_on_ready=require_verify_on_ready,
        )
        if blocker:
            return CheckOutcome(ok=False, status_line=status_line, nudge_reason=blocker)

    if (edited or footer.claims_ready_to_ship) and (footer.state is None or not footer.next_action):
        reason = (
            f"End this reply with the mandatory 2-line footer (`State: <{STATES_SUMMARY}>` and "
            f"`Next: <one concrete action>`). Real git state: {status_line}."
        )
        return CheckOutcome(ok=False, status_line=status_line, nudge_reason=reason)

    return CheckOutcome(ok=True, status_line=status_line, nudge_reason="")


def _read_json_stdin() -> dict[str, Any] | None:
    raw = sys.stdin.read()
    if not raw.strip():
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        logger.exception("Malformed JSON passed to agent_finish_status")
        return None
    return parsed if isinstance(parsed, dict) else None


def _handle_hermes_pre_verify() -> int:
    payload = _read_json_stdin()
    if payload is None:
        print("{}")
        return 0

    extra = payload.get("extra") if isinstance(payload.get("extra"), dict) else {}
    raw_attempt = extra.get("attempt") if "attempt" in extra else payload.get("attempt", 0)
    try:
        attempt = int(raw_attempt)
    except (TypeError, ValueError):
        attempt = 0
    if attempt >= 1:
        print("{}")
        return 0

    cwd = Path(str(payload.get("cwd") or "."))
    raw_response = extra.get("final_response") if "final_response" in extra else payload.get("final_response")
    final_response = str(raw_response or "")
    changed_paths = extra.get("changed_paths") if "changed_paths" in extra else payload.get("changed_paths")
    edited = bool(changed_paths) if isinstance(changed_paths, list) else False
    verify_passed = bool(
        extra.get("verify_passed") if "verify_passed" in extra else payload.get("verify_passed", False)
    )

    git_state = inspect_git_state(cwd)
    outcome = evaluate_turn(
        git_state,
        final_response,
        edited=edited,
        verify_passed=verify_passed,
        require_verify_on_ready=False,
    )
    if not outcome.ok and outcome.nudge_reason:
        print(json.dumps({"action": "continue", "message": outcome.nudge_reason}))
    else:
        print("{}")
    return 0


def _handle_pi_check() -> int:
    payload = _read_json_stdin() or {}
    cwd = Path(str(payload.get("cwd") or "."))
    text = str(payload.get("text") or "")
    edited = bool(payload.get("edited", False))
    verify_passed = bool(payload.get("verify_passed", False))

    git_state = inspect_git_state(cwd)
    outcome = evaluate_turn(
        git_state,
        text,
        edited=edited,
        verify_passed=verify_passed,
        require_verify_on_ready=True,
    )
    print(
        json.dumps(
            {
                "ok": outcome.ok,
                "status_line": outcome.status_line,
                "nudge_reason": outcome.nudge_reason,
            }
        )
    )
    return 0


def _handle_status(cwd: Path) -> int:
    git_state = inspect_git_state(cwd)
    if not git_state.in_git_repo:
        print("Branch: (non-git directory)")
        print("Tree:   n/a")
        print("State:  ALIGNING")
        print("Next:   Enter a git repo or worktree to check ship readiness.")
        return 0

    tree = "clean" if git_state.dirty_count == 0 else f"{git_state.dirty_count} dirty"
    if git_state.dirty_count > 0:
        suggested_state = TurnState.CODING.value
        suggested_next = "Run /verify; once green, report State: READY_TO_SHIP (do not commit without asking)."
    elif git_state.uses_worktree_workflow and git_state.is_main_branch:
        suggested_state = TurnState.ALIGNING.value
        suggested_next = "Create a worktree (`./scripts/worktree-new.sh <slug>`) for feature work."
    else:
        suggested_state = TurnState.CODING.value
        suggested_next = "Run /verify if not yet green on HEAD, then report State: READY_TO_SHIP."

    print(f"Branch: {git_state.branch}")
    print(f"Tree:   {tree}")
    print(f"State:  {suggested_state}")
    print(f"Next:   {suggested_next}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic turn-finish status checker.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--status", action="store_true", help="Print machine-verified branch and tree state.")
    mode.add_argument("--hermes-pre-verify", action="store_true", help="Run as a Hermes pre_verify shell hook.")
    mode.add_argument("--pi-check", action="store_true", help="Run as a Pi extension status/settle checker.")
    parser.add_argument("--cwd", default=".", help="Working directory to inspect (for --status).")
    args = parser.parse_args(argv)

    if args.hermes_pre_verify:
        return _handle_hermes_pre_verify()
    if args.pi_check:
        return _handle_pi_check()
    return _handle_status(Path(args.cwd))


if __name__ == "__main__":
    raise SystemExit(main())
