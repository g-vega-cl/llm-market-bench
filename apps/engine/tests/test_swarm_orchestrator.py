"""Hermetic unit tests for scripts/swarm_{audit,workers,orchestrator}.py."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import swarm_audit  # noqa: E402
import swarm_orchestrator  # noqa: E402
import swarm_workers  # noqa: E402


def _make_worker_result(
    worker_id: int,
    *,
    status: swarm_audit.WorkerStatus = swarm_audit.WorkerStatus.OK,
    raw_text: str = "",
    duration_s: float = 1.0,
    input_tokens: int = 100,
    output_tokens: int = 50,
    provider: str = "groq",
    model: str = "gpt-oss-120b",
    error: str = "",
) -> swarm_audit.WorkerResult:
    return swarm_audit.WorkerResult(
        worker_id=worker_id,
        is_baseline=(worker_id == 1),
        status=status,
        duration_s=duration_s,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        raw_text=raw_text,
        provider=provider,
        model=model,
        error=error,
    )


def test_parse_review_verdict_extracts_sections() -> None:
    text = """
VERDICT: FAIL
BLOCKING:
- apps/engine/foo.py:42 negative qty allowed. Repro: sell 15 when holding 10.
- apps/engine/bar.py:10 missing timeout. Repro: hang forever.
NON-BLOCKING:
- apps/engine/foo.py:8 rename var.
OUT-OF-SCOPE:
- apps/engine/legacy.py:3 unused import.
UNVERIFIED: None
SIMPLER DESIGN: Inline the 3-line wrapper.
"""
    verdict = swarm_audit.parse_review_verdict(text)
    assert verdict.verdict == "FAIL"
    assert len(verdict.blocking) == 2
    assert "foo.py:42" in verdict.blocking[0]
    assert len(verdict.non_blocking) == 1
    assert len(verdict.out_of_scope) == 1
    assert verdict.unverified == ()
    assert "Inline the 3-line wrapper" in verdict.simpler_design


def test_parse_review_verdict_inline_none_returns_pass() -> None:
    text = "VERDICT: PASS | BLOCKING: None | NON-BLOCKING: None | OUT-OF-SCOPE: None | UNVERIFIED: None"
    verdict = swarm_audit.parse_review_verdict(text)
    assert verdict.verdict == "PASS"
    assert verdict.blocking == ()
    assert verdict.non_blocking == ()
    assert verdict.out_of_scope == ()


def test_parse_review_verdict_block_with_pipe_keeps_fail_and_blocking() -> None:
    text = (
        "VERDICT: FAIL\n"
        "BLOCKING:\n"
        "- apps/engine/foo.py:42 handle int | None. Repro: pass None.\n"
        "NON-BLOCKING: None\n"
        "OUT-OF-SCOPE: None\n"
        "UNVERIFIED: None"
    )
    verdict = swarm_audit.parse_review_verdict(text)
    assert verdict.verdict == "FAIL"
    assert len(verdict.blocking) == 1
    assert "int | None" in verdict.blocking[0]


def test_dedupe_findings_collapses_same_file_line_and_whitespace() -> None:
    items = [
        "apps/engine/foo.py:42 negative qty allowed. Repro: pass 15",
        "apps/engine/foo.py:42   negative qty allowed. Repro: pass 15",
        "apps/engine/bar.py:7 division by zero",
    ]
    deduped = swarm_audit.dedupe_findings(items)
    assert len(deduped) == 2
    assert deduped[0].startswith("apps/engine/foo.py:42")
    assert deduped[1].startswith("apps/engine/bar.py:7")


def test_aggregate_reviews_zero_success_fails_closed() -> None:
    results = [
        _make_worker_result(1, status=swarm_audit.WorkerStatus.TIMEOUT, error="timeout"),
        _make_worker_result(2, status=swarm_audit.WorkerStatus.ERROR, error="exit 1"),
        _make_worker_result(3, status=swarm_audit.WorkerStatus.ERROR, error="exit 1"),
    ]
    summary = swarm_audit.aggregate_reviews(results)
    assert summary["verdict"] == "UNVERIFIED"
    assert summary["exit_code"] == 1
    assert summary["succeeded"] == 0
    assert summary["failed"] == 3
    assert any("0/3" in msg for msg in summary["unverified"])


def test_aggregate_reviews_partial_failure_returns_survivors_and_lift() -> None:
    results = [
        _make_worker_result(
            1,
            raw_text="VERDICT: PASS\nBLOCKING: None\nNON-BLOCKING: None\nOUT-OF-SCOPE: None\nUNVERIFIED: None",
        ),
        _make_worker_result(
            2,
            raw_text=(
                "VERDICT: FAIL\n"
                "BLOCKING:\n"
                "- apps/engine/order.py:88 stale lot sum. Repro: double sell.\n"
                "NON-BLOCKING: None\nOUT-OF-SCOPE: None\nUNVERIFIED: None"
            ),
            provider="opencode-go",
            model="deepseek-v4.1-flash",
        ),
        _make_worker_result(3, status=swarm_audit.WorkerStatus.TIMEOUT, error="180s cap"),
    ]
    summary = swarm_audit.aggregate_reviews(results)
    assert summary["verdict"] == "FAIL"
    assert summary["exit_code"] == 0
    assert summary["succeeded"] == 2
    assert summary["failed"] == 1
    assert summary["baseline_blocking_count"] == 0
    assert summary["swarm_unique_blocking_count"] == 1
    assert any("UNVERIFIED: 1/3 workers failed" in msg for msg in summary["unverified"])


def test_build_pi_command_enforces_auto_go_and_tool_allowlist() -> None:
    cmd = swarm_workers.build_pi_command(
        "Review this diff",
        model="auto",
        tools="read,bash",
        system_prompt_file=Path(".pi/agents/reviewer.md"),
    )
    assert cmd[:6] == ["pi", "-p", "--mode", "json", "--no-session", "--model"]
    assert "auto" in cmd
    assert "--tools" in cmd
    assert "read,bash" in cmd
    assert "--append-system-prompt" in cmd


def test_parse_pi_json_output_extracts_text_and_tokens() -> None:
    stdout = "\n".join(
        [
            json.dumps({"type": "message_start"}),
            json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "VERDICT: PASS\nBLOCKING: None"}],
                        "usage": {"input": 420, "output": 80},
                    },
                }
            ),
        ]
    )
    text, inp, out = swarm_workers.parse_pi_json_output(stdout)
    assert "VERDICT: PASS" in text
    assert inp == 420
    assert out == 80


def test_run_pi_worker_handles_timeout_gracefully(tmp_path: Path) -> None:
    def _timeout_runner(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd=["pi"], timeout=1.0)

    result = swarm_workers.run_pi_worker(
        2,
        "prompt",
        cwd=tmp_path,
        timeout_s=1.0,
        runner=_timeout_runner,
    )
    assert result.worker_id == 2
    assert result.is_baseline is False
    assert result.status == swarm_audit.WorkerStatus.TIMEOUT
    assert "timeout" in result.error.lower()


def test_ephemeral_worktree_cleans_up_on_exception(tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def _fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with (
        pytest.raises(RuntimeError, match="boom"),
        swarm_workers.ephemeral_worktree(tmp_path, base_ref="HEAD", runner=_fake_run) as wt_path,
    ):
        assert wt_path.exists()
        raise RuntimeError("boom")

    assert any("add" in c and "--detach" in c for c in calls)
    assert any("remove" in c and "--force" in c for c in calls)


def test_ledger_append_load_and_report(tmp_path: Path) -> None:
    ledger = tmp_path / "runs.jsonl"
    swarm_audit.append_run(
        {
            "mode": "review",
            "succeeded": 3,
            "failed": 0,
            "total_tokens": 100000,
            "wall_clock_s": 42.0,
            "baseline_blocking_count": 1,
            "swarm_unique_blocking_count": 2,
            "providers": ["groq", "opencode-go"],
        },
        path=ledger,
    )
    runs = swarm_audit.load_runs(path=ledger)
    assert len(runs) == 1
    report = swarm_audit.build_report(runs)
    assert report["modes"]["review"]["runs"] == 1
    assert report["modes"]["review"]["lift_per_100k_tokens"] == pytest.approx(2.0)
    rendered = swarm_audit.format_report(report)
    assert "review" in rendered
    assert "groq" in rendered


def test_orchestrator_review_cli_runs_with_mocked_workers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "apps" / "engine" / "a.py"
    target.parent.mkdir(parents=True)
    target.write_text("\n".join(f"line_{i} = {i}" for i in range(1, 12)) + "\n", encoding="utf-8")
    ledger = tmp_path / "runs.jsonl"
    mock_run = MagicMock(
        side_effect=[
            _make_worker_result(1, raw_text="VERDICT: PASS\nBLOCKING: None"),
            _make_worker_result(
                2,
                raw_text="VERDICT: FAIL\nBLOCKING:\n- apps/engine/a.py:5 bad math. Repro: 1+1=3",
                provider="opencode-go",
            ),
            _make_worker_result(3, raw_text="VERDICT: PASS\nBLOCKING: None"),
            _make_worker_result(0, raw_text="KEEP 1: verified bad math at line 5 with caller passing 1"),
        ]
    )
    monkeypatch.setattr(swarm_orchestrator, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(swarm_orchestrator, "run_pi_worker", mock_run)
    monkeypatch.setattr(swarm_orchestrator, "fetch_proxy_models", lambda *_a, **_kw: [])
    monkeypatch.setattr(swarm_orchestrator, "_git_diff", lambda *_a, **_kw: "diff --git a/x b/x\n+print(1)\n")

    rc = swarm_orchestrator.main(["review", "--goal", "check math", "--workers", "3", "--ledger", str(ledger)])
    assert rc == 0
    assert mock_run.call_count == 4
    runs = swarm_audit.load_runs(path=ledger)
    assert len(runs) == 1
    assert runs[0]["verdict"] == "FAIL"
    assert runs[0]["swarm_unique_blocking_count"] == 1
    assert runs[0]["skeptic_status"] == "OK"


def test_orchestrator_skeptic_disproves_single_worker_hallucination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "apps" / "engine" / "a.py"
    target.parent.mkdir(parents=True)
    target.write_text("\n".join(f"line_{i} = {i}" for i in range(1, 12)) + "\n", encoding="utf-8")
    ledger = tmp_path / "runs.jsonl"
    mock_run = MagicMock(
        side_effect=[
            _make_worker_result(1, raw_text="VERDICT: PASS\nBLOCKING: None"),
            _make_worker_result(
                2,
                raw_text="VERDICT: FAIL\nBLOCKING:\n- apps/engine/a.py:5 fake null bug. Repro: pass None.",
                provider="opencode-go",
            ),
            _make_worker_result(3, raw_text="VERDICT: PASS\nBLOCKING: None"),
            _make_worker_result(
                0,
                raw_text="DISPROVED 1: caller validates non-null before line 5",
                input_tokens=50,
                output_tokens=20,
            ),
        ]
    )
    monkeypatch.setattr(swarm_orchestrator, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(swarm_orchestrator, "run_pi_worker", mock_run)
    monkeypatch.setattr(swarm_orchestrator, "fetch_proxy_models", lambda *_a, **_kw: [])
    monkeypatch.setattr(swarm_orchestrator, "_git_diff", lambda *_a, **_kw: "diff --git a/x b/x\n+print(1)\n")

    rc = swarm_orchestrator.main(["review", "--goal", "check math", "--workers", "3", "--ledger", str(ledger)])
    assert rc == 0
    runs = swarm_audit.load_runs(path=ledger)
    assert runs[0]["verdict"] == "PASS"
    assert runs[0]["blocking"] == []
    assert runs[0]["skeptic_disproved_count"] == 1
    assert runs[0]["swarm_unique_blocking_count"] == 0
    assert runs[0]["total_tokens"] == 520


def test_orchestrator_skips_skeptic_when_two_workers_corroborate_bug(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "apps" / "engine" / "a.py"
    target.parent.mkdir(parents=True)
    target.write_text("\n".join(f"line_{i} = {i}" for i in range(1, 12)) + "\n", encoding="utf-8")
    ledger = tmp_path / "runs.jsonl"
    finding = "VERDICT: FAIL\nBLOCKING:\n- apps/engine/a.py:5 real bug. Repro: pass negative qty."
    mock_run = MagicMock(
        side_effect=[
            _make_worker_result(1, raw_text=finding),
            _make_worker_result(2, raw_text=finding),
            _make_worker_result(3, raw_text="VERDICT: PASS\nBLOCKING: None"),
        ]
    )
    monkeypatch.setattr(swarm_orchestrator, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(swarm_orchestrator, "run_pi_worker", mock_run)
    monkeypatch.setattr(swarm_orchestrator, "fetch_proxy_models", lambda *_a, **_kw: [])
    monkeypatch.setattr(swarm_orchestrator, "_git_diff", lambda *_a, **_kw: "diff --git a/x b/x\n+print(1)\n")

    rc = swarm_orchestrator.main(["review", "--goal", "check math", "--workers", "3", "--ledger", str(ledger)])
    assert rc == 0
    assert mock_run.call_count == 3
    runs = swarm_audit.load_runs(path=ledger)
    assert runs[0]["verdict"] == "FAIL"
    assert len(runs[0]["blocking"]) == 1
    assert runs[0]["single_worker_blocking"] == []


def test_orchestrator_skeptic_timeout_fails_safe_and_keeps_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "apps" / "engine" / "a.py"
    target.parent.mkdir(parents=True)
    target.write_text("\n".join(f"line_{i} = {i}" for i in range(1, 12)) + "\n", encoding="utf-8")
    ledger = tmp_path / "runs.jsonl"
    mock_run = MagicMock(
        side_effect=[
            _make_worker_result(1, raw_text="VERDICT: PASS\nBLOCKING: None"),
            _make_worker_result(
                2,
                raw_text="VERDICT: FAIL\nBLOCKING:\n- apps/engine/a.py:5 real bug. Repro: pass negative qty.",
            ),
            _make_worker_result(0, status=swarm_audit.WorkerStatus.TIMEOUT, error="timeout"),
        ]
    )
    monkeypatch.setattr(swarm_orchestrator, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(swarm_orchestrator, "run_pi_worker", mock_run)
    monkeypatch.setattr(swarm_orchestrator, "fetch_proxy_models", lambda *_a, **_kw: [])
    monkeypatch.setattr(swarm_orchestrator, "_git_diff", lambda *_a, **_kw: "diff --git a/x b/x\n+print(1)\n")

    rc = swarm_orchestrator.main(["review", "--goal", "check math", "--workers", "2", "--ledger", str(ledger)])
    assert rc == 0
    runs = swarm_audit.load_runs(path=ledger)
    assert runs[0]["verdict"] == "FAIL"
    assert len(runs[0]["blocking"]) == 1
    assert runs[0]["skeptic_status"] == "TIMEOUT"


def test_has_proof_of_bug_and_aggregate_drop_unproven_blocking(tmp_path: Path) -> None:
    real_file = tmp_path / "apps" / "engine" / "ok.py"
    real_file.parent.mkdir(parents=True)
    real_file.write_text("x = 1\ny = 2\nz = 3\n", encoding="utf-8")

    assert swarm_audit.has_proof_of_bug("missing path Repro: pass 1")[0] is False
    assert swarm_audit.has_proof_of_bug("apps/engine/ok.py:2 no repro here")[0] is False
    assert swarm_audit.has_proof_of_bug("apps/engine/ok.py:2 bad. Repro: None")[0] is False
    assert swarm_audit.has_proof_of_bug("apps/engine/ghost.py:2 bad. Repro: pass 0", repo_root=tmp_path)[0] is False
    assert swarm_audit.has_proof_of_bug("apps/engine/ok.py:99 bad. Repro: pass 0", repo_root=tmp_path)[0] is False
    assert swarm_audit.has_proof_of_bug("apps/engine/ok.py:2 bad. Repro: pass 0", repo_root=tmp_path) == (True, "")

    results = [
        _make_worker_result(
            1,
            raw_text=(
                "VERDICT: FAIL\n"
                "BLOCKING:\n"
                "- apps/engine/ok.py:2 hypothetical race condition if called from threads.\n"
                "- apps/engine/ghost.py:5 hallucinated path. Repro: pass None.\n"
                "NON-BLOCKING: None\nOUT-OF-SCOPE: None\nUNVERIFIED: None"
            ),
        )
    ]
    summary = swarm_audit.aggregate_reviews(results, repo_root=tmp_path)
    assert summary["verdict"] == "PASS"
    assert summary["blocking"] == []
    assert summary["dropped_blocking_count"] == 2


def test_orchestrator_review_cli_fails_closed_on_zero_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger = tmp_path / "runs.jsonl"
    monkeypatch.setattr(
        swarm_orchestrator,
        "run_pi_worker",
        lambda wid, *_a, **_kw: _make_worker_result(wid, status=swarm_audit.WorkerStatus.ERROR, error="down"),
    )
    monkeypatch.setattr(swarm_orchestrator, "fetch_proxy_models", lambda *_a, **_kw: [])
    monkeypatch.setattr(swarm_orchestrator, "_git_diff", lambda *_a, **_kw: "diff --git a/x b/x\n+print(1)\n")

    rc = swarm_orchestrator.main(["review", "--goal", "check math", "--workers", "2", "--ledger", str(ledger)])
    assert rc == 1
    runs = swarm_audit.load_runs(path=ledger)
    assert runs[0]["verdict"] == "UNVERIFIED"


def test_aggregate_reviews_does_not_count_extra_when_baseline_failed() -> None:
    results = [
        _make_worker_result(1, status=swarm_audit.WorkerStatus.TIMEOUT, error="180s cap"),
        _make_worker_result(
            2,
            raw_text=(
                "VERDICT: FAIL\n"
                "BLOCKING:\n"
                "- apps/engine/a.py:10 real bug. Repro: pass 0.\n"
                "NON-BLOCKING: None\nOUT-OF-SCOPE: None\nUNVERIFIED: None"
            ),
        ),
    ]
    summary = swarm_audit.aggregate_reviews(results)
    assert summary["verdict"] == "FAIL"
    assert summary["baseline_succeeded"] is False
    assert summary["baseline_blocking_count"] == 0
    assert summary["swarm_unique_blocking_count"] == 0
    assert len(summary["blocking"]) == 1
    assert any("UNVERIFIED: 1/2 workers failed" in msg for msg in summary["unverified"])


def test_build_report_excludes_rows_without_baseline_from_lift() -> None:
    runs = [
        {
            "mode": "replay",
            "baseline_succeeded": False,
            "total_tokens": 50000,
            "wall_clock_s": 180.0,
            "baseline_blocking_count": 0,
            "swarm_unique_blocking_count": 4,
            "providers": [],
        },
        {
            "mode": "replay",
            "baseline_succeeded": True,
            "total_tokens": 100000,
            "wall_clock_s": 90.0,
            "baseline_blocking_count": 1,
            "swarm_unique_blocking_count": 0,
            "providers": ["groq"],
        },
    ]
    report = swarm_audit.build_report(runs)
    stats = report["modes"]["replay"]
    assert stats["runs"] == 2
    assert stats["baseline_runs"] == 1
    assert stats["extra_hits"] == 0
    assert stats["recommendation"] == "NEEDS_DATA"


def test_truncate_diff_cuts_on_line_boundary_and_flags_truncation() -> None:
    diff_text = "line1\nlogger = logging.getLogger(__name__)\nline3\n"
    truncated, was_truncated = swarm_orchestrator._truncate_diff(diff_text, max_chars=25)
    assert was_truncated is True
    assert "logging.get" not in truncated
    assert truncated == "line1"


def test_review_prompt_includes_truncation_notice() -> None:
    prompt = swarm_orchestrator._review_prompt("goal", "line1", worker_id=1, truncated=True, orig_chars=99999)
    assert "DIFF TRUNCATED" in prompt
    assert "99999" in prompt
    assert "Default to PASS" in prompt
    prompt_w2 = swarm_orchestrator._review_prompt("goal", "line1", worker_id=2)
    assert "Default to PASS" in prompt_w2
    assert "Be adversarial" not in prompt_w2
    assert "hunt for" not in prompt_w2


def test_load_env_key_prefers_environ_and_reads_file_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / "proxy.env"
    env_file.write_text("OTHER_KEY=foo\nFREE_PROXY_MASTER_KEY='secret-from-file'\n", encoding="utf-8")

    monkeypatch.delenv("FREE_PROXY_MASTER_KEY", raising=False)
    assert swarm_orchestrator._load_env_key("FREE_PROXY_MASTER_KEY", (env_file,)) == "secret-from-file"

    monkeypatch.setenv("FREE_PROXY_MASTER_KEY", "secret-from-env")
    assert swarm_orchestrator._load_env_key("FREE_PROXY_MASTER_KEY", (env_file,)) == "secret-from-env"


def test_orchestrator_review_records_pass_receipt_only_on_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import agy_auto_review_hook

    target = tmp_path / "apps" / "engine" / "a.py"
    target.parent.mkdir(parents=True)
    target.write_text("x = 1\n", encoding="utf-8")
    ledger = tmp_path / "runs.jsonl"
    receipt_file = tmp_path / "review_receipts.json"

    monkeypatch.setattr(swarm_orchestrator, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(swarm_orchestrator, "fetch_proxy_models", lambda *_a, **_kw: [])
    monkeypatch.setattr(swarm_orchestrator, "_git_diff", lambda *_a, **_kw: "diff --git a/x b/x\n+x = 1\n")
    monkeypatch.setattr(agy_auto_review_hook, "collect_changed_source_files", lambda _r: ["apps/engine/a.py"])
    monkeypatch.setattr(agy_auto_review_hook, "compute_source_diff_hash", lambda _r, _f: "hash-pass-123")
    monkeypatch.setattr(
        swarm_orchestrator,
        "run_pi_worker",
        lambda wid, *_a, **_kw: _make_worker_result(wid, raw_text="VERDICT: PASS\nBLOCKING: None"),
    )

    rc = swarm_orchestrator.main(["review", "--goal", "check pass", "--workers", "2", "--ledger", str(ledger)])
    assert rc == 0
    assert receipt_file.is_file()
    saved = json.loads(receipt_file.read_text(encoding="utf-8"))
    assert saved[str(tmp_path.resolve())] == "hash-pass-123"
