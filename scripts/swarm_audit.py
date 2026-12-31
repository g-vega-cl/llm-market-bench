"""Pure audit ledger, verdict parsing, deduplication, and reporting for auto swarms."""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

VERDICT_RANK = {"PASS": 0, "WARN": 1, "FAIL": 2, "UNVERIFIED": 3}
FILE_LINE_RE = re.compile(r"([A-Za-z0-9_./-]+\.[A-Za-z0-9]+):(\d+)")
REPRO_EVIDENCE_RE = re.compile(r"\bRepro\s*:\s*(.+)", re.IGNORECASE)
SKEPTIC_DECISION_RE = re.compile(r"^\s*(?:[-*]\s*)?(KEEP|DISPROVED)\s+#?(\d+)\s*:\s*(.+?)\s*$", re.IGNORECASE)
NON_EVIDENCE_REPRO = frozenset({"none", "none.", "n/a", "na", "tbd", "unknown", "?", "-"})
SECTION_NAMES = (
    "VERDICT",
    "BLOCKING",
    "NON-BLOCKING",
    "OUT-OF-SCOPE",
    "UNVERIFIED",
    "SIMPLER DESIGN",
)
INLINE_HEADER_RE = re.compile(
    r"(VERDICT|BLOCKING|NON-BLOCKING|OUT-OF-SCOPE|UNVERIFIED|SIMPLER DESIGN):\s*(.*?)(?=\s*\|\s*(?:"
    + "|".join(SECTION_NAMES)
    + r"):|$)",
    re.IGNORECASE,
)


class WorkerStatus(StrEnum):
    """Closed lifecycle statuses for a single swarm worker execution."""

    OK = "OK"
    TIMEOUT = "TIMEOUT"
    ERROR = "ERROR"
    PARSE_ERROR = "PARSE_ERROR"


class RunMode(StrEnum):
    """Supported orchestrator workflow modes."""

    REVIEW = "review"
    PROBE = "probe"
    RACE = "race"
    REPLAY = "replay"


@dataclass(frozen=True)
class WorkerResult:
    """Normalized outcome for one headless pi worker."""

    worker_id: int
    is_baseline: bool
    status: WorkerStatus
    duration_s: float
    input_tokens: int
    output_tokens: int
    raw_text: str
    provider: str = ""
    model: str = ""
    error: str = ""


@dataclass(frozen=True)
class ReviewVerdict:
    """Structured verdict parsed from .pi/agents/reviewer.md output."""

    verdict: str
    blocking: tuple[str, ...]
    non_blocking: tuple[str, ...]
    out_of_scope: tuple[str, ...]
    unverified: tuple[str, ...]
    simpler_design: str = ""


def _clean_items(raw_lines: list[str]) -> tuple[str, ...]:
    items: list[str] = []
    for line in raw_lines:
        cleaned = line.strip().lstrip("-*").strip()
        if not cleaned or cleaned.lower() in {"none", "n/a", "none."}:
            continue
        items.append(cleaned)
    return tuple(items)


def _parse_inline_verdict(text: str) -> dict[str, list[str]]:
    buckets: dict[str, list[str]] = {name: [] for name in SECTION_NAMES}
    for match in INLINE_HEADER_RE.finditer(text):
        key = match.group(1).upper()
        value = match.group(2).strip()
        if value:
            buckets[key].append(value)
    return buckets


def _parse_block_verdict(text: str) -> dict[str, list[str]]:
    buckets: dict[str, list[str]] = {name: [] for name in SECTION_NAMES}
    current: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        matched_header = False
        for name in SECTION_NAMES:
            prefix = f"{name}:"
            if line.upper().startswith(prefix):
                current = name
                remainder = line[len(prefix) :].strip()
                if remainder:
                    buckets[name].append(remainder)
                matched_header = True
                break
        if not matched_header and current is not None:
            buckets[current].append(line)
    return buckets


