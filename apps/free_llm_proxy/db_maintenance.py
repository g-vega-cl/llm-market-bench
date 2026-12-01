"""Retention and WAL-safe backup for the proxy audit database.

Run from a systemd timer (see ``scripts/install-fedora-agent-units.sh``):

    python3 apps/free_llm_proxy/db_maintenance.py --retention-days 30 \
        --backup-dir "$HOME/.local/share/llm-market-bench/free-llm-proxy/backups"

Ordering matters: the snapshot is taken **before** the delete, so a retention run can
never destroy rows that no backup holds. ``VACUUM INTO`` is used instead of copying the
file: a copy of a live WAL database omits whatever still sits in ``-wal`` and can be
internally inconsistent, while ``VACUUM INTO`` reads through a real connection and writes
a compact, consistent snapshot. Snapshots land under a temporary name and are renamed, so
a crash mid-run never leaves a half-written file under the published name.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

DEFAULT_RETENTION_DAYS = 30
DEFAULT_KEEP_BACKUPS = 7
DEFAULT_BATCH_ROWS = 5000
BUSY_TIMEOUT_MS = 5000
CHECKPOINT_ATTEMPTS = 3
CHECKPOINT_BACKOFF_SECONDS = 0.5

# Aggregates of the rows retention removed, so lifetime counters survive the delete.
ROLLUP_SCHEMA = """
CREATE TABLE IF NOT EXISTS call_logs_rollup (
    day TEXT NOT NULL,
    routed_provider TEXT NOT NULL,
    billing TEXT NOT NULL,
    calls INTEGER NOT NULL DEFAULT 0,
    successes INTEGER NOT NULL DEFAULT 0,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, routed_provider, billing)
)
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=BUSY_TIMEOUT_MS / 1000)
    conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    return conn


def roll_up(conn: sqlite3.Connection, cutoff: str) -> int:
    """Aggregate the rows about to be deleted into ``call_logs_rollup``.

    Runs in the same transaction as the delete (see :func:`prune`), so an interrupted run
    can never double-count a day. Counters that read the whole table — ``get_metrics``'
    lifetime figures — stay meaningful after retention trims it.
    """
    conn.execute(ROLLUP_SCHEMA)
    cursor = conn.execute(
        """
        INSERT INTO call_logs_rollup (
            day, routed_provider, billing, calls, successes,
            prompt_tokens, completion_tokens, total_tokens
        )
        SELECT substr(timestamp, 1, 10), routed_provider, billing,
               COUNT(*),
               SUM(CASE WHEN status_code = 200 THEN 1 ELSE 0 END),
               COALESCE(SUM(CASE WHEN status_code = 200 THEN prompt_tokens END), 0),
               COALESCE(SUM(CASE WHEN status_code = 200 THEN completion_tokens END), 0),
               COALESCE(SUM(CASE WHEN status_code = 200 THEN total_tokens END), 0)
        FROM call_logs
        WHERE timestamp < ?
        GROUP BY 1, 2, 3
        ON CONFLICT(day, routed_provider, billing) DO UPDATE SET
            calls = calls + excluded.calls,
            successes = successes + excluded.successes,
            prompt_tokens = prompt_tokens + excluded.prompt_tokens,
            completion_tokens = completion_tokens + excluded.completion_tokens,
            total_tokens = total_tokens + excluded.total_tokens
        """,
        (cutoff,),
    )
    return cursor.rowcount


def prune(
    conn: sqlite3.Connection, retention_days: int, *, dry_run: bool = False
) -> int:
    """Delete audit rows older than the retention window; return the row count.

    ``timestamp`` is a lexicographically sortable ISO-8601 string with a ``T``
    separator, so the cutoff must be built the same way — SQLite's ``datetime()``
    uses a space and would compare wrongly against it. The roll-up and the delete share
    one transaction; deletes are chunked so no single statement scans the whole table.
    """
    if retention_days < 1:
        raise ValueError("retention_days must be >= 1; refusing a whole-table delete")
    cutoff = (datetime.now(UTC) - timedelta(days=retention_days)).isoformat()
    if dry_run:
        row = conn.execute(
            "SELECT COUNT(*) FROM call_logs WHERE timestamp < ?", (cutoff,)
        ).fetchone()
        return int(row[0])
    deleted = 0
    try:
        roll_up(conn, cutoff)
        while True:
            cursor = conn.execute(
                "DELETE FROM call_logs WHERE rowid IN "
                "(SELECT rowid FROM call_logs WHERE timestamp < ? LIMIT ?)",
                (cutoff, DEFAULT_BATCH_ROWS),
            )
            if cursor.rowcount <= 0:
                break
            deleted += cursor.rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return deleted


