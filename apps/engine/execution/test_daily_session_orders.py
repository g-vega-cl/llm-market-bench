"""Live daily session orders: one entry at 09:31 ET, one exit at 15:57 ET.

These tests are the contract for `execution.daily_session_orders`. They are hermetic:
in-memory Supabase (`execution.picks_fakes.FakeSupabase`), patched quote and broker,
and an explicit `now_et` so nothing depends on the wall clock.
"""

from datetime import datetime
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest

from execution.picks_fakes import FakeSupabase, stored_portfolio_getter

ET = ZoneInfo("America/New_York")
SESSION = "2026-12-04"  # Friday, regular 16:00 close
HALF_DAY = "2026-12-24"  # 13:00 close
QUOTE = 734.0
OWNER = "sys-daily-spy-deepseek-flash"
CLOSE_OWNER = "sys-daily-spy-close-deepseek-flash"


def now_et(day: str, hour: int, minute: int) -> datetime:
    year, month, date_part = (int(part) for part in day.split("-"))
    return datetime(year, month, date_part, hour, minute, tzinfo=ET)


def seed_prediction(
    store,
    day: str = SESSION,
    direction: str = "UP",
    model: str = "deepseek-flash",
    pct: float = 0.3,
    ticker: str = "SPY",
):
    store.rows.setdefault("daily_predictions", []).append(
        {
            "id": f"pred-{model}-{day}",
            "ticker": ticker,
            "target_date": day,
            "model_name": model,
            "predicted_direction": direction,
            "expected_return_pct": pct,
        }
    )


def seed_open_long(
    store, portfolio_id: str, owner: str = OWNER, qty: int = 13, price: float = QUOTE, ticker: str = "SPY"
):
    store.rows.setdefault("trades", []).append(
        {
            "id": f"entry-{owner}",
            "portfolio_id": portfolio_id,
            "ticker": ticker,
            "signal": "BUY",
            "quantity": qty,
            "price": price,
            "total_cost": qty * price,
            "executed_at": "2026-12-04T14:31:00Z",
            "realized_pnl": None,
        }
    )
    store.rows.setdefault("portfolio_positions", []).append(
        {
            "id": f"pos-{owner}",
            "portfolio_id": portfolio_id,
            "ticker": ticker,
            "quantity": qty,
            "average_cost_basis": price,
        }
    )


def seed_open_short(store, portfolio_id: str, owner: str = OWNER, qty: int = 13, price: float = QUOTE):
    store.rows.setdefault("trades", []).append(
        {
            "id": f"entry-{owner}",
            "portfolio_id": portfolio_id,
            "ticker": "SPY",
            "signal": "SHORT",
            "quantity": qty,
            "price": price,
            "total_cost": qty * price,
            "executed_at": "2026-12-04T14:31:00Z",
            "realized_pnl": None,
        }
    )


def _patched(store, created, getter, quote=QUOTE, submit=None, cancel=None):
    """Patch the slice's I/O boundary: DB client, portfolio loader, quote, broker."""
    return (
        patch("execution.daily_session_orders.get_supabase_client", return_value=store),
        patch("execution.daily_session_orders.get_or_create_system_portfolio", new=getter),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": quote})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=submit or AsyncMock(return_value={"status": "SUBMITTED", "order_id": "ord-1"}),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent",
            new=cancel or AsyncMock(return_value=0),
        ),
    )


# ---------------------------------------------------------------- entry timing


@pytest.mark.asyncio
async def test_entry_waits_for_0931():
    """09:30 is not the entry minute; 09:31 is."""
    from execution.daily_session_orders import execute_daily_session_entry

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    seed_prediction(store)

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": QUOTE})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        early = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 30))
        assert early["status"] == "skipped"
        assert store.count("trades") == 0

        result = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31))

    assert result["status"] == "success"
    # Both families trade the same 09:31 signal: the intraday and the close-exit portfolio.
    assert len(result["entries"]) == 2
    portfolio_id = created[OWNER].id
    trade = next(r for r in store.rows["trades"] if r["portfolio_id"] == portfolio_id)
    assert trade["signal"] == "BUY"
    assert trade["quantity"] == int(10000 // QUOTE)
    assert trade["price"] == QUOTE
    assert trade["executed_at"] == "2026-12-04T14:31:00Z"  # 09:31 EST
    position = next(r for r in store.rows["portfolio_positions"] if r["portfolio_id"] == portfolio_id)
    assert position["quantity"] == int(10000 // QUOTE)
    assert position["average_cost_basis"] == QUOTE
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio_id)
    assert row["cash_balance"] == pytest.approx(10000 - int(10000 // QUOTE) * QUOTE)


@pytest.mark.asyncio
async def test_entry_refuses_after_the_window():
    """A daemon that was down at 09:31 does not enter late on a stale signal."""
    from execution.daily_session_orders import execute_daily_session_entry

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store)
    seed_prediction(store)

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": QUOTE})()),
        ),
    ):
        result = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 36))

    assert result["status"] == "skipped"
    assert "window" in result["reason"].lower()
    assert store.count("trades") == 0


