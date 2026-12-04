"""The pending-exit sweep: every close that left a balance behind must finish itself.

Split from `test_daily_session_recovery.py` for the 800-LOC ceiling; the seeds come from
the sibling modules so the fixtures stay single-source.
"""

from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

from execution.picks_fakes import FakeSupabase, stored_portfolio_getter
from execution.test_daily_session_orders import OWNER, SESSION, now_et, seed_open_long, seed_prediction

# ------------------------------------------------------- the pending sweep


def _pending(cash_after: float, proceeds: float) -> str:
    return f"session-exit:pending:{cash_after:.2f}:{proceeds:.2f}"


@pytest.mark.asyncio
async def test_interrupted_cover_is_paid_even_though_the_short_is_already_stamped():
    """The cover stamps the short before the cash lands; the sweep must still find it."""
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=1000.0)
    portfolio = await getter(OWNER)
    store.rows.setdefault("trades", []).extend(
        [
            {
                "id": "short-1",
                "portfolio_id": portfolio.id,
                "ticker": "SPY",
                "signal": "SHORT",
                "quantity": 13,
                "price": 720.0,
                "executed_at": "2026-12-04T14:31:00Z",
                "realized_pnl": 130.0,  # already stamped: open_short can no longer see it
            },
            {
                "id": "cover-1",
                "portfolio_id": portfolio.id,
                "ticker": "SPY",
                "signal": "COVER",
                "quantity": 13,
                "price": 710.0,
                "executed_at": "2026-12-04T20:57:00Z",
                "realized_pnl": 130.0,
                "reasoning": _pending(1130.0, 130.0),
            },
        ]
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
    assert row["cash_balance"] == pytest.approx(1130.0)
    cover = next(t for t in store.rows["trades"] if t["id"] == "cover-1")
    assert cover["reasoning"] == "session-exit:credited"


@pytest.mark.asyncio
async def test_interrupted_orphan_settlement_is_completed():
    """The SELL hides its BUY from every leg query; the row's own marker is the way back."""
    from execution.daily_session_orders import execute_daily_session_exit, leg_trade_id

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=30.0)
    portfolio = await getter(OWNER)
    store.rows.setdefault("trades", []).extend(
        [
            {
                "id": leg_trade_id(portfolio.id, SESSION, "BUY"),
                "portfolio_id": portfolio.id,
                "ticker": "SPY",
                "signal": "BUY",
                "quantity": 13,
                "price": 700.0,
                "executed_at": "2026-12-04T14:31:00Z",
                "realized_pnl": 130.0,
                "reasoning": "session-entry:cash:30.00",
            },
            {
                "id": "orphan-sell",
                "portfolio_id": portfolio.id,
                "ticker": "SPY",
                "signal": "SELL",
                "quantity": 13,
                "price": 710.0,
                "executed_at": "2026-12-04T20:57:00Z",
                "realized_pnl": 130.0,
                "reasoning": _pending(30.0 + 9230.0, 9230.0),
            },
        ]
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
    # 30 of cash plus the 9,230 proceeds the settlement recorded.
    assert row["cash_balance"] == pytest.approx(9260.0)


@pytest.mark.asyncio
async def test_a_position_sold_on_an_earlier_session_is_cleared_not_resold():
    """The delete failed on day D; selling again on D+1 would double the proceeds."""
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=9957.0)
    portfolio = await getter(OWNER)
    seed_open_long(store, portfolio.id)
    # The leg was opened yesterday too, or it would not be a cross-day case.
    next(t for t in store.rows["trades"] if t["signal"] == "BUY")["executed_at"] = "2026-12-03T14:31:00Z"
    store.rows["trades"].append(
        {
            "id": "yesterday-sell",
            "portfolio_id": portfolio.id,
            "ticker": "SPY",
            "signal": "SELL",
            "quantity": 13,
            "price": 739.0,
            "executed_at": "2026-12-03T20:57:00Z",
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
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    assert len([t for t in store.rows["trades"] if t["signal"] == "SELL"]) == 1
    assert store.count("portfolio_positions") == 0
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(9957.0)
    assert row["total_equity"] == pytest.approx(9957.0)


@pytest.mark.asyncio
async def test_interrupted_entry_is_completed_on_the_next_tick():
    """BUY written, debit and position never ran: the retry must finish it, not skip it."""
    from execution.daily_session_orders import execute_daily_session_entry, leg_trade_id

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=10000.0)
    portfolio = await getter(OWNER)
    store.rows.setdefault("trades", []).append(
        {
            "id": leg_trade_id(portfolio.id, SESSION, "BUY"),
            "portfolio_id": portfolio.id,
            "ticker": "SPY",
            "signal": "BUY",
            "quantity": 13,
            "price": 734.0,
            "executed_at": "2026-12-04T14:31:00Z",
            "realized_pnl": None,
            "reasoning": "session-entry:cash:458.00",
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
            new=AsyncMock(return_value=type("Q", (), {"price": 734.0})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        result = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 33))

    assert result["status"] == "success"
    assert any(e.get("recovered") for e in result["entries"])
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(458.0)
    position = next(p for p in store.rows["portfolio_positions"] if p["portfolio_id"] == portfolio.id)
    assert position["quantity"] == 13


@pytest.mark.asyncio
async def test_entry_leaves_equity_carrying_the_position():
    """Equity is cash + position; writing equity = cash understates the book all session."""
    from execution.daily_session_orders import execute_daily_session_entry

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=10000.0)
    portfolio = await getter(OWNER)
    seed_prediction(store)

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": 734.0})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31))

    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] < 10000.0
    assert row["total_equity"] == pytest.approx(10000.0)


