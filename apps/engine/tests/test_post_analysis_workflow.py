"""Keep the daily trust audit out of the slow LLM post-analysis job.

The post-analysis step runs ~14 minutes of per-trade LLM calls. When the trust
audit steps were appended to the same GitHub Actions job, the 15-minute job
timeout cancelled the runs before ``audit-trust`` could write fresh verdicts, so
``portfolio_trust_audits`` froze at the last manual run. The audit must live in
its own job (no ``needs`` on post-analysis) with its own timeout, and the
post-analysis job needs headroom above its own runtime.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

WORKFLOW = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "post-analysis.yml"
AUDIT_STEP = "Run portfolio and strategy trust audits"
POST_ANALYSIS_STEP = "Run post-analysis pipeline"


def _workflow() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW.read_text())


def _job_with_step(doc: dict[str, Any], step_name: str) -> tuple[str, dict[str, Any], dict[str, Any]]:
    jobs = doc.get("jobs") or {}
    for name, job in jobs.items():
        for step in job.get("steps") or []:
            if isinstance(step, dict) and step.get("name") == step_name:
                return name, job, step
    raise AssertionError(f"missing step {step_name!r} in {WORKFLOW.name}")


def test_trust_audit_is_a_separate_job_that_does_not_wait_on_post_analysis() -> None:
    doc = _workflow()
    audit_job_name, audit_job, _ = _job_with_step(doc, AUDIT_STEP)
    post_job_name, _, _ = _job_with_step(doc, POST_ANALYSIS_STEP)

    assert audit_job_name != post_job_name, "the audit step must not share the LLM post-analysis job"
    assert "needs" not in audit_job, (
        "the trust audit must run independently: a slow or cancelled post-analysis "
        "must not block or cancel the daily verdicts"
    )


def test_audit_job_is_self_contained_and_runs_both_audits() -> None:
    doc = _workflow()
    _, job, step = _job_with_step(doc, AUDIT_STEP)
    steps = job.get("steps") or []
    run_text = str(step.get("run", ""))
    env = step.get("env") or {}

    assert "audit-portfolios --lookback-days 5" in run_text
    assert "audit-trust" in run_text
    for key in ("ARCHIVE_DB_URL", "ARCHIVE_DB_ANON_KEY", "ARCHIVE_DB_SERVICE_ROLE_KEY"):
        assert key in env, f"audit step is missing {key}"
    assert any(s.get("uses", "").startswith("actions/checkout") for s in steps)
    assert any(s.get("uses", "").startswith("actions/setup-python") for s in steps)
    assert any("pip install -r requirements.lock" in str(s.get("run", "")) for s in steps)


def test_audit_job_has_its_own_timeout() -> None:
    doc = _workflow()
    _, job, _ = _job_with_step(doc, AUDIT_STEP)

    assert int(job.get("timeout-minutes", 0)) >= 10, "the independent audit job needs its own timeout"


def test_post_analysis_job_has_headroom_above_its_llm_runtime() -> None:
    doc = _workflow()
    _, job, _ = _job_with_step(doc, POST_ANALYSIS_STEP)

    assert int(job.get("timeout-minutes", 0)) >= 30, (
        "post-analysis alone runs ~14 minutes; 15 minutes leaves no headroom and "
        "cancels the job before its work finishes"
    )
