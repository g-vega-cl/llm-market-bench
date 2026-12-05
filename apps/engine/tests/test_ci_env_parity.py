"""Every workflow step that names the primary Alpaca key must name the secondary pair too.

Why this exists: the receipt book splits buys and sells across two paper accounts. A step
that runs a trading command with only the primary key resolves one account; sell receipts
then fail closed — refused rather than sent to the primary — so the lane stops attesting
sells with nothing in the log that says why.

The check is per `env:` block, not per file. A workflow can name both keys somewhere and
still run the order-placing step with one: that reads green and behaves like a single
account, which is exactly the drift this test is for.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

WORKFLOWS = Path(__file__).resolve().parents[3] / ".github" / "workflows"

PRIMARY_KEYS = ("ALPACA_API_KEY", "ALPACA_SECRET_KEY")
SECONDARY_KEYS = ("ALPACA_API_KEY_ACC0002", "ALPACA_SECRET_KEY_ACC0002")


def _env_blocks(doc: Any) -> Iterator[dict[str, Any]]:
    """Every env mapping in a workflow document: top level, per job, per step."""
    if not isinstance(doc, dict):
        return
    if isinstance(doc.get("env"), dict):
        yield doc["env"]
    for job in (doc.get("jobs") or {}).values():
        if not isinstance(job, dict):
            continue
        if isinstance(job.get("env"), dict):
            yield job["env"]
        for step in job.get("steps") or []:
            if isinstance(step, dict) and isinstance(step.get("env"), dict):
                yield step["env"]


def test_every_env_block_with_the_primary_key_has_the_secondary_pair() -> None:
    files = sorted(WORKFLOWS.glob("*.yml"))
    assert files, "no workflows found — the path is wrong"

    violations: list[str] = []
    for path in files:
        doc = yaml.safe_load(path.read_text())
        for block in _env_blocks(doc):
            if not any(key in block for key in PRIMARY_KEYS):
                continue
            missing = [key for key in SECONDARY_KEYS if key not in block]
            if missing:
                violations.append(f"{path.name}: an env block is missing {missing}")

    assert not violations, "env blocks that would resolve a single account:\n" + "\n".join(violations)
