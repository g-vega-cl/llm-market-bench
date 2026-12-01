"""Retention and backup behaviour of the audit database maintenance CLI."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apps.free_llm_proxy import db_maintenance

_SCHEMA = """
CREATE TABLE call_logs (
    id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    routed_provider TEXT NOT NULL,
    routed_model TEXT NOT NULL,
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    billing TEXT DEFAULT 'free',
    latency_ms REAL NOT NULL,
    status_code INTEGER NOT NULL
)
"""


def _make_db(path: Path, *, old_rows: int = 0, fresh_rows: int = 0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(_SCHEMA)
    now = datetime.now(UTC)
    rows = [
        (f"old-{i}", (now - timedelta(days=45)).isoformat()) for i in range(old_rows)
    ] + [(f"new-{i}", now.isoformat()) for i in range(fresh_rows)]
    conn.executemany(
        "INSERT INTO call_logs (id, timestamp, requested_model, routed_provider, "
        "routed_model, latency_ms, status_code) VALUES (?, ?, 'm', 'p', 'm', 1.0, 200)",
        rows,
    )
    conn.commit()
    conn.close()
    return path


def _count(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM call_logs").fetchone()[0])
    finally:
        conn.close()


def test_prune_deletes_only_rows_outside_the_window(tmp_path):
    db = _make_db(tmp_path / "audit.db", old_rows=3, fresh_rows=2)
    conn = db_maintenance.connect(db)
    try:
        assert db_maintenance.prune(conn, retention_days=30) == 3
    finally:
        conn.close()

    assert _count(db) == 2


def test_prune_deletes_in_batches(tmp_path, monkeypatch):
    monkeypatch.setattr(db_maintenance, "DEFAULT_BATCH_ROWS", 5)
    db = _make_db(tmp_path / "audit.db", old_rows=12, fresh_rows=1)
    conn = db_maintenance.connect(db)
    try:
        assert db_maintenance.prune(conn, retention_days=30) == 12
    finally:
        conn.close()

    assert _count(db) == 1


def test_prune_refuses_a_whole_table_delete(tmp_path):
    db = _make_db(tmp_path / "audit.db", old_rows=3)
    conn = db_maintenance.connect(db)
    try:
        with pytest.raises(ValueError):
            db_maintenance.prune(conn, retention_days=0)
    finally:
        conn.close()

    assert _count(db) == 3


def test_prune_dry_run_counts_without_deleting(tmp_path):
    db = _make_db(tmp_path / "audit.db", old_rows=4, fresh_rows=1)
    conn = db_maintenance.connect(db)
    try:
        assert db_maintenance.prune(conn, retention_days=30, dry_run=True) == 4
    finally:
        conn.close()

    assert _count(db) == 5


def test_prune_rolls_deleted_rows_into_the_archive(tmp_path):
    db = _make_db(tmp_path / "audit.db", old_rows=3, fresh_rows=2)
    conn = db_maintenance.connect(db)
    try:
        db_maintenance.prune(conn, retention_days=30)
        calls, successes = conn.execute(
            "SELECT SUM(calls), SUM(successes) FROM call_logs_rollup"
        ).fetchone()
    finally:
        conn.close()

    assert (calls, successes) == (3, 3)


def test_prune_does_not_double_count_the_archive(tmp_path):
    db = _make_db(tmp_path / "audit.db", old_rows=3)
    conn = db_maintenance.connect(db)
    try:
        assert db_maintenance.prune(conn, retention_days=30) == 3
        assert db_maintenance.prune(conn, retention_days=30) == 0
        assert (
            conn.execute("SELECT SUM(calls) FROM call_logs_rollup").fetchone()[0] == 3
        )
    finally:
        conn.close()


def test_dry_run_does_not_write_the_archive(tmp_path):
    db = _make_db(tmp_path / "audit.db", old_rows=2)
    conn = db_maintenance.connect(db)
    try:
        db_maintenance.prune(conn, retention_days=30, dry_run=True)
    finally:
        conn.close()

    check = sqlite3.connect(db)
    try:
        tables = {
            row[0]
            for row in check.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    finally:
        check.close()
    assert "call_logs_rollup" not in tables


def test_lifetime_metrics_survive_pruning(tmp_path):
    from apps.free_llm_proxy.db import AuditDB

    path = tmp_path / "audit.db"
    metrics_db = AuditDB(db_path=str(path))
    old = (datetime.now(UTC) - timedelta(days=45)).isoformat()
    conn = db_maintenance.connect(path)
    try:
        conn.executemany(
            "INSERT INTO call_logs (id, timestamp, requested_model, routed_provider, "
            "routed_model, total_tokens, billing, latency_ms, status_code) "
            "VALUES (?, ?, 'm', 'p', 'm', 10, 'paid', 1.0, 200)",
            [(f"old-{i}", old) for i in range(3)],
        )
        conn.commit()
    finally:
        conn.close()

    before = metrics_db.get_metrics()
    db_maintenance.run(path, retention_days=30, backup_dir=tmp_path / "backups")
    after = metrics_db.get_metrics()

    assert (
        after["total_requests"] == before["total_requests"] - 3
    )  # windowed view shrinks
    assert (
        after["lifetime_requests"] == before["total_requests"]
    )  # lifetime view does not
    assert after["lifetime_paid_calls"] == 3
    assert after["retention_archived_calls"] == 3


def test_run_snapshots_before_it_prunes(tmp_path):
    """A retention run must never delete rows that no snapshot holds."""
    db = _make_db(tmp_path / "audit.db", old_rows=2, fresh_rows=3)
    backup_dir = tmp_path / "backups"

    result = db_maintenance.run(db, retention_days=30, backup_dir=backup_dir)

    snapshot = Path(str(result["backup"]))
    assert snapshot.exists()
    assert _count(snapshot) == 5  # pre-prune row set, read back independently
    assert _count(db) == 3
    assert result["deleted"] == 2


def test_run_reports_the_wal_checkpoint(tmp_path):
    db = _make_db(tmp_path / "audit.db", fresh_rows=1)
    conn = db_maintenance.connect(db)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.commit()
    finally:
        conn.close()

    result = db_maintenance.run(db, retention_days=30)

    assert result["wal"] == {"wal_busy": False, "wal_frames": 0}


def _snapshot(backup_dir: Path, stamp: str, mtime: float) -> Path:
    path = backup_dir / f"free_llm_proxy-{stamp}.db"
    path.write_bytes(b"")
    os.utime(path, (mtime, mtime))
    return path


def test_rotate_keeps_the_newest_snapshots(tmp_path):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    _snapshot(backup_dir, "20260101T000000Z", 1_000)
    _snapshot(backup_dir, "20260102T000000Z", 2_000)
    _snapshot(backup_dir, "20260103T000000Z", 3_000)

    removed = db_maintenance.rotate(backup_dir, keep=2)

    assert [p.name for p in removed] == ["free_llm_proxy-20260101T000000Z.db"]
    assert len(list(backup_dir.glob("free_llm_proxy-*.db"))) == 2


def test_rotate_never_drops_the_snapshot_just_written(tmp_path):
    """A backwards clock step must not let rotation delete the fresh snapshot."""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    _snapshot(backup_dir, "20260101T000000Z", 1_000)
    _snapshot(backup_dir, "20260102T000000Z", 2_000)
    fresh = _snapshot(backup_dir, "20251231T235959Z", 500)  # sorts oldest by mtime

    db_maintenance.rotate(backup_dir, keep=1, keep_latest=fresh)

    assert fresh.exists()


def test_rotate_clears_abandoned_partials(tmp_path):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    (backup_dir / "free_llm_proxy-20260101T000000Z.db.tmp").write_bytes(b"")

    db_maintenance.rotate(backup_dir, keep=7)

    assert not list(backup_dir.glob("*.tmp"))


def test_rotate_rejects_a_zero_keep(tmp_path):
    with pytest.raises(ValueError):
        db_maintenance.rotate(tmp_path, keep=0)


def test_checkpoint_truncates_the_write_ahead_log(tmp_path):
    db = _make_db(tmp_path / "audit.db", fresh_rows=1)
    writer = db_maintenance.connect(db)
    try:
        writer.execute("PRAGMA journal_mode = WAL")
        writer.execute(
            "INSERT INTO call_logs (id, timestamp, requested_model, routed_provider, "
            "routed_model, latency_ms, status_code) VALUES "
            "('x', '2026-01-01T00:00:00+00:00', 'm', 'p', 'm', 1.0, 200)"
        )
        writer.commit()
        wal = tmp_path / "audit.db-wal"
        assert wal.stat().st_size > 0

        assert db_maintenance.checkpoint(writer) == {"wal_busy": False, "wal_frames": 0}

        assert wal.stat().st_size == 0
    finally:
        writer.close()


def test_checkpoint_reports_a_busy_writer_instead_of_silently_no_op(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(db_maintenance, "CHECKPOINT_BACKOFF_SECONDS", 0)
    db = _make_db(tmp_path / "audit.db", fresh_rows=1)
    writer = db_maintenance.connect(db)
    reader = db_maintenance.connect(db)
    try:
        writer.execute(
            "PRAGMA busy_timeout = 0"
        )  # fail fast instead of blocking the test
        writer.execute("PRAGMA journal_mode = WAL")
        writer.execute(
            "INSERT INTO call_logs (id, timestamp, requested_model, routed_provider, "
            "routed_model, latency_ms, status_code) VALUES "
            "('x', '2026-01-01T00:00:00+00:00', 'm', 'p', 'm', 1.0, 200)"
        )
        writer.commit()
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM call_logs").fetchone()  # open read txn

        result = db_maintenance.checkpoint(writer)

        assert result["wal_busy"] is True
        assert (tmp_path / "audit.db-wal").stat().st_size > 0
    finally:
        reader.close()
        writer.close()


def test_dry_run_skips_backup_and_checkpoint(tmp_path):
    db = _make_db(tmp_path / "audit.db", old_rows=1)
    backup_dir = tmp_path / "backups"

    result = db_maintenance.run(
        db, retention_days=30, backup_dir=backup_dir, dry_run=True
    )

    assert "backup" not in result
    assert "wal" not in result
    assert not backup_dir.exists()
    assert _count(db) == 1


def test_main_reports_missing_database(tmp_path, capsys):
    code = db_maintenance.main(["--db", str(tmp_path / "absent.db")])

    assert code == 1
    assert "database not found" in capsys.readouterr().err


def test_main_reports_sqlite_errors_as_json(tmp_path, capsys):
    directory = tmp_path / "not-a-database"
    directory.mkdir()

    code = db_maintenance.main(["--db", str(directory)])

    assert code == 1
    payload = json.loads(capsys.readouterr().err)
    assert payload["error"] == "OperationalError"


def test_main_rejects_zero_retention_before_touching_rows(tmp_path, capsys):
    db = _make_db(tmp_path / "audit.db", old_rows=2)

    assert db_maintenance.main(["--db", str(db), "--retention-days", "0"]) == 1

    assert "ValueError" in capsys.readouterr().err
    assert _count(db) == 2


def test_main_prints_a_json_summary(tmp_path, capsys):
    db = _make_db(tmp_path / "audit.db", old_rows=1, fresh_rows=1)

    assert db_maintenance.main(["--db", str(db), "--retention-days", "30"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["deleted"] == 1
    assert payload["dry_run"] is False
    assert payload["wal"]["wal_busy"] is False


def test_migrate_copies_rows_to_the_target(tmp_path):
    source = _make_db(tmp_path / "old" / "audit.db", old_rows=1, fresh_rows=2)
    target = tmp_path / "new" / "audit.db"

    result = db_maintenance.migrate(source, target)

    assert result["rows"] == 3
    assert _count(target) == 3
    assert _count(source) == 3  # source is left untouched


def test_migrate_refuses_to_overwrite_a_live_database(tmp_path):
    source = _make_db(tmp_path / "audit.db", fresh_rows=1)
    target = _make_db(tmp_path / "live.db", fresh_rows=5)

    with pytest.raises(FileExistsError):
        db_maintenance.migrate(source, target)

    assert _count(target) == 5


def test_migrate_refuses_when_another_migration_is_running(tmp_path):
    source = _make_db(tmp_path / "audit.db", fresh_rows=1)
    target = tmp_path / "new" / "audit.db"
    target.parent.mkdir(parents=True)
    (target.parent / "audit.db.migrate.lock").write_text("held")

    with pytest.raises(RuntimeError, match="already running"):
        db_maintenance.migrate(source, target)


def test_migrate_can_displace_an_existing_target(tmp_path):
    source = _make_db(tmp_path / "audit.db", fresh_rows=1)
    target = _make_db(tmp_path / "live.db", fresh_rows=5)

    result = db_maintenance.migrate(source, target, replace=True)

    displaced = Path(str(result["displaced"]))
    assert displaced.exists()
    assert displaced.name.startswith("live.db.pre-cutover-")
    assert _count(displaced) == 5  # the stray rows are preserved, not deleted
    assert _count(target) == 1


def test_main_reports_a_missing_migration_source(tmp_path, capsys):
    code = db_maintenance.main(
        [
            "--db",
            str(tmp_path / "new.db"),
            "--migrate-from",
            str(tmp_path / "absent.db"),
        ]
    )

    assert code == 1
    assert "source database not found" in capsys.readouterr().err
