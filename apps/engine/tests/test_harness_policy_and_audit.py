"""Hermetic contract tests for centralized harness policy, drift prevention, and harness audit telemetry."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import agent_trace_eval
import gate_policies
import harness_audit
import harness_policy

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_script(name: str):
    path = SCRIPTS_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_harness_policy_is_single_source_of_truth_across_modules() -> None:
    policy = json.loads((REPO_ROOT / ".agents" / "harness-policy.json").read_text(encoding="utf-8"))
    assert tuple(policy["redline_exact_suffixes"]) == gate_policies.REDLINE_EXACT_SUFFIXES
    assert tuple(policy["high_risk_prefixes"]) == harness_policy.HIGH_RISK_PREFIXES
    assert tuple(policy["high_risk_hook_markers"]) == harness_policy.HIGH_RISK_MARKERS
    assert policy["max_low_risk_prod_files"] == harness_policy.MAX_LOW_RISK_PROD_FILES

    assert agent_trace_eval.HIGH_RISK_REVIEW_PREFIXES == harness_policy.HIGH_RISK_PREFIXES
    assert agent_trace_eval.MAX_LOW_RISK_PROD_FILES == harness_policy.MAX_LOW_RISK_PROD_FILES

    ship_preflight = _load_script("ship_preflight")
    nightly_slow_loop = _load_script("nightly_slow_loop")
    agy_hook = _load_script("agy_auto_review_hook")
    swarm_workers = _load_script("swarm_workers")

    assert ship_preflight.HIGH_RISK_PREFIXES == harness_policy.HIGH_RISK_PREFIXES
    assert nightly_slow_loop.HIGH_RISK_PREFIXES == harness_policy.HIGH_RISK_PREFIXES
    assert agy_hook.HIGH_RISK_MARKERS == harness_policy.HIGH_RISK_MARKERS
    assert swarm_workers.DEFAULT_MODEL == harness_policy.DEFAULT_REVIEWER_MODEL == "auto"

    for protected in (".agents/harness-policy.json", "apps/engine/harness_policy.py"):
        assert gate_policies.evaluate_file_edit(protected)[0] == "ask"


def test_reviewer_profiles_use_current_auto_alias() -> None:
    raw = (REPO_ROOT / ".agents" / "reviewer-profiles.json").read_text(encoding="utf-8")
    assert "auto-go" not in raw, "reviewer-profiles.json must not reference retired auto-go alias"
    data = json.loads(raw)
    assert data["harnesses"]["autoSwarm"]["model"] == "auto"
    assert "auto" in data["harnesses"]["pi"]["recommendedModels"]
    assert "auto" in data["harnesses"]["hermes"]["recommendedModels"]


def test_skill_tax_and_duplicate_references_cleaned_up() -> None:
    startup = harness_audit.measure_startup_context(agent_trace_eval._read_harness_files(REPO_ROOT))
    assert startup["always_apply_skills"] == [], "No skill should force turn-1 reads via 'Always apply.'"

    manual_runbooks = {
        "autoresearch-loop-audit",
        "ci-parity-triage",
        "code-hotspots",
        "portfolio-mark-to-market",
        "state-audit",
        "system-portfolio-execution",
        "trade-alert-forensics",
    }
    assert manual_runbooks.issubset(set(startup["skills_manual_only"]))

    assert not (
        REPO_ROOT / ".agents" / "skills" / "system-portfolio-execution" / "references" / "trade-broadcast.md"
    ).exists()
    assert not (
        REPO_ROOT / ".agents" / "skills" / "frontend-change" / "references" / "page-surface-conventions.md"
    ).exists()
    assert "wiki/concepts/trade-broadcast-feed.md" in (
        REPO_ROOT / ".agents" / "skills" / "system-portfolio-execution" / "SKILL.md"
    ).read_text(encoding="utf-8")
    assert "wiki/concepts/page-surface-conventions.md" in (
        REPO_ROOT / ".agents" / "skills" / "frontend-change" / "SKILL.md"
    ).read_text(encoding="utf-8")


def test_harness_audit_counts_skills_and_friction_and_cli_json(tmp_path: Path, capsys) -> None:
    trace_path = tmp_path / "session.jsonl"
    records = [
        {"role": "user", "content": "Run /verify on my diff"},
        {
            "role": "assistant",
            "tool_calls": [
                {"id": "t1", "name": "read_file", "arguments": {"Path": ".agents/skills/verify/SKILL.md"}},
                {"id": "t2", "name": "run_command", "arguments": {"CommandLine": "git add -A"}},
            ],
        },
        {"role": "tool", "tool_call_id": "t2", "content": "Targeted Git Staging Gate: prohibited.", "is_error": True},
        {
            "role": "user",
            "content": "Automatic Red-lane review (proof-of-bug + cold skeptic) found proven BLOCKING defect(s):",
        },
    ]
    trace_path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    rc = agent_trace_eval.main([str(trace_path), "--harness-audit", "--repo-root", str(REPO_ROOT), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    audit = payload["harness_audit"]
    assert audit["traces_scanned"] == 1
    assert audit["skill_invocations"]["verify"] >= 1
    assert audit["gate_blocks"] == 1
    assert audit["stop_hook_continuations"] == 1
    assert "verify" not in audit["unused_model_invocable_skills"]
    assert "gemini-api-dev" in audit["unused_model_invocable_skills"]

    rendered = harness_audit.format_harness_audit(audit)
    assert "Harness Audit (1 trace(s))" in rendered
    assert "gate_blocks=1" in rendered
    assert "stop_hook_continuations=1" in rendered