def checkpoint(conn: sqlite3.Connection) -> dict[str, object]:
    """Fold the write-ahead log back into the main file and report what happened.

    ``PRAGMA wal_checkpoint(TRUNCATE)`` returns ``(busy, log, checkpointed)`` and never
    raises: with another connection holding a read transaction it returns ``busy=1`` and
    truncates nothing. Ignoring that return value is how a "successful" maintenance run
    leaves a growing ``-wal`` behind, so the result is retried and surfaced.
    """
    busy, log_frames, checkpointed = 0, 0, 0
    for attempt in range(CHECKPOINT_ATTEMPTS):
        busy, log_frames, checkpointed = conn.execute(
            "PRAGMA wal_checkpoint(TRUNCATE)"
        ).fetchone()
        if not busy:
            return {"wal_busy": False, "wal_frames": int(log_frames)}
        if attempt + 1 < CHECKPOINT_ATTEMPTS:
            time.sleep(CHECKPOINT_BACKOFF_SECONDS)
    return {"wal_busy": True, "wal_frames": int(log_frames)}


def backup(conn: sqlite3.Connection, backup_dir: str | Path, stamp: str) -> Path:
    directory = Path(backup_dir)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"free_llm_proxy-{stamp}.db"
    partial = target.with_name(target.name + ".tmp")
    partial.unlink(missing_ok=True)
    conn.execute("VACUUM INTO ?", (str(partial),))
    partial.replace(target)
    return target


def rotate(
    backup_dir: str | Path, keep: int, *, keep_latest: Path | None = None
) -> list[Path]:
    """Delete the oldest snapshots beyond ``keep``; return what was removed.

    Ordered by mtime, not filename: a backwards clock step can make the snapshot just
    written sort oldest by name, and the freshly written one is never rotated away.
    """
    if keep < 1:
        raise ValueError("keep must be >= 1")
    snapshots = sorted(
        Path(backup_dir).glob("free_llm_proxy-*.db"), key=lambda p: p.stat().st_mtime
    )
    stale = snapshots[:-keep] if len(snapshots) > keep else []
    for path in stale:
        if keep_latest is not None and path.name == Path(keep_latest).name:
            continue
        path.unlink(missing_ok=True)
    for leftover in Path(backup_dir).glob("free_llm_proxy-*.db.tmp"):
        leftover.unlink(missing_ok=True)
    return stale


def migrate(
    source: str | Path, target: str | Path, *, replace: bool = False
) -> dict[str, object]:
    """Copy an existing database into host state.

    One-time cutover helper for databases created inside the checkout. Run it with every
    writer stopped: ``VACUUM INTO`` reads the source through a connection, so an active
    writer's uncheckpointed frames are included, but rows written after the vacuum reads
    are not. An existing target is refused unless ``replace`` is set, which moves it aside
    to ``<name>.pre-cutover-<stamp>`` rather than deleting it.
    """
    target_path = Path(target)
    displaced = None
    rows = 0
    target_path.parent.mkdir(parents=True, exist_ok=True)
    lock = target_path.with_name(target_path.name + ".migrate.lock")
    try:
        handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError as exc:
        raise RuntimeError(f"another migration is already running: {lock}") from exc
    os.close(handle)
    try:
        if target_path.exists():
            if not replace:
                raise FileExistsError(
                    f"refusing to overwrite existing database: {target_path}"
                )
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            displaced = target_path.with_name(f"{target_path.name}.pre-cutover-{stamp}")
            target_path.replace(displaced)
        partial = target_path.with_name(target_path.name + ".tmp")
        partial.unlink(missing_ok=True)
        source_conn = sqlite3.connect(
            f"{Path(source).resolve().as_uri()}?mode=ro",
            uri=True,
            timeout=BUSY_TIMEOUT_MS / 1000,
        )
        try:
            rows = int(
                source_conn.execute("SELECT COUNT(*) FROM call_logs").fetchone()[0]
            )
            source_conn.execute("VACUUM INTO ?", (str(partial),))
        finally:
            source_conn.close()
        partial.replace(target_path)
    finally:
        lock.unlink(missing_ok=True)
    result: dict[str, object] = {
        "source": str(source),
        "target": str(target_path),
        "rows": rows,
    }
    if displaced is not None:
        result["displaced"] = str(displaced)
    return result


