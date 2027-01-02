"""Hermetic TDD tests for weekly retro aggregation in harness_audit + hotspots --retro CLI."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

import harness_audit
import hotspots
from agent_trace_eval import TraceEvent


def test_build_weekly_retro_ranks_pruning_candidates_and_targets_prod_hotspot() -> None:
    commits = [
        hotspots.CommitRecord("aaa111", "fix(web): repair chart test", True, ["apps/web/src/chart.test.tsx"]),
        hotspots.CommitRecord("bbb222", "fix(web): patch chart test", True, ["apps/web/src/chart.test.tsx"]),
        hotspots.CommitRecord("ccc333", "fix(web): patch chart", True, ["apps/web/src/chart.tsx"]),
        hotspots.CommitRecord("ddd444", "fix(web): fix axis floor", True, ["apps/web/src/chart.tsx"]),
        hotspots.CommitRecord("eee555", "feat(engine): add freeze", False, ["apps/engine/gate_policies.py"]),
    ]
    ranked = [asdict(h) for h in hotspots.calculate_hotspots(commits, top_n=5)]
    couplings = [asdict(c) for c in hotspots.calculate_coupling(commits)]

    harness_files = {
        "AGENTS.md": "# Root rules\n",
        ".agents/skills/verify/SKILL.md": "---\nname: verify\ndescription: Short verify desc.\n---\n",
        ".agents/skills/heavy-unused/SKILL.md": (
            "---\nname: heavy-unused\ndescription: Very long description explaining an unused workflow in great detail.\n---\n"
        ),
        ".agents/skills/light-unused/SKILL.md": "---\nname: light-unused\ndescription: Tiny desc.\n---\n",
        ".agents/skills/retro/SKILL.md": "---\nname: retro\ndescription: Manual retro.\ndisable-model-invocation: true\n---\n",
    }

    trace_events = [
        type(
            "Ev", (), {"role": "user", "text": "Run /verify", "tool_name": "", "tool_args": None, "tool_error": False}
        )(),
        type(
            "Ev",
            (),
            {
                "role": "tool",
                "text": "Targeted Git Staging Gate: prohibited.",
                "tool_name": "run_command",
                "tool_args": {"CommandLine": "git add -A"},
                "tool_error": True,
            },
        )(),
    ]
    traces = [(f"trace-{i}.jsonl", trace_events) for i in range(3)]
    triage_md = (
        "## Pending observations\n"
        "- [ ] [UNVERIFIED] `apps/a.py`:1 — item 1\n"
        "- [ ] [UNVERIFIED] `apps/b.py`:2 — item 2\n"
        "- [ ] `apps/c.py`:3 — verified item\n"
    )

    summary = harness_audit.build_weekly_retro(
        window="7 days ago",
        total_commits=len(commits),
        fix_commits=4,
        top_hotspots=ranked,
        top_couplings=couplings,
        traces=traces,
        harness_files=harness_files,
        triage_markdown=triage_md,
    )

    assert summary["delivery"]["total_commits"] == 5
    assert summary["delivery"]["fix_commits"] == 4
    assert summary["delivery"]["fix_ratio"] == 0.8

    assert summary["harness"]["traces_scanned"] == 3
    assert summary["harness"]["gate_blocks"] == 3
    # Pruning candidates sorted descending by desc_bytes; manual-only `retro` excluded.
    candidates = summary["harness"]["pruning_candidates"]
    assert [c["name"] for c in candidates] == ["heavy-unused", "light-unused"]
    assert candidates[0]["desc_bytes"] > candidates[1]["desc_bytes"]

    assert summary["triage"]["open_items"] == 3
    assert summary["triage"]["unverified_items"] == 2
    assert 1 <= len(summary["recommendations"]) <= 5
    # Hotspot recommendation targets production file, not `.test.tsx`.
    assert "apps/web/src/chart.tsx" in summary["recommendations"][0]

    text = harness_audit.format_terminal_retro(summary)
    assert "Weekly Retro" in text
    assert "heavy-unused" in text

    md = harness_audit.format_markdown_retro(summary)
    assert "# Weekly Engineering & Harness Retro" in md


def test_hotspots_retro_cli_json_and_markdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    trace = tmp_path / "session.jsonl"
    trace.write_text(json.dumps({"role": "user", "content": "Run /verify"}) + "\n", encoding="utf-8")
    monkeypatch.setattr(
        hotspots,
        "run_git_log",
        lambda since, scopes=None: (
            "COMMIT:abc123:::fix(web): repair chart:::cv:::cv@x:::2027-01\napps/web/src/chart.tsx\n"
        ),
    )

    monkeypatch.setattr(
        sys, "argv", ["hotspots.py", "--retro", "--since", "7 days ago", "--traces", str(trace), "--json"]
    )
    assert hotspots.main() == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["harness"]["traces_scanned"] == 1
    assert "delivery" in payload
    assert "triage" in payload
    assert "recommendations" in payload

    monkeypatch.setattr(
        sys, "argv", ["hotspots.py", "--retro", "--since", "7 days ago", "--traces", str(trace), "--markdown"]
    )
    assert hotspots.main() == 0
    assert "# Weekly Engineering & Harness Retro" in capsys.readouterr().out


def test_filter_traces_for_workspace_drops_unrelated_repo_sessions():
    repo_events = [
        TraceEvent(role="tool", tool_name="read_file", tool_args={"Path": "/home/cv/llm-market-bench/AGENTS.md"})
    ]
    other_events = [
        TraceEvent(
            role="tool", tool_name="read_file", tool_args={"Path": "/home/cv/other-repo/services/lipread/roi.py"}
        )
    ]
    traces = [("repo.jsonl", repo_events), ("other.jsonl", other_events)]

    filtered = harness_audit.filter_traces_for_workspace(traces, "llm-market-bench")
    assert [src for src, _ in filtered] == ["repo.jsonl"]
    assert harness_audit.filter_traces_for_workspace(traces, None) == traces
