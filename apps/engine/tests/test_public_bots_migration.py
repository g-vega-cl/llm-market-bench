"""Guard the all-bots-public contract.

The product decision is that a bot has no privacy switch: every row is public,
and the database refuses to store a private one. A migration that only filters
private rows out of a query would not satisfy that, so these tests pin the
backfill plus the CHECK constraint that makes a future false write fail.
"""

import re
from pathlib import Path

_MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"


def _migration_text() -> str:
    files = sorted(_MIGRATIONS.glob("*.sql"))
    assert files, f"No migrations found under {_MIGRATIONS}"
    return "\n".join(path.read_text(encoding="utf-8") for path in files)


def _normalise(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).lower()


def test_every_existing_bot_is_backfilled_public():
    sql = _normalise(_migration_text())

    assert "update public.strategy_recipes set is_public = true" in sql
    assert "where is_public is distinct from true" in sql


def _our_migration() -> str:
    path = _MIGRATIONS / "20261209200000_bots_are_always_public.sql"
    assert path.is_file(), f"Missing migration {path}"
    return _normalise(path.read_text(encoding="utf-8"))


def test_legacy_multistage_rows_are_retired_before_the_backfill():
    """A NOT VALID check still fires on UPDATE, so the legacy row must be archived."""
    sql = _our_migration()

    drop = sql.index("drop constraint if exists strategy_recipes_single_stage_check")
    archive = sql.index("set archived_at = coalesce(archived_at, now())")
    backfill = sql.index("update public.strategy_recipes set is_public = true")
    readd = sql.index("add constraint strategy_recipes_single_stage_check")

    assert drop < archive < backfill < readd
    assert "not valid" in sql[readd:]
    # Never archive a user's bot by graph shape alone.
    assert "name = '2-stage research -> trade decision'" in sql[archive:backfill]


def test_database_rejects_a_private_bot():
    sql = _our_migration()

    assert "add constraint strategy_recipes_public_only check (is_public)" in sql
    assert "alter column is_public set default true" in sql
    # The anon read policy must not expose a removed bot now that is_public is constant.
    assert "using ((is_public = true and archived_at is null) or is_template = true)" in sql
