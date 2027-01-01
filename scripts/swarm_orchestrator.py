#!/usr/bin/env python3
"""Portable auto swarm orchestrator for Antigravity, Pi, and Hermes."""

from __future__ import annotations

import argparse
import json
import logging
import os
import shlex
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from swarm_audit import (  # noqa: E402
    RunMode,
    WorkerResult,
    WorkerStatus,
    aggregate_reviews,
    append_run,
    apply_skeptic_results,
    baseline_blocking_keys,
    build_report,
    fetch_proxy_models,
    format_report,
    load_runs,
    parse_skeptic_verdict,
)
from swarm_workers import (  # noqa: E402
    DEFAULT_MODEL,
    ephemeral_worktree,
    run_parallel,
    run_pi_worker,
    run_referee,
    scratch_repo_copy,
)

logger = logging.getLogger(__name__)
REPO_ROOT = SCRIPTS_DIR.parent
DEFAULT_PROXY_URL = "https://llm.clvg.uk/v1"
REVIEWER_PROMPT_PATH = REPO_ROOT / ".pi" / "agents" / "reviewer.md"


def _git_diff(repo_root: Path, base_ref: str = "HEAD") -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "diff", base_ref],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    return proc.stdout if proc.returncode == 0 else ""


def _recent_fix_commits(repo_root: Path, limit: int) -> list[tuple[str, str]]:
    clamped = max(1, min(limit, 10))
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(repo_root),
            "log",
            "--grep=^fix",
            "-n",
            str(clamped),
            "--format=%H\t%s",
        ],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    commits: list[tuple[str, str]] = []
    for line in proc.stdout.splitlines():
        if "\t" in line:
            sha, subject = line.split("\t", 1)
            commits.append((sha.strip(), subject.strip()))
    return commits


DEFAULT_MAX_DIFF_CHARS = 40_000
DEFAULT_ENV_FILES = (
    REPO_ROOT / "apps" / "free_llm_proxy" / ".env",
    REPO_ROOT / "apps" / "engine" / ".env",
)


def _load_env_key(key: str, env_files: tuple[Path, ...] = DEFAULT_ENV_FILES) -> str | None:
    """Resolve an env key from os.environ or local .env files in-process without printing."""
    existing = os.environ.get(key)
    if existing:
        return existing
    prefix = f"{key}="
    for path in env_files:
        if not path.is_file():
            continue
        try:
            for raw_line in path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if line.startswith(prefix):
                    return line[len(prefix) :].strip().strip('"').strip("'") or None
        except OSError:
            logger.exception("Failed to read env file %s", path.name)
    return None


def _truncate_diff(diff_text: str, max_chars: int = DEFAULT_MAX_DIFF_CHARS) -> tuple[str, bool]:
    """Truncate diff strictly on a line boundary so code lines are never cut mid-token."""
    if len(diff_text) <= max_chars:
        return diff_text, False
    cut = diff_text.rfind("\n", 0, max_chars)
    if cut <= 0:
        return diff_text[:max_chars], True
    return diff_text[:cut], True


def _enrich_providers(results: list[WorkerResult], since_iso: str) -> list[str]:
    proxy_url = _load_env_key("FREE_LLM_PROXY_URL") or DEFAULT_PROXY_URL
    master_key = _load_env_key("FREE_PROXY_MASTER_KEY")
    telemetry = fetch_proxy_models(proxy_url, master_key, since_iso)
    providers = sorted(
        {r.provider for r in results if r.provider} | {t["provider"] for t in telemetry if t["provider"]}
    )
    return providers


