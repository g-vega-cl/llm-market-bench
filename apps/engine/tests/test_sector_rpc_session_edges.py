"""The sector rebalance RPC stamped `T13:30:00Z` / `T20:00:00Z` — 08:30 and 15:00 ET in EST.

The lane's own rows carry the decision instant, but the atomic rebalance writes its legs
inside SQL and kept the fixed literals, so every winter entry reads as a pre-market trade.
A source-level test: applying the migration is a deploy step of its own.
"""

from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"


def _latest_sector_rebalance_sql() -> str:
    matches = sorted(
        path
        for path in MIGRATIONS.glob("*.sql")
        if "execute_sector_rebalance" in path.read_text(encoding="utf-8").lower()
    )
    assert matches, "expected a migration that defines execute_sector_rebalance"
    return matches[-1].read_text(encoding="utf-8")


def _code_only(sql: str) -> str:
    return "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))


def test_the_sector_rpc_stamps_entries_and_exits_at_the_eastern_edge():
    body = _code_only(_latest_sector_rebalance_sql())

    assert "v_start_ts TIMESTAMPTZ := (p_week_start_date::date + time '09:30') AT TIME ZONE 'America/New_York'" in body
    assert "v_end_ts TIMESTAMPTZ := (p_week_end_date::date + time '16:00') AT TIME ZONE 'America/New_York'" in body
    assert "'T13:30:00Z'" not in body.split("v_legacy_start_ts")[0], "entry stamp is a fixed UTC literal again"


def test_the_sector_rpc_still_matches_a_legacy_stamped_row():
    """A re-run of a week booked before this fix must replace it, not double-book it."""
    body = _code_only(_latest_sector_rebalance_sql())

    assert "'T13:30:00Z'" in body
    assert "'T20:00:00Z'" in body
    assert body.count("v_legacy_start_ts") >= 3  # declared, reverted, deleted
    assert body.count("v_legacy_end_ts") >= 3
