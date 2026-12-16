"""Hermetic tests for the Daily Stock Picker Arena system portfolios (sys-picks-*)."""

import os
import sys

import pytest

sys.path.append(os.path.join(os.getcwd(), "apps", "engine"))

from datetime import datetime, time
from zoneinfo import ZoneInfo

from execution.picks_fakes import (
    LONG_TICKERS,
    SESSION,
    SHORT_TICKERS,
    FakeSupabase,
    open_price_map,
    portfolio_getter,
    seed_session,
    stored_portfolio_getter,
)
from execution.stock_picks_trading import (
    PICKS_MODEL_TRACKS,
    SYS_PICKS_OWNER_PREFIX,
    SYS_PICKS_START_DATE,
    execute_picks_entries,
    execute_picks_exits,
    picks_owner_id,
    within_entry_window,
)


@pytest.fixture(autouse=True)
def alpaca_mirror(monkeypatch):
    """Keep tests off the shared Alpaca paper account and record the mirror calls."""
    from execution import stock_picks_trading

    mirrored: dict[str, list[dict]] = {}

    async def _record(legs, owner_id):
        mirrored.setdefault(owner_id, []).extend(legs)

    receipts: list[dict] = []

    async def _attest(**kwargs):
        receipts.append(kwargs)
        return {"status": "SUBMITTED"}

    monkeypatch.setattr(stock_picks_trading, "_mirror_long_legs_to_alpaca", _record)
    monkeypatch.setattr("execution.attestation.attest_trade", _attest)
    mirrored["_receipts"] = receipts
    return mirrored


@pytest.mark.asyncio
async def test_run_picks_trade_historical_session_uses_session_bar(alpaca_mirror, monkeypatch):
    """A backfill stamped with a past session must price off that session's bar."""
    from execution import stock_picks_trading as spt

    store = seed_session(FakeSupabase())
    store.rows["price_history"] = [
        {
            "ticker": ticker,
            "fetched_at": f"{SESSION}T14:30:00Z",
            "open": 100.0,
            "price": 105.0,
            "high": 110.0,
            "low": 90.0,
            "close": 105.0,
        }
        for ticker in LONG_TICKERS + SHORT_TICKERS
    ]
    _, getter = portfolio_getter()
    monkeypatch.setattr(spt, "get_db_client", lambda: store)
    monkeypatch.setattr(spt, "get_or_create_system_portfolio", getter)

    class FakeMarketDataManager:
        async def get_quotes(self, _tickers, force_refresh=False):
            raise AssertionError("live quotes must not price a past session")

    monkeypatch.setattr("execution.market_data.MarketDataManager", FakeMarketDataManager)

    result = await spt.run_picks_trade(action="entry", target_date=SESSION)

    assert result["status"] == "success"
    trades = store.rows["trades"]
    assert len(trades) == 24
    assert all(t["price"] in (pytest.approx(100.05), pytest.approx(99.95)) for t in trades)


def test_entry_window_bounds():
    et = ZoneInfo("America/New_York")
    assert within_entry_window(datetime(2026, 11, 19, 9, 30, tzinfo=et)) is False
    assert within_entry_window(datetime(2026, 11, 19, 9, 31, tzinfo=et)) is True
    assert within_entry_window(datetime(2026, 11, 19, 10, 0, tzinfo=et)) is True
    assert within_entry_window(datetime(2026, 11, 19, 10, 1, tzinfo=et)) is False


def test_owner_id_preserves_model_case():
    assert SYS_PICKS_OWNER_PREFIX == "sys-picks-"
    assert picks_owner_id("MiniMax-M3.1-Flash") == "sys-picks-minimax-flash"
    assert picks_owner_id("consensus") == "sys-picks-consensus"
    assert SYS_PICKS_START_DATE == "2026-11-19"