@pytest.mark.asyncio
async def test_entry_is_idempotent_inside_the_window():
    from execution.daily_session_orders import execute_daily_session_entry

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store)
    seed_prediction(store)

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": QUOTE})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        first = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31))
        second = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 33))

    assert first["status"] == "success"
    assert second["entries"] == []
    assert store.count("trades") == 2  # one per family


@pytest.mark.asyncio
async def test_entry_stamps_edt_and_est_correctly():
    """13:31Z under EDT, 14:31Z under EST — never a fixed hour."""
    from execution.daily_session_orders import execute_daily_session_entry

    for day, hour, expected in (("2026-10-02", 9, "2026-10-02T13:31:00Z"), (SESSION, 9, "2026-12-04T14:31:00Z")):
        store = FakeSupabase()
        _, getter = stored_portfolio_getter(store)
        seed_prediction(store, day=day)

        with (
            patch.multiple(
                "execution.daily_session_orders",
                get_supabase_client=lambda s=store: s,
                get_or_create_system_portfolio=getter,
            ),
            patch(
                "execution.market_data.MarketDataManager.get_fresh_quote",
                new=AsyncMock(return_value=type("Q", (), {"price": QUOTE})()),
            ),
            patch(
                "execution.alpaca_broker.AlpacaBroker.submit_market_order",
                new=AsyncMock(return_value={"status": "SUBMITTED"}),
            ),
        ):
            await execute_daily_session_entry(now_et=now_et(day, hour, 31))

        assert store.rows["trades"][0]["executed_at"] == expected


# ------------------------------------------------------------------ entry legs


@pytest.mark.asyncio
async def test_down_prediction_writes_virtual_short_and_submits_a_short_receipt():
    from execution.daily_session_orders import execute_daily_session_entry

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store)
    seed_prediction(store, direction="DOWN", pct=-0.4)
    submit = AsyncMock(return_value={"status": "SUBMITTED"})

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": QUOTE})()),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.submit_market_order", new=submit),
    ):
        result = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31))

    assert result["status"] == "success"
    trade = store.rows["trades"][0]
    assert trade["signal"] == "SHORT"
    # No NO_MIRROR stamp any more: the broker's own write fills this in after submit.
    assert trade["alpaca_status"] is None
    # The receipt must name the short. Sending "BUY" here was the bug the old gate hid.
    assert submit.await_args.kwargs["signal"] == "SHORT"
    assert store.count("portfolio_positions") == 0


@pytest.mark.asyncio
async def test_entry_skips_hold_and_disallowed_models():
    from execution.daily_session_orders import execute_daily_session_entry

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    seed_prediction(store, direction="HOLD", model="deepseek-flash")
    seed_prediction(store, direction="UP", model="gpt-6-luna", pct=0.5)

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": QUOTE})()),
        ),
    ):
        result = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31))

    assert result["entries"] == []
    assert store.count("trades") == 0
    assert created == {}


# ------------------------------------------------------------------- exit legs


@pytest.mark.asyncio
async def test_exit_waits_for_1557_and_sells_the_long():
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    _ = await getter(OWNER)
    portfolio_id = created[OWNER].id
    seed_open_long(store, portfolio_id)
    submit = AsyncMock(return_value={"status": "SUBMITTED"})
    cancel = AsyncMock(return_value=0)

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": 739.0})()),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.submit_market_order", new=submit),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=cancel),
    ):
        early = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 56))
        assert early["exits"] == []
        assert store.count("portfolio_positions") == 1

        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    assert result["status"] == "success"
    assert result["exits"][0]["signal"] == "SELL"
    assert result["exits"][0]["pnl"] == pytest.approx((739.0 - QUOTE) * 13)
    sell = next(r for r in store.rows["trades"] if r["signal"] == "SELL")
    assert sell["price"] == 739.0
    assert store.count("portfolio_positions") == 0
    row = next(r for r in store.rows["portfolios"] if r["id"] == created[OWNER].id)
    assert row["cash_balance"] == pytest.approx(10000.0 + 13 * 739.0)
    assert store.rows["portfolio_performance"][0]["date"] == SESSION
    assert submit.call_args.kwargs["signal"] == "SELL"


@pytest.mark.asyncio
async def test_exit_is_idempotent():
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    _ = await getter(OWNER)
    seed_open_long(store, created[OWNER].id)

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": 739.0})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
    ):
        await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))
        second = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 58))

    assert second["exits"] == []
    assert store.count("trades") == 2  # the BUY and one SELL
    assert store.count("portfolio_performance") == 1


