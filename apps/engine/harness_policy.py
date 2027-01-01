"""Canonical pure policy constants mirrored by `.agents/harness-policy.json`."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
POLICY_PATH = REPO_ROOT / ".agents" / "harness-policy.json"

DEFAULT_REVIEWER_MODEL = "auto"
MAX_LOW_RISK_PROD_FILES = 2

REDLINE_EXACT_SUFFIXES: tuple[str, ...] = (
    "apps/engine/autoresearch/evaluator.py",
    "apps/engine/local_autoresearch/single_prompt_ratchet.py",
    "apps/engine/agent_pre_tool_gate.py",
    "apps/engine/agent_finish_status.py",
    "apps/engine/agent_trace_eval.py",
    "apps/engine/gate_policies.py",
    "apps/engine/harness_policy.py",
    "apps/engine/shell_scanner.py",
    "apps/engine/secret_scanner.py",
    "apps/engine/commit_msg_lint.py",
    ".agents/hooks.json",
    ".agents/harness-policy.json",
    ".agents/skills/verify/scripts/verify.sh",
    ".husky/pre-commit",
    ".husky/commit-msg",
    ".husky/post-commit",
    ".husky/post-merge",
    ".pi/extensions/bench-gate.ts",
    ".pi/extensions/finish-gate.ts",
)

HIGH_RISK_PREFIXES: tuple[str, ...] = (
    "db/migrations/",
    "apps/engine/execution/",
    "apps/engine/trading/",
    "apps/engine/autoresearch/",
    "packages/config/",
    "apps/web/src/routes/",
    ".github/workflows/",
)

HIGH_RISK_MARKERS: tuple[str, ...] = (
    "db/migrations/",
    "/execution/",
    "/trading/",
    "/autoresearch/",
    "packages/config/",
    "apps/web/src/routes/",
    ".github/workflows/",
    ".husky/",
    ".pi/extensions/",
    ".agents/hooks.json",
    ".agents/harness-policy.json",
    "harness_policy.py",
    "gate_policies.py",
    "agent_pre_tool_gate.py",
)