@pytest.mark.asyncio
async def test_picks_entries_create_six_legs_per_basket(alpaca_mirror):
    store = seed_session(FakeSupabase())
    portfolios, getter = portfolio_getter()

    result = await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert result["status"] == "success"
    assert len(portfolios) == 4
    assert set(portfolios) == {picks_owner_id(m) for m in PICKS_MODEL_TRACKS}

    trades = store.rows["trades"]
    assert len(trades) == 24  # 4 baskets x 6 legs
    assert len([t for t in trades if t["signal"] == "BUY"]) == 12
    assert len([t for t in trades if t["signal"] == "SHORT"]) == 12
    # SHORTs no longer stamp NO_MIRROR: the lane attests them inline, so the row starts
    # bare and the receipt lands on it.
    assert all(t.get("alpaca_status") is None for t in trades if t["signal"] == "SHORT")
    assert len(alpaca_mirror["_receipts"]) == 12
    assert all(t.get("alpaca_status") is None for t in trades if t["signal"] == "BUY")
    assert len(store.rows["portfolio_positions"]) == 12  # longs only
    assert all(t["executed_at"] == "2026-11-19T14:30:00Z" for t in trades)
    assert all(t["decision_id"] for t in trades)

    # $10,000 equity -> 50% long budget -> 3 legs, $1,666.67 each, entry 100 * (1 + 5bps)
    entry_long = 100.0 * 1.0005
    shares = int((5000.0 / 3) // entry_long)
    assert shares == 16
    for portfolio in portfolios.values():
        assert portfolio.cash_balance == pytest.approx(10000.0 - 3 * shares * entry_long)
        assert portfolio.total_equity == pytest.approx(10000.0)

    # All legs are handed to the mirror, which drops shorts; long legs carry the order.
    mirrored_legs = [leg for owner, legs in alpaca_mirror.items() if owner != "_receipts" for leg in legs]
    assert len(mirrored_legs) == 24
    assert len([leg for leg in mirrored_legs if leg["side"] == "LONG"]) == 12
    assert all(leg["trade_id"] for leg in mirrored_legs if leg["side"] == "LONG")


@pytest.mark.asyncio
async def test_picks_entries_are_idempotent():
    store = seed_session(FakeSupabase())
    _, getter = portfolio_getter()

    first = await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )
    second = await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert first["status"] == "success"
    assert second["status"] == "skipped"
    assert len(store.rows["trades"]) == 24