def _review_prompt(
    goal: str,
    diff_text: str,
    worker_id: int,
    *,
    truncated: bool = False,
    orig_chars: int = 0,
) -> str:
    focus = (
        "Default to PASS. Check correctness, regressions, and real caller contracts."
        if worker_id == 1
        else "Default to PASS. Check state transitions, failure paths, and data invariants."
    )
    trunc_note = (
        f"\n[DIFF TRUNCATED at {len(diff_text)}/{orig_chars} chars on a line boundary; "
        "inspect full files via read/bash before flagging missing definitions or syntax errors.]\n"
        if truncated
        else ""
    )
    return (
        f"Goal: {goal}\n"
        f"{focus}\n"
        "Returning VERDICT: PASS with BLOCKING: None is the expected outcome when the diff is sound. "
        "Never invent hypothetical bugs. Report BLOCKING only with an exact file:line in this workspace "
        "and a concrete Repro: trace reachable from real callers.\n"
        "Inspect 100% of modified production files referenced in the diff below. "
        "Follow the exact output format (VERDICT, BLOCKING, NON-BLOCKING, OUT-OF-SCOPE, UNVERIFIED, SIMPLER DESIGN).\n"
        f"{trunc_note}\n"
        f"```diff\n{diff_text}\n```"
    )


def _skeptic_prompt(goal: str, diff_text: str, candidates: list[str]) -> str:
    numbered = "\n".join(f"{idx}. {item}" for idx, item in enumerate(candidates, start=1))
    return (
        f"Goal: {goal}\n"
        "You are a Cold Skeptic auditing uncorroborated single-worker BLOCKING review findings.\n"
        "Your job is to DISPROVE each finding by reading the real code and callers in the workspace.\n"
        "For every numbered finding below, output exactly one line:\n"
        "  KEEP <n>: <1-sentence proof the bug is real and reachable from actual callers>\n"
        "  DISPROVED <n>: <1-sentence proof it relies on impossible inputs, misread code, dead path, or style nit>\n"
        "Only output KEEP when the failure is real in this codebase.\n\n"
        f"Candidate BLOCKING findings:\n{numbered}\n\n"
        f"```diff\n{diff_text}\n```"
    )


def _run_skeptic_pass(
    goal: str,
    diff_text: str,
    summary: dict[str, object],
    results: list[WorkerResult],
    *,
    cwd: Path,
    timeout_s: float,
) -> dict[str, object]:
    candidates = [str(item) for item in summary.get("single_worker_blocking", [])]  # type: ignore[union-attr]
    if not candidates:
        return summary

    skeptic_res = run_pi_worker(
        0,
        _skeptic_prompt(goal, diff_text, candidates),
        cwd=cwd,
        timeout_s=min(timeout_s, 90.0),
        model=DEFAULT_MODEL,
        tools="read,bash",
    )
    updated = dict(summary)
    updated["input_tokens"] = int(updated.get("input_tokens", 0)) + skeptic_res.input_tokens  # type: ignore[arg-type]
    updated["output_tokens"] = int(updated.get("output_tokens", 0)) + skeptic_res.output_tokens  # type: ignore[arg-type]
    updated["total_tokens"] = int(updated.get("total_tokens", 0)) + skeptic_res.input_tokens + skeptic_res.output_tokens  # type: ignore[arg-type]
    updated["skeptic_status"] = skeptic_res.status.value
    if skeptic_res.status != WorkerStatus.OK:
        return updated

    decisions = parse_skeptic_verdict(skeptic_res.raw_text, len(candidates))
    base_keys = baseline_blocking_keys(results, repo_root=cwd)
    return apply_skeptic_results(updated, candidates, decisions, baseline_keys=base_keys)


def _maybe_record_pass_receipt(
    repo_root: Path,
    summary: dict[str, object],
    base_ref: str,
    ledger_path: Path | None,
) -> None:
    if summary.get("verdict") != "PASS" or summary.get("exit_code") != 0 or base_ref != "HEAD":
        return
    from agy_auto_review_hook import (
        collect_changed_source_files,
        compute_source_diff_hash,
        record_pass_review_receipt,
    )

    changed = collect_changed_source_files(repo_root)
    if not changed:
        return
    receipt_file = ledger_path.with_name("review_receipts.json") if ledger_path is not None else None
    record_pass_review_receipt(repo_root, compute_source_diff_hash(repo_root, changed), receipt_path=receipt_file)