def parse_review_verdict(text: str) -> ReviewVerdict:
    """Parse a reviewer response (block or pipe-delimited single line) into ReviewVerdict."""
    if not text.strip():
        return ReviewVerdict("UNVERIFIED", (), (), (), ("Empty reviewer response",))

    is_inline = len(text.strip().splitlines()) == 1 and "|" in text and "VERDICT:" in text.upper()
    buckets = _parse_inline_verdict(text) if is_inline else _parse_block_verdict(text)
    raw_verdict = " ".join(buckets["VERDICT"]).upper()
    verdict = "UNVERIFIED"
    for candidate in ("FAIL", "WARN", "PASS", "UNVERIFIED"):
        if candidate in raw_verdict:
            verdict = candidate
            break

    blocking = _clean_items(buckets["BLOCKING"])
    if verdict == "UNVERIFIED" and blocking:
        verdict = "FAIL"
    return ReviewVerdict(
        verdict=verdict,
        blocking=blocking,
        non_blocking=_clean_items(buckets["NON-BLOCKING"])[:5],
        out_of_scope=_clean_items(buckets["OUT-OF-SCOPE"])[:3],
        unverified=_clean_items(buckets["UNVERIFIED"]),
        simpler_design=" ".join(_clean_items(buckets["SIMPLER DESIGN"])),
    )


def _finding_key(item: str) -> str:
    normalized = re.sub(r"\s+", " ", item.strip().lower())
    match = FILE_LINE_RE.search(normalized)
    if match:
        rest = re.sub(r"[^a-z0-9 ]+", "", normalized)
        return f"{match.group(1)}:{match.group(2)}|{rest[:60]}"
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()[:80]


def has_proof_of_bug(item: str, *, repo_root: Path | None = None) -> tuple[bool, str]:
    """Deterministically verify that a BLOCKING finding cites a real file:line and Repro: evidence."""
    file_match = FILE_LINE_RE.search(item)
    if not file_match:
        return False, "missing file:line"

    repro_match = REPRO_EVIDENCE_RE.search(item)
    if not repro_match:
        return False, "missing Repro: evidence"
    repro_val = repro_match.group(1).strip()
    if len(repro_val) < 5 or repro_val.lower() in NON_EVIDENCE_REPRO:
        return False, "empty Repro: evidence"

    if repo_root is not None:
        rel_path = file_match.group(1).lstrip("./")
        line_no = int(file_match.group(2))
        root_resolved = repo_root.resolve()
        target = (root_resolved / rel_path).resolve()
        if not target.is_relative_to(root_resolved) or not target.is_file():
            return False, f"ungrounded file {rel_path}"
        line_count = len(target.read_text(encoding="utf-8", errors="replace").splitlines())
        if line_no < 1 or line_no > line_count:
            return (
                False,
                f"line {line_no} out of range (1..{line_count}) for {rel_path}",
            )

    return True, ""


def filter_blocking_findings(
    findings: Iterable[str],
    *,
    repo_root: Path | None = None,
) -> tuple[list[str], list[str]]:
    """Split deduplicated BLOCKING findings into (proven, dropped_unproven)."""
    proven: list[str] = []
    dropped: list[str] = []
    for item in dedupe_findings(findings):
        ok, reason = has_proof_of_bug(item, repo_root=repo_root)
        if ok:
            proven.append(item)
        else:
            dropped.append(f"{item} [dropped: {reason}]")
    return proven, dropped


def _recompute_verdict(
    blocking: list[str],
    non_blocking: list[str],
    out_of_scope: list[str],
    had_warn: bool,
) -> str:
    if blocking:
        return "FAIL"
    if non_blocking or out_of_scope or had_warn:
        return "WARN"
    return "PASS"


def parse_skeptic_verdict(text: str, total_items: int) -> dict[int, tuple[str, str]]:
    """Parse numbered KEEP/DISPROVED lines from a cold skeptic pass (1-indexed)."""
    decisions: dict[int, tuple[str, str]] = {}
    for raw_line in text.splitlines():
        match = SKEPTIC_DECISION_RE.match(raw_line)
        if not match:
            continue
        idx = int(match.group(2))
        if 1 <= idx <= total_items:
            decisions[idx] = (match.group(1).upper(), match.group(3).strip())
    return decisions


