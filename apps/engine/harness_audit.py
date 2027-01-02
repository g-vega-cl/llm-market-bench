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


TRIAGE_OPEN_RE = re.compile(r"^\s*-\s*\[\s*\]\s+(.*)$")


def _skill_desc_bytes_map(files: dict[str, str]) -> dict[str, int]:
    result: dict[str, int] = {}
    for rel, text in files.items():
        match = SKILL_PATH_RE.fullmatch(rel)
        if not match:
            continue
        fm = _parse_frontmatter(text)
        name = str(fm.get("name") or match.group(1))
        desc = str(fm.get("description") or "")
        result[name] = len(desc.encode("utf-8"))
    return result


def _count_triage_inbox(markdown: str) -> dict[str, int]:
    open_items = 0
    unverified_items = 0
    for line in markdown.splitlines():
        match = TRIAGE_OPEN_RE.match(line)
        if not match:
            continue
        open_items += 1
        if "[UNVERIFIED]" in match.group(1):
            unverified_items += 1
    return {"open_items": open_items, "unverified_items": unverified_items}


def _is_test_path(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    return (
        "/tests/" in f"/{path}"
        or "/test/" in f"/{path}"
        or name.startswith("test_")
        or ".test." in name
        or ".spec." in name
    )


def _build_retro_recommendations(
    delivery: dict[str, Any],
    harness: dict[str, Any],
    triage: dict[str, int],
) -> list[str]:
    recs: list[str] = []
    if delivery["total_commits"] >= 5 and delivery["fix_ratio"] >= 0.35 and delivery["top_hotspots"]:
        prod = [h for h in delivery["top_hotspots"] if not _is_test_path(h["path"])]
        top = prod[0] if prod else delivery["top_hotspots"][0]
        recs.append(
            f"High fix ratio ({delivery['fix_ratio'] * 100:.0f}% across {delivery['total_commits']} commits): "
            f"refactor or add regression coverage around `{top['path']}` ({top['bug_fixes']}/{top['churn']} fixes)."
        )
    if harness["traces_scanned"] >= 3 and harness["pruning_candidates"]:
        top_unused = harness["pruning_candidates"][:3]
        names = ", ".join(f"`{c['name']}` ({c['desc_bytes']}B)" for c in top_unused)
        savings = sum(c["desc_bytes"] for c in harness["pruning_candidates"])
        recs.append(
            f"Skill pruning: {len(harness['pruning_candidates'])} model-invocable skill(s) unused in "
            f"{harness['traces_scanned']} traces (top: {names}; {savings}B recoverable via `disable-model-invocation: true` or removal)."
        )
    if harness["gate_blocks"] >= 3:
        recs.append(
            f"Gate friction: {harness['gate_blocks']} PreToolUse blocks detected — inspect traces via `agent_trace_eval.py`."
        )
    if harness["stop_hook_continuations"] >= 3:
        recs.append(
            f"Stop-hook churn: {harness['stop_hook_continuations']} review/finish continuations — run `/verify` before concluding turns."
        )
    if triage["unverified_items"] >= 5:
        recs.append(
            f"Triage inbox debt: {triage['unverified_items']} unverified item(s) open in `wiki/entities/triage-inbox.md` — verify, promote, or delete stale entries."
        )
    return recs[:5]


def build_weekly_retro(
    *,
    window: str,
    total_commits: int,
    fix_commits: int,
    top_hotspots: list[dict[str, Any]],
    top_couplings: list[dict[str, Any]],
    traces: list[tuple[str, list[Any]]],
    harness_files: dict[str, str],
    triage_markdown: str = "",
) -> dict[str, Any]:
    """Pure weekly retro assembler combining delivery churn, harness efficiency, pruning candidates, and triage debt."""
    fix_ratio = round(fix_commits / total_commits, 4) if total_commits > 0 else 0.0
    delivery = {
        "window": window,
        "total_commits": total_commits,
        "fix_commits": fix_commits,
        "fix_ratio": fix_ratio,
        "top_hotspots": top_hotspots[:5],
        "top_couplings": top_couplings[:3],
    }
    audit = build_harness_audit(traces, harness_files)
    desc_bytes = _skill_desc_bytes_map(harness_files)
    pruning_candidates = sorted(
        ({"name": name, "desc_bytes": desc_bytes.get(name, 0)} for name in audit["unused_model_invocable_skills"]),
        key=lambda item: (-item["desc_bytes"], item["name"]),
    )
    harness = {
        "traces_scanned": audit["traces_scanned"],
        "total_always_on_bytes": audit["startup_context"]["total_always_on_bytes"],
        "skills_model_invocable": len(audit["startup_context"]["skills_model_invocable"]),
        "skills_manual_only": len(audit["startup_context"]["skills_manual_only"]),
        "gate_blocks": audit["gate_blocks"],
        "stop_hook_continuations": audit["stop_hook_continuations"],
        "skill_invocations": audit["skill_invocations"],
        "pruning_candidates": pruning_candidates,
    }
    triage = _count_triage_inbox(triage_markdown)
    recommendations = _build_retro_recommendations(delivery, harness, triage)
    return {
        "delivery": delivery,
        "harness": harness,
        "triage": triage,
        "recommendations": recommendations,
    }


def filter_traces_for_workspace(
    traces: list[tuple[str, list[Any]]],
    workspace_name: str | None,
) -> list[tuple[str, list[Any]]]:
    """Keep only traces that reference `workspace_name` in tool args or text."""
    if not workspace_name:
        return traces
    matched: list[tuple[str, list[Any]]] = []
    for source, events in traces:
        if any(
            workspace_name in str(getattr(ev, "text", "") or "")
            or any(workspace_name in str(val) for val in (getattr(ev, "tool_args", None) or {}).values())
            for ev in events
        ):
            matched.append((source, events))
    return matched


def format_terminal_retro(summary: dict[str, Any]) -> str:
    """Render compact terminal output for `/retro`."""
    d, h, t = summary["delivery"], summary["harness"], summary["triage"]
    lines = [
        f"Weekly Retro (Window: {d['window']})",
        "─" * 72,
        f"Delivery: {d['total_commits']} commits | {d['fix_commits']} fixes ({d['fix_ratio'] * 100:.1f}%)",
    ]
    if d["top_hotspots"]:
        lines.append("Top Hotspots:")
        lines.extend(
            f"  - {item['path']} (churn={item['churn']}, fixes={item['bug_fixes']}, risk={item['risk_level']})"
            for item in d["top_hotspots"]
        )
    lines.append(
        f"Harness ({h['traces_scanned']} traces): always-on={h['total_always_on_bytes']}B "
        f"| skills={h['skills_model_invocable']} auto / {h['skills_manual_only']} manual "
        f"| gate_blocks={h['gate_blocks']} | stop_continuations={h['stop_hook_continuations']}"
    )
    if h["pruning_candidates"]:
        top_c = ", ".join(f"{c['name']} ({c['desc_bytes']}B)" for c in h["pruning_candidates"][:5])
        lines.append(f"Pruning Candidates ({len(h['pruning_candidates'])}): {top_c}")
    lines.append(f"Triage Inbox: {t['open_items']} open ({t['unverified_items']} unverified)")
    if summary["recommendations"]:
        lines.append("Recommendations:")
        lines.extend(f"  {idx}. {rec}" for idx, rec in enumerate(summary["recommendations"], start=1))
    else:
        lines.append("Recommendations: none (clean window)")
    return "\n".join(lines)


def format_markdown_retro(summary: dict[str, Any]) -> str:
    """Render Markdown output for `/retro --markdown`."""
    d, h, t = summary["delivery"], summary["harness"], summary["triage"]
    lines = [
        "# Weekly Engineering & Harness Retro",
        "",
        f"- **Window**: `{d['window']}` ({d['total_commits']} commits, {d['fix_commits']} fixes, {d['fix_ratio'] * 100:.1f}% fix ratio)",
        f"- **Harness**: {h['traces_scanned']} trace(s), `{h['total_always_on_bytes']}B` always-on context, `{h['gate_blocks']}` gate block(s), `{h['stop_hook_continuations']}` stop continuation(s)",
        f"- **Triage Inbox**: {t['open_items']} open ({t['unverified_items']} `[UNVERIFIED]`)",
        "",
    ]
    if d["top_hotspots"]:
        lines.extend(["## Top Hotspots", ""])
        lines.extend(
            f"- `{item['path']}` — churn {item['churn']}, fixes {item['bug_fixes']} ({item['risk_level']})"
            for item in d["top_hotspots"]
        )
        lines.append("")
    if h["pruning_candidates"]:
        lines.extend(["## Skill Pruning Candidates", ""])
        lines.extend(
            f"- `{cand['name']}` (`{cand['desc_bytes']}B` startup description)" for cand in h["pruning_candidates"][:10]
        )
        lines.append("")
    lines.extend(["## Recommendations", ""])
    lines.extend(
        [f"- {rec}" for rec in summary["recommendations"]]
        if summary["recommendations"]
        else ["- None — delivery churn and harness friction look clean."]
    )
    return "\n".join(lines)
