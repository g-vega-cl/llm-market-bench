"""Pure rule-pruning and startup-context telemetry for agent harness audits."""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

import yaml

from agent_pre_tool_gate import SHELL_TOOL_NAMES, evaluate_command
from gate_policies import (
    FILE_TOOL_NAMES,
    READ_TOOL_NAMES,
    evaluate_file_edit,
    evaluate_file_read,
    extract_file_targets,
)

SKILL_PATH_RE = re.compile(r"(?:\.agents|\.pi)/skills/([a-z0-9][a-z0-9-]*)/SKILL\.md", re.IGNORECASE)
GATE_BLOCK_MARKER_RE = re.compile(
    r"(?:Safety gate failed closed|Gate:|Red-Line Protected Path|Secret Protection Gate|prohibited\.)",
    re.IGNORECASE,
)
STOP_CONTINUATION_RE = re.compile(
    r"(?:Automatic Red-lane review|finish-gate-nudge|Cannot report READY_TO_SHIP)",
    re.IGNORECASE,
)
PATH_KEYS = ("Path", "TargetFile", "file_path", "path", "target_file", "filePath")
CMD_KEYS = ("CommandLine", "command", "cmd")


def _parse_frontmatter(raw: str) -> dict[str, Any]:
    if not raw.startswith("---\n"):
        return {}
    end = raw.find("\n---", 4)
    if end == -1:
        return {}
    try:
        parsed = yaml.safe_load(raw[4:end])
    except yaml.YAMLError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def measure_startup_context(files: dict[str, str]) -> dict[str, Any]:
    """Measure always-on root/skill/rule bytes from an in-memory map of relative repo paths to UTF-8 text."""
    root_agents_bytes = len(files.get("AGENTS.md", "").encode("utf-8"))
    scoped_agents_bytes = sum(
        len(files.get(rel, "").encode("utf-8")) for rel in ("apps/engine/AGENTS.md", "apps/web/AGENTS.md")
    )
    rules_bytes = sum(
        len(text.encode("utf-8"))
        for rel, text in files.items()
        if rel.startswith(".agents/rules/") and rel.endswith(".md")
    )

    model_invocable: list[str] = []
    manual_only: list[str] = []
    always_apply: list[str] = []
    model_desc_bytes = 0
    for rel, text in sorted(files.items()):
        match = SKILL_PATH_RE.fullmatch(rel)
        if not match:
            continue
        fm = _parse_frontmatter(text)
        name = str(fm.get("name") or match.group(1))
        desc = str(fm.get("description") or "")
        if fm.get("disable-model-invocation") is True:
            manual_only.append(name)
            continue
        model_invocable.append(name)
        model_desc_bytes += len(desc.encode("utf-8"))
        if "always apply" in desc.lower():
            always_apply.append(name)

    return {
        "root_agents_bytes": root_agents_bytes,
        "scoped_agents_bytes": scoped_agents_bytes,
        "rules_bytes": rules_bytes,
        "skills_total": len(model_invocable) + len(manual_only),
        "skills_model_invocable": model_invocable,
        "skills_manual_only": manual_only,
        "model_invocable_desc_bytes": model_desc_bytes,
        "always_apply_skills": always_apply,
        "total_always_on_bytes": root_agents_bytes + model_desc_bytes,
    }


def _extract_skill_hits(ev: Any, known_skills: set[str]) -> set[str]:
    args = getattr(ev, "tool_args", None)
    arg_vals = [args[k] for k in PATH_KEYS if isinstance(args, dict) and isinstance(args.get(k), str)]
    hits = {m.group(1).lower() for val in arg_vals for m in SKILL_PATH_RE.finditer(val)}
    text = str(getattr(ev, "text", "") or "")
    if not text:
        return hits
    hits.update(m.group(1).lower() for m in SKILL_PATH_RE.finditer(text))
    if getattr(ev, "role", "") == "user":
        hits.update(s for s in known_skills if re.search(rf"(?:^|\s)/{re.escape(s)}\b", text))
    return hits