def apply_skeptic_results(
    summary: dict[str, Any],
    candidates: list[str],
    decisions: dict[int, tuple[str, str]],
    *,
    baseline_keys: set[str] | None = None,
) -> dict[str, Any]:
    """Remove skeptic-disproved single-worker findings and recompute verdict (fail-safe: unparsed = KEEP)."""
    disproved_keys: set[str] = set()
    disproved_notes: list[str] = list(summary.get("skeptic_disproved", []))
    for idx, item in enumerate(candidates, start=1):
        verdict_pair = decisions.get(idx)
        if verdict_pair and verdict_pair[0] == "DISPROVED":
            disproved_keys.add(_finding_key(item))
            disproved_notes.append(f"{item} [skeptic: {verdict_pair[1]}]")

    if not disproved_keys:
        return summary

    surviving = [item for item in summary["blocking"] if _finding_key(item) not in disproved_keys]
    single_surviving = [
        item for item in summary.get("single_worker_blocking", []) if _finding_key(item) not in disproved_keys
    ]
    updated = dict(summary)
    updated["blocking"] = surviving
    updated["single_worker_blocking"] = single_surviving
    updated["skeptic_disproved"] = dedupe_findings(disproved_notes)
    updated["skeptic_disproved_count"] = len(updated["skeptic_disproved"])
    updated["verdict"] = _recompute_verdict(
        surviving,
        updated.get("non_blocking", []),
        updated.get("out_of_scope", []),
        had_warn=False,
    )
    if baseline_keys is not None:
        surviving_keys = {_finding_key(item) for item in surviving}
        updated["baseline_blocking_count"] = len(surviving_keys & baseline_keys)
        updated["swarm_unique_blocking_count"] = (
            len(surviving_keys - baseline_keys) if updated.get("baseline_succeeded", False) else 0
        )
    else:
        updated["baseline_blocking_count"] = min(int(updated.get("baseline_blocking_count", 0)), len(surviving))
        updated["swarm_unique_blocking_count"] = min(int(updated.get("swarm_unique_blocking_count", 0)), len(surviving))
    return updated


def dedupe_findings(findings: Iterable[str]) -> list[str]:
    """Deduplicate findings by normalized file:line prefix and wording while preserving order."""
    seen: set[str] = set()
    unique: list[str] = []
    for item in findings:
        cleaned = re.sub(r"\s+", " ", item.strip())
        if not cleaned:
            continue
        key = _finding_key(cleaned)
        if key not in seen:
            seen.add(key)
            unique.append(cleaned)
    return unique


def _count_tokens(results: list[WorkerResult]) -> tuple[int, int, int]:
    inp = sum(r.input_tokens for r in results)
    out = sum(r.output_tokens for r in results)
    return inp, out, inp + out


def baseline_blocking_keys(results: list[WorkerResult], *, repo_root: Path | None = None) -> set[str]:
    """Return normalized finding keys for proven BLOCKING findings reported by baseline worker(s)."""
    raw: list[str] = []
    for res in results:
        if res.is_baseline and res.status == WorkerStatus.OK:
            verdict = parse_review_verdict(res.raw_text)
            if verdict.verdict != "UNVERIFIED":
                raw.extend(verdict.blocking)
    proven, _ = filter_blocking_findings(raw, repo_root=repo_root)
    return {_finding_key(item) for item in proven}


def _collect_parsed_sections(
    parsed: list[tuple[WorkerResult, ReviewVerdict]],
) -> tuple[list[str], list[str], list[str], list[str], list[str], dict[str, int], bool]:
    baseline_blocking: list[str] = []
    extra_blocking: list[str] = []
    all_non_blocking: list[str] = []
    all_out_of_scope: list[str] = []
    all_unverified: list[str] = []
    support_counts: dict[str, int] = {}
    had_warn = False

    for res, v in parsed:
        had_warn = had_warn or v.verdict == "WARN"
        for key in {_finding_key(item) for item in dedupe_findings(v.blocking)}:
            support_counts[key] = support_counts.get(key, 0) + 1
        target = baseline_blocking if res.is_baseline else extra_blocking
        target.extend(v.blocking)
        all_non_blocking.extend(v.non_blocking)
        all_out_of_scope.extend(v.out_of_scope)
        all_unverified.extend(v.unverified)

    return (
        baseline_blocking,
        extra_blocking,
        all_non_blocking,
        all_out_of_scope,
        all_unverified,
        support_counts,
        had_warn,
    )


