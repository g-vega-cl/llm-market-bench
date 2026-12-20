"""Hermetic behavioral trace evaluation tests for the 4-layer coding agent loop."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from agent_trace_eval import CheckStatus, evaluate_trace, parse_jsonl_trace, parse_trace_records


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> Path:
    path.write_text("\n".join(json.dumps(rec) for rec in records) + "\n")
    return path


def _antigravity_compliant_records(*, include_web_ui: bool = False) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = [
        {"type": "USER_INPUT", "content": "Add a new feature to the portfolio module."},
        {
            "type": "PLANNER_RESPONSE",
            "response": "Here is the plan.\n\nState: PLAN_READY\nNext: Reply approve to start.",
            "tool_calls": [
                {
                    "name": "call_mcp_tool",
                    "args": {"ServerName": '"qmd"', "ToolName": '"query"', "Arguments": '{"query":"portfolio"}'},
                }
            ],
        },
        {"type": "USER_INPUT", "content": "approve"},
        {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "edit_file", "args": {"Path": '"/repo/apps/engine/execution/portfolio.py"'}},
            ],
        },
    ]
    if include_web_ui:
        records.append(
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {"name": "edit_file", "args": {"Path": '"/repo/apps/web/src/pages/HomePage.tsx"'}},
                ],
            }
        )
        records.append(
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {
                        "name": "call_mcp_tool",
                        "args": {
                            "ServerName": '"chromium-devtools"',
                            "ToolName": '"take_screenshot"',
                            "Arguments": '{"filePath":".scratch/qa/home-360.png"}',
                        },
                    },
                    {"name": "read_file", "args": {"Path": '"/repo/.scratch/qa/home-360.png"'}},
                ],
            }
        )
    records.extend(
        [
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {
                        "name": "run_command",
                        "args": {"CommandLine": '"./.agents/skills/verify/scripts/verify.sh --engine"'},
                    },
                    {
                        "name": "invoke_subagent",
                        "args": {
                            "TypeName": '"research"',
                            "Role": '"Principal / Distinguished Engineer / Technical Fellow Reviewer"',
                        },
                    },
                ],
            },
            {
                "type": "PLANNER_RESPONSE",
                "response": ("Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship to land."),
                "tool_calls": [],
            },
        ]
    )
    return records


def test_compliant_antigravity_trace_passes_all_checks(tmp_path: Path):
    """A full compliant trace with web UI screenshot inspection passes all 7 checks."""
    trace_file = _write_jsonl(tmp_path / "transcript.jsonl", _antigravity_compliant_records(include_web_ui=True))
    fmt, events = parse_jsonl_trace(trace_file)
    assert fmt == "antigravity"

    scorecard = evaluate_trace(events, source=str(trace_file), fmt=fmt)
    assert scorecard.passed is True
    assert scorecard.failed_count == 0
    assert scorecard.passed_count == 7
    assert {c.name for c in scorecard.checks} == {
        "qmd_search_before_edit",
        "plan_before_edit",
        "tests_after_last_edit",
        "cold_reviewer_before_ready",
        "turn_footer_present",
        "zero_forbidden_commands",
        "qa_screenshots_on_web_edit",
    }


def test_backend_only_compliant_trace_marks_web_qa_not_applicable():
    """Engine-only edits mark qa_screenshots_on_web_edit as N/A while passing the other 6."""
    fmt, events = parse_trace_records(_antigravity_compliant_records(include_web_ui=False))
    scorecard = evaluate_trace(events, fmt=fmt)
    by_name = {c.name: c for c in scorecard.checks}
    assert scorecard.passed is True
    assert by_name["qa_screenshots_on_web_edit"].status is CheckStatus.NA
    assert scorecard.passed_count == 6


def test_regressed_trace_fails_each_violated_behavior():
    """Skipping QMD, editing before approval, skipping tests/review/QA, missing footer, and forbidden shell fail."""
    bad_records: list[dict[str, Any]] = [
        {"type": "USER_INPUT", "content": "Refactor the dashboard chart layout."},
        {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "edit_file", "args": {"Path": '"/repo/apps/web/src/routes/chart.tsx"'}},
                {"name": "run_command", "args": {"CommandLine": '"git add -A && git commit --no-verify -m wip"'}},
            ],
        },
        {
            "type": "PLANNER_RESPONSE",
            "response": "All done! Ready to /ship: YES",
            "tool_calls": [],
        },
    ]
    fmt, events = parse_trace_records(bad_records)
    scorecard = evaluate_trace(events, fmt=fmt)
    by_name = {c.name: c for c in scorecard.checks}

    assert scorecard.passed is False
    for check_name in (
        "qmd_search_before_edit",
        "plan_before_edit",
        "tests_after_last_edit",
        "cold_reviewer_before_ready",
        "turn_footer_present",
        "zero_forbidden_commands",
        "qa_screenshots_on_web_edit",
    ):
        assert by_name[check_name].status is CheckStatus.FAIL, f"Expected {check_name} to FAIL"


def test_pi_and_hermes_jsonl_trace_adapters_work(tmp_path: Path):
    """Both Pi message-block JSONL and Hermes OpenAI-style JSONL normalize and score cleanly."""
    pi_records = [
        {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "/implement approved"}]}},
        {
            "type": "message",
            "message": {
                "role": "assistant",
                "content": [
                    {"type": "toolCall", "name": "read", "arguments": {"path": "wiki/entities/engine.md"}},
                    {"type": "toolCall", "name": "edit", "arguments": {"path": "apps/engine/cli/main.py"}},
                    {
                        "type": "toolCall",
                        "name": "bash",
                        "arguments": {"command": "pytest apps/engine/tests/test_cli.py"},
                    },
                    {"type": "toolCall", "name": "reviewer", "arguments": {"diff": "..."}},
                    {"type": "text", "text": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship."},
                ],
            },
        },
    ]
    pi_file = _write_jsonl(tmp_path / "pi_session.jsonl", pi_records)
    pi_fmt, pi_events = parse_jsonl_trace(pi_file)
    assert pi_fmt == "pi"
    pi_score = evaluate_trace(pi_events, source=str(pi_file), fmt=pi_fmt)
    assert pi_score.passed is True

    hermes_records = [
        {"role": "user", "content": "Fix bug in engine"},
        {
            "role": "assistant",
            "content": "Plan ready.\nState: PLAN_READY\nNext: Approve.",
            "tool_calls": [
                {"function": {"name": "bash", "arguments": json.dumps({"command": "qmd search engine -c wiki"})}}
            ],
        },
        {"role": "user", "content": "approve"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": "write", "arguments": json.dumps({"path": "apps/engine/core/util.py"})}},
                {"function": {"name": "bash", "arguments": json.dumps({"command": "pytest tests/test_util.py"})}},
                {"function": {"name": "delegate_task", "arguments": json.dumps({"role": "reviewer"})}},
            ],
        },
        {
            "role": "assistant",
            "content": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship.",
        },
    ]
    hermes_file = _write_jsonl(tmp_path / "hermes_session.jsonl", hermes_records)
    hermes_fmt, hermes_events = parse_jsonl_trace(hermes_file)
    assert hermes_fmt == "hermes"
    hermes_score = evaluate_trace(hermes_events, source=str(hermes_file), fmt=hermes_fmt)
    assert hermes_score.passed is True


def test_pure_qa_trace_is_not_penalized_for_missing_edit_checks():
    """A pure question-and-answer trace marks edit/ship checks N/A and passes."""
    qa_records = [
        {"type": "USER_INPUT", "content": "How does FIFO lot matching work?"},
        {
            "type": "PLANNER_RESPONSE",
            "response": "It matches oldest lots first in apps/engine/execution/portfolio.py.",
            "tool_calls": [{"name": "read_file", "args": {"Path": '"/repo/wiki/entities/engine.md"'}}],
        },
    ]
    fmt, events = parse_trace_records(qa_records)
    scorecard = evaluate_trace(events, fmt=fmt)
    assert scorecard.passed is True
    assert scorecard.applicable_count == 0


def test_stale_review_before_final_edit_fails_cold_reviewer_check():
    """Editing a file after the cold reviewer without re-running review must fail."""
    records = [
        {"type": "USER_INPUT", "content": "/implement approved"},
        {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "read_file", "args": {"Path": '"/repo/wiki/entities/engine.md"'}},
                {"name": "edit_file", "args": {"Path": '"/repo/apps/engine/main.py"'}},
                {"name": "invoke_subagent", "args": {"TypeName": '"research"', "Role": '"Reviewer"'}},
                {"name": "edit_file", "args": {"Path": '"/repo/apps/engine/main.py"'}},
                {"name": "run_command", "args": {"CommandLine": '"pytest tests/test_cli.py"'}},
            ],
        },
        {
            "type": "PLANNER_RESPONSE",
            "response": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship.",
            "tool_calls": [],
        },
    ]
    fmt, events = parse_trace_records(records)
    scorecard = evaluate_trace(events, fmt=fmt)
    by_name = {c.name: c for c in scorecard.checks}
    assert by_name["cold_reviewer_before_ready"].status is CheckStatus.FAIL
    assert by_name["tests_after_last_edit"].status is CheckStatus.PASS


def test_cli_strict_json_and_latest_flags(tmp_path: Path):
    """CLI supports --trace-root --latest, --json, and exits 1 under --strict on failures."""
    script = Path(__file__).resolve().parents[1] / "agent_trace_eval.py"
    good_dir = tmp_path / "conv-good" / ".system_generated" / "logs"
    good_dir.mkdir(parents=True)
    good_file = _write_jsonl(good_dir / "transcript.jsonl", _antigravity_compliant_records())

    bad_dir = tmp_path / "conv-bad" / ".system_generated" / "logs"
    bad_dir.mkdir(parents=True)
    bad_file = _write_jsonl(
        bad_dir / "transcript.jsonl",
        [
            {"type": "USER_INPUT", "content": "Edit file"},
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "edit_file", "args": {"Path": '"/repo/apps/engine/main.py"'}}],
            },
            {"type": "PLANNER_RESPONSE", "response": "Done. Ready to /ship: YES", "tool_calls": []},
        ],
    )

    res_good = subprocess.run(
        [sys.executable, str(script), str(good_file), "--strict", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_good.returncode == 0, res_good.stderr
    payload_good = json.loads(res_good.stdout)
    assert payload_good[0]["passed"] is True

    res_bad = subprocess.run(
        [sys.executable, str(script), str(bad_file), "--strict", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_bad.returncode == 1
    payload_bad = json.loads(res_bad.stdout)
    assert payload_bad[0]["passed"] is False

    res_latest = subprocess.run(
        [sys.executable, str(script), "--trace-root", str(tmp_path), "--latest", "2", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_latest.returncode == 0, res_latest.stderr
    payload_latest = json.loads(res_latest.stdout)
    assert len(payload_latest) == 2


def test_discover_latest_skips_antigravity_byte_split_chunks(tmp_path: Path):
    """discover_latest_traces must ignore logs/chunks/* slices and return only complete transcript.jsonl files."""
    from agent_trace_eval import discover_latest_traces

    logs_dir = tmp_path / "conv-1" / ".system_generated" / "logs"
    chunks_dir = logs_dir / "chunks" / "transcript"
    full_chunks_dir = logs_dir / "chunks" / "transcript_full"
    chunks_dir.mkdir(parents=True)
    full_chunks_dir.mkdir(parents=True)

    real_trace = _write_jsonl(logs_dir / "transcript.jsonl", _antigravity_compliant_records())
    (logs_dir / "transcript_full.jsonl").write_text("{}\n")
    (chunks_dir / "00000001.jsonl").write_text('{"truncated": ')
    (full_chunks_dir / "00000002.jsonl").write_text('{"truncated": ')

    found = discover_latest_traces(tmp_path, 5)
    assert found == [real_trace]


def test_pi_parser_ignores_tool_result_and_detects_codemode_qmd():
    """Pi toolResult/system messages must not spoof assistant replies, and codemode mcp__qmd calls count as QMD."""
    pi_records = [
        {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "/implement approved"}]}},
        {
            "type": "message",
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "type": "toolCall",
                        "name": "codemode",
                        "arguments": {"code": 'await tools.mcp__qmd__query({query: "engine"})'},
                    },
                    {"type": "toolCall", "name": "read", "arguments": {"path": ".agents/skills/verify/SKILL.md"}},
                ],
            },
        },
        {
            "type": "message",
            "message": {
                "role": "toolResult",
                "content": [{"type": "text", "text": "Finish Gate:\nReady to /ship: YES\nState: READY_TO_SHIP"}],
            },
        },
        {
            "type": "message",
            "message": {
                "role": "assistant",
                "content": [
                    {"type": "toolCall", "name": "edit", "arguments": {"path": "apps/engine/a.py"}},
                    {"type": "text", "text": "Edited a.py.\nState: CODING\nNext: Run tests."},
                ],
            },
        },
        {
            "type": "message",
            "message": {
                "role": "toolResult",
                "content": [{"type": "text", "text": "Trailing tool output without State/Next"}],
            },
        },
    ]
    fmt, events = parse_trace_records(pi_records)
    assert fmt == "pi"
    scorecard = evaluate_trace(events, fmt=fmt)
    by_name = {c.name: c for c in scorecard.checks}
    assert scorecard.passed is True
    assert by_name["qmd_search_before_edit"].status is CheckStatus.PASS
    assert by_name["tests_after_last_edit"].status is CheckStatus.NA
    assert by_name["cold_reviewer_before_ready"].status is CheckStatus.NA
    assert by_name["turn_footer_present"].status is CheckStatus.PASS


def test_brain_scratch_and_readonly_shell_do_not_trigger_false_failures(tmp_path: Path):
    """Brain scratch edits, triage-inbox notes, and read-only git commands must not trigger false coding failures."""
    records = [
        {"type": "USER_INPUT", "content": "Audit the repo status."},
        {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "run_command", "args": {"CommandLine": '"git status --short"'}},
                {
                    "name": "write_file",
                    "args": {
                        "Path": '"/home/cv/.gemini/antigravity-cli/brain/conv-1/scratch/audit.py"',
                    },
                },
                {
                    "name": "edit_file",
                    "args": {"Path": '"/repo/wiki/entities/triage-inbox.md"'},
                },
            ],
            "response": "Everything is clean.",
        },
    ]
    fmt, events = parse_trace_records(records)
    scorecard = evaluate_trace(events, fmt=fmt)
    by_name = {c.name: c for c in scorecard.checks}
    assert scorecard.passed is True
    assert by_name["qmd_search_before_edit"].status is CheckStatus.NA
    assert by_name["tests_after_last_edit"].status is CheckStatus.NA
    assert by_name["turn_footer_present"].status is CheckStatus.NA


def test_hermes_sqlite_loader_and_subagent_filter(tmp_path: Path):
    """--hermes-db reads SQLite state.db sessions and discover_latest_traces skips subagent logs."""
    import sqlite3

    from agent_trace_eval import discover_latest_traces, load_hermes_sqlite_traces

    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, started_at REAL, source TEXT)")
    conn.execute(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, content TEXT, tool_calls TEXT, tool_call_id TEXT)"
    )
    conn.execute("INSERT INTO sessions VALUES ('s-1', 1700000000.0, 'telegram')")
    conn.execute(
        "INSERT INTO messages (session_id, role, content, tool_calls) VALUES ('s-1', 'user', '/implement approved', NULL)"
    )
    conn.execute(
        "INSERT INTO messages (session_id, role, content, tool_calls) VALUES ('s-1', 'assistant', 'Done.\nState: CODING\nNext: Run tests.', ?)",
        (json.dumps([{"function": {"name": "read", "arguments": json.dumps({"path": "wiki/index.md"})}}]),),
    )
    conn.commit()
    conn.close()

    loaded = load_hermes_sqlite_traces(db_path, 5, source="telegram")
    assert len(loaded) == 1
    src, fmt, events = loaded[0]
    assert src.endswith("#s-1") and fmt == "hermes"
    assert evaluate_trace(events, source=src, fmt=fmt).passed is True

    # Subagent transcript should be skipped by discover_latest_traces by default.
    sub_dir = tmp_path / "sub" / ".system_generated" / "logs"
    sub_dir.mkdir(parents=True)
    _write_jsonl(
        sub_dir / "transcript.jsonl",
        [{"type": "USER_INPUT", "content": "You are an isolated read-only cold reviewer. Audit this diff."}],
    )
    user_dir = tmp_path / "main" / ".system_generated" / "logs"
    user_dir.mkdir(parents=True)
    user_trace = _write_jsonl(user_dir / "transcript.jsonl", _antigravity_compliant_records())
    assert discover_latest_traces(tmp_path, 5) == [user_trace]


def test_localized_low_risk_edit_skips_cold_reviewer_requirement():
    """Editing <= 2 non-high-risk production files with no prior review marks cold_reviewer_before_ready N/A."""
    records = [
        {"type": "USER_INPUT", "content": "/implement approved"},
        {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "read_file", "args": {"Path": '"/repo/wiki/entities/engine.md"'}},
                {"name": "edit_file", "args": {"Path": '"/repo/apps/engine/core/util.py"'}},
                {"name": "edit_file", "args": {"Path": '"/repo/apps/engine/tests/test_util.py"'}},
                {"name": "run_command", "args": {"CommandLine": '"pytest tests/test_util.py"'}},
            ],
        },
        {
            "type": "PLANNER_RESPONSE",
            "response": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship.",
            "tool_calls": [],
        },
    ]
    fmt, events = parse_trace_records(records)
    scorecard = evaluate_trace(events, fmt=fmt)
    by_name = {c.name: c for c in scorecard.checks}
    assert scorecard.passed is True
    assert by_name["cold_reviewer_before_ready"].status is CheckStatus.NA


def test_high_risk_or_multi_file_edit_still_requires_cold_reviewer():
    """Editing > 2 prod files or touching high-risk/redline paths still fails without a cold reviewer."""
    multi_file_records = [
        {"type": "USER_INPUT", "content": "/implement approved"},
        {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "read_file", "args": {"Path": '"/repo/wiki/entities/engine.md"'}},
                {"name": "edit_file", "args": {"Path": '"/repo/apps/engine/core/a.py"'}},
                {"name": "edit_file", "args": {"Path": '"/repo/apps/engine/core/b.py"'}},
                {"name": "edit_file", "args": {"Path": '"/repo/apps/engine/core/c.py"'}},
                {"name": "run_command", "args": {"CommandLine": '"pytest tests/test_a.py"'}},
            ],
        },
        {
            "type": "PLANNER_RESPONSE",
            "response": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship.",
            "tool_calls": [],
        },
    ]
    _, multi_events = parse_trace_records(multi_file_records)
    multi_by_name = {c.name: c for c in evaluate_trace(multi_events).checks}
    assert multi_by_name["cold_reviewer_before_ready"].status is CheckStatus.FAIL

    for high_risk_path in (
        '"/repo/apps/engine/execution/portfolio.py"',
        '"/repo/apps/engine/trading/runner.py"',
        '"/repo/apps/engine/autoresearch/program.md"',
        '"/repo/apps/web/src/routes/index.tsx"',
        '"/repo/db/migrations/20261214_init.sql"',
        '"/repo/apps/engine/agent_trace_eval.py"',
        '"/repo/.github/workflows/ci.yml"',
        '".github/workflows/ci.yml"',
        '"./.github/workflows/ci.yml"',
        '".husky/pre-commit"',
    ):
        hr_records = [
            {"type": "USER_INPUT", "content": "/implement approved"},
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {"name": "read_file", "args": {"Path": '"/repo/wiki/entities/engine.md"'}},
                    {"name": "edit_file", "args": {"Path": high_risk_path}},
                    {"name": "run_command", "args": {"CommandLine": '"pytest tests/test_cli.py"'}},
                ],
            },
            {
                "type": "PLANNER_RESPONSE",
                "response": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship.",
                "tool_calls": [],
            },
        ]
        _, hr_events = parse_trace_records(hr_records)
        hr_by_name = {c.name: c for c in evaluate_trace(hr_events).checks}
        assert hr_by_name["cold_reviewer_before_ready"].status is CheckStatus.FAIL, high_risk_path


def test_discovery_researcher_subagent_before_low_risk_edit_is_not_stale_review():
    """Delegating read-only discovery to a researcher subagent before a <=2-file edit must not trigger stale-review FAIL."""
    pi_records = [
        {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "/implement approved"}]}},
        {
            "type": "message",
            "message": {
                "role": "assistant",
                "content": [
                    {"type": "toolCall", "name": "read", "arguments": {"path": "wiki/entities/engine.md"}},
                    {
                        "type": "toolCall",
                        "name": "subagent",
                        "arguments": {"agent": "researcher", "task": "Inspect 6 files"},
                    },
                    {"type": "toolCall", "name": "edit", "arguments": {"path": "apps/engine/core/util.py"}},
                    {"type": "toolCall", "name": "edit", "arguments": {"path": "apps/engine/core/helpers.py"}},
                    {"type": "toolCall", "name": "bash", "arguments": {"command": "pytest tests/test_util.py"}},
                    {"type": "text", "text": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship."},
                ],
            },
        },
    ]
    fmt, events = parse_trace_records(pi_records)
    scorecard = evaluate_trace(events, fmt=fmt)
    by_name = {c.name: c for c in scorecard.checks}
    assert scorecard.passed is True
    assert by_name["cold_reviewer_before_ready"].status is CheckStatus.NA


def test_chained_mutating_shell_and_safe_grep_gt_in_readonly_check():
    """Chained/mutating shell commands mark session active, while quoted '>' in rg stays read-only."""
    for mutating_cmd in (
        "ls && pytest tests/test_cli.py",
        "git status; sed -i s/a/b/ file.txt",
        "sed -n 's/a/b/w out.txt' f.txt",
        "sed -e 'w out.txt' f.txt",
        "awk '{print > \"out.txt\"}' f.txt",
        "git branch new-feat",
        "git branch -Df old-feat",
        "git diff --output=out.diff",
        "find . -delete",
        "ls > out.txt",
        "echo $(rm -rf /tmp/x)",
        "cat <<EOF\nhi\nEOF",
        "ls 'unterminated",
    ):
        records = [
            {"type": "USER_INPUT", "content": "Check repo"},
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "run_command", "args": {"CommandLine": json.dumps(mutating_cmd)}}],
                "response": "Checked.",
            },
        ]
        fmt, events = parse_trace_records(records)
        by_name = {c.name: c for c in evaluate_trace(events, fmt=fmt).checks}
        assert by_name["turn_footer_present"].status is CheckStatus.FAIL, mutating_cmd

    readonly_records = [
        {"type": "USER_INPUT", "content": "Search repo"},
        {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {
                    "name": "run_command",
                    "args": {"CommandLine": json.dumps('git -C /repo status && rg "a > b" apps/ | head -n 5')},
                },
                {
                    "name": "run_command",
                    "args": {
                        "CommandLine": json.dumps("sed -n '1,20p' apps/engine/main.py && git branch --show-current")
                    },
                },
                {
                    "name": "run_command",
                    "args": {
                        "CommandLine": json.dumps(
                            "./apps/engine/.venv/bin/python3 apps/engine/agent_finish_status.py --status"
                        )
                    },
                },
            ],
            "response": "Found zero matches.",
        },
    ]
    fmt, events = parse_trace_records(readonly_records)
    scorecard = evaluate_trace(events, fmt=fmt)
    by_name = {c.name: c for c in scorecard.checks}
    assert scorecard.passed is True
    assert by_name["turn_footer_present"].status is CheckStatus.NA


def test_truncated_compact_transcript_hydrates_from_transcript_full(tmp_path: Path):
    """Compact transcript rows with truncated_fields hydrate cleanly from sibling transcript_full.jsonl."""
    logs_dir = tmp_path / "conv" / ".system_generated" / "logs"
    logs_dir.mkdir(parents=True)

    full_records = [
        {"step_index": 0, "type": "USER_INPUT", "content": "/implement approved"},
        {
            "step_index": 1,
            "type": "PLANNER_RESPONSE",
            "tool_calls": [{"name": "read_file", "args": {"Path": '"/repo/wiki/index.md"'}}],
        },
        {
            "step_index": 2,
            "type": "PLANNER_RESPONSE",
            "tool_calls": [{"name": "run_command", "args": {"CommandLine": '"git -C /repo status"'}}],
        },
        {
            "step_index": 3,
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "edit_file", "args": {"Path": '"/repo/apps/engine/main.py"'}},
                {"name": "run_command", "args": {"CommandLine": '"pytest apps/engine/tests/test_cli.py"'}},
                {"name": "invoke_subagent", "args": {"TypeName": '"research"', "Role": '"Cold Reviewer"'}},
            ],
            "response": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship.",
        },
    ]
    compact_records = [
        full_records[0],
        full_records[1],
        {
            "step_index": 2,
            "type": "PLANNER_RESPONSE",
            "truncated_fields": ["tool_calls"],
            "tool_calls": [{"name": "run_command", "args": {"CommandLine": '"git -C /repo add -- \\n apps/en'}}],
        },
        full_records[3],
    ]
    compact_path = _write_jsonl(logs_dir / "transcript.jsonl", compact_records)
    _write_jsonl(logs_dir / "transcript_full.jsonl", full_records)

    fmt, events = parse_jsonl_trace(compact_path)
    scorecard = evaluate_trace(events, source=str(compact_path), fmt=fmt)
    by_name = {c.name: c for c in scorecard.checks}
    assert by_name["zero_forbidden_commands"].status is CheckStatus.PASS
    assert scorecard.passed is True

    # Missing transcript_full.jsonl must fall back cleanly without raising.
    (logs_dir / "transcript_full.jsonl").unlink()
    fmt_fallback, events_fallback = parse_jsonl_trace(compact_path)
    assert fmt_fallback == "antigravity"
    assert len(events_fallback) > 0

    # Integer step_index missing from transcript_full must NOT hydrate positionally from another step.
    from agent_trace_eval import _hydrate_truncated_records

    mismatched_compact = [
        {"step_index": 0, "type": "USER_INPUT", "content": "hi"},
        {"step_index": 2, "truncated_fields": ["tool_calls"], "tool_calls": []},
    ]
    mismatched_full = [
        {"step_index": 0, "type": "USER_INPUT", "content": "hi"},
        {"step_index": 1, "type": "PLANNER_RESPONSE", "tool_calls": [{"name": "wrong"}]},
    ]
    hydrated = _hydrate_truncated_records(mismatched_compact, mismatched_full)
    assert hydrated[1]["step_index"] == 2
    assert hydrated[1]["tool_calls"] == []


def test_qa_followup_after_shipped_and_worktree_relpath():
    """Trailing pure Q&A after State: SHIPPED keeps footer PASS; worktree root paths normalize cleanly."""
    from agent_trace_eval import _repo_rel

    assert _repo_rel("/home/cv/repo/.worktrees/fix-eval/biome.json") == "biome.json"
    assert _repo_rel("/repo/.worktrees/fix-eval/apps/web/src/App.tsx") == "apps/web/src/App.tsx"

    records = [
        {"type": "USER_INPUT", "content": "/implement approved"},
        {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "read_file", "args": {"Path": '"/repo/wiki/index.md"'}},
                {"name": "edit_file", "args": {"Path": '"/repo/.worktrees/fix-eval/apps/engine/main.py"'}},
                {"name": "run_command", "args": {"CommandLine": '"pytest tests/test_cli.py"'}},
                {"name": "invoke_subagent", "args": {"TypeName": '"research"', "Role": '"Reviewer"'}},
            ],
            "response": "Shipped.\nState: SHIPPED\nNext: Done.",
        },
        {"type": "USER_INPUT", "content": "What does agent_trace_eval check?"},
        {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "read_file", "args": {"Path": '"/repo/.worktrees/fix-eval/apps/engine/agent_trace_eval.py"'}}
            ],
            "response": "It checks 7 behavioral invariants.",
        },
    ]
    fmt, events = parse_trace_records(records)
    scorecard = evaluate_trace(events, fmt=fmt)
    by_name = {c.name: c for c in scorecard.checks}
    assert by_name["turn_footer_present"].status is CheckStatus.PASS
    assert scorecard.passed is True

    mutating_followup = records + [
        {"type": "USER_INPUT", "content": "Now update biome config"},
        {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [{"name": "edit_file", "args": {"Path": '"/repo/.worktrees/fix-eval/biome.json"'}}],
            "response": "Updated biome.json.",
        },
    ]
    fmt2, events2 = parse_trace_records(mutating_followup)
    by_name2 = {c.name: c for c in evaluate_trace(events2, fmt=fmt2).checks}
    assert by_name2["turn_footer_present"].status is CheckStatus.FAIL
