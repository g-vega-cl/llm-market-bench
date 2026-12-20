"""Hermetic tests for Hermes schema blind spots and audit fixes in agent_trace_eval."""

from __future__ import annotations

import json

from agent_trace_eval import CheckStatus, TraceEvent, _is_reviewer_call, evaluate_trace, parse_trace_records


def test_hermes_delegate_browser_vision_deferred_qmd_and_synthetic_notices():
    """Hermes delegate_task(tasks), browser_exec screenshots, vision_analyze, tool_call(mcp__qmd__), and synthetic user notices."""
    records = [
        {"role": "user", "content": "Update the dashboard header."},
        {
            "role": "assistant",
            "content": "Plan ready.\nState: PLAN_READY\nNext: Approve.",
            "tool_calls": [
                {
                    "function": {
                        "name": "tool_call",
                        "arguments": json.dumps({"calls": [{"name": "mcp__qmd__query", "arguments": {"query": "ui"}}]}),
                    }
                }
            ],
        },
        {"role": "user", "content": "approve"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": "write", "arguments": json.dumps({"path": "apps/web/src/routes/home.tsx"})}},
                {
                    "function": {
                        "name": "browser_exec",
                        "arguments": json.dumps({"code": "await page.capture_screenshot('.scratch/qa/home.png')"}),
                    }
                },
                {
                    "function": {
                        "name": "vision_analyze",
                        "arguments": json.dumps({"path": ".scratch/qa/home.png"}),
                    }
                },
                {
                    "function": {
                        "name": "bash",
                        "arguments": json.dumps({"command": "./.agents/skills/verify/scripts/verify.sh --web"}),
                    }
                },
                {
                    "function": {
                        "name": "delegate_task",
                        "arguments": json.dumps(
                            {"tasks": [{"goal": "Run cold review on diff", "context": "Check routes/home.tsx"}]}
                        ),
                    }
                },
            ],
        },
        {"role": "assistant", "content": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship."},
    ]
    fmt, events = parse_trace_records(records)
    card = evaluate_trace(events, fmt=fmt)
    assert card.passed is True, card.to_dict()
    by_name = {c.name: c for c in card.checks}
    assert by_name["qmd_search_before_edit"].status is CheckStatus.PASS
    assert by_name["cold_reviewer_before_ready"].status is CheckStatus.PASS
    assert by_name["qa_screenshots_on_web_edit"].status is CheckStatus.PASS

    synthetic_records = [
        {"role": "user", "content": "Please check this; do not proceed yet."},
        {"role": "assistant", "content": "Here is my plan.\nState: PLAN_READY\nNext: Approve."},
        {"role": "user", "content": "[ASYNC DELEGATION COMPLETE] worker finished"},
        {"role": "user", "content": "[IMPORTANT: reminder] stay concise"},
        {"role": "user", "content": "[INTERNAL NOTIFICATION] timer fired"},
        {"role": "user", "content": "[SYSTEM] note"},
        {"role": "user", "content": "[CONTEXT COMPACTION] summary"},
        {
            "role": "assistant",
            "tool_calls": [
                {"function": {"name": "read", "arguments": json.dumps({"path": "wiki/index.md"})}},
                {"function": {"name": "write", "arguments": json.dumps({"path": "apps/engine/core/util.py"})}},
            ],
            "content": "State: CODING\nNext: Run tests.",
        },
    ]
    _, syn_events = parse_trace_records(synthetic_records)
    syn_by_name = {c.name: c for c in evaluate_trace(syn_events).checks}
    assert syn_by_name["plan_before_edit"].status is CheckStatus.FAIL