def aggregate_reviews(results: list[WorkerResult], *, repo_root: Path | None = None) -> dict[str, Any]:
    """Aggregate parallel reviewer WorkerResults with deterministic proof-of-bug filtering."""
    total = len(results)
    parsed = [
        (res, verdict)
        for res in results
        if res.status == WorkerStatus.OK and (verdict := parse_review_verdict(res.raw_text)).verdict != "UNVERIFIED"
    ]
    failed = total - len(parsed)
    inp, out, total_tokens = _count_tokens(results)
    providers = sorted({r.provider for r in results if r.provider})
    models = sorted({r.model for r in results if r.model})

    if not parsed:
        return {
            "verdict": "UNVERIFIED",
            "exit_code": 1,
            "succeeded": 0,
            "failed": failed,
            "blocking": [],
            "dropped_blocking": [],
            "dropped_blocking_count": 0,
            "single_worker_blocking": [],
            "skeptic_disproved": [],
            "skeptic_disproved_count": 0,
            "non_blocking": [],
            "out_of_scope": [],
            "unverified": [f"0/{total} workers succeeded"],
            "baseline_succeeded": False,
            "baseline_blocking_count": 0,
            "swarm_unique_blocking_count": 0,
            "input_tokens": inp,
            "output_tokens": out,
            "total_tokens": total_tokens,
            "providers": providers,
            "models": models,
        }

    (
        baseline_blocking,
        extra_blocking,
        all_non_blocking,
        all_out_of_scope,
        all_unverified,
        support_counts,
        had_warn,
    ) = _collect_parsed_sections(parsed)
    if failed > 0:
        all_unverified.append(f"UNVERIFIED: {failed}/{total} workers failed")

    baseline_ok = any(res.is_baseline for res, _ in parsed)
    deduped_baseline, dropped_baseline = filter_blocking_findings(baseline_blocking, repo_root=repo_root)
    deduped_extra, dropped_extra = filter_blocking_findings(extra_blocking, repo_root=repo_root)
    baseline_keys = {_finding_key(item) for item in deduped_baseline}
    unique_extra = [item for item in deduped_extra if _finding_key(item) not in baseline_keys] if baseline_ok else []
    all_blocking = dedupe_findings([*deduped_baseline, *deduped_extra])
    dropped_blocking = dedupe_findings([*dropped_baseline, *dropped_extra])
    single_worker_blocking = [item for item in all_blocking if support_counts.get(_finding_key(item), 1) <= 1]
    non_blocking = dedupe_findings(all_non_blocking)[:5]
    out_of_scope = dedupe_findings(all_out_of_scope)[:3]
    verdict_label = _recompute_verdict(all_blocking, non_blocking, out_of_scope, had_warn)

    return {
        "verdict": verdict_label,
        "exit_code": 0,
        "succeeded": len(parsed),
        "failed": failed,
        "blocking": all_blocking,
        "dropped_blocking": dropped_blocking,
        "dropped_blocking_count": len(dropped_blocking),
        "single_worker_blocking": single_worker_blocking,
        "skeptic_disproved": [],
        "skeptic_disproved_count": 0,
        "non_blocking": non_blocking,
        "out_of_scope": out_of_scope,
        "unverified": dedupe_findings(all_unverified),
        "baseline_succeeded": baseline_ok,
        "baseline_blocking_count": len(deduped_baseline),
        "swarm_unique_blocking_count": len(unique_extra),
        "input_tokens": inp,
        "output_tokens": out,
        "total_tokens": total_tokens,
        "providers": providers,
        "models": models,
    }


def default_ledger_path() -> Path:
    """Return host-state JSONL ledger path outside the git checkout."""
    xdg_data = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data) if xdg_data else Path.home() / ".local" / "share"
    return base / "llm-market-bench" / "swarm-audit" / "runs.jsonl"


def append_run(record: dict[str, Any], path: Path | None = None) -> Path:
    """Append one JSONL audit record with UTC timestamp."""
    target = path or default_ledger_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {"recorded_at": datetime.now(UTC).isoformat(), **record}
    with target.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, sort_keys=True) + "\n")
    return target


