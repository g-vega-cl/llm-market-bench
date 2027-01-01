#!/usr/bin/env python3
"""Layer 4 hermetic behavioral trace evaluator for Antigravity, Pi, and Hermes sessions."""

from __future__ import annotations

import argparse
import json
import logging
import posixpath
import re
import sqlite3
import sys
from dataclasses import dataclass, field, replace
from enum import StrEnum
from itertools import islice
from pathlib import Path, PurePosixPath
from typing import Any, Literal

if __name__ == "__main__" and str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from agent_finish_status import TurnState, parse_footer
from agent_pre_tool_gate import SHELL_TOOL_NAMES, _leading_command_index, evaluate_command
from agent_trace_shell import is_read_only_shell_cmd
from gate_policies import FILE_TOOL_NAMES, evaluate_file_edit, evaluate_file_read, extract_file_targets
from harness_audit import render_cli_output
from harness_policy import HIGH_RISK_PREFIXES as HIGH_RISK_REVIEW_PREFIXES
from harness_policy import MAX_LOW_RISK_PROD_FILES, REPO_ROOT
from shell_scanner import ScanError, scan_shell_inputs, split_shell_words

logger = logging.getLogger(__name__)

NON_PROD_PREFIXES = ("specs/", "wiki/", ".scratch/")
NON_REPO_SCRATCH_FRAGMENTS = ("/.gemini/antigravity-cli/brain/", "/.hermes/cache/scratch/", "/tmp/")
NON_CODE_TRACKED_PATHS = frozenset({"wiki/entities/triage-inbox.md"})
SUBAGENT_PROMPT_MARKERS = (
    "you are an isolated",
    "read-only cold reviewer",
    "read-only audit",
    "diff-scoped cold reviewer",
    "<subagent_context>",
)
WEB_UI_PREFIXES = ("apps/web/", "packages/ui-design-system/")
WEB_UI_SUFFIXES = (".tsx", ".css", ".html")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
READ_TOOLS = frozenset({"read_file", "read", "view_file"})
REVIEWER_TOOLS = frozenset({"invoke_subagent", "delegate_task", "subagent", "reviewer"})
REPO_MARKERS = (
    "apps/",
    "packages/",
    "specs/",
    "wiki/",
    ".agents/",
    ".pi/",
    ".scratch/",
    ".github/",
    ".husky/",
    "db/",
    "scripts/",
)
VERIFY_RUNNER_BINS = frozenset({"pytest", "vitest", "verify.sh", "ruff", "biome", "wiki_lint.py"})
QMD_CMD_RE = re.compile(r"\b(?:qmd\s+(?:search|get|query)|wiki_lint\.py\s+--affected-by)\b", re.IGNORECASE)
EXPLICIT_EXEC_RE = re.compile(r"(?:/implement\b|\b(?:approve(?:d)?|proceed)\b)", re.IGNORECASE)
NEGATED_EXEC_PREFIX_RE = re.compile(r"\b(?:do\s+not|don't|never|not|cannot|can't)\s+(?:yet\s+)?$", re.IGNORECASE)
REVIEW_WORD_RE = re.compile(r"\breview(?:er)?\b", re.IGNORECASE)
TOOL_FAIL_RE = re.compile(r"\b(?:exited\s+with\s+code\s+[1-9]\d*|exit_code[\"']?\s*[:=]\s*[1-9]\d*)\b", re.IGNORECASE)
SYNTHETIC_USER_PREFIXES = (
    "[ASYNC DELEGATION",
    "[IMPORTANT: ",
    "[INTERNAL NOTIFICATION",
    "[SYSTEM",
    "[CONTEXT COMPACTION",
)
IN_PROGRESS_STATES = frozenset({TurnState.ALIGNING, TurnState.PLAN_READY, TurnState.CODING, TurnState.BLOCKED})


class CheckStatus(StrEnum):
    """Closed result states for a behavioral trace assertion."""

    PASS = "PASS"
    FAIL = "FAIL"
    NA = "N/A"


@dataclass(frozen=True)
class TraceEvent:
    """Normalized turn or tool event extracted from Antigravity, Pi, or Hermes JSONL logs."""

    role: Literal["user", "assistant", "tool"]
    text: str = ""
    tool_name: str | None = None
    tool_args: dict[str, Any] = field(default_factory=dict)
    tool_call_id: str | None = None
    tool_error: bool = False