@pytest.mark.asyncio
async def test_half_day_exits_at_1257_and_never_after_the_bell():
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    _ = await getter(OWNER)
    seed_open_long(store, created[OWNER].id)

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": 739.0})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
    ):
        early = await execute_daily_session_exit(now_et=now_et(HALF_DAY, 12, 56))
        assert early["exits"] == []

        result = await execute_daily_session_exit(now_et=now_et(HALF_DAY, 12, 57))

        assert result["exits"][0]["signal"] == "SELL"
        sell = next(r for r in store.rows["trades"] if r["signal"] == "SELL")
        assert sell["executed_at"] == "2026-12-24T17:57:00Z"  # 12:57 EST

        late = await execute_daily_session_exit(now_et=now_et(HALF_DAY, 15, 57))
        assert late["exits"] == []
        assert store.count("trades") == 2


@pytest.mark.asyncio
async def test_close_family_exits_at_1550():
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    _ = await getter(CLOSE_OWNER)
    seed_open_long(store, created[CLOSE_OWNER].id, owner=CLOSE_OWNER)

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": 739.0})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
    ):
        not_yet = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 49))
        assert not_yet["exits"] == []

        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 50))

    assert result["exits"][0]["signal"] == "SELL"
    sell = next(r for r in store.rows["trades"] if r["signal"] == "SELL")
    assert sell["executed_at"] == "2026-12-04T20:50:00Z"  # 15:50 EST


@pytest.mark.asyncio
async def test_short_leg_is_covered_and_marked_realized():
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    _ = await getter(OWNER)
    seed_open_short(store, created[OWNER].id)

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": 730.0})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
    ):
        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))
        second = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 58))

    assert result["exits"][0]["signal"] == "COVER"
    assert result["exits"][0]["pnl"] == pytest.approx((QUOTE - 730.0) * 13)
    cover = next(r for r in store.rows["trades"] if r["signal"] == "COVER")
    assert cover["alpaca_status"] == "NO_MIRROR"
    assert cover["realized_pnl"] == pytest.approx((QUOTE - 730.0) * 13)
    entry = next(r for r in store.rows["trades"] if r["signal"] == "SHORT")
    assert entry["realized_pnl"] == pytest.approx((QUOTE - 730.0) * 13)
    assert second["exits"] == []


@pytest.mark.asyncio
async def test_broker_failure_marks_the_row_and_keeps_the_ledger_closed():
    """A raising broker must not roll back the ledger, and must leave evidence."""
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    _ = await getter(OWNER)
    seed_open_long(store, created[OWNER].id)

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": 739.0})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(side_effect=RuntimeError("broker down")),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
    ):
        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    assert result["status"] == "success"
    assert store.count("portfolio_positions") == 0
    sell = next(r for r in store.rows["trades"] if r["signal"] == "SELL")
    assert sell["alpaca_status"] == "ERROR"


@pytest.mark.asyncio
async def test_no_session_day_is_a_skip_without_db_traffic():
    from execution import daily_session_orders as dso

    def _forbid():
        raise AssertionError("database must not be touched on a market holiday")

    with patch.object(dso, "get_supabase_client", _forbid):
        entry = await dso.execute_daily_session_entry(now_et=now_et("2026-11-26", 9, 31))
        exit_ = await dso.execute_daily_session_exit(now_et=now_et("2026-11-26", 15, 57))

    assert entry["status"] == "skipped"
    assert exit_["status"] == "skipped"


# ------------------------------------------------------------------ bond (TLT) lane

TLT_QUOTE = 80.02
TLT_OWNER = "sys-daily-tlt-close-deepseek-flash"


