"""The drill's assertions, tested without a database.

Restoring into a bare cluster silently drops every RLS policy and grant while
the rows all arrive, so a row-count check passes on an unprotected restore. These
tests pin the comparison logic that catches that, plus the committed expectations
the drill reads.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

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


LIB = ROOT / "scripts" / "lib" / "backup_common.sh"


def _run_lib(script: str, backup_root: Path) -> subprocess.CompletedProcess[str]:
    """Run a snippet under the same `set -euo pipefail` the backup scripts use."""
    return subprocess.run(
        ["bash", "-c", f'set -euo pipefail; source "{LIB}"; {script}'],
        env={**os.environ, "BACKUP_ROOT": str(backup_root), "REPO_ROOT": str(ROOT)},
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def test_write_drill_cannot_abort_the_caller(tmp_path):
    """A missing BACKUP_ROOT is a logged no-op, not an exit 1 under `set -e`.

    restore_drill.sh calls this bare, so a non-zero return skipped both the ops
    notify and the documented 21/22 exit codes.
    """
    result = _run_lib(
        "write_drill fail 'pg_restore reported errors'; die 21 'pg_restore reported errors'", tmp_path / "absent"
    )

    assert result.returncode == 21, result.stderr
    assert "drill state not written" in result.stderr


def test_write_drill_records_the_verdict_when_root_exists(tmp_path):
    root = tmp_path / "backups"
    root.mkdir()

    result = _run_lib("write_drill fail 'stale rows'; die 22 'stale rows'", root)

    assert result.returncode == 22, result.stderr
    written = json.loads((root / "drill.json").read_text())
    assert written["status"] == "fail"
    assert written["reason"] == "stale rows"


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores the 0555 bits, so the write succeeds")
def test_a_read_only_root_cannot_abort_the_caller(tmp_path):
    """An unwritable root plus a leftover .tmp is the other way out of this function.

    `rm -f` returns 1 on EACCES, so a bare cleanup under `set -e` would exit 1 here
    even though the write itself was already handled.
    """
    root = tmp_path / "ro"
    root.mkdir()
    (root / "drill.json.tmp").write_text("{}")
    root.chmod(0o555)
    try:
        result = _run_lib("write_drill fail 'unwritable'; die 21 'unwritable'", root)
    finally:
        root.chmod(0o755)

    assert result.returncode == 21, result.stderr
    assert "could not write" in result.stderr