@pytest.mark.asyncio
async def test_cover_paid_but_short_unstamped_is_not_covered_twice():
    """The cash landed, the stamp did not: the leg is still 'open' until the sweep stamps it."""
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=1130.0)  # the credit already landed
    portfolio = await getter(OWNER)
    store.rows.setdefault("trades", []).extend(
        [
            {
                "id": "short-1",
                "portfolio_id": portfolio.id,
                "ticker": "SPY",
                "signal": "SHORT",
                "quantity": 13,
                "price": 720.0,
                "executed_at": "2026-12-04T14:31:00Z",
                "realized_pnl": None,  # never stamped
            },
            {
                "id": "cover-1",
                "portfolio_id": portfolio.id,
                "ticker": "SPY",
                "signal": "COVER",
                "quantity": 13,
                "price": 710.0,
                "executed_at": "2026-12-04T20:57:00Z",
                "realized_pnl": 130.0,
                "reasoning": _pending(1130.0, 130.0),
            },
        ]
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

    covers = [t for t in store.rows["trades"] if t["signal"] == "COVER"]
    assert len(covers) == 1, "a second cover would pay the same leg twice"
    short = next(t for t in store.rows["trades"] if t["id"] == "short-1")
    assert short["realized_pnl"] == pytest.approx(130.0)
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(1130.0)


@pytest.mark.asyncio
async def test_a_losing_cover_that_never_paid_still_posts_its_loss():
    """Negative proceeds put the pre-credit balance *above* the post-credit one."""
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=1000.0)
    portfolio = await getter(OWNER)
    store.rows.setdefault("trades", []).extend(
        [
            {
                "id": "short-1",
                "portfolio_id": portfolio.id,
                "ticker": "SPY",
                "signal": "SHORT",
                "quantity": 13,
                "price": 710.0,
                "executed_at": "2026-12-04T14:31:00Z",
                "realized_pnl": None,
            },
            {
                "id": "cover-1",
                "portfolio_id": portfolio.id,
                "ticker": "SPY",
                "signal": "COVER",
                "quantity": 13,
                "price": 720.0,
                "executed_at": "2026-12-04T20:57:00Z",
                "realized_pnl": -130.0,
                "reasoning": _pending(870.0, -130.0),
            },
        ]
    )

    with (
        patch.multiple(
            "execution.daily_session_orders",
            get_supabase_client=lambda: store,
            get_or_create_system_portfolio=getter,
        ),
        patch(
            "execution.market_data.MarketDataManager.get_fresh_quote",
            new=AsyncMock(return_value=type("Q", (), {"price": 720.0})()),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(870.0)


@pytest.mark.asyncio
async def test_an_unrelated_credit_does_not_re_debit_a_healthy_entry():
    """Cash above the marker is only proof of a missing debit at exactly marker + notional."""
    from execution.daily_session_orders import execute_daily_session_entry, leg_trade_id

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=558.0)  # 458 after the entry, plus 100
    portfolio = await getter(OWNER)
    store.rows.setdefault("trades", []).append(
        {
            "id": leg_trade_id(portfolio.id, SESSION, "BUY"),
            "portfolio_id": portfolio.id,
            "ticker": "SPY",
            "signal": "BUY",
            "quantity": 13,
            "price": 734.0,
            "executed_at": "2026-12-04T14:31:00Z",
            "realized_pnl": None,
            "reasoning": "session-entry:cash:458.00",
        }
    )
    store.rows.setdefault("portfolio_positions", []).append(
        {"id": "pos", "portfolio_id": portfolio.id, "ticker": "SPY", "quantity": 13, "average_cost_basis": 734.0}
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
            new=AsyncMock(return_value=type("Q", (), {"price": 734.0})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        result = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 33))

    assert not any(e.get("recovered") for e in result["entries"])
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(558.0)


def test_cash_write_refuses_when_the_balance_moved():
    """The compare-and-set is the lost-update guard: a moved balance must not be overwritten."""
    from execution.daily_session_ledger import set_portfolio_cash

    store = FakeSupabase()
    store.rows["portfolios"] = [{"id": "pf-1", "owner_id": OWNER, "cash_balance": 500.0}]

    assert set_portfolio_cash(store, {"id": "pf-1"}, 900.0, date(2026, 12, 4), expected=500.0) is True
    assert set_portfolio_cash(store, {"id": "pf-1"}, 1400.0, date(2026, 12, 4), expected=500.0) is False
    assert store.rows["portfolios"][0]["cash_balance"] == 900.0


@pytest.mark.asyncio
async def test_sweep_stamps_the_short_the_marker_names():
    """Two open shorts: stamping 'the oldest' marks the wrong leg and leaves a live one hidden."""
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=1130.0)
    portfolio = await getter(OWNER)
    store.rows.setdefault("trades", []).extend(
        [
            {
                "id": "short-a",
                "portfolio_id": portfolio.id,
                "ticker": "SPY",
                "signal": "SHORT",
                "quantity": 3,
                "price": 700.0,
                "executed_at": "2026-12-03T14:31:00Z",
                "realized_pnl": None,  # genuinely open, older
            },
            {
                "id": "short-b",
                "portfolio_id": portfolio.id,
                "ticker": "SPY",
                "signal": "SHORT",
                "quantity": 13,
                "price": 720.0,
                "executed_at": "2026-12-04T14:31:00Z",
                "realized_pnl": None,  # the leg the cover closed
            },
            {
                "id": "cover-b",
                "portfolio_id": portfolio.id,
                "ticker": "SPY",
                "signal": "COVER",
                "quantity": 13,
                "price": 710.0,
                "executed_at": "2026-12-04T20:57:00Z",
                "realized_pnl": 130.0,
                "reasoning": _pending(1130.0, 130.0) + ":short-b",
            },
        ]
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

    stamped_b = next(t for t in store.rows["trades"] if t["id"] == "short-b")
    covered_a = next(t for t in store.rows["trades"] if t["id"] == "short-a")
    # The marker named short-b, so that is the leg the sweep stamped with 130.
    assert stamped_b["realized_pnl"] == pytest.approx(130.0)
    # short-a is genuinely open, so the exit covers it — with its own PnL, not short-b's.
    assert covered_a["realized_pnl"] == pytest.approx((700.0 - 710.0) * 3)
    assert len([t for t in store.rows["trades"] if t["signal"] == "COVER"]) == 2


@pytest.mark.asyncio
async def test_a_losing_cover_larger_than_cash_books_a_negative_balance():
    """Clamping at zero made the row's own marker unmatchable, wedging it forever."""
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=1000.0)
    portfolio = await getter(OWNER)
    store.rows.setdefault("trades", []).append(
        {
            "id": "short-1",
            "portfolio_id": portfolio.id,
            "ticker": "SPY",
            "signal": "SHORT",
            "quantity": 13,
            "price": 640.0,
            "executed_at": "2026-12-04T14:31:00Z",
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
            new=AsyncMock(return_value=type("Q", (), {"price": 720.0})()),
        ),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock(return_value=0)),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        result = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

    assert result["status"] == "success"
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(1000.0 - 13 * 80.0)


