"""The drill's assertions, tested without a database.

Restoring into a bare cluster silently drops every RLS policy and grant while
the rows all arrive, so a row-count check passes on an unprotected restore. These
tests pin the comparison logic that catches that, plus the committed expectations
the drill reads.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = ROOT / "scripts" / "verify_restore.py"
EXPECTED_PATH = ROOT / "docker" / "archive" / "backup" / "expected_objects.json"

_spec = importlib.util.spec_from_file_location("verify_restore", MODULE_PATH)
assert _spec and _spec.loader
verify_restore = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify_restore)

EXPECTED = json.loads(EXPECTED_PATH.read_text())


def healthy_actual() -> dict:
    return {
        "objects": dict(EXPECTED["objects"]),
        "age_days": {table: 0.5 for table in EXPECTED["recency_days"]},
    }


def test_a_healthy_restore_passes():
    assert verify_restore.evaluate(EXPECTED, healthy_actual()) == []


def test_missing_roles_are_caught_by_the_policy_count():
    actual = healthy_actual()
    actual["objects"]["policies"] = 73  # 46 of 119 lost to missing anon/service_role

    failures = verify_restore.evaluate(EXPECTED, actual)

    assert len(failures) == 1
    assert "policies" in failures[0]
    assert "119" in failures[0]


def test_stale_data_fails_the_drill():
    actual = healthy_actual()
    actual["age_days"]["trades.executed_at"] = 30.0

    failures = verify_restore.evaluate(EXPECTED, actual)

    assert len(failures) == 1
    assert "stale" in failures[0]


def test_absent_object_class_is_a_failure_not_a_skip():
    actual = healthy_actual()
    actual["objects"].pop("rls_tables")

    failures = verify_restore.evaluate(EXPECTED, actual)

    assert len(failures) == 1
    assert "rls_tables" in failures[0]


def test_committed_expectations_cover_every_object_class():
    assert set(EXPECTED["objects"]) == set(verify_restore.OBJECT_KEYS)
    assert EXPECTED["recency_days"], "recency must be configured, not inferred"