def _cmd_review(args: argparse.Namespace) -> int:
    start = time.monotonic()
    since_iso = datetime.now(UTC).isoformat()
    diff_text = _git_diff(REPO_ROOT, args.base)
    if not diff_text.strip():
        print("VERDICT: PASS | BLOCKING: None | NON-BLOCKING: None | OUT-OF-SCOPE: None | UNVERIFIED: empty diff")
        return 0

    orig_chars = len(diff_text)
    sliced_diff, was_truncated = _truncate_diff(diff_text, args.max_diff_chars)

    def _run_one(wid: int) -> WorkerResult:
        return run_pi_worker(
            wid,
            _review_prompt(
                args.goal,
                sliced_diff,
                wid,
                truncated=was_truncated,
                orig_chars=orig_chars,
            ),
            cwd=REPO_ROOT,
            timeout_s=args.timeout,
            model=DEFAULT_MODEL,
            tools="read,bash",
            system_prompt_file=REVIEWER_PROMPT_PATH if REVIEWER_PROMPT_PATH.exists() else None,
        )

    results = run_parallel(
        [lambda w=wid: _run_one(w) for wid in range(1, args.workers + 1)],
        max_workers=args.workers,
    )
    summary = aggregate_reviews(results, repo_root=REPO_ROOT)
    if not args.no_skeptic and summary["exit_code"] == 0:
        summary = _run_skeptic_pass(
            args.goal,
            sliced_diff,
            summary,
            results,
            cwd=REPO_ROOT,
            timeout_s=args.timeout,
        )
    if was_truncated:
        summary["diff_truncated"] = True
        summary["unverified"].append(f"diff truncated at {len(sliced_diff)}/{orig_chars} chars")
    summary["providers"] = _enrich_providers(results, since_iso) or summary["providers"]
    wall_s = round(time.monotonic() - start, 2)
    ledger_path = Path(args.ledger) if args.ledger else None
    append_run(
        {
            "mode": RunMode.REVIEW.value,
            "goal": args.goal,
            "wall_clock_s": wall_s,
            **summary,
        },
        path=ledger_path,
    )
    _maybe_record_pass_receipt(REPO_ROOT, summary, args.base, ledger_path)

    filter_note = ""
    dropped = int(summary.get("dropped_blocking_count", 0))
    disproved = int(summary.get("skeptic_disproved_count", 0))
    if dropped or disproved:
        filter_note = f" | filtered={dropped} unproven, {disproved} disproved"
    print(
        f"VERDICT: {summary['verdict']} | succeeded={summary['succeeded']}/{args.workers} "
        f"| tokens={summary['total_tokens']}{filter_note}"
    )
    for key in ("blocking", "non_blocking", "out_of_scope", "unverified"):
        values = summary[key]
        if values:
            print(f"{key.upper()}:")
            for item in values:
                print(f"- {item}")
    return int(summary["exit_code"])


def _cmd_probe(args: argparse.Namespace) -> int:
    start = time.monotonic()
    since_iso = datetime.now(UTC).isoformat()
    test_cmd = shlex.split(args.test_cmd)

    def _run_one(wid: int) -> WorkerResult:
        with scratch_repo_copy(REPO_ROOT) as copy_dir:
            ok, out = run_referee(copy_dir / "apps" / "engine", test_cmd, timeout_s=args.timeout)
            if not ok:
                return WorkerResult(
                    wid,
                    wid == 1,
                    WorkerStatus.ERROR,
                    0.0,
                    0,
                    0,
                    "",
                    error=f"baseline failed: {out[:200]}",
                )
            prompt = (
                f"Goal: {args.goal}\n"
                "Write and run a throwaway edge-case or single-line mutation probe against the copied code. "
                "Never count collection errors or skips as caught. Report verified failing edge cases or MISSED mutants."
            )
            return run_pi_worker(wid, prompt, cwd=copy_dir, timeout_s=args.timeout, model=DEFAULT_MODEL)

    results = run_parallel(
        [lambda w=wid: _run_one(w) for wid in range(1, args.workers + 1)],
        max_workers=args.workers,
    )
    ok_results = [r for r in results if r.status == WorkerStatus.OK]
    wall_s = round(time.monotonic() - start, 2)
    total_tokens = sum(r.input_tokens + r.output_tokens for r in results)
    ledger_path = Path(args.ledger) if args.ledger else None
    append_run(
        {
            "mode": RunMode.PROBE.value,
            "goal": args.goal,
            "succeeded": len(ok_results),
            "failed": len(results) - len(ok_results),
            "total_tokens": total_tokens,
            "wall_clock_s": wall_s,
            "providers": _enrich_providers(results, since_iso),
        },
        path=ledger_path,
    )
    if not ok_results:
        print(f"UNVERIFIED: 0/{args.workers} probe workers succeeded")
        return 1
    for res in ok_results:
        print(f"--- Probe worker {res.worker_id} ({res.duration_s}s) ---\n{res.raw_text[:2000]}")
    return 0