@pytest.mark.asyncio
async def test_a_deferred_close_is_reported_and_later_sends_the_broker_leg():
    """A lost CAS must not report a sale, and the retry that finishes it must reach the venue."""
    from execution import daily_session_ledger
    from execution.daily_session_orders import execute_daily_session_exit

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=1000.0)
    portfolio = await getter(OWNER)
    seed_open_long(store, portfolio.id, qty=13, price=700.0)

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
        ) as broker,
    ):
        with patch.object(daily_session_ledger, "set_portfolio_cash", return_value=False):
            first = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 57))

        assert first["status"] == "error"  # deferred counts as a failed close
        assert first["exits"] == []
        assert broker.await_count == 0
        assert store.count("portfolio_positions") == 1  # nothing was cleared

        second = await execute_daily_session_exit(now_et=now_et(SESSION, 15, 58))

    assert second["status"] == "success"
    assert broker.await_count == 1, "the retry must send the sale the deferred tick skipped"
    assert store.count("portfolio_positions") == 0
    row = next(r for r in store.rows["portfolios"] if r["id"] == portfolio.id)
    assert row["cash_balance"] == pytest.approx(1000.0 + 13 * 710.0)


@pytest.mark.asyncio
async def test_a_refused_orphan_stops_the_entry_instead_of_trading_over_it():
    """Unknown cost basis: fail the tick rather than open a position on an unprovable leg."""
    from execution.daily_session_orders import execute_daily_session_entry, leg_trade_id

    store = FakeSupabase()
    _, getter = stored_portfolio_getter(store, cash=1000.0)
    portfolio = await getter(OWNER)
    store.rows.setdefault("trades", []).append(
        {
            "id": leg_trade_id(portfolio.id, "2026-12-03", "BUY"),
            "portfolio_id": portfolio.id,
            "ticker": "SPY",
            "signal": "BUY",
            "quantity": 10,
            "price": 100.0,
            "executed_at": "2026-12-03T14:31:00Z",
            "realized_pnl": None,
            "reasoning": "session-entry:cash:400.00",  # cash is 1000: neither 400 nor 1400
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
            new=AsyncMock(return_value=type("Q", (), {"price": 734.0})()),
        ),
        patch(
            "execution.alpaca_broker.AlpacaBroker.submit_market_order",
            new=AsyncMock(return_value={"status": "SUBMITTED"}),
        ),
    ):
        result = await execute_daily_session_entry(now_et=now_et(SESSION, 9, 31))

    # The refusal is per portfolio: this one must not trade over its unprovable leg, while
    # the sibling family, which has no orphan, still enters.
    assert result["status"] == "error"
    assert not [e for e in result["entries"] if e["owner_id"] == OWNER]
    assert not [
        t
        for t in store.rows["trades"]
        if t["portfolio_id"] == portfolio.id
        and t["signal"] == "BUY"
        and t["id"] != leg_trade_id(portfolio.id, "2026-12-03", "BUY")
    ]
    assert not [p for p in store.rows.get("portfolio_positions", []) if p["portfolio_id"] == portfolio.id]