def load_runs(path: Path | None = None) -> list[dict[str, Any]]:
    """Load JSONL audit records, returning [] if ledger does not yet exist."""
    target = path or default_ledger_path()
    if not target.exists():
        return []
    runs: list[dict[str, Any]] = []
    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            runs.append(json.loads(line))
        except json.JSONDecodeError:
            logger.exception("Skipping malformed swarm audit row")
    return runs


def fetch_proxy_models(
    proxy_url: str,
    master_key: str | None,
    since_iso: str,
    timeout_s: float = 5.0,
) -> list[dict[str, str]]:
    """Best-effort fetch of routed provider/model pairs from proxy /v1/logs."""
    if not master_key:
        return []
    url = f"{proxy_url.rstrip('/')}/logs?limit=50&offset=0"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {master_key}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        logger.exception("Failed to fetch proxy routing telemetry")
        return []

    rows: list[dict[str, str]] = []
    for entry in data.get("logs", []):
        ts = str(entry.get("timestamp") or "")
        if since_iso and ts and ts < since_iso:
            continue
        provider = str(entry.get("routed_provider") or "")
        model = str(entry.get("routed_model") or "")
        if provider or model:
            rows.append(
                {
                    "provider": provider,
                    "model": model,
                    "billing": str(entry.get("billing") or "free"),
                }
            )
    return rows


def build_report(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize per-mode quality lift per 100k tokens and keep/cut recommendation."""
    modes: dict[str, dict[str, Any]] = {}
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in runs:
        mode = str(row.get("mode") or "unknown")
        grouped.setdefault(mode, []).append(row)

    for mode, items in sorted(grouped.items()):
        total_tokens = sum(int(r.get("total_tokens") or 0) for r in items)
        wall_s = sum(float(r.get("wall_clock_s") or 0.0) for r in items)
        baseline_items = [r for r in items if r.get("baseline_succeeded", True) is not False]
        baseline_tokens = sum(int(r.get("total_tokens") or 0) for r in baseline_items)
        baseline_hits = sum(int(r.get("baseline_blocking_count") or 0) for r in baseline_items)
        extra_hits = sum(int(r.get("swarm_unique_blocking_count") or r.get("extra_wins") or 0) for r in baseline_items)
        providers = sorted({p for r in items for p in r.get("providers", []) if p})
        lift_per_100k = (extra_hits / baseline_tokens * 100_000.0) if baseline_tokens > 0 else 0.0
        if len(baseline_items) < 5:
            verdict = "NEEDS_DATA"
        elif extra_hits > 0:
            verdict = "KEEP"
        else:
            verdict = "CUT"
        modes[mode] = {
            "runs": len(items),
            "baseline_runs": len(baseline_items),
            "total_tokens": total_tokens,
            "avg_wall_clock_s": round(wall_s / len(items), 2),
            "baseline_hits": baseline_hits,
            "extra_hits": extra_hits,
            "lift_per_100k_tokens": round(lift_per_100k, 3),
            "providers": providers,
            "recommendation": verdict,
        }
    return {"total_runs": len(runs), "modes": modes}


def format_report(report: dict[str, Any]) -> str:
    """Format the audit summary report as a compact terminal table."""
    if not report["modes"]:
        return "No swarm audit runs recorded yet."
    lines = [
        f"Swarm audit summary ({report['total_runs']} runs)",
        "mode      runs  base_ok  tokens    avg_s  base  extra  lift/100k  rec         providers",
    ]
    for mode, stats in report["modes"].items():
        providers = ",".join(stats["providers"]) or "-"
        lines.append(
            f"{mode:<9} {stats['runs']:>4}  {stats.get('baseline_runs', stats['runs']):>7}  "
            f"{stats['total_tokens']:>6}  {stats['avg_wall_clock_s']:>5.1f}  "
            f"{stats['baseline_hits']:>4}  {stats['extra_hits']:>5}  {stats['lift_per_100k_tokens']:>9.2f}  "
            f"{stats['recommendation']:<10}  {providers}"
        )
    return "\n".join(lines)
