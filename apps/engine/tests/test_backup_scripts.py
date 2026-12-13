"""Hermetic tests for backup retention, watch, and drill scripts."""

import json
import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts"


def test_prune_backups_preserves_monthly_archives_when_fewer_than_keep_months(tmp_path: Path):
    """When fewer than MONTHLY_KEEP months exist, Bash slice must clamp to 0 instead of dropping monthly keeps."""
    backup_root = tmp_path / "backups"
    backup_root.mkdir()
    (backup_root / "state.json").write_text(json.dumps({"status": "ok"}))

    # 3 distinct months (< MONTHLY_KEEP=12), DAILY_KEEP=1 so only newest is kept by daily rule.
    files = [
        "market_bench_archive-20260101T010000Z.dump.zst.gpg",
        "market_bench_archive-20260115T010000Z.dump.zst.gpg",
        "market_bench_archive-20260201T010000Z.dump.zst.gpg",
        "market_bench_archive-20260301T010000Z.dump.zst.gpg",
    ]
    for name in files:
        (backup_root / name).write_bytes(b"stub")

    env = {
        **os.environ,
        "BACKUP_ROOT": str(backup_root),
        "DAILY_KEEP": "1",
        "MONTHLY_KEEP": "12",
    }
    res = subprocess.run(
        ["bash", str(SCRIPTS_DIR / "prune_backups.sh")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr

    remaining = sorted(p.name for p in backup_root.glob("market_bench_archive-*.dump.zst.gpg"))
    assert remaining == [
        "market_bench_archive-20260101T010000Z.dump.zst.gpg",
        "market_bench_archive-20260201T010000Z.dump.zst.gpg",
        "market_bench_archive-20260301T010000Z.dump.zst.gpg",
    ]


def test_backup_watch_dry_run_does_not_write_dedupe_stamps_and_detects_state_mismatch(tmp_path: Path):
    """--dry-run must not persist .last dedupe files, and mismatched state.json object must fire an alert."""
    backup_root = tmp_path / "backups"
    alert_dir = tmp_path / "alerts"
    backup_root.mkdir()

    newest = "market_bench_archive-20261213T010000Z.dump.zst.gpg"
    (backup_root / newest).write_bytes(b"dump-bytes")
    (backup_root / "state.json").write_text(
        json.dumps(
            {
                "status": "ok",
                "object": "market_bench_archive-20261212T010000Z.dump.zst.gpg",
                "sha256": "deadbeef",
            }
        )
    )

    env = {
        **os.environ,
        "BACKUP_ROOT": str(backup_root),
        "ALERT_DIR": str(alert_dir),
    }
    res = subprocess.run(
        ["bash", str(SCRIPTS_DIR / "backup_watch.sh"), "--dry-run"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 1
    assert "state_mismatch" in res.stderr
    assert list(alert_dir.glob("*.last")) == []
