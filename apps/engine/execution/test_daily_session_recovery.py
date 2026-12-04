"""Crash, concurrency and containment tests for the daily session lane.

Split from `test_daily_session_orders.py` to stay under the 800-LOC ceiling; the
timing/entry/exit contract lives there, the "what happens when it breaks" contract
lives here. Shared seeds come from the sibling module so the fixtures stay single-source.
"""

from unittest.mock import AsyncMock, patch

import pytest

from execution.picks_fakes import FakeSupabase, stored_portfolio_getter
from execution.test_daily_session_orders import (
    OWNER,
    QUOTE,
    SESSION,
    now_et,
    seed_open_long,
    seed_prediction,
)


@pytest.mark.asyncio
async def test_entry_settles_a_stale_leg_before_sizing_the_new_one():
    """A missed exit must not lock the portfolio out: settle it, then trade the session."""
    from execution.daily_session_orders import execute_daily_session_entry

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store, cash=100.0)
    portfolio = await getter(OWNER)
    # Yesterday's long: 10 shares bought at 700, never sold.
    store.rows.setdefault("portfolio_positions", []).append(
        {"id": "stale", "portfolio_id": portfolio.id, "ticker": "SPY", "quantity": 10, "average_cost_basis": 700.0}
    )
    store.rows.setdefault("trades", []).append(
        {
            "id": "stale-buy",
            "portfolio_id": portfolio.id,
            "ticker": "SPY",
            "signal": "BUY",
            "quantity": 10,
            "price": 700.0,
            "executed_at": "2026-12-03T14:31:00Z",
            "realized_pnl": None,
        }
    )
    seed_prediction(store, model="deepseek-flash")

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": 740.0})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31))

    sell = next(r for r in store.rows["trades"] if r["signal"] == "SELL")
    assert sell["quantity"] == 10
    assert sell["price"] == 740.0
    # Stamped with the injected instant, not a wall clock and not a session edge.
    assert sell["executed_at"] == "2026-12-04T14:31:00Z"
    buy = next(r for r in store.rows["trades"] if r["signal"] == "BUY" and r["id"] != "stale-buy")
    assert buy["quantity"] == int((100.0 + 10 * 740.0) // 740.0)
    position = next(r for r in store.rows["portfolio_positions"] if r["portfolio_id"] == portfolio.id)
    assert position["quantity"] == buy["quantity"]


@pytest.mark.asyncio
async def test_interrupted_exit_is_finished_not_repeated():
    """SELL written but position never cleared: clear it and credit once, no second SELL."""
    from execution.daily_session_orders import execute_daily_session_exit, leg_trade_id

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store, cash=100.0)
    portfolio = await getter(OWNER)
    seed_open_long(store, portfolio.id)
    store.rows["trades"].append(
        {
            "id": leg_trade_id(portfolio.id, SESSION, "SELL"),
            "portfolio_id": portfolio.id,
            "ticker": "SPY",
            "signal": "SELL",
            "quantity": 13,
            "price": 739.0,
            "executed_at": "2026-12-04T20:57:00Z",
            "realized_pnl": 65.0,
        }
    )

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
        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    assert result["exits"][0]["recovered"] is True
    assert store.count("portfolio_positions") == 0
    assert len([t for t in store.rows["trades"] if t["signal"] == "SELL"]) == 1
    # A SELL with a live position means the credit already ran; the recovery must not credit twice.
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(100.0)


@pytest.mark.asyncio
async def test_one_broken_portfolio_does_not_block_the_rest():
    """The exit window is three minutes short; a bad row must not strand the whole book."""
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    broken = await getter("sys-daily-spy-MiniMax-M3.1-Flash")
    healthy = await getter(OWNER)
    seed_open_long(store, healthy.id)
    store.rows.setdefault("portfolio_positions", []).append(
        {
            "id": "bad",
            "portfolio_id": broken.id,
            "ticker": "SPY",
            "quantity": "not-a-number",
            "average_cost_basis": 700.0,
        }
    )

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
        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    # The healthy book still closed, but a portfolio that needed a close and raised means
    # the run is not healthy: the loop turns "error" into a loop_health entry.
    assert result["status"] == "error"
    assert [e["owner_id"] for e in result["exits"]] == [OWNER]
    assert store.count("portfolio_positions") == 1  # the broken one is still there, unharmed