def run(
    db_path: str | Path,
    *,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    backup_dir: str | Path | None = None,
    keep: int = DEFAULT_KEEP_BACKUPS,
    dry_run: bool = False,
) -> dict[str, object]:
    if retention_days < 1:
        raise ValueError("retention_days must be >= 1; refusing a whole-table delete")
    conn = connect(db_path)
    try:
        result: dict[str, object] = {
            "db": str(db_path),
            "retention_days": retention_days,
            "dry_run": dry_run,
        }
        snapshot: Path | None = None
        if backup_dir is not None and not dry_run:
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            snapshot = backup(conn, backup_dir, stamp)
            result["backup"] = str(snapshot)
        result["deleted"] = prune(conn, retention_days, dry_run=dry_run)
        if snapshot is not None:
            assert backup_dir is not None
            result["rotated"] = [
                p.name for p in rotate(backup_dir, keep, keep_latest=snapshot)
            ]
        if not dry_run:
            result["wal"] = checkpoint(conn)
        return result
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db",
        default=None,
        help="audit database path (default: SQLITE_DB_PATH or the XDG data dir)",
    )
    parser.add_argument("--retention-days", type=int, default=DEFAULT_RETENTION_DAYS)
    parser.add_argument(
        "--backup-dir",
        default=None,
        help="write a VACUUM INTO snapshot here and rotate old ones",
    )
    parser.add_argument("--keep", type=int, default=DEFAULT_KEEP_BACKUPS)
    parser.add_argument(
        "--migrate-from",
        default=None,
        help="copy this database to --db and exit (stop every writer first)",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="with --migrate-from, move an existing target aside instead of refusing",
    )
    parser.add_argument("--dry-run", action="store_true", help="report, change nothing")
    args = parser.parse_args(argv)

    db_path = args.db
    if db_path is None:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from apps.free_llm_proxy.paths import resolve_db_path

        db_path = resolve_db_path()

    try:
        if args.migrate_from is not None:
            if not Path(args.migrate_from).exists():
                print(
                    json.dumps(
                        {
                            "source": args.migrate_from,
                            "error": "source database not found",
                        }
                    ),
                    file=sys.stderr,
                )
                return 1
            print(json.dumps(migrate(args.migrate_from, db_path, replace=args.replace)))
            return 0

        if not Path(db_path).exists():
            print(
                json.dumps({"db": db_path, "error": "database not found"}),
                file=sys.stderr,
            )
            return 1

        payload = run(
            db_path,
            retention_days=args.retention_days,
            backup_dir=args.backup_dir,
            keep=args.keep,
            dry_run=args.dry_run,
        )
    except (sqlite3.Error, OSError, ValueError, RuntimeError) as exc:
        print(
            json.dumps(
                {"db": db_path, "error": type(exc).__name__, "detail": str(exc)}
            ),
            file=sys.stderr,
        )
        return 1

    wal = payload.get("wal")
    if isinstance(wal, dict) and wal.get("wal_busy"):
        print(
            json.dumps(
                {
                    "warning": "wal_checkpoint reported busy; -wal was not truncated",
                    "wal_frames": wal.get("wal_frames"),
                }
            ),
            file=sys.stderr,
        )
    print(json.dumps(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
