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
    """SELL written and credited, position never cleared: finish it, credit once.

    The marker on the SELL row is what distinguishes this from "SELL written, credit never
    ran" — the state alone is identical, and guessing wrong either pays twice or loses the
    proceeds.
    """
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
            "reasoning": "session-exit:credited",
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
    # Marked as credited, so the recovery must not credit a second time.
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(100.0)


@pytest.mark.asyncio
async def test_interrupted_exit_credits_when_the_credit_never_ran():
    """SELL written, credit never reached the portfolio: the next tick must pay it.

    This is the crash window the old code absorbed silently: it deleted the position and
    reported success, so the sale's 9,607 never landed and nothing ever repaired it.
    """
    from execution.daily_session_orders import execute_daily_session_exit, leg_trade_id

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=100.0)
    portfolio = await getter(OWNER)
    seed_open_long(store, portfolio.id)
    sell_id = leg_trade_id(portfolio.id, SESSION, "SELL")
    store.rows["trades"].append(
        {
            "id": sell_id,
            "portfolio_id": portfolio.id,
            "ticker": "SPY",
            "signal": "SELL",
            "quantity": 13,
            "price": 739.0,
            "executed_at": "2026-12-04T20:57:00Z",
            "realized_pnl": 65.0,
            "reasoning": f"session-exit:pending:{100.0 + 13 * 739.0:.2f}",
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
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(100.0 + 13 * 739.0)
    marked = next(t for t in store.rows["trades"] if t["id"] == sell_id)
    assert marked["reasoning"] == "session-exit:credited"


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


# ---------------------------------------------------------------- invisible legs

YESTERDAY = "2026-12-03"


@pytest.mark.asyncio
async def test_orphan_legacy_buy_without_a_position_is_settled_at_the_next_entry():
    """The retired MOO path wrote a BUY, no position and no cash debit. Nothing else sees it.

    The lane's own exit needs a position row, `_open_short` only matches SHORT, so without an
    orphan branch this leg stays on the book forever and the portfolio keeps trading over it.
    """
    from execution.daily_session_orders import execute_daily_session_entry

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=10000.0)
    portfolio = await getter(OWNER)
    store.rows.setdefault("trades", []).append(
        {
            "id": "legacy-moo-buy",
            "portfolio_id": portfolio.id,
            "ticker": "SPY",
            "signal": "BUY",
            "quantity": 12,
            "price": 700.0,
            "executed_at": f"{YESTERDAY}T14:30:00Z",
            "realized_pnl": None,
        }
    )
    seed_prediction(store)

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": 710.0})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31))

    settles = [t for t in store.rows["trades"] if t["signal"] == "SELL"]
    assert len(settles) == 1
    assert settles[0]["quantity"] == 12
    # Never paid for, so only the PnL is real: crediting the proceeds would invent the basis.
    assert settles[0]["realized_pnl"] == pytest.approx((710.0 - 700.0) * 12)
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    shares = int((10000.0 + 120.0) // 710.0)
    assert row["cash_balance"] == pytest.approx(10000.0 + 120.0 - shares * 710.0)


@pytest.mark.asyncio
async def test_orphan_lane_buy_without_a_position_returns_the_proceeds():
    """A crash between the lane's insert and its position upsert: the leg was paid for."""
    from execution.daily_session_orders import execute_daily_session_exit, leg_trade_id

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=30.0)
    portfolio = await getter(OWNER)
    store.rows.setdefault("trades", []).append(
        {
            "id": leg_trade_id(portfolio.id, SESSION, "BUY"),
            "portfolio_id": portfolio.id,
            "ticker": "SPY",
            "signal": "BUY",
            "quantity": 13,
            "price": 700.0,
            "executed_at": "2026-12-04T14:31:00Z",
            "realized_pnl": None,
            # The lane records the balance its debit should have produced (30.00), which is
            # what tells the settlement this leg was paid for.
            "reasoning": "session-entry:cash:30.00",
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
            new=AsyncMock(return_value=type("Q", (), {"price": 710.0})()),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    assert result["exits"][0]["signal"] == "SELL"
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(30.0 + 13 * 710.0)


@pytest.mark.asyncio
async def test_two_open_shorts_cover_the_oldest():
    """A session with no prediction never settles the previous short, so two can be open."""
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=1000.0)
    portfolio = await getter(OWNER)
    # Today's row is inserted first on purpose: the fake's order()/limit() are no-ops, so
    # without the query's ORDER BY this test would cover the newest short and fail.
    for day, price in ((SESSION, 720.0), (YESTERDAY, 700.0)):
        store.rows.setdefault("trades", []).append(
            {
                "id": f"short-{day}",
                "portfolio_id": portfolio.id,
                "ticker": "SPY",
                "signal": "SHORT",
                "quantity": 10,
                "price": price,
                "executed_at": f"{day}T14:31:00Z",
                "realized_pnl": None,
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
            new=AsyncMock(return_value=type("Q", (), {"price": 690.0})()),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
    ):
        await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    covered = next(t for t in store.rows["trades"] if t["signal"] == "COVER")
    # Oldest first: the 700 entry, not whichever row the database returned first.
    assert covered["price"] == 690.0
    assert covered["realized_pnl"] == pytest.approx((700.0 - 690.0) * 10)


def test_merge_reports_a_stuck_lane_as_partial():
    """A lane that wanted to trade and could not must not be reported as a healthy tick."""
    from execution.daily_session_orders import merge_session_outcomes

    assert (
        merge_session_outcomes(
            [
                {"status": "success", "entries": []},
                {"status": "skipped", "reason": "No SPY price", "entries": []},
            ]
        )["status"]
        == "partial"
    )
    # Having nothing to trade is not a failure.
    assert (
        merge_session_outcomes(
            [
                {"status": "success"},
                {"status": "skipped", "reason": "No daily TLT predictions"},
            ]
        )["status"]
        == "success"
    )


@pytest.mark.asyncio
async def test_interrupted_exit_does_not_double_credit_when_the_cash_already_landed():
    """The marker records the balance the credit produces, so a crash after it is a no-op."""
    from execution.daily_session_orders import execute_daily_session_exit, leg_trade_id

    cash_after = 100.0 + 13 * 739.0
    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=cash_after)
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
            "reasoning": f"session-exit:pending:{cash_after:.2f}",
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
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(cash_after)


@pytest.mark.asyncio
async def test_pre_marker_rows_are_treated_as_already_credited():
    """Rows written before the marker existed credited first; re-paying them would inflate."""
    from execution.daily_session_orders import execute_daily_session_exit, leg_trade_id

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=100.0)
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
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(100.0)


@pytest.mark.asyncio
async def test_orphan_whose_debit_never_ran_credits_only_the_pnl():
    """The entry marker records the post-debit balance; a balance above it means no debit."""
    from execution.daily_session_orders import execute_daily_session_exit, leg_trade_id

    store = FakeSupabase()
    # The debit never ran, so the portfolio holds the marker's figure plus the notional.
    _, getter = stored_portfolio_getter(store, cash=10000.0)
    portfolio = await getter(OWNER)
    store.rows.setdefault("trades", []).append(
        {
            "id": leg_trade_id(portfolio.id, SESSION, "BUY"),
            "portfolio_id": portfolio.id,
            "ticker": "SPY",
            "signal": "BUY",
            "quantity": 13,
            "price": 700.0,
            "executed_at": "2026-12-04T14:31:00Z",
            "realized_pnl": None,
            # The debit was supposed to leave 9,100; the portfolio still holds 10,000, so it
            # never ran and the cost was never paid.
            "reasoning": "session-entry:cash:900.00",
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
            new=AsyncMock(return_value=type("Q", (), {"price": 710.0})()),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    # 10,000 + realized (130), not + the 9,230 proceeds the portfolio never spent.
    assert row["cash_balance"] == pytest.approx(10000.0 + 10.0 * 13)