@pytest.mark.asyncio
async def test_a_skipped_owner_is_still_closed():
    """Dropping a model from the allowlist must not strand an open position."""
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store)
    retired = await getter("sys-daily-spy-gpt-6-luna")  # not allowlisted
    seed_open_long(store, retired.id, owner="sys-daily-spy-gpt-6-luna")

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
        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    assert [e["owner_id"] for e in result["exits"]] == ["sys-daily-spy-gpt-6-luna"]
    assert store.count("portfolio_positions") == 0


@pytest.mark.asyncio
async def test_dry_run_never_creates_a_portfolio():
    """`daily-trade --action entry --dry-run` is the rehearsal path; it must not write."""
    from execution.daily_session_orders import execute_daily_session_entry

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store)
    seed_prediction(store)

    def _forbidden(*_a, **_k):
        raise AssertionError("dry run must not call get_or_create_system_portfolio")

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=_forbidden,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": QUOTE})()),
        ),
    ):
        result = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31), dry_run=True)

    assert result["status"] == "success"
    assert store.count("portfolios") == 0
    assert store.count("trades") == 0


@pytest.mark.asyncio
async def test_no_fresh_quote_means_no_trade():
    """A cached or day-old price is not an execution price; skip instead of booking it."""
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
        patch("execution.market_data.MarketDataManager.get_fresh_quote", new=AsyncMock(return_value=None)),
    ):
        result = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31))

    assert result["status"] == "skipped"
    assert result["reason"] == "No SPY price"
    assert store.count("trades") == 0


@pytest.mark.asyncio
async def test_stale_settlement_emits_the_broker_leg():
    """A ledger-only settlement leaves the paper account long while the ledger is flat."""
    from execution.daily_session_orders import execute_daily_session_entry

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store, cash=100.0)
    portfolio = await getter(OWNER)
    store.rows.setdefault("portfolio_positions", []).append(
        {"id": "stale", "portfolio_id": portfolio.id, "ticker": "SPY", "quantity": 10, "average_cost_basis": 700.0}
    )
    seed_prediction(store, model="deepseek-flash")
    submit = AsyncMock(return_value={"status": "SUBMITTED"})

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": 740.0})()),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.submit_market_order", new=submit),
    ):
        await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31))

    signals = [c.kwargs["signal"] for c in submit.call_args_list]
    assert signals == ["SELL", "BUY"]  # settle the stale leg, then open the session


@pytest.mark.asyncio
async def test_exit_dry_run_writes_nothing():
    """The rehearsal path must not clear a position or move cash."""
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    created, getter = stored_portfolio_getter(store, cash=100.0)
    portfolio = await getter(OWNER)
    seed_open_long(store, portfolio.id)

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
    ):
        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57), dry_run=True)

    assert result["exits"][0]["signal"] == "SELL"
    assert store.count("portfolio_positions") == 1
    assert store.count("trades") == 1
    assert store.count("portfolio_performance") == 0


@pytest.mark.asyncio
async def test_all_failed_exits_report_error_not_success():
    """Nothing closed and something raised must not look like a healthy run."""
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store)
    broken = await getter(OWNER)
    store.rows.setdefault("portfolio_positions", []).append(
        {"id": "bad", "portfolio_id": broken.id, "ticker": "SPY", "quantity": "x", "average_cost_basis": 700.0}
    )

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
    ):
        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    assert result["status"] == "error"
    assert result["exits"] == []