@pytest.mark.asyncio
async def test_picks_entries_before_inception_are_skipped():
    store = seed_session(FakeSupabase(), session="2026-11-18")
    _, getter = portfolio_getter()

    result = await execute_picks_entries(
        "2026-11-18",
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert result["status"] == "skipped"
    assert store.count("trades") == 0


@pytest.mark.asyncio
async def test_picks_entry_skips_leg_without_price():
    store = seed_session(FakeSupabase())
    _, getter = portfolio_getter()
    price_map = open_price_map()
    price_map.pop("CCC")

    result = await execute_picks_entries(
        SESSION,
        price_map=price_map,
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert result["status"] == "success"
    assert len(store.rows["trades"]) == 20  # 4 baskets x 5 priced legs
    assert not [t for t in store.rows["trades"] if t["ticker"] == "CCC"]


@pytest.mark.asyncio
async def test_picks_exit_realizes_pnl_and_snapshots_performance(alpaca_mirror):
    store = seed_session(FakeSupabase())
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    result = await execute_picks_exits(
        SESSION,
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert result["status"] == "success"
    exit_trades = [t for t in store.rows["trades"] if t["signal"] in ("SELL", "COVER")]
    assert len(exit_trades) == 24
    # Exits are attested inline instead of being stamped NO_MIRROR and left for a sweep.
    assert all(t.get("alpaca_status") is None for t in exit_trades)
    assert len(alpaca_mirror["_receipts"]) == 36  # 12 SHORT entries + 24 exits
    assert all(t["executed_at"] == "2026-11-19T21:00:00Z" for t in exit_trades)
    assert all(t["realized_pnl"] is not None for t in exit_trades)

    entry_trades = [t for t in store.rows["trades"] if t["signal"] in ("BUY", "SHORT")]
    assert all(t["realized_pnl"] is not None for t in entry_trades)
    assert store.count("portfolio_positions") == 0

    entry_long = 100.0 * 1.0005
    exit_long = 101.0 * (1 - 0.0005)
    long_pnl = (exit_long - entry_long) * 16
    entry_short = 100.0 * (1 - 0.0005)
    exit_short = 101.0 * (1 + 0.0005)
    short_pnl = (entry_short - exit_short) * 16

    expected_cash = (10000.0 - 3 * 16 * entry_long) + 3 * 16 * exit_long + 3 * short_pnl
    for portfolio in portfolios.values():
        assert portfolio.cash_balance == pytest.approx(expected_cash)
        row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
        assert row["cash_balance"] == pytest.approx(expected_cash)
        assert row["total_equity"] == pytest.approx(expected_cash)
        assert row["realized"] == pytest.approx(expected_cash)
        assert row["buying_power"] == pytest.approx(expected_cash)

    perf = store.rows["portfolio_performance"]
    assert len(perf) == 4
    assert all(p["date"] == SESSION for p in perf)
    assert all(p["total_equity"] == pytest.approx(expected_cash) for p in perf)
    assert long_pnl > 0 > short_pnl


@pytest.mark.asyncio
async def test_picks_exit_with_a_missing_close_price_writes_nothing():
    store = seed_session(FakeSupabase())
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )
    cash_after_entry = {portfolio.id: portfolio.cash_balance for portfolio in portfolios.values()}

    price_map = open_price_map(price=101.0)
    price_map.pop("CCC")
    result = await execute_picks_exits(
        SESSION,
        price_map=price_map,
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    # Fail closed: no partial session, no wrong equity snapshot.
    assert result["status"] == "skipped"
    assert set(result["skipped"]) == set(portfolios)
    assert all("CCC" in reason for reason in result["skipped"].values())
    assert store.count("trades") == 24  # entries only, no exits
    assert all(t.get("realized_pnl") is None for t in store.rows["trades"])
    assert store.count("portfolio_positions") == 12
    assert not store.rows.get("portfolio_performance")
    for portfolio in portfolios.values():
        row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
        assert row["cash_balance"] == pytest.approx(cash_after_entry[portfolio.id])


@pytest.mark.asyncio
async def test_picks_exit_resumes_a_partially_written_session():
    store = seed_session(FakeSupabase())
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    # Simulate a crash after the first leg of the first portfolio was committed.
    victim = portfolios[picks_owner_id(PICKS_MODEL_TRACKS[0])]
    entry = next(t for t in store.rows["trades"] if t["portfolio_id"] == victim.id and t["signal"] == "BUY")
    store.rows["trades"].append(
        {
            "id": "exit-already-written",
            "portfolio_id": victim.id,
            "ticker": entry["ticker"],
            "signal": "SELL",
            "quantity": entry["quantity"],
            "price": 101.0,
            "realized_pnl": 1.0,
            "executed_at": "2026-11-19T21:00:00Z",
        }
    )

    result = await execute_picks_exits(
        SESSION,
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert result["status"] == "success"
    victim_exits = [
        t for t in store.rows["trades"] if t["portfolio_id"] == victim.id and t["signal"] in ("SELL", "COVER")
    ]
    assert len(victim_exits) == 6  # the pre-existing row plus the five it still owed
    assert len([t for t in victim_exits if t["ticker"] == entry["ticker"]]) == 1
    for owner, portfolio in portfolios.items():
        exits = [
            t for t in store.rows["trades"] if t["portfolio_id"] == portfolio.id and t["signal"] in ("SELL", "COVER")
        ]
        assert len(exits) == 6, owner


@pytest.mark.asyncio
async def test_picks_exit_without_open_legs_is_skipped():
    store = seed_session(FakeSupabase())
    _, getter = portfolio_getter()

    result = await execute_picks_exits(
        SESSION,
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert result["status"] == "skipped"
    assert store.count("trades") == 0


# The prior-legs guard no longer latches the lane: `execute_picks_entries` settles a
# prior session's stranded legs first and only refuses the owners it could not clear.
# That contract is pinned by `test_picks_settlement.py`.


@pytest.mark.asyncio
async def test_picks_exit_with_later_open_session_snapshots_true_historical_equity():
    store = seed_session(FakeSupabase(), session="2026-11-19")
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        "2026-11-19",
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )
    # Simulate a later session's open BUY leg already deducting cash before 2026-11-19 was closed.
    consensus_pf = portfolios[picks_owner_id("consensus")]
    later_long_cost = 2000.0
    consensus_pf.cash_balance -= later_long_cost
    store.rows["trades"].append(
        {
            "id": "later-buy",
            "portfolio_id": consensus_pf.id,
            "ticker": "ZZZ",
            "signal": "BUY",
            "quantity": 20,
            "price": 100.0,
            "total_cost": later_long_cost,
            "realized_pnl": None,
            "executed_at": "2026-11-20T14:30:00Z",
        }
    )

    result = await execute_picks_exits(
        "2026-11-19",
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )
    assert result["status"] == "success"

    entry_long = 100.0 * 1.0005
    exit_long = 101.0 * (1 - 0.0005)
    entry_short = 100.0 * (1 - 0.0005)
    exit_short = 101.0 * (1 + 0.0005)
    pnl_1119 = 3 * 16 * (exit_long - entry_long) + 3 * 16 * (entry_short - exit_short)
    expected_1119_eq = 10000.0 + pnl_1119

    perf = next(
        r
        for r in store.rows["portfolio_performance"]
        if r["portfolio_id"] == consensus_pf.id and r["date"] == "2026-11-19"
    )
    assert perf["total_equity"] == pytest.approx(expected_1119_eq)
    pf_row = next(r for r in store.rows["portfolios"] if r["id"] == consensus_pf.id)
    assert pf_row["cash_balance"] == pytest.approx(expected_1119_eq - later_long_cost)
    assert pf_row["total_equity"] == pytest.approx(expected_1119_eq)


def test_run_picks_trade_skips_market_holiday(monkeypatch):
    """Thanksgiving 2026-11-26 is a US market holiday: no DB access, no trades."""
    import asyncio

    from execution import stock_picks_trading as spt

    def _forbid_db():
        raise AssertionError("database must not be touched on a market holiday")

    monkeypatch.setattr(spt, "get_db_client", _forbid_db)

    result = asyncio.run(spt.run_picks_trade(action="entry", target_date="2026-11-26"))

    assert result["status"] == "skipped"
    assert "trading day" in result["reason"].lower()


def test_run_picks_trade_skips_weekend(monkeypatch):
    """Sunday 2026-11-22 is not a trading day: no DB access, no trades."""
    import asyncio

    from execution import stock_picks_trading as spt

    def _forbid_db():
        raise AssertionError("database must not be touched on a weekend")

    monkeypatch.setattr(spt, "get_db_client", _forbid_db)

    result = asyncio.run(spt.run_picks_trade(action="entry", target_date="2026-11-22"))

    assert result["status"] == "skipped"
    assert "trading day" in result["reason"].lower()


@pytest.mark.asyncio
async def test_picks_exit_stamps_the_instant_it_ran():
    """A live exit is stamped when it ran, not at a fixed bell.

    The one-share receipt is attested by `drain_unattested_trades`, which only reads rows
    whose `executed_at` is already in the past and only runs while the session is open.
    """
    from datetime import time

    store = seed_session(FakeSupabase())
    _, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    await execute_picks_exits(
        SESSION,
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        at=time(15, 57, 20),
    )

    exit_trades = [t for t in store.rows["trades"] if t["signal"] in ("SELL", "COVER")]
    assert len(exit_trades) == 24
    assert all(t["executed_at"] == "2026-11-19T20:57:20Z" for t in exit_trades)


def test_exit_stamp_is_the_run_instant_for_the_live_session():
    from execution.stock_picks_trading import SESSION_CLOSE_ET, exit_stamp_time

    live = datetime(2026, 11, 19, 15, 57, 20, 123456, tzinfo=ZoneInfo("America/New_York"))
    assert exit_stamp_time(live, "2026-11-19") == time(15, 57, 20)
    # A backdated run has no live instant of its own: keep the session's close stamp.
    assert exit_stamp_time(live, "2026-11-18") == SESSION_CLOSE_ET


@pytest.mark.asyncio
async def test_a_live_exit_hands_its_own_instant_to_the_close(alpaca_mirror, monkeypatch):
    """The wiring, not just the helper: the lane must pass the stamp down itself."""
    from types import SimpleNamespace

    from execution import stock_picks_trading as spt

    store = seed_session(FakeSupabase())
    _, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )
    monkeypatch.setattr(spt, "get_db_client", lambda: store)
    monkeypatch.setattr(spt, "get_or_create_system_portfolio", getter)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 19, 15, 57, 20, tzinfo=ZoneInfo("America/New_York"))

    class FakeMarketDataManager:
        async def get_quotes(self, tickers, force_refresh=False):
            return {ticker: SimpleNamespace(price=101.0) for ticker in tickers}

    captured = {}

    async def fake_exits(session_date, price_map, dry_run=False, at=None):
        captured["at"] = at
        return {"status": "success"}

    monkeypatch.setattr(spt, "datetime", FrozenDateTime)
    monkeypatch.setattr(spt, "execute_picks_exits", fake_exits)
    monkeypatch.setattr("execution.market_data.MarketDataManager", FakeMarketDataManager)

    assert await spt.run_picks_trade(action="exit") == {"status": "success"}
    assert captured["at"] == time(15, 57, 20)


@pytest.mark.asyncio
async def test_picks_entry_resumes_a_partially_written_session(alpaca_mirror):
    """A crash mid-short-loop leaves the priced legs; the next run owes only the missing legs."""
    store = seed_session(FakeSupabase())
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    victim_owner = picks_owner_id(PICKS_MODEL_TRACKS[0])
    victim = portfolios[victim_owner]
    victim_shorts = [t for t in store.rows["trades"] if t["portfolio_id"] == victim.id and t["signal"] == "SHORT"]
    assert len(victim_shorts) == 3
    # Mimic the aborted short loop: only the first short leg was written.
    dropped = victim_shorts[1:]
    store.rows["trades"] = [t for t in store.rows["trades"] if t not in dropped]
    cash_before = victim.cash_balance
    receipts_before = len(alpaca_mirror["_receipts"])

    result = await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert result["status"] == "success"
    assert result["portfolios"][victim_owner]["resumed"] is True
    assert len(store.rows["trades"]) == 24
    restored = [t for t in store.rows["trades"] if t["portfolio_id"] == victim.id and t["signal"] == "SHORT"]
    assert {(t["ticker"], t["quantity"]) for t in restored} == {("DDD", 16), ("EEE", 16), ("FFF", 16)}
    assert all(t["executed_at"] == "2026-11-19T14:30:00Z" for t in restored)
    row = next(r for r in store.rows["portfolios"] if r["id"] == victim.id)
    assert row["cash_balance"] == pytest.approx(cash_before)
    assert len(alpaca_mirror["_receipts"]) == receipts_before + 2


@pytest.mark.asyncio
async def test_picks_entry_rerun_after_close_does_not_resurrect_positions(alpaca_mirror):
    """A closed session's BUY rows are history: an entry rerun must not heal positions back."""
    store = seed_session(FakeSupabase())
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )
    await execute_picks_exits(
        SESSION,
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )
    assert store.count("portfolio_positions") == 0
    cash_after_close = {
        p.id: next(r for r in store.rows["portfolios"] if r["id"] == p.id)["cash_balance"] for p in portfolios.values()
    }

    again = await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert again["status"] == "skipped"
    assert set(again["skipped"].values()) == {"already entered for this session"}
    assert store.count("portfolio_positions") == 0
    assert store.count("trades") == 48  # the closed session is not reopened
    for p in portfolios.values():
        row = next(r for r in store.rows["portfolios"] if r["id"] == p.id)
        assert row["cash_balance"] == pytest.approx(cash_after_close[p.id])


@pytest.mark.asyncio
async def test_picks_entry_rerun_after_close_does_not_fill_a_skipped_leg(alpaca_mirror):
    """A closed session stays closed even when the original entry could not price a leg."""
    store = seed_session(FakeSupabase())
    _, getter = stored_portfolio_getter(store)
    partial = open_price_map()
    partial.pop("CCC")
    first = await execute_picks_entries(
        SESSION,
        price_map=partial,
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )
    assert first["status"] == "success"
    await execute_picks_exits(
        SESSION,
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )
    trades_closed = store.count("trades")
    assert store.count("portfolio_positions") == 0

    again = await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert again["status"] == "skipped"
    assert set(again["skipped"].values()) == {"already entered for this session"}
    assert store.count("trades") == trades_closed
    assert store.count("portfolio_positions") == 0


@pytest.mark.asyncio
async def test_picks_entry_heals_a_long_leg_missing_its_position_row(alpaca_mirror):
    """A leg whose trade row landed but whose position upsert did not is repaired on resume."""
    store = seed_session(FakeSupabase())
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    victim_owner = picks_owner_id(PICKS_MODEL_TRACKS[0])
    victim = portfolios[victim_owner]
    long_leg = next(t for t in store.rows["trades"] if t["portfolio_id"] == victim.id and t["signal"] == "BUY")
    store.rows["portfolio_positions"] = [
        p
        for p in store.rows["portfolio_positions"]
        if not (p["portfolio_id"] == victim.id and p["ticker"] == long_leg["ticker"])
    ]

    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    restored = [p for p in store.rows["portfolio_positions"] if p["portfolio_id"] == victim.id]
    assert {(p["ticker"], p["quantity"]) for p in restored} == {("AAA", 16), ("BBB", 16), ("CCC", 16)}


def test_entry_stamp_is_the_run_instant_for_the_live_session():
    from execution.stock_picks_trading import SESSION_OPEN_ET, entry_stamp_time

    live = datetime(2026, 11, 19, 9, 31, 22, 123456, tzinfo=ZoneInfo("America/New_York"))
    assert entry_stamp_time(live, "2026-11-19") == time(9, 31, 22)
    assert entry_stamp_time(live, "2026-11-18") == SESSION_OPEN_ET


@pytest.mark.asyncio
async def test_a_live_entry_hands_its_own_instant_to_the_open(alpaca_mirror, monkeypatch):
    """The wiring, not just the helper: run_picks_trade passes the live entry instant down."""
    from types import SimpleNamespace

    from execution import stock_picks_trading as spt

    store = seed_session(FakeSupabase())
    _, getter = portfolio_getter()
    monkeypatch.setattr(spt, "get_db_client", lambda: store)
    monkeypatch.setattr(spt, "get_or_create_system_portfolio", getter)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 19, 9, 31, 22, tzinfo=ZoneInfo("America/New_York"))

    class FakeMarketDataManager:
        async def get_quotes(self, tickers, force_refresh=False):
            return {ticker: SimpleNamespace(price=100.0, open_price=100.0) for ticker in tickers}

    captured = {}

    async def fake_entries(session_date, price_map, dry_run=False, live_date=None, at=None):
        captured["at"] = at
        return {"status": "success"}

    monkeypatch.setattr(spt, "datetime", FrozenDateTime)
    monkeypatch.setattr(spt, "execute_picks_entries", fake_entries)
    monkeypatch.setattr("execution.market_data.MarketDataManager", FakeMarketDataManager)

    assert await spt.run_picks_trade(action="entry") == {"status": "success"}
    assert captured["at"] == time(9, 31, 22)