def _cmd_race(args: argparse.Namespace) -> int:
    start = time.monotonic()
    since_iso = datetime.now(UTC).isoformat()
    test_cmd = shlex.split(args.test_cmd)
    candidates: list[dict[str, object]] = []

    def _run_one(wid: int) -> WorkerResult:
        with ephemeral_worktree(REPO_ROOT, base_ref="HEAD", prefix=f"swarm-race-{wid}-") as wt_dir:
            res = run_pi_worker(
                wid,
                f"Task: {args.task}\nMake the minimal fix. Do not commit.",
                cwd=wt_dir,
                timeout_s=args.timeout,
                model=DEFAULT_MODEL,
            )
            passed, ref_out = run_referee(wt_dir, test_cmd, timeout_s=args.timeout)
            diff_text = _git_diff(wt_dir, "HEAD")
            candidates.append(
                {
                    "worker_id": wid,
                    "passed": passed and res.status == WorkerStatus.OK,
                    "diff_lines": len(diff_text.splitlines()),
                    "diff": diff_text[:15000],
                    "referee": ref_out[:400],
                }
            )
            return res

    results = run_parallel(
        [lambda w=wid: _run_one(w) for wid in range(1, args.workers + 1)],
        max_workers=args.workers,
    )
    passing = sorted((c for c in candidates if c["passed"]), key=lambda c: int(c["diff_lines"]))
    wall_s = round(time.monotonic() - start, 2)
    total_tokens = sum(r.input_tokens + r.output_tokens for r in results)
    ledger_path = Path(args.ledger) if args.ledger else None
    append_run(
        {
            "mode": RunMode.RACE.value,
            "goal": args.task,
            "succeeded": len(passing),
            "failed": args.workers - len(passing),
            "total_tokens": total_tokens,
            "wall_clock_s": wall_s,
            "providers": _enrich_providers(results, since_iso),
        },
        path=ledger_path,
    )
    if not passing:
        print(f"UNVERIFIED: 0/{args.workers} race candidates passed referee")
        return 1
    winner = passing[0]
    print(f"WINNER: worker {winner['worker_id']} ({winner['diff_lines']} diff lines)\n{winner['diff']}")
    return 0