def _is_gate_block_event(ev: Any) -> bool:
    text = str(getattr(ev, "text", "") or "")
    if getattr(ev, "tool_error", False) and GATE_BLOCK_MARKER_RE.search(text):
        return True
    if getattr(ev, "role", "") != "tool":
        return False
    name_l = str(getattr(ev, "tool_name", "") or "").lower()
    args = getattr(ev, "tool_args", None)
    if not isinstance(args, dict):
        return False
    if name_l in SHELL_TOOL_NAMES:
        cmd = next((args[k] for k in CMD_KEYS if isinstance(args.get(k), str)), None)
        if cmd is not None and evaluate_command(cmd)[0] == "deny":
            return True
    targets = extract_file_targets({"toolCall": {"args": args}})
    if targets and name_l in FILE_TOOL_NAMES:
        return any(evaluate_file_edit(t)[0] == "deny" for t in targets)
    if targets and name_l in READ_TOOL_NAMES:
        return evaluate_file_read(targets)[0] == "deny"
    return False


def build_harness_audit(traces: list[tuple[str, list[Any]]], files: dict[str, str]) -> dict[str, Any]:
    """Summarize startup context budget, skill usage frequency, and gate/stop-hook friction."""
    startup = measure_startup_context(files)
    known_skills = set(startup["skills_model_invocable"]) | set(startup["skills_manual_only"])
    skill_counts: Counter[str] = Counter()
    gate_blocks = 0
    stop_continuations = 0

    for _source, events in traces:
        for ev in events:
            skill_counts.update(_extract_skill_hits(ev, known_skills))
            gate_blocks += int(_is_gate_block_event(ev))
            if getattr(ev, "role", "") == "user" and STOP_CONTINUATION_RE.search(str(getattr(ev, "text", "") or "")):
                stop_continuations += 1

    unused_model_skills = sorted(s for s in startup["skills_model_invocable"] if skill_counts[s] == 0)
    return {
        "traces_scanned": len(traces),
        "startup_context": startup,
        "skill_invocations": dict(sorted(skill_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        "unused_model_invocable_skills": unused_model_skills,
        "gate_blocks": gate_blocks,
        "stop_hook_continuations": stop_continuations,
    }


def format_harness_audit(audit: dict[str, Any]) -> str:
    """Render a compact text report for `agent_trace_eval.py --harness-audit`."""
    sc = audit["startup_context"]
    lines = [
        f"Harness Audit ({audit['traces_scanned']} trace(s))",
        (
            f"  Startup bytes: root={sc['root_agents_bytes']}B "
            f"| skill-descs={sc['model_invocable_desc_bytes']}B "
            f"| total-always-on={sc['total_always_on_bytes']}B "
            f"| scoped={sc['scoped_agents_bytes']}B | rules={sc['rules_bytes']}B"
        ),
        (
            f"  Skills: {len(sc['skills_model_invocable'])} model-invocable, "
            f"{len(sc['skills_manual_only'])} manual-only "
            f"(always-apply: {', '.join(sc['always_apply_skills']) or 'none'})"
        ),
        f"  Friction: gate_blocks={audit['gate_blocks']} | stop_hook_continuations={audit['stop_hook_continuations']}",
    ]
    invoked = audit["skill_invocations"]
    if invoked:
        top = ", ".join(f"{k}={v}" for k, v in list(invoked.items())[:8])
        lines.append(f"  Invoked skills: {top}")
    unused = audit["unused_model_invocable_skills"]
    lines.append(f"  Unused model-invocable skills ({len(unused)}): {', '.join(unused) or 'none'}")
    return "\n".join(lines)


def render_cli_output(
    cards: list[Any],
    raw_traces: list[tuple[str, list[Any]]],
    args: Any,
    format_card_fn: Any,
    harness_files: dict[str, str] | None = None,
) -> str:
    """Render standard or --harness-audit output for agent_trace_eval CLI."""
    if args.harness_audit:
        audit = build_harness_audit(raw_traces, harness_files or {})
        if args.as_json:
            return json.dumps({"traces": [c.to_dict() for c in cards], "harness_audit": audit}, indent=2)
        parts = [*(format_card_fn(c) for c in cards), format_harness_audit(audit)]
        return "\n\n".join(p for p in parts if p)
    if args.as_json:
        return json.dumps([c.to_dict() for c in cards], indent=2)
    return "\n".join(format_card_fn(c) for c in cards)