@pytest.mark.asyncio
async def test_tlt_entry_prices_the_live_quote_and_debits_cash():
    """TLT enters at 09:31 on the live quote, not the pre-market print that mispriced it."""
    from execution.daily_session_orders import TLT_LANE, execute_daily_session_entry

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    seed_prediction(store, ticker="TLT")

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": TLT_QUOTE})()),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.submit_market_order", new=AsyncMock()) as broker,
    ):
        result = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31), lane=TLT_LANE)

    assert result["status"] == "success"
    assert [e["owner_id"] for e in result["entries"]] == [TLT_OWNER]
    portfolio_id = created[TLT_OWNER].id
    trade = next(r for r in store.rows["trades"] if r["portfolio_id"] == portfolio_id)
    assert (trade["signal"], trade["ticker"], trade["price"]) == ("BUY", "TLT", TLT_QUOTE)
    assert trade["quantity"] == int(10000 // TLT_QUOTE)
    assert trade["executed_at"] == "2026-12-04T14:31:00Z"
    # Virtual instrument: no receipt, and the flag keeps Alpaca sync/repair away from it.
    assert trade["alpaca_status"] == "NO_MIRROR"
    broker.assert_not_awaited()
    position = next(r for r in store.rows["portfolio_positions"] if r["portfolio_id"] == portfolio_id)
    assert position["ticker"] == "TLT"
    assert position["average_cost_basis"] == TLT_QUOTE
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio_id)
    assert row["cash_balance"] == pytest.approx(10000 - int(10000 // TLT_QUOTE) * TLT_QUOTE)


@pytest.mark.asyncio
async def test_tlt_short_is_virtual_and_holds_no_position():
    from execution.daily_session_orders import TLT_LANE, execute_daily_session_entry

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    seed_prediction(store, ticker="TLT", direction="DOWN")

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": TLT_QUOTE})()),
        ),
    ):
        await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31), lane=TLT_LANE)

    portfolio_id = created[TLT_OWNER].id
    trade = next(r for r in store.rows["trades"] if r["portfolio_id"] == portfolio_id)
    assert (trade["signal"], trade["alpaca_status"]) == ("SHORT", "NO_MIRROR")
    assert not [r for r in store.rows["portfolio_positions"] if r["portfolio_id"] == portfolio_id]


@pytest.mark.asyncio
async def test_tlt_exit_fires_at_1550():
    """Close-10 on a 16:00 session; one minute early is too early, 15:57 is too late."""
    from execution.daily_session_orders import TLT_LANE, execute_daily_session_exit

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store)
    portfolio_id = str((await getter(TLT_OWNER)).id)
    seed_open_long(store, portfolio_id, owner=TLT_OWNER, qty=120, price=TLT_QUOTE, ticker="TLT")
    exit_price = 80.14

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": exit_price})()),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
        patch("execution.alpaca_broker.AlpacaBroker.submit_market_order", new=AsyncMock()) as broker,
    ):
        early = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 49), lane=TLT_LANE)
        assert early["exits"] == []
        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 50), lane=TLT_LANE)

    assert result["status"] == "success"
    sell = next(r for r in store.rows["trades"] if r["signal"] == "SELL")
    assert sell["ticker"] == "TLT"
    assert sell["price"] == exit_price
    assert sell["executed_at"] == "2026-12-04T20:50:00Z"  # 15:50 EST
    assert sell["realized_pnl"] == pytest.approx((exit_price - TLT_QUOTE) * 120)
    # Every TLT leg carries a status: a NULL here would be read as "never mirrored" by the
    # Alpaca NULL-repair pass and queried against a broker this lane never called.
    assert sell["alpaca_status"] == "NO_MIRROR"
    broker.assert_not_awaited()


@pytest.mark.asyncio
async def test_lanes_do_not_see_each_others_predictions():
    """A TLT tick must not open a SPY portfolio, and vice versa."""
    from execution.daily_session_orders import SPY_LANE, TLT_LANE, execute_daily_session_entry

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    seed_prediction(store)  # SPY only

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": QUOTE})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        tlt = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31), lane=TLT_LANE)
        spy = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31), lane=SPY_LANE)

    assert tlt["status"] == "skipped" and "TLT" in tlt["reason"]
    assert len(spy["entries"]) == 2
    assert not [r for r in store.rows["trades"] if r["ticker"] == "TLT"]


def test_entry_leg_id_is_deterministic():
    """The primary key is the idempotency claim, so the id must not depend on the clock."""
    from execution.daily_session_orders import leg_trade_id

    first = leg_trade_id("portfolio-1", SESSION, "BUY")
    assert first == leg_trade_id("portfolio-1", SESSION, "BUY")
    assert first != leg_trade_id("portfolio-1", SESSION, "SHORT")
    assert first != leg_trade_id("portfolio-1", HALF_DAY, "BUY")
    assert first != leg_trade_id("portfolio-2", SESSION, "BUY")


@pytest.mark.asyncio
async def test_tlt_exit_leaves_spy_portfolios_alone():
    """The owner prefix is the only isolation the exit path has; it has to hold."""
    from execution.daily_session_orders import TLT_LANE, execute_daily_session_exit

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store)
    spy_portfolio = await getter(OWNER)
    seed_open_long(store, spy_portfolio.id, owner=OWNER, qty=13, price=QUOTE, ticker="SPY")

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": TLT_QUOTE})()),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
        patch("execution.alpaca_broker.AlpacaBroker.submit_market_order", new=AsyncMock()),
    ):
        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 50), lane=TLT_LANE)

    assert result["exits"] == []
    assert not [t for t in store.rows["trades"] if t["signal"] == "SELL"]
    assert [p for p in store.rows["portfolio_positions"] if p["portfolio_id"] == spy_portfolio.id]
