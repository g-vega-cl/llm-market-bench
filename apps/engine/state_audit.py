#!/usr/bin/env python3
"""Deterministic implicit state machine candidate scanner.

Scans Python, TypeScript/React, and SQL migrations for structural signals of
implicit state machines (correlated boolean/nullable flags, multi-None guards,
raw string status literals, ref latches, unconstrained status columns) and
cross-ranks findings with git hotspot fix-ratio and domain blast radius.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = ENGINE_DIR.parent.parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from hotspots import HotspotMetric, calculate_hotspots, parse_git_log, run_git_log  # noqa: E402
from sql_state_scan import scan_migration_tables  # noqa: E402

SKIP_DIRS = {
    ".venv",
    "venv",
    "market",
    "site-packages",
    "node_modules",
    ".git",
    ".worktrees",
    "dist",
    "build",
    "coverage",
    "__pycache__",
    ".pytest_cache",
    ".scratch",
    "scratch",
    ".netlify",
}

PY_LIFECYCLE_ATTR_RE = re.compile(
    r"^(?:_?(?:is_[a-z0-9_]+|has_[a-z0-9_]+|in_flight|pending|loading|connected|reconnecting|closed|stopped|"
    r"running|paused|ready|retrying|synced|aborted|active|cancelled|canceled)|"
    r".*(?:_status|_state|_at|_trade_id|_cooldown|_lock|_phase))$",
    re.IGNORECASE,
)
PY_STATUS_TARGET_RE = re.compile(r"^(?:.*_)?(?:status|state|phase)$", re.IGNORECASE)
PY_SENTINEL_SUBJECT_RE = re.compile(
    r"(?:status|state|phase|trade|order|entry|exit|filled|closed|cancelled|canceled|"
    r"evaluated|claimed|sent|halted|error|pending|lock|task|session|client|socket|"
    r"cooldown|retry|reconcil|realized_pnl|started_at|completed_at|heartbeat)",
    re.IGNORECASE,
)
WEB_USE_STATE_RE = re.compile(
    r"const\s*\[\s*([a-zA-Z0-9_]+)\s*,\s*set[A-Z][a-zA-Z0-9_]*\s*\]\s*=\s*(?:React\.)?useState\b"
)
WEB_LIFECYCLE_STATE_RE = re.compile(
    r"^(?:is[A-Z]|has[A-Z]|show[A-Z]|open[A-Z]|active[A-Z]|"
    r"loading|error|pending|submitting|saving|status|phase|mode|step|retry)",
)
WEB_REF_LATCH_RE = re.compile(
    r"const\s+((?:[a-zA-Z0-9_]*_)?(?:inFlight|inflight|submitting|pending|lock|busy|mounted|aborted|retry)[a-zA-Z0-9_]*"
    r"|[a-z][a-zA-Z0-9_]*(?:InFlight|Submitting|Pending|Lock|Busy|Mounted|Aborted|Retry)[a-zA-Z0-9_]*)"
    r"\s*=\s*(?:React\.)?useRef\b",
)


@dataclass(frozen=True)
class StateSignal:
    kind: str
    detail: str
    line: int
    weight: float


@dataclass
class StateCandidate:
    path: str
    surface: str
    domain_weight: float
    signal_score: float
    hotspot_fix_ratio: float
    hotspot_churn: int
    final_score: float
    signals: list[StateSignal] = field(default_factory=list)


@dataclass
class AuditReport:
    total_candidates: int
    candidates: list[StateCandidate]

    def to_json(self) -> str:
        return json.dumps(
            {
                "total_candidates": self.total_candidates,
                "candidates": [{**asdict(c), "signals": [asdict(s) for s in c.signals]} for c in self.candidates],
            },
            indent=2,
        )


def _is_test_path(rel_path: str) -> bool:
    name = Path(rel_path).name
    parts = set(Path(rel_path).parts)
    if "tests" in parts or "__tests__" in parts or name.startswith("test_") or name.endswith("_test.py"):
        return True
    return bool(re.search(r"\.(?:test|spec)\.[tj]sx?$", name)) or name.endswith(".gen.ts")


def _extract_class_lifecycle_attrs(cls_node: ast.ClassDef) -> set[str]:
    attrs: set[str] = set()
    for stmt in cls_node.body:
        if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            if PY_LIFECYCLE_ATTR_RE.match(stmt.target.id):
                attrs.add(stmt.target.id)
        elif isinstance(stmt, ast.FunctionDef) and stmt.name == "__init__":
            for node in ast.walk(stmt):
                if isinstance(node, (ast.Assign, ast.AnnAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    for tgt in targets:
                        if (
                            isinstance(tgt, ast.Attribute)
                            and isinstance(tgt.value, ast.Name)
                            and tgt.value.id == "self"
                            and PY_LIFECYCLE_ATTR_RE.match(tgt.attr)
                        ):
                            attrs.add(tgt.attr)
    return attrs


def _none_compared_subject(expr: ast.expr) -> str | None:
    if not isinstance(expr, ast.Compare) or len(expr.ops) != 1 or len(expr.comparators) != 1:
        return None
    if not isinstance(expr.ops[0], (ast.Is, ast.IsNot)):
        return None
    left, right = expr.left, expr.comparators[0]
    if isinstance(right, ast.Constant) and right.value is None:
        return ast.unparse(left)
    if isinstance(left, ast.Constant) and left.value is None:
        return ast.unparse(right)
    return None


def _status_subject_name(expr: ast.expr) -> str | None:
    if isinstance(expr, ast.Name) and PY_STATUS_TARGET_RE.match(expr.id):
        return expr.id
    if isinstance(expr, ast.Attribute) and PY_STATUS_TARGET_RE.match(expr.attr):
        return expr.attr
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Attribute)
        and expr.func.attr == "get"
        and expr.args
        and isinstance(expr.args[0], ast.Constant)
        and isinstance(expr.args[0].value, str)
        and PY_STATUS_TARGET_RE.match(expr.args[0].value)
    ):
        return expr.args[0].value
    if (
        isinstance(expr, ast.Subscript)
        and isinstance(expr.slice, ast.Constant)
        and isinstance(expr.slice.value, str)
        and PY_STATUS_TARGET_RE.match(expr.slice.value)
    ):
        return expr.slice.value
    return None


def _status_literal_from_compare(node: ast.Compare) -> set[str]:
    if len(node.ops) != 1 or len(node.comparators) != 1 or not _status_subject_name(node.left):
        return set()
    comp = node.comparators[0]
    if isinstance(node.ops[0], (ast.Eq, ast.NotEq)) and isinstance(comp, ast.Constant) and isinstance(comp.value, str):
        return {comp.value}
    if isinstance(node.ops[0], (ast.In, ast.NotIn)) and isinstance(comp, (ast.Tuple, ast.List, ast.Set)):
        return {elt.value for elt in comp.elts if isinstance(elt, ast.Constant) and isinstance(elt.value, str)}
    return set()


def _has_enum_definition(tree: ast.AST) -> bool:
    return any(
        isinstance(node, ast.ClassDef) and any("Enum" in ast.unparse(base) for base in node.bases)
        for node in ast.walk(tree)
    )


def scan_python_source(source: str, rel_path: str) -> list[StateSignal]:
    """Scan a single Python source file for implicit state signals."""
    if _is_test_path(rel_path):
        return []
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError:
        return []

    signals: list[StateSignal] = []
    status_literals: set[str] = set()
    first_status_line = 0

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            attrs = _extract_class_lifecycle_attrs(node)
            if len(attrs) >= 3:
                preview = ", ".join(sorted(attrs)[:5])
                signals.append(
                    StateSignal(
                        "class_lifecycle_flags",
                        f"class {node.name} has {len(attrs)} lifecycle attrs ({preview})",
                        node.lineno,
                        1.5 + 0.4 * len(attrs),
                    )
                )
        elif isinstance(node, ast.BoolOp):
            subjects = {s for v in node.values if (s := _none_compared_subject(v))}
            if len(subjects) >= 2 and any(PY_SENTINEL_SUBJECT_RE.search(s) for s in subjects):
                signals.append(
                    StateSignal(
                        "multi_none_guard",
                        f"compound None check on {', '.join(sorted(subjects)[:4])}",
                        node.lineno,
                        1.8,
                    )
                )
        elif isinstance(node, ast.Compare):
            found = _status_literal_from_compare(node)
            if found:
                status_literals.update(found)
                first_status_line = first_status_line or node.lineno

    if len(status_literals) >= 2 and not _has_enum_definition(tree):
        preview = ", ".join(sorted(status_literals)[:5])
        signals.append(
            StateSignal(
                "raw_status_literal",
                f"{len(status_literals)} raw status string literals ({preview})",
                first_status_line,
                1.6,
            )
        )
    return signals


def scan_web_source(source: str, rel_path: str) -> list[StateSignal]:
    """Scan a TypeScript/React file for correlated useState sprawl and ref latches."""
    if _is_test_path(rel_path):
        return []
    signals: list[StateSignal] = []
    lifecycle_states: list[tuple[int, str]] = []

    for lineno, line in enumerate(source.splitlines(), start=1):
        for m in WEB_USE_STATE_RE.finditer(line):
            if WEB_LIFECYCLE_STATE_RE.match(m.group(1)):
                lifecycle_states.append((lineno, m.group(1)))
        for m in WEB_REF_LATCH_RE.finditer(line):
            signals.append(StateSignal("ref_latch", f"manual ref latch `{m.group(1)}`", lineno, 1.4))

    if len(lifecycle_states) >= 3:
        names = ", ".join(name for _, name in lifecycle_states[:5])
        signals.append(
            StateSignal(
                "correlated_use_state",
                f"{len(lifecycle_states)} lifecycle useState hooks ({names})",
                lifecycle_states[0][0],
                1.2 + 0.35 * len(lifecycle_states),
            )
        )
    return signals


def scan_migrations(sql_files: list[tuple[str, str]]) -> list[StateCandidate]:
    """Scan ordered SQL migrations and return candidate implicit state tables."""
    candidates: list[StateCandidate] = []
    for origin_file, sql_signals in scan_migration_tables(sql_files):
        signals = [StateSignal(s.kind, s.detail, s.line, s.weight) for s in sql_signals]
        sig_score = round(sum(s.weight for s in signals), 2)
        candidates.append(
            StateCandidate(origin_file, "sql", 2.0, sig_score, 0.0, 0, round(sig_score * 2.0, 2), signals)
        )
    return candidates


def _domain_weight(rel_path: str) -> float:
    high = ("db/migrations/", "apps/engine/execution/", "apps/engine/pipeline/")
    med = ("apps/engine/tasks/", "apps/engine/trading/", "apps/free_llm_proxy/")
    if rel_path.startswith(high):
        return 2.0
    if rel_path.startswith(med):
        return 1.6
    return 1.2 if rel_path.startswith("apps/engine/") else 1.0


def _iter_files(root: Path, suffixes: tuple[str, ...]) -> list[Path]:
    if not root.exists():
        return []
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        base = Path(dirpath)
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not (base / d / "pyvenv.cfg").exists())
        found.extend(base / name for name in sorted(filenames) if name.endswith(suffixes))
    return found


def _apply_hotspot_ranking(
    candidates: list[StateCandidate], hotspot_map: dict[str, HotspotMetric]
) -> list[StateCandidate]:
    for cand in candidates:
        metric = hotspot_map.get(cand.path)
        if metric:
            cand.hotspot_fix_ratio = round(metric.fix_ratio, 3)
            cand.hotspot_churn = metric.churn
        mult = 1.0 + (2.0 * cand.hotspot_fix_ratio) + (min(cand.hotspot_churn, 30) / 30.0)
        cand.final_score = round(cand.signal_score * cand.domain_weight * mult, 2)
    candidates.sort(key=lambda c: (c.final_score, c.signal_score, c.path), reverse=True)
    return candidates


def audit_repo(
    repo_root: Path,
    *,
    hotspot_map: dict[str, HotspotMetric] | None = None,
    top_n: int = 20,
    surface: str = "all",
) -> AuditReport:
    """Scan repo_root for implicit state candidates and rank by risk."""
    candidates: list[StateCandidate] = []

    if surface in ("all", "python"):
        for sub in ("apps/engine", "apps/free_llm_proxy"):
            for path in _iter_files(repo_root / sub, (".py",)):
                rel = path.relative_to(repo_root).as_posix()
                sigs = scan_python_source(path.read_text(encoding="utf-8", errors="ignore"), rel)
                if sigs:
                    score = round(sum(s.weight for s in sigs), 2)
                    candidates.append(StateCandidate(rel, "python", _domain_weight(rel), score, 0.0, 0, score, sigs))

    if surface in ("all", "web"):
        for path in _iter_files(repo_root / "apps" / "web" / "src", (".ts", ".tsx")):
            rel = path.relative_to(repo_root).as_posix()
            sigs = scan_web_source(path.read_text(encoding="utf-8", errors="ignore"), rel)
            if sigs:
                score = round(sum(s.weight for s in sigs), 2)
                candidates.append(StateCandidate(rel, "web", _domain_weight(rel), score, 0.0, 0, score, sigs))

    if surface in ("all", "sql"):
        mig_dir = repo_root / "db" / "migrations"
        if mig_dir.exists():
            sql_files = [
                (p.name, p.read_text(encoding="utf-8", errors="ignore")) for p in sorted(mig_dir.glob("*.sql"))
            ]
            candidates.extend(scan_migrations(sql_files))

    ranked = _apply_hotspot_ranking(candidates, hotspot_map or {})
    return AuditReport(total_candidates=len(ranked), candidates=ranked[:top_n])


def format_terminal(report: AuditReport) -> str:
    lines = [
        f"Implicit State Machine Candidates (showing {len(report.candidates)} of {report.total_candidates}):",
        f"{'Score':>6}  {'Surf':<6} {'Fix%':>5}  {'Path'}",
        "-" * 78,
    ]
    for c in report.candidates:
        fix_pct = f"{int(round(c.hotspot_fix_ratio * 100))}%"
        lines.append(f"{c.final_score:>6.1f}  {c.surface:<6} {fix_pct:>5}  {c.path}")
        for sig in c.signals[:3]:
            lines.append(f"        L{sig.line}: [{sig.kind}] {sig.detail}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan repo for implicit state machine candidates.")
    parser.add_argument("--top", type=int, default=20, help="Max candidates to display (default: 20)")
    parser.add_argument("--since", default="60 days ago", help="Git lookback window for hotspot scoring")
    parser.add_argument("--surface", choices=("all", "python", "web", "sql"), default="all")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    parser.add_argument("--no-git", action="store_true", help="Skip git hotspot weighting")
    args = parser.parse_args(argv)

    hotspot_map = {} if args.no_git else {m.path: m for m in calculate_hotspots(parse_git_log(run_git_log(args.since)))}
    report = audit_repo(REPO_ROOT, hotspot_map=hotspot_map, top_n=args.top, surface=args.surface)
    print(report.to_json() if args.as_json else format_terminal(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