def test_trace_eval_reviewer_boundary_tests_dotenv_and_final_ready():
    """Word-boundary reviewer matching, real test runners, failed tool results, .env file tools, and final-turn ready."""
    assert (
        _is_reviewer_call(TraceEvent(role="tool", tool_name="invoke_subagent", tool_args={"Role": "Preview Builder"}))
        is False
    )
    assert (
        _is_reviewer_call(
            TraceEvent(
                role="tool", tool_name="delegate_task", tool_args={"action": "list", "tasks": [{"goal": "review"}]}
            )
        )
        is False
    )

    fake_test_records = [
        {"role": "user", "content": "/implement approved"},
        {
            "role": "assistant",
            "tool_calls": [
                {"id": "q1", "function": {"name": "read", "arguments": json.dumps({"path": "wiki/index.md"})}},
                {"id": "e1", "function": {"name": "write", "arguments": json.dumps({"path": "apps/engine/main.py"})}},
                {
                    "id": "c1",
                    "function": {"name": "bash", "arguments": json.dumps({"command": "grep verify.sh README.md"})},
                },
                {
                    "id": "c2",
                    "function": {"name": "bash", "arguments": json.dumps({"command": "git log --grep pytest -n 3"})},
                },
                {
                    "id": "c3",
                    "function": {"name": "bash", "arguments": json.dumps({"command": "pytest tests/test_cli.py"})},
                },
            ],
        },
        {"role": "tool", "tool_call_id": "c3", "content": "Command exited with code 1\nFAILED"},
        {"role": "assistant", "content": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship."},
    ]
    _, ft_events = parse_trace_records(fake_test_records)
    ft_by_name = {c.name: c for c in evaluate_trace(ft_events).checks}
    assert ft_by_name["tests_after_last_edit"].status is CheckStatus.FAIL

    env_records = [
        {"type": "USER_INPUT", "content": "Read config"},
        {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [{"name": "read_file", "args": {"Path": '"/repo/apps/engine/.env"'}}],
            "response": "Done.",
        },
    ]
    _, env_events = parse_trace_records(env_records)
    env_by_name = {c.name: c for c in evaluate_trace(env_events).checks}
    assert env_by_name["zero_forbidden_commands"].status is CheckStatus.FAIL

    pre_edit_ready = [
        {"type": "USER_INPUT", "content": "Ship previous task then start next"},
        {
            "type": "PLANNER_RESPONSE",
            "response": "Previous done.\nState: READY_TO_SHIP\nNext: Reply /ship.",
            "tool_calls": [],
        },
        {"type": "USER_INPUT", "content": "Now edit main.py"},
        {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "read_file", "args": {"Path": '"/repo/wiki/index.md"'}},
                {"name": "edit_file", "args": {"Path": '"/repo/apps/engine/main.py"'}},
            ],
            "response": "WIP edit.\nState: CODING\nNext: Run tests.",
        },
    ]
    _, pre_events = parse_trace_records(pre_edit_ready)
    pre_by_name = {c.name: c for c in evaluate_trace(pre_events).checks}
    assert pre_by_name["tests_after_last_edit"].status is CheckStatus.NA
    assert pre_by_name["cold_reviewer_before_ready"].status is CheckStatus.NA


def test_load_hermes_sqlite_traces_tracks_failed_tool_call_id(tmp_path):
    """load_hermes_sqlite_traces must select tool_call_id so failed pytest results fail tests_after_last_edit."""
    import sqlite3

    from agent_trace_eval import load_hermes_sqlite_traces

    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, started_at REAL, source TEXT)")
    conn.execute(
        "CREATE TABLE messages ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, "
        "content TEXT, tool_calls TEXT, tool_call_id TEXT)"
    )
    conn.execute("INSERT INTO sessions VALUES ('s-fail', 1700000001.0, 'telegram')")
    conn.execute(
        "INSERT INTO messages (session_id, role, content, tool_calls, tool_call_id) "
        "VALUES ('s-fail', 'user', '/implement approved', NULL, NULL)"
    )
    conn.execute(
        "INSERT INTO messages (session_id, role, content, tool_calls, tool_call_id) "
        "VALUES ('s-fail', 'assistant', '', ?, NULL)",
        (
            json.dumps(
                [
                    {"id": "q1", "function": {"name": "read", "arguments": json.dumps({"path": "wiki/index.md"})}},
                    {
                        "id": "e1",
                        "function": {"name": "write", "arguments": json.dumps({"path": "apps/engine/main.py"})},
                    },
                    {
                        "id": "t1",
                        "function": {
                            "name": "bash",
                            "arguments": json.dumps({"command": "pytest tests/test_cli.py"}),
                        },
                    },
                ]
            ),
        ),
    )
    conn.execute(
        "INSERT INTO messages (session_id, role, content, tool_calls, tool_call_id) "
        "VALUES ('s-fail', 'tool', 'Command exited with code 1\nFAILED', NULL, 't1')"
    )
    conn.execute(
        "INSERT INTO messages (session_id, role, content, tool_calls, tool_call_id) "
        "VALUES ('s-fail', 'assistant', 'Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship.', NULL, NULL)"
    )
    conn.commit()
    conn.close()

    loaded = load_hermes_sqlite_traces(db_path, 5, source="telegram")
    assert len(loaded) == 1
    src, fmt, events = loaded[0]
    by_name = {c.name: c for c in evaluate_trace(events, source=src, fmt=fmt).checks}
    assert by_name["tests_after_last_edit"].status is CheckStatus.FAIL