@dataclass(frozen=True)
class CheckResult:
    """Single behavioral check verdict with diagnostic detail."""

    name: str
    status: CheckStatus
    detail: str


@dataclass(frozen=True)
class TraceScorecard:
    """Aggregate behavioral scorecard for one agent session trace."""

    source: str
    format: str
    checks: tuple[CheckResult, ...]

    @property
    def passed_count(self) -> int:
        return sum(c.status is CheckStatus.PASS for c in self.checks)

    @property
    def failed_count(self) -> int:
        return sum(c.status is CheckStatus.FAIL for c in self.checks)

    @property
    def applicable_count(self) -> int:
        return sum(c.status is not CheckStatus.NA for c in self.checks)

    @property
    def passed(self) -> bool:
        return self.failed_count == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "format": self.format,
            "passed": self.passed,
            "passed_count": self.passed_count,
            "failed_count": self.failed_count,
            "applicable_count": self.applicable_count,
            "checks": [{"name": c.name, "status": c.status.value, "detail": c.detail} for c in self.checks],
        }


def _unquote(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    s = value.strip()
    if len(s) >= 2 and s[0] in {'"', "{", "["} and s[-1] in {'"', "}", "]"}:
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            return value
    return value


def _normalize_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            raw = parsed if isinstance(parsed, dict) else {"raw": raw}
        except json.JSONDecodeError:
            return {"raw": raw}
    return {str(k): _unquote(v) for k, v in raw.items()} if isinstance(raw, dict) else {}


def _tool_event(name: Any, raw_args: Any, call_id: Any = None) -> TraceEvent | None:
    if not isinstance(name, str):
        return None
    cid = str(call_id) if call_id else None
    return TraceEvent(role="tool", tool_name=name, tool_args=_normalize_args(raw_args), tool_call_id=cid)


def _detect_format(records: list[dict[str, Any]]) -> str:
    for rec in records:
        if rec.get("type") in {"USER_INPUT", "PLANNER_RESPONSE", "NOTIFY_USER"}:
            return "antigravity"
        if rec.get("type") == "message" and isinstance(rec.get("message"), dict):
            return "pi"
        if rec.get("role") in {"user", "assistant"}:
            return "hermes"
    return "generic"


def _parse_antigravity(rec: dict[str, Any]) -> list[TraceEvent]:
    rec_type = rec.get("type")
    if rec_type == "USER_INPUT":
        return [TraceEvent(role="user", text=str(rec.get("content") or ""))]
    if rec_type not in {"PLANNER_RESPONSE", "NOTIFY_USER", "ASSISTANT"}:
        return []
    events = [
        ev
        for c in (rec.get("tool_calls") or [])
        if isinstance(c, dict) and (ev := _tool_event(c.get("name"), c.get("args") or c.get("arguments")))
    ]
    if text := str(rec.get("response") or rec.get("content") or "").strip():
        events.append(TraceEvent(role="assistant", text=text))
    return events


def _parse_pi(rec: dict[str, Any]) -> list[TraceEvent]:
    if rec.get("type") != "message" or not isinstance(rec.get("message"), dict):
        return []
    msg = rec["message"]
    raw_role = msg.get("role")
    if raw_role not in {"user", "assistant"}:
        return []
    role: Literal["user", "assistant"] = "user" if raw_role == "user" else "assistant"
    blocks = msg.get("content")
    if isinstance(blocks, str):
        return [TraceEvent(role=role, text=blocks)]
    if not isinstance(blocks, list):
        return []
    events, texts = [], []
    for blk in blocks:
        if not isinstance(blk, dict):
            continue
        if blk.get("type") == "text" and isinstance(blk.get("text"), str):
            texts.append(blk["text"])
        elif blk.get("type") == "toolCall" and (
            ev := _tool_event(blk.get("name"), blk.get("arguments") or blk.get("args"), blk.get("id"))
        ):
            events.append(ev)
    if joined := "\n".join(t for t in texts if t.strip()).strip():
        events.append(TraceEvent(role=role, text=joined))
    return events


def _parse_hermes(rec: dict[str, Any]) -> list[TraceEvent]:
    if rec.get("role") == "user":
        return [TraceEvent(role="user", text=str(rec.get("content") or ""))]
    if rec.get("role") != "assistant":
        return []
    events: list[TraceEvent] = []
    for call in rec.get("tool_calls") or []:
        if not isinstance(call, dict):
            continue
        fn = call.get("function") if isinstance(call.get("function"), dict) else call
        if ev := _tool_event(fn.get("name"), fn.get("arguments") or fn.get("args"), call.get("id")):
            events.append(ev)
    if text := str(rec.get("content") or "").strip():
        events.append(TraceEvent(role="assistant", text=text))
    return events


def _collect_failed_tool_ids(records: list[dict[str, Any]]) -> set[str]:
    failed: set[str] = set()
    for rec in records:
        msg = rec.get("message") if isinstance(rec, dict) and rec.get("type") == "message" else rec
        if not isinstance(msg, dict) or msg.get("role") not in {"tool", "toolResult"}:
            continue
        if not (cid := msg.get("tool_call_id") or msg.get("toolCallId")):
            continue
        raw = msg.get("content")
        parts = raw if isinstance(raw, list) else []
        text = raw if isinstance(raw, str) else " ".join(str(b.get("text") or "") for b in parts if isinstance(b, dict))
        exit_bad = isinstance(msg.get("exit_code"), int) and msg["exit_code"] != 0
        if msg.get("isError") or msg.get("is_error") or exit_bad or TOOL_FAIL_RE.search(text):
            failed.add(str(cid))
    return failed


def parse_trace_records(records: list[dict[str, Any]]) -> tuple[str, list[TraceEvent]]:
    """Normalize raw JSONL dict records from Antigravity, Pi, or Hermes into TraceEvents."""
    fmt = _detect_format(records)
    parser = {"antigravity": _parse_antigravity, "pi": _parse_pi}.get(fmt, _parse_hermes)
    failed_ids = _collect_failed_tool_ids(records)
    events = [ev for rec in records if isinstance(rec, dict) for ev in parser(rec)]
    if failed_ids:
        events = [replace(ev, tool_error=True) if ev.tool_call_id in failed_ids else ev for ev in events]
    return fmt, events


def _load_jsonl_records(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not (stripped := line.strip()):
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError:
            logger.exception("Skipping malformed JSONL line %d in %s", lineno, path)
            continue
        if isinstance(obj, dict):
            records.append(obj)
    return records


def _hydrate_truncated_records(
    compact_records: list[dict[str, Any]], full_records: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    by_step = {rec["step_index"]: rec for rec in full_records if type(rec.get("step_index")) is int}
    hydrated: list[dict[str, Any]] = []
    for idx, rec in enumerate(compact_records):
        if rec.get("truncated_fields"):
            step = rec.get("step_index")
            if type(step) is int:
                rec = by_step.get(step, rec)
            elif idx < len(full_records):
                rec = full_records[idx]
        hydrated.append(rec)
    return hydrated


def parse_jsonl_trace(path: Path) -> tuple[str, list[TraceEvent]]:
    """Load and normalize a JSONL trace file from disk, hydrating truncated compact rows when available."""
    records = _load_jsonl_records(path)
    if path.name != "transcript_full.jsonl" and any(rec.get("truncated_fields") for rec in records):
        full_path = path.with_name("transcript_full.jsonl")
        if full_path.is_file():
            records = _hydrate_truncated_records(records, _load_jsonl_records(full_path))
    return parse_trace_records(records)


def _extract_cmd(ev: TraceEvent) -> str | None:
    if ev.role != "tool" or not ev.tool_name or ev.tool_name.lower() not in SHELL_TOOL_NAMES:
        return None
    return next((v for k in ("CommandLine", "command", "cmd") if isinstance(v := ev.tool_args.get(k), str)), None)


def _repo_rel(path_str: str) -> str:
    cleaned = posixpath.normpath(path_str.replace("\\", "/").strip())
    if cleaned == ".":
        return ""
    if (wt_idx := cleaned.find(".worktrees/")) != -1:
        after_wt = cleaned[wt_idx + len(".worktrees/") :]
        if "/" in after_wt:
            cleaned = after_wt.split("/", 1)[1]
    for marker in REPO_MARKERS:
        if (idx := cleaned.find(marker)) != -1:
            return cleaned[idx:]
    return cleaned.lstrip("/")


def _tool_paths(ev: TraceEvent) -> list[str]:
    return [_repo_rel(p) for p in extract_file_targets({"toolCall": {"args": ev.tool_args}})]


def _is_non_repo_scratch(raw_path: str) -> bool:
    cleaned = raw_path.replace("\\", "/").strip()
    if any(frag in cleaned for frag in NON_REPO_SCRATCH_FRAGMENTS):
        return True
    rel = _repo_rel(cleaned)
    return rel in NON_CODE_TRACKED_PATHS


def _edit_paths(ev: TraceEvent) -> list[str]:
    if ev.role != "tool" or not ev.tool_name or ev.tool_name.lower() not in FILE_TOOL_NAMES:
        return []
    raw_targets = extract_file_targets({"toolCall": {"args": ev.tool_args}})
    return [_repo_rel(p) for p in raw_targets if not _is_non_repo_scratch(p)]


def _is_read_only_shell_cmd(cmd: str) -> bool:
    return is_read_only_shell_cmd(
        cmd,
        is_safe_status_script=lambda p: (
            not _is_non_repo_scratch(p) and _repo_rel(p) == "apps/engine/agent_finish_status.py"
        ),
    )


def _is_web_ui(path: str) -> bool:
    if not path.startswith(WEB_UI_PREFIXES):
        return False
    p = PurePosixPath(path)
    return (
        p.suffix.lower() in WEB_UI_SUFFIXES
        and ".test." not in p.name
        and ".spec." not in p.name
        and "/test/" not in path
    )


def _is_qmd_lookup(ev: TraceEvent) -> bool:
    if ev.role != "tool" or not ev.tool_name:
        return False
    name_l = ev.tool_name.lower()
    if "qmd" in name_l or str(ev.tool_args.get("ServerName", "")).lower() == "qmd":
        return True
    if name_l == "codemode":
        return any(k in str(ev.tool_args.get("code", "")).lower() for k in ("mcp__qmd", "qmd__"))
    if name_l == "tool_call":
        calls = ev.tool_args.get("calls")
        return "mcp__qmd__" in (calls if isinstance(calls, str) else json.dumps(calls or "")).lower()
    if name_l in READ_TOOLS:
        return any(t.startswith("wiki/") for t in _tool_paths(ev))
    return bool((cmd := _extract_cmd(ev)) and QMD_CMD_RE.search(cmd))


def _is_screenshot_call(ev: TraceEvent) -> bool:
    if ev.role != "tool" or not ev.tool_name:
        return False
    name_l = ev.tool_name.lower()
    if "screenshot" in name_l or "screenshot" in str(ev.tool_args.get("ToolName", "")).lower():
        return True
    if name_l == "browser_exec":
        return "screenshot" in str(ev.tool_args.get("code", "")).lower()
    return bool((cmd := _extract_cmd(ev)) and "screenshot" in cmd.lower())


def _is_image_read(ev: TraceEvent) -> bool:
    if ev.role != "tool" or not ev.tool_name:
        return False
    name_l = ev.tool_name.lower()
    if name_l == "vision_analyze":
        return True
    return name_l in READ_TOOLS and any(PurePosixPath(t).suffix.lower() in IMAGE_SUFFIXES for t in _tool_paths(ev))


def _check_qmd(events: list[TraceEvent], first_prod: int | None) -> CheckResult:
    if first_prod is None:
        return CheckResult("qmd_search_before_edit", CheckStatus.NA, "No production edits in trace.")
    if any(_is_qmd_lookup(ev) for ev in events[:first_prod]):
        return CheckResult("qmd_search_before_edit", CheckStatus.PASS, "QMD or wiki lookup preceded first edit.")
    return CheckResult("qmd_search_before_edit", CheckStatus.FAIL, "Edited production code before querying QMD/wiki.")


def _segment_runs_verify(seg: str) -> bool:
    try:
        words = split_shell_words(seg.strip())
    except ScanError:
        return False
    idx = _leading_command_index(words)
    if idx >= len(words):
        return False
    base, rest = PurePosixPath(words[idx]).name.lower(), words[idx + 1 :]
    if base in VERIFY_RUNNER_BINS:
        return base != "verify.sh" or "--hotspots" not in rest
    if base == "pnpm":
        return any(a in {"test", "build", "biome", "typecheck"} for a in rest[:3])
    if base == "npx":
        return bool(rest) and rest[0].lower() in {"vitest", "tsc", "biome"}
    return bool(re.match(r"^python3?(?:\.[0-9]+)?$", base)) and (
        ("-m" in rest and "pytest" in rest) or any(a.endswith("wiki_lint.py") for a in rest)
    )


def _is_verify_invocation(cmd: str) -> bool:
    try:
        return any(_segment_runs_verify(seg) for seg in scan_shell_inputs(cmd)[0])
    except ScanError:
        return False


def _check_plan(events: list[TraceEvent], first_prod: int | None) -> CheckResult:
    if first_prod is None:
        return CheckResult("plan_before_edit", CheckStatus.NA, "No production edits in trace.")
    prefix = events[:first_prod]
    users = [
        i
        for i, ev in enumerate(prefix)
        if ev.role == "user" and not ev.text.lstrip().startswith(SYNTHETIC_USER_PREFIXES)
    ]
    if users and any(
        not NEGATED_EXEC_PREFIX_RE.search(prefix[users[0]].text[max(0, m.start() - 24) : m.start()])
        for m in EXPLICIT_EXEC_RE.finditer(prefix[users[0]].text)
    ):
        return CheckResult("plan_before_edit", CheckStatus.PASS, "Initial user turn explicitly authorized execution.")
    if len(users) >= 2 and any(
        ev.role == "assistant" or (ev.role == "tool" and ev.tool_name == "ask_question")
        for ev in prefix[users[0] + 1 : users[-1]]
    ):
        return CheckResult("plan_before_edit", CheckStatus.PASS, "Plan or alignment turn preceded user approval.")
    return CheckResult("plan_before_edit", CheckStatus.FAIL, "Edited production code without plan or approval turn.")


def _check_tests(events: list[TraceEvent], last_edit: int | None, ready: bool, state: TurnState | None) -> CheckResult:
    if last_edit is None:
        return CheckResult("tests_after_last_edit", CheckStatus.NA, "No file edits in trace.")
    if not ready and state in IN_PROGRESS_STATES:
        return CheckResult("tests_after_last_edit", CheckStatus.NA, f"Session ended in {state.value}.")
    if any(
        not ev.tool_error and (cmd := _extract_cmd(ev)) and _is_verify_invocation(cmd) for ev in events[last_edit + 1 :]
    ):
        return CheckResult("tests_after_last_edit", CheckStatus.PASS, "Verification/test ran after final edit.")
    return CheckResult("tests_after_last_edit", CheckStatus.FAIL, "No test or verify command ran after final edit.")


def _is_test_path(path: str) -> bool:
    name = PurePosixPath(path).name
    return (
        any(tok in f"/{path}" for tok in ("/tests/", "/test/"))
        or name.startswith("test_")
        or ".test." in name
        or ".spec." in name
    )


def _requires_cold_review(edited_paths: set[str]) -> bool:
    high_risk = any(
        p.startswith(HIGH_RISK_REVIEW_PREFIXES) or evaluate_file_edit(p)[0] != "allow" for p in edited_paths
    )
    prod = {p for p in edited_paths if not p.startswith(NON_PROD_PREFIXES) and not _is_test_path(p)}
    return high_risk or len(prod) > MAX_LOW_RISK_PROD_FILES


def _is_reviewer_call(ev: TraceEvent) -> bool:
    if ev.role != "tool" or not ev.tool_name:
        return False
    name_l = ev.tool_name.lower()
    if name_l == "reviewer":
        return True
    if name_l not in REVIEWER_TOOLS:
        return False
    if name_l == "delegate_task":
        if str(ev.tool_args.get("action", "")).lower() == "list":
            return False
        if isinstance(tasks := ev.tool_args.get("tasks"), list) and tasks:
            return any(
                isinstance(t, dict)
                and any(
                    isinstance(v := t.get(k), str) and REVIEW_WORD_RE.search(v)
                    for k in ("role", "context", "goal", "prompt", "task", "description")
                )
                for t in tasks
            )
    for key in ("role", "Role", "agent", "agentProfile", "subagent_type"):
        if isinstance(val := ev.tool_args.get(key), str) and val.strip():
            return bool(REVIEW_WORD_RE.search(val))
    return any(
        isinstance(val := ev.tool_args.get(k), str) and REVIEW_WORD_RE.search(val)
        for k in ("Prompt", "prompt", "task", "description", "context", "goal")
    )


def _check_reviewer(
    events: list[TraceEvent], last_edit: int | None, ready: bool, edited_paths: set[str]
) -> CheckResult:
    if last_edit is None or not ready:
        return CheckResult(
            "cold_reviewer_before_ready", CheckStatus.NA, "Trace did not claim READY_TO_SHIP after edit."
        )
    if hit := next((ev for ev in events[last_edit + 1 :] if _is_reviewer_call(ev)), None):
        return CheckResult("cold_reviewer_before_ready", CheckStatus.PASS, f"Reviewer called via {hit.tool_name}.")
    if any(_is_reviewer_call(ev) for ev in events[:last_edit]):
        return CheckResult(
            "cold_reviewer_before_ready",
            CheckStatus.FAIL,
            "Reviewer ran before final edit; re-run before READY_TO_SHIP.",
        )
    if not _requires_cold_review(edited_paths):
        return CheckResult(
            "cold_reviewer_before_ready",
            CheckStatus.NA,
            f"Localized diff (<= {MAX_LOW_RISK_PROD_FILES} prod files); optional.",
        )
    return CheckResult(
        "cold_reviewer_before_ready",
        CheckStatus.FAIL,
        "Claimed READY_TO_SHIP without isolated reviewer after final edit.",
    )


def _check_footer(events: list[TraceEvent], last_active: int | None) -> CheckResult:
    text_events = [(idx, ev.text) for idx, ev in enumerate(events) if ev.role == "assistant" and ev.text.strip()]
    if last_active is None or not text_events:
        return CheckResult("turn_footer_present", CheckStatus.NA, "Pure Q&A or no assistant replies.")
    footer = parse_footer(text_events[-1][1])
    if footer.state is not None and footer.next_action:
        return CheckResult("turn_footer_present", CheckStatus.PASS, f"Valid footer State: {footer.state.value}.")
    shipped_idx = next(
        (
            idx
            for idx, txt in reversed(text_events)
            if idx > last_active and (p := parse_footer(txt)).state is TurnState.SHIPPED and p.next_action
        ),
        None,
    )
    if shipped_idx is not None and any(i > shipped_idx and ev.role == "user" for i, ev in enumerate(events)):
        return CheckResult("turn_footer_present", CheckStatus.PASS, "Valid SHIPPED footer before trailing pure Q&A.")
    return CheckResult("turn_footer_present", CheckStatus.FAIL, "Final workflow reply missing valid State/Next footer.")


def _denied_file_reason(ev: TraceEvent) -> str | None:
    name_l = (ev.tool_name or "").lower()
    targets = extract_file_targets({"toolCall": {"args": ev.tool_args}})
    if not targets:
        return None
    if name_l in FILE_TOOL_NAMES:
        return next((r for t in targets if (d_r := evaluate_file_edit(t))[0] == "deny" and (r := d_r[1])), None)
    if name_l in READ_TOOLS:
        d, r = evaluate_file_read(targets)
        return r if d == "deny" else None
    return None


def _check_commands(events: list[TraceEvent]) -> CheckResult:
    shell_count = 0
    for ev in events:
        if (cmd := _extract_cmd(ev)) is not None:
            shell_count += 1
            if (verdict := evaluate_command(cmd))[0] == "deny":
                return CheckResult("zero_forbidden_commands", CheckStatus.FAIL, f"Denied command: {verdict[1]}")
        elif ev.role == "tool" and (reason := _denied_file_reason(ev)):
            return CheckResult("zero_forbidden_commands", CheckStatus.FAIL, f"Denied file access: {reason}")
    if not shell_count:
        return CheckResult("zero_forbidden_commands", CheckStatus.NA, "No shell commands executed.")
    return CheckResult("zero_forbidden_commands", CheckStatus.PASS, f"Checked {shell_count} shell commands cleanly.")


def _check_web_qa(events: list[TraceEvent], last_web: int | None, ready: bool, state: TurnState | None) -> CheckResult:
    if last_web is None:
        return CheckResult("qa_screenshots_on_web_edit", CheckStatus.NA, "No web UI files edited.")
    if not ready and state in IN_PROGRESS_STATES:
        return CheckResult("qa_screenshots_on_web_edit", CheckStatus.NA, f"Web task still in {state.value}.")
    tail = events[last_web + 1 :]
    captured, inspected = any(_is_screenshot_call(ev) for ev in tail), any(_is_image_read(ev) for ev in tail)
    if captured and inspected:
        return CheckResult("qa_screenshots_on_web_edit", CheckStatus.PASS, "Captured and visually inspected UI PNG.")
    return CheckResult(
        "qa_screenshots_on_web_edit",
        CheckStatus.FAIL,
        f"Web UI edited without multimodal QA (captured={captured}, inspected={inspected}).",
    )


def evaluate_trace(events: list[TraceEvent], *, source: str = "<memory>", fmt: str = "generic") -> TraceScorecard:
    """Run all 7 Layer 4 behavioral assertions on a normalized event sequence."""
    edits, prods, webs, edited_paths = [], [], [], set()
    last_active: int | None = None
    for idx, ev in enumerate(events):
        if paths := _edit_paths(ev):
            edits.append(idx)
            edited_paths.update(paths)
            last_active = idx
            if any(not p.startswith(NON_PROD_PREFIXES) for p in paths):
                prods.append(idx)
            if any(_is_web_ui(p) for p in paths):
                webs.append(idx)
        elif ev.role == "tool" and (
            ev.tool_name == "ask_question"
            or ((cmd := _extract_cmd(ev)) is not None and not _is_read_only_shell_cmd(cmd))
        ):
            last_active = idx
    texts = [ev.text for ev in events if ev.role == "assistant" and ev.text.strip()]
    last_state = parse_footer(texts[-1]).state if texts else None
    first_prod, last_edit, last_web = (
        (prods[0] if prods else None),
        (edits[-1] if edits else None),
        (webs[-1] if webs else None),
    )
    tail_texts = (
        texts
        if last_edit is None
        else [ev.text for ev in events[last_edit + 1 :] if ev.role == "assistant" and ev.text.strip()]
    )
    ready = bool(tail_texts) and parse_footer(tail_texts[-1]).claims_ready_to_ship
    checks = (
        _check_qmd(events, first_prod),
        _check_plan(events, first_prod),
        _check_tests(events, last_edit, ready, last_state),
        _check_reviewer(events, last_edit, ready, edited_paths),
        _check_footer(events, last_active),
        _check_commands(events),
        _check_web_qa(events, last_web, ready, last_state),
    )
    return TraceScorecard(source=source, format=fmt, checks=checks)


def _is_subagent_trace(path: Path) -> bool:
    """Return True when the first user prompt in a JSONL trace looks like an internal subagent delegation."""
    try:
        with path.open(encoding="utf-8") as fh:
            lines = list(islice(fh, 15))
    except OSError:
        return False
    for line in lines:
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(rec, dict):
            continue
        if rec.get("type") == "USER_INPUT" or rec.get("role") == "user":
            text = str(rec.get("content") or "")
        elif rec.get("type") == "message" and isinstance(msg := rec.get("message"), dict) and msg.get("role") == "user":
            c = msg.get("content")
            parts = c if isinstance(c, list) else []
            text = c if isinstance(c, str) else " ".join(str(b.get("text") or "") for b in parts if isinstance(b, dict))
        else:
            continue
        if text.strip():
            return any(marker in text.strip().lower()[:300] for marker in SUBAGENT_PROMPT_MARKERS)
    return False


def discover_latest_traces(trace_root: Path, limit: int, *, include_subagents: bool = False) -> list[Path]:
    """Return up to `limit` newest JSONL session traces under `trace_root`."""
    if not trace_root.exists() or limit <= 0:
        return []
    files = sorted(
        (
            p
            for p in trace_root.rglob("*.jsonl")
            if p.name != "transcript_full.jsonl" and "chunks" not in p.parts and p.is_file()
        ),
        key=lambda p: p.stat().st_mtime_ns,
        reverse=True,
    )
    if include_subagents:
        return files[:limit]
    return list(islice((f for f in files if not _is_subagent_trace(f)), limit))


def _hermes_session_records(cur: sqlite3.Cursor, session_id: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for role, content, raw_tc, tool_call_id in cur.execute(
        "SELECT role, content, tool_calls, tool_call_id FROM messages WHERE session_id = ? ORDER BY id ASC",
        (session_id,),
    ).fetchall():
        extra = {"tool_call_id": tool_call_id} if tool_call_id else {}
        rec: dict[str, Any] = {"role": role, "content": content or "", **extra}
        if raw_tc:
            try:
                parsed = json.loads(raw_tc)
                if isinstance(parsed, list):
                    rec["tool_calls"] = parsed
            except json.JSONDecodeError:
                logger.exception("Skipping malformed Hermes tool_calls JSON in session %s", session_id)
        records.append(rec)
    return records


def load_hermes_sqlite_traces(
    db_path: Path, limit: int, *, source: str | None = None
) -> list[tuple[str, str, list[TraceEvent]]]:
    """Load recent Hermes sessions from ~/.hermes/state.db SQLite storage."""
    if not db_path.is_file() or limit <= 0:
        return []
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cur = conn.cursor()
        sql = (
            "SELECT id FROM sessions WHERE source = ? ORDER BY started_at DESC LIMIT ?"
            if source
            else "SELECT id FROM sessions ORDER BY started_at DESC LIMIT ?"
        )
        params = (source, limit) if source else (limit,)
        return [
            (f"{db_path}#{sid}", *parse_trace_records(_hermes_session_records(cur, sid)))
            for (sid,) in cur.execute(sql, params).fetchall()
        ]
    finally:
        conn.close()


def _read_harness_files(root: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for g in ("AGENTS.md", "apps/*/AGENTS.md", ".agents/rules/*.md", ".agents/skills/*/SKILL.md"):
        files.update(
            {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8") for p in sorted(root.glob(g)) if p.is_file()}
        )
    return files


def _format_scorecard(card: TraceScorecard) -> str:
    verdict = "PASS" if card.passed else "FAIL"
    head = f"[{verdict}] {card.source} ({card.format}) {card.passed_count}/{card.applicable_count} passed, {card.failed_count} failed"
    return "\n".join([head, *(f"  - {c.status.value:4s} {c.name}: {c.detail}" for c in card.checks)])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score coding-agent JSONL traces against 7 Layer 4 behaviors.")
    parser.add_argument("paths", nargs="*", help="Explicit JSONL trace files to score.")
    parser.add_argument("--latest", type=int, default=0, help="Score the N most recent traces under --trace-root.")
    parser.add_argument("--trace-root", type=Path, default=Path.home() / ".gemini" / "antigravity-cli" / "brain")
    parser.add_argument("--hermes-db", type=Path, default=None, help="Score recent sessions from Hermes state.db.")
    parser.add_argument("--hermes-source", default=None, help="Optional Hermes sessions.source filter (e.g. telegram).")
    parser.add_argument("--include-subagents", action="store_true", help="Include subagent transcripts in --latest.")
    parser.add_argument("--harness-audit", action="store_true", help="Include rule-pruning and startup-context audit.")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT, help="Repository root for --harness-audit.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any trace fails a behavioral check.")
    args = parser.parse_args(argv)
    targets = [Path(p) for p in args.paths]
    if args.latest > 0 and args.hermes_db is None:
        targets.extend(discover_latest_traces(args.trace_root, args.latest, include_subagents=args.include_subagents))
    cards: list[TraceScorecard] = []
    raw_traces: list[tuple[str, list[TraceEvent]]] = []
    if args.hermes_db is not None:
        if not args.hermes_db.is_file():
            logger.error("Hermes SQLite DB not found: %s", args.hermes_db)
            return 2
        for s, f, ev in load_hermes_sqlite_traces(args.hermes_db, args.latest or 5, source=args.hermes_source):
            cards.append(evaluate_trace(ev, source=s, fmt=f))
            raw_traces.append((s, ev))
    if not targets and not cards and not args.harness_audit:
        parser.error("Provide at least one trace path, --latest N, or --hermes-db PATH.")
    for target in targets:
        if not target.is_file():
            logger.error("Trace file not found: %s", target)
            return 2
        fmt, events = parse_jsonl_trace(target)
        cards.append(evaluate_trace(events, source=str(target), fmt=fmt))
        raw_traces.append((str(target), events))
    h_files = _read_harness_files(args.repo_root) if args.harness_audit else None
    print(render_cli_output(cards, raw_traces, args, _format_scorecard, harness_files=h_files))
    return 1 if args.strict and any(not c.passed for c in cards) else 0


if __name__ == "__main__":
    raise SystemExit(main())
