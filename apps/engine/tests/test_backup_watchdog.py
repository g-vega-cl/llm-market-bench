"""The 09:00 staleness check must fail loudly, and only once per condition.

Silence is the alarm: if last night's dump did not happen, nothing else in the
system notices. The check therefore has to exit non-zero and message, and has to
dedupe so a broken night does not turn into 24 identical messages.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "backup_watch.sh"


@pytest.fixture()
def backup_tree(tmp_path):
    root = tmp_path / "backups"
    root.mkdir()
    obj = root / "market_bench_archive-20261206T000000Z.dump.zst.gpg"
    obj.write_bytes(b"ciphertext")
    digest = hashlib.sha256(obj.read_bytes()).hexdigest()
    (root / "state.json").write_text(
        json.dumps(
            {
                "status": "ok",
                "bytes": obj.stat().st_size,
                "sha256": digest,
                "object": obj.name,
                "started_at": "2026-12-06T00:00:00Z",
                "finished_at": "2026-12-06T00:02:00Z",
                "reason": "",
                "key_id": "DEADBEEF",
                "pg_version": "15.4",
            }
        )
    )
    (root / "drill.json").write_text(
        json.dumps(
            {
                "status": "ok",
                "reason": "",
                "finished_epoch": int(time.time()) - 2 * 86400,
                "object": obj.name,
            }
        )
    )
    return root


def run_watch(root: Path, *args: str) -> subprocess.CompletedProcess:
    env = {
        "PATH": os.environ["PATH"],
        "BACKUP_ROOT": str(root),
        "ALERT_DIR": str(root.parent / "alerts"),
        "NOTIFY_DRY_RUN": "1",
        "ENV_FILE": str(root.parent / "missing.env"),
    }
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_healthy_state_is_silent(backup_tree):
    proc = run_watch(backup_tree)
    assert proc.returncode == 0, proc.stderr
    assert "NOTIFY" not in proc.stdout


def test_stale_dump_alerts_and_fails(backup_tree):
    proc = run_watch(backup_tree, "--stamp-hours-ago", "30")
    assert proc.returncode == 1
    assert "NOTIFY" in proc.stdout
    assert "30h old" in proc.stdout


def test_second_run_is_deduped(backup_tree):
    first = run_watch(backup_tree, "--stamp-hours-ago", "30")
    second = run_watch(backup_tree, "--stamp-hours-ago", "30")
    assert first.returncode == 1
    assert second.returncode == 0, "a repeated alert inside the dedupe window must not re-fire"
    assert "NOTIFY" not in second.stdout


def test_tampered_object_alerts(backup_tree):
    newest = sorted(backup_tree.glob("*.gpg"))[-1]
    newest.write_bytes(b"tampered")

    proc = run_watch(backup_tree)
    assert proc.returncode == 1
    assert "sha256 mismatch" in proc.stdout


def test_recorded_failure_alerts_even_when_the_object_is_fresh(backup_tree):
    """First night after install: last night's file is under 26 h old, but the run failed."""
    (backup_tree / "state.json").write_text(
        json.dumps(
            {
                "status": "fail",
                "bytes": 0,
                "sha256": "",
                "object": "",
                "started_at": "2026-12-06T00:00:00Z",
                "finished_at": "2026-12-06T00:00:05Z",
                "reason": "dump pipeline failed",
                "key_id": "DEADBEEF",
                "pg_version": "15.4",
            }
        )
    )

    proc = run_watch(backup_tree)

    assert proc.returncode == 1
    assert "status=fail" in proc.stdout
    assert "dump pipeline failed" in proc.stdout


def test_undelivered_alert_is_not_recorded_as_sent(backup_tree):
    """A dropped alert must be retried, not suppressed for the dedupe window.

    No ops credentials, no dry run: notify returns non-zero and the stamp files must
    stay absent, or the next 6 h of real failures are silent.
    """
    env = {
        "PATH": os.environ["PATH"],
        "BACKUP_ROOT": str(backup_tree),
        "ALERT_DIR": str(backup_tree.parent / "alerts"),
        "ENV_FILE": str(backup_tree.parent / "missing.env"),
        "OPS_ENV_FILE": str(backup_tree.parent / "absent-ops.env"),
    }
    proc = subprocess.run(
        ["bash", str(SCRIPT), "--stamp-hours-ago", "30"],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert proc.returncode == 1
    assert "not delivered" in proc.stderr
    assert list((backup_tree.parent / "alerts").glob("*.last")) == [], "dedupe stamped an undelivered alert"


def test_missing_drill_alerts(backup_tree):
    (backup_tree / "drill.json").unlink()

    proc = run_watch(backup_tree)
    assert proc.returncode == 1
    assert "no restore has ever been verified" in proc.stdout


def test_corrupt_state_and_drill_json_alert_cleanly(backup_tree):
    (backup_tree / "state.json").write_text("{truncated")
    (backup_tree / "drill.json").write_text("not-json")

    proc = run_watch(backup_tree)
    assert proc.returncode == 1
    assert "NOTIFY" in proc.stdout
    assert "state.json is corrupt" in proc.stdout
    assert "drill.json is corrupt" in proc.stdout