def _cmd_replay_audit(args: argparse.Namespace) -> int:
    commits = _recent_fix_commits(REPO_ROOT, args.commits)
    if not commits:
        print("No fix commits found in git log.")
        return 1
    ledger_path = Path(args.ledger) if args.ledger else None
    for sha, subject in commits:
        start = time.monotonic()
        since_iso = datetime.now(UTC).isoformat()
        with ephemeral_worktree(REPO_ROOT, base_ref=f"{sha}^", prefix="swarm-replay-") as wt_dir:
            diff_text = subprocess.run(
                ["git", "-C", str(REPO_ROOT), "show", "--format=", sha],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            ).stdout
            orig_chars = len(diff_text)
            sliced_diff, was_truncated = _truncate_diff(diff_text, args.max_diff_chars)
            results = run_parallel(
                [
                    lambda w=wid, s=subject, d=sliced_diff, wd=wt_dir, tr=was_truncated, oc=orig_chars: run_pi_worker(
                        w,
                        _review_prompt(s, d, w, truncated=tr, orig_chars=oc),
                        cwd=wd,
                        timeout_s=args.timeout,
                        model=DEFAULT_MODEL,
                        tools="read,bash",
                        system_prompt_file=REVIEWER_PROMPT_PATH if REVIEWER_PROMPT_PATH.exists() else None,
                    )
                    for wid in range(1, args.workers + 1)
                ],
                max_workers=args.workers,
            )
            summary = aggregate_reviews(results, repo_root=None)
            if not args.no_skeptic and summary["exit_code"] == 0:
                summary = _run_skeptic_pass(
                    subject,
                    sliced_diff,
                    summary,
                    results,
                    cwd=wt_dir,
                    timeout_s=args.timeout,
                )
            if was_truncated:
                summary["diff_truncated"] = True
                summary["unverified"].append(f"diff truncated at {len(sliced_diff)}/{orig_chars} chars")
            summary["providers"] = _enrich_providers(results, since_iso) or summary["providers"]
            append_run(
                {
                    "mode": RunMode.REPLAY.value,
                    "commit": sha[:12],
                    "goal": subject,
                    "wall_clock_s": round(time.monotonic() - start, 2),
                    **summary,
                },
                path=ledger_path,
            )
    print(format_report(build_report(load_runs(ledger_path))))
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    ledger_path = Path(args.ledger) if args.ledger else None
    report = build_report(load_runs(ledger_path))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_report(report))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Auto swarm quality orchestrator")
    sub = parser.add_subparsers(dest="command", required=True)

    rev = sub.add_parser("review", help="Run parallel cold-context reviewers on git diff")
    rev.add_argument("--goal", required=True)
    rev.add_argument("--base", default="HEAD")
    rev.add_argument("--workers", type=int, default=3)
    rev.add_argument("--timeout", type=float, default=180.0)
    rev.add_argument("--max-diff-chars", type=int, default=DEFAULT_MAX_DIFF_CHARS)
    rev.add_argument(
        "--no-skeptic",
        action="store_true",
        help="Skip cold skeptic pass on single-worker BLOCKING items",
    )
    rev.add_argument("--ledger", default="")
    rev.set_defaults(func=_cmd_review)

    prb = sub.add_parser("probe", help="Run test-gated edge-case/mutation probes in scratch copies")
    prb.add_argument("--goal", required=True)
    prb.add_argument("--workers", type=int, default=2)
    prb.add_argument("--timeout", type=float, default=300.0)
    prb.add_argument("--test-cmd", default="pytest -q")
    prb.add_argument("--ledger", default="")
    prb.set_defaults(func=_cmd_probe)

    rac = sub.add_parser("race", help="Race parallel fixes in ephemeral git worktrees")
    rac.add_argument("--task", required=True)
    rac.add_argument("--workers", type=int, default=3)
    rac.add_argument("--timeout", type=float, default=300.0)
    rac.add_argument("--test-cmd", default="./.agents/skills/verify/scripts/verify.sh --fast")
    rac.add_argument("--ledger", default="")
    rac.set_defaults(func=_cmd_race)

    rep = sub.add_parser("replay-audit", help="Replay recent fix commits to measure swarm lift")
    rep.add_argument("--commits", type=int, default=5)
    rep.add_argument("--workers", type=int, default=3)
    rep.add_argument("--timeout", type=float, default=240.0)
    rep.add_argument("--max-diff-chars", type=int, default=DEFAULT_MAX_DIFF_CHARS)
    rep.add_argument(
        "--no-skeptic",
        action="store_true",
        help="Skip cold skeptic pass on single-worker BLOCKING items",
    )
    rep.add_argument("--ledger", default="")
    rep.set_defaults(func=_cmd_replay_audit)

    rpt = sub.add_parser("report", help="Summarize swarm audit ledger")
    rpt.add_argument("--ledger", default="")
    rpt.add_argument("--json", action="store_true")
    rpt.set_defaults(func=_cmd_report)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
