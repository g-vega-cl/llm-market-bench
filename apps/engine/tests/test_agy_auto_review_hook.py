"""Hermetic unit tests for scripts/agy_auto_review_hook.py and .agents/hooks.json Stop hook."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import agy_auto_review_hook  # noqa: E402


def test_hooks_json_registers_auto_review_stop_hook() -> None:
    config = json.loads((REPO_ROOT / ".agents" / "hooks.json").read_text(encoding="utf-8"))
    assert "auto-review-stop" in config
    stop_handlers = config["auto-review-stop"]["Stop"]
    assert stop_handlers[0]["type"] == "command"
    assert "agy_auto_review_hook.py" in stop_handlers[0]["command"]
    assert (REPO_ROOT / "scripts" / "agy_auto_review_hook.py").is_file()


def test_stop_hook_skips_continuation_and_non_normal_termination() -> None:
    assert agy_auto_review_hook.evaluate_stop_hook({"continuationActive": True}) == {}
    assert agy_auto_review_hook.evaluate_stop_hook({"terminationReason": "USER_CANCELED"}) == {}


def test_stop_hook_skips_pure_qa_turn_even_if_repo_has_dirty_files(tmp_path: Path) -> None:
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text('{"role":"user","content":"what is this?"}\n', encoding="utf-8")
    payload = {
        "conversationId": "conv-1",
        "cwd": str(REPO_ROOT),
        "transcriptPath": str(transcript),
        "terminationReason": "NO_TOOL_CALL",
        "continuationActive": False,
    }
    assert agy_auto_review_hook.evaluate_stop_hook(payload) == {}


def test_stop_hook_forces_continue_on_proven_review_reject_and_dedupes_diff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_bin = tmp_path / "forma"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    art_dir = tmp_path / "artifacts"

    monkeypatch.setattr(agy_auto_review_hook, "resolve_target_repo", lambda _p: tmp_path)
    monkeypatch.setattr(agy_auto_review_hook, "collect_changed_source_files", lambda _r: ["apps/engine/foo.py"])
    monkeypatch.setattr(agy_auto_review_hook, "compute_source_diff_hash", lambda _r, _f: "hash-abc")

    calls: list[list[str]] = []

    def _fake_json_cmd(cmd: list[str], **_kwargs: object) -> dict[str, object]:
        calls.append(cmd)
        if cmd[1] == "gate":
            return {"verdict": "clean", "files_checked": [{"path": "apps/engine/foo.py"}]}
        return {
            "verdict": "reject",
            "blast_radius": "green",
            "refactor_instruction": "Fix inverted condition at foo.py:10",
        }

    monkeypatch.setattr(agy_auto_review_hook, "_run_json_cmd", _fake_json_cmd)

    payload = {
        "conversationId": "conv-2",
        "artifactDirectoryPath": str(art_dir),
        "lastUserInput": "fix order side",
        "terminationReason": "NO_TOOL_CALL",
        "continuationActive": False,
    }
    first = agy_auto_review_hook.evaluate_stop_hook(payload, forma_bin=fake_bin)
    assert first == {"decision": "continue", "reason": "Fix inverted condition at foo.py:10"}
    assert len(calls) == 2

    # Same diff hash in same conversation should not re-run review.
    second = agy_auto_review_hook.evaluate_stop_hook(payload, forma_bin=fake_bin)
    assert second == {}
    assert len(calls) == 2


def test_stop_hook_escalates_red_lane_to_swarm_and_blocks_on_proven_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_bin = tmp_path / "forma"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")

    monkeypatch.setattr(agy_auto_review_hook, "resolve_target_repo", lambda _p: tmp_path)
    monkeypatch.setattr(
        agy_auto_review_hook,
        "collect_changed_source_files",
        lambda _r: ["apps/engine/trading/runner.py"],
    )
    monkeypatch.setattr(agy_auto_review_hook, "compute_source_diff_hash", lambda _r, _f: "hash-red")
    monkeypatch.setattr(
        agy_auto_review_hook,
        "_run_json_cmd",
        lambda cmd, **_kw: {"verdict": "clean"} if cmd[1] == "gate" else {"verdict": "pass", "blast_radius": "red"},
    )
    monkeypatch.setattr(
        agy_auto_review_hook,
        "_run_red_lane_swarm",
        lambda _r, _g: ["apps/engine/trading/runner.py:42 missing guard. Repro: sell 15 with 10 held."],
    )

    payload = {
        "conversationId": "conv-3",
        "artifactDirectoryPath": str(tmp_path / "artifacts"),
        "lastUserInput": "update runner",
        "terminationReason": "NO_TOOL_CALL",
        "continuationActive": False,
    }
    res = agy_auto_review_hook.evaluate_stop_hook(payload, forma_bin=fake_bin)
    assert res["decision"] == "continue"
    assert "runner.py:42" in res["reason"]


def test_parse_swarm_blocking_and_classify_blast_radius() -> None:
    out = (
        "VERDICT: FAIL | succeeded=3/3 | tokens=900\n"
        "BLOCKING:\n"
        "- apps/engine/a.py:9 bad sign. Repro: input -1.\n"
        "NON_BLOCKING:\n"
        "- apps/engine/a.py:2 rename x.\n"
    )
    verdict, blocking = agy_auto_review_hook.parse_swarm_blocking(out)
    assert verdict == "FAIL"
    assert blocking == ["apps/engine/a.py:9 bad sign. Repro: input -1."]
    assert agy_auto_review_hook.classify_blast_radius(["apps/engine/utils/a.py"]) == "green"
    assert agy_auto_review_hook.classify_blast_radius(["apps/engine/trading/runner.py"]) == "red"
    assert (
        agy_auto_review_hook.classify_blast_radius(["apps/engine/a.py", "apps/engine/b.py", "apps/engine/c.py"])
        == "red"
    )


def test_stop_hook_timeout_budget_fits_hooks_json_cap() -> None:
    config = json.loads((REPO_ROOT / ".agents" / "hooks.json").read_text(encoding="utf-8"))
    hook_timeout = int(config["auto-review-stop"]["Stop"][0]["timeout"])
    worst_case_s = (
        agy_auto_review_hook.FORMA_GATE_TIMEOUT_S
        + agy_auto_review_hook.FORMA_REVIEW_SUBPROC_TIMEOUT_S
        + agy_auto_review_hook.RED_LANE_SWARM_SUBPROC_TIMEOUT_S
    )
    assert worst_case_s < hook_timeout, f"Sequential budget {worst_case_s}s must stay below {hook_timeout}s hook cap"


def test_stop_hook_skips_red_lane_swarm_when_pass_receipt_matches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_bin = tmp_path / "forma"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    receipt_file = tmp_path / "review_receipts.json"
    agy_auto_review_hook.record_pass_review_receipt(tmp_path, "hash-red-pass", receipt_path=receipt_file)

    monkeypatch.setattr(agy_auto_review_hook, "resolve_target_repo", lambda _p: tmp_path)
    monkeypatch.setattr(
        agy_auto_review_hook,
        "collect_changed_source_files",
        lambda _r: ["apps/engine/trading/runner.py"],
    )
    monkeypatch.setattr(agy_auto_review_hook, "compute_source_diff_hash", lambda _r, _f: "hash-red-pass")
    monkeypatch.setattr(
        agy_auto_review_hook,
        "_run_json_cmd",
        lambda cmd, **_kw: {"verdict": "clean"} if cmd[1] == "gate" else {"verdict": "pass", "blast_radius": "red"},
    )
    swarm_called: list[str] = []
    monkeypatch.setattr(
        agy_auto_review_hook,
        "_run_red_lane_swarm",
        lambda _r, goal: swarm_called.append(goal) or ["should not run"],
    )

    payload = {
        "conversationId": "conv-receipt",
        "artifactDirectoryPath": str(tmp_path / "artifacts"),
        "lastUserInput": "update runner",
        "terminationReason": "NO_TOOL_CALL",
        "continuationActive": False,
    }
    res = agy_auto_review_hook.evaluate_stop_hook(payload, forma_bin=fake_bin, receipt_path=receipt_file)
    assert res == {}
    assert swarm_called == []

    # Editing code changes the diff hash, so Red-lane swarm must run again.
    monkeypatch.setattr(agy_auto_review_hook, "compute_source_diff_hash", lambda _r, _f: "hash-red-new")
    res2 = agy_auto_review_hook.evaluate_stop_hook(payload, forma_bin=fake_bin, receipt_path=receipt_file)
    assert res2["decision"] == "continue"
    assert len(swarm_called) == 1
