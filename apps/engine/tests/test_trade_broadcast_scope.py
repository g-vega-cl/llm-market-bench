"""The outbox migration must stay in step with the config it duplicates.

The archived-owner list lives in `packages/config/models.json` and is inlined
into the trigger's SQL, because a plpgsql function cannot read a JSON file. This
test is the drift guard for that duplication, plus the structural invariants the
delivery design depends on. It reads the migration as text: CI has no Postgres,
so *behaviour* is covered by `scripts/test_trade_broadcast.sh`.
"""

from __future__ import annotations

import re
from pathlib import Path

from core.config import ARCHIVED_PORTFOLIO_OWNER_IDS

REPO_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_DIR = REPO_ROOT / "db" / "migrations"
MIGRATION = MIGRATIONS_DIR / "20261205120000_create_trade_broadcast_outbox.sql"


def sql() -> str:
    return MIGRATION.read_text()


def archived_array_sql() -> str:
    """The newest migration that defines the enqueue guard.

    Each revision of `enqueue_trade_broadcasts` carries the archived-owner array
    inline, and only the last one runs, so parity must be checked against the
    newest definition — not the original outbox migration, which keeps its own
    (now historical) copy. Match on the function name too so other migrations
    that inline archived ids for their own purpose (anchoring, trust-history
    purge) don't hijack this guard.
    """
    defining = sorted(
        p
        for p in MIGRATIONS_DIR.glob("*.sql")
        if "archived_owner_ids_begin" in p.read_text() and "enqueue_trade_broadcasts" in p.read_text()
    )
    assert defining, "no migration inlines the archived-owner guard"
    return defining[-1].read_text()


def test_migrations_exist_and_sort_last():
    """The trade-broadcast migrations must apply after everything that shipped
    before them, in this order and without anything interleaved.

    They need not be the newest files on disk: migrations added later (the
    leaderboard rewrite, for one) legitimately sort after them. Pinning the tail
    of the directory made every subsequent migration fail this check.
    """
    expected = [
        "20261205130000_trade_broadcast_delivery_fixes.sql",
        "20261205140000_trade_broadcast_send_intent.sql",
        "20261205150000_trade_broadcast_live_window.sql",
        "20261207235716_create_monid_ingest_tables.sql",
        "20261208050000_monid_lane_health.sql",
        "20261209190000_archive_three_superseded_agent_books.sql",
        "20261209200000_bots_are_always_public.sql",
        "20261209213000_sector_rpc_session_edges.sql",
    ]
    paths = [MIGRATIONS_DIR / name for name in expected]
    assert MIGRATION.is_file() and all(path.is_file() for path in paths[1:])
    migrations = sorted(p.name for p in MIGRATIONS_DIR.glob("*.sql"))
    start = migrations.index(expected[0])
    end = start + len(expected)
    assert migrations[start:end] == expected, migrations[max(0, start - 1) : end + 2]


def test_inlined_archive_list_matches_config():
    body = archived_array_sql()
    start = body.index("archived_owner_ids_begin")
    end = body.index("archived_owner_ids_end")
    inlined = set(re.findall(r"'([^']+)'", body[start:end]))
    assert inlined == set(ARCHIVED_PORTFOLIO_OWNER_IDS)


def test_outbox_has_no_foreign_key_to_trades():
    """A FK would abort the delete-first rebalance and backfill lanes with 23503."""
    body = sql()
    table = body[body.index("CREATE TABLE IF NOT EXISTS public.trade_broadcasts") :]
    table = table[: table.index(");")]
    assert "trade_id" in table
    assert "REFERENCES" not in table
    assert "FOREIGN KEY" not in table


def test_delivery_unit_is_trade_plus_channel():
    assert "UNIQUE (trade_id, channel)" in sql()


def test_content_key_discriminates_channel_and_two_lot_exits():
    body = sql()
    key = body[body.index("trade_broadcasts_content_key") :]
    key = key[: key.index(")")]
    for column in ("portfolio_id", "ticker", "signal", "executed_at", "quantity", "price", "realized_pnl", "channel"):
        assert column in key, column
    assert "NULLS NOT DISTINCT" in key


def test_trigger_is_insert_only_and_exception_guarded():
    body = sql()
    assert "AFTER INSERT ON public.trades" in body
    assert "AFTER UPDATE" not in body
    assert "EXCEPTION WHEN OTHERS THEN" in body
    # The guard must wrap the body, not sit outside it: the INSERT happens inside BEGIN ... EXCEPTION.
    guard = body.index("EXCEPTION WHEN OTHERS THEN")
    insert = body.index("INSERT INTO public.trade_broadcasts")
    assert insert < guard


def test_delete_cancels_every_unsent_state():
    body = sql()
    cancel = body[body.index("FUNCTION public.cancel_trade_broadcasts") :]
    cancel = cancel[: cancel.index("$fn$;")]
    assert "'pending'" in cancel and "'sending'" in cancel


def test_claim_is_bounded_and_skips_without_starving():
    body = sql()
    claim = body[body.index("FUNCTION public.claim_trade_broadcasts") :]
    claim = claim[: claim.index("$fn$;")]
    assert "p_limit         integer DEFAULT 1" in claim
    assert "FOR UPDATE SKIP LOCKED" in claim
    assert "ORDER BY min(b.created_at)" in claim
    # the candidate scan must not LIMIT before acquiring locks
    assert "LIMIT p_limit" not in claim
    assert "hashtextextended" in claim and "hashtext(" not in claim.replace("hashtextextended", "")


def test_pacing_is_per_message_not_per_claim():
    body = sql()
    assert "reserve_trade_broadcast_slot" in body
    claim = body[body.index("FUNCTION public.claim_trade_broadcasts") :]
    claim = claim[: claim.index("$fn$;")]
    assert "pacer" not in claim


def test_retry_budget_has_a_terminal_state():
    body = sql()
    assert "deliver_by" in body
    assert "expire_trade_broadcasts" in body
    attempt = body[body.index("FUNCTION public.mark_trade_broadcast_attempt") :]
    attempt = attempt[: attempt.index("$fn$;")]
    assert "CASE WHEN p_charge THEN 1 ELSE 0 END" in attempt


def test_grants_are_service_role_only():
    body = sql()
    for table in ("trade_broadcasts", "trade_broadcast_pacer"):
        assert f"REVOKE ALL ON public.{table} FROM anon, authenticated;" in body
    assert "ENABLE ROW LEVEL SECURITY" in body
    assert "TO service_role" in body
    assert "GRANT EXECUTE ON FUNCTION public.claim_trade_broadcasts" in body
    assert "NOTIFY pgrst, 'reload schema';" in body
