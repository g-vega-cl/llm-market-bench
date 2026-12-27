"""Hermetic tests for system_shorts and symmetric shorting in Fader, Max Pain, and PEAD."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from execution.max_pain import compute_max_pain_rebalance_orders, evaluate_max_pain_holding_exit
from execution.pead_drift import compute_pead_rebalance_orders, evaluate_holding_exit
from execution.sentiment_fader import compute_sentiment_fader_rebalance_orders, evaluate_sentiment_holding_exit
from execution.system_shorts import (
    OpenShort,
    apply_open_shorts_to_metrics,
    deployable_cash_for_portfolio,
    execute_short_cover,
    execute_short_entry,
    load_open_shorts,
    supports_system_shorts,
)


def test_system_shorts_fifo_and_deployable_cash_cap():
    """Open SHORT lots reduce deployable cash under the 100% gross notional cap."""
    assert supports_system_shorts("sys-sentiment-fader") is True
    assert supports_system_shorts("sys-max-pain") is True
    assert supports_system_shorts("sys-pead-drift") is True
    assert supports_system_shorts("sys-sector-ls-consensus") is True
    assert supports_system_shorts("sys-future-forces") is True
    assert supports_system_shorts("") is False

    client = MagicMock()
    rows = [
        {
            "id": "s1",
            "ticker": "SPY",
            "signal": "SHORT",
            "quantity": 10,
            "price": 500.0,
            "realized_pnl": None,
            "executed_at": "2026-12-01T14:30:00Z",
        },
        {
            "id": "s2",
            "ticker": "QQQ",
            "signal": "SHORT",
            "quantity": 10,
            "price": 400.0,
            "realized_pnl": None,
            "executed_at": "2026-12-01T14:35:00Z",
        },
        {
            "id": "c1",
            "ticker": "SPY",
            "signal": "COVER",
            "quantity": 10,
            "price": 490.0,
            "realized_pnl": 100.0,
            "executed_at": "2026-12-01T15:30:00Z",
        },
    ]
    q = client.table.return_value.select.return_value.eq.return_value.in_.return_value.order.return_value
    q.order.return_value.range.return_value.execute.return_value = MagicMock(data=rows)

    open_shorts = load_open_shorts(client, "pf-1")
    assert len(open_shorts) == 1
    assert open_shorts[0].ticker == "QQQ"
    assert open_shorts[0].notional == 4000.0
    assert deployable_cash_for_portfolio(10000.0, open_shorts) == 6000.0


def test_system_shorts_preserves_fractional_btc_quantities():
    """Fractional BTC/USD SHORT/COVER lots preserve 8-decimal quantities in FIFO and MTM."""
    client = MagicMock()
    rows = [
        {
            "id": "s-btc-1",
            "ticker": "BTC/USD",
            "signal": "SHORT",
            "quantity": 0.025,
            "price": 100000.0,
            "realized_pnl": None,
            "executed_at": "2026-12-27T14:30:00Z",
        },
        {
            "id": "s-btc-2",
            "ticker": "BTC/USD",
            "signal": "SHORT",
            "quantity": 0.015,
            "price": 98000.0,
            "realized_pnl": None,
            "executed_at": "2026-12-27T14:35:00Z",
        },
        {
            "id": "c-btc-1",
            "ticker": "BTC/USD",
            "signal": "COVER",
            "quantity": 0.025,
            "price": 99000.0,
            "realized_pnl": 25.0,
            "executed_at": "2026-12-27T15:00:00Z",
        },
    ]
    q = client.table.return_value.select.return_value.eq.return_value.in_.return_value.order.return_value
    q.order.return_value.range.return_value.execute.return_value = MagicMock(data=rows)

    open_shorts = load_open_shorts(client, "pf-btc")
    assert len(open_shorts) == 1
    assert open_shorts[0].trade_id == "s-btc-2"
    assert open_shorts[0].quantity == pytest.approx(0.015)
    assert open_shorts[0].notional == pytest.approx(1470.0)

    portfolio = MagicMock(metrics=MagicMock(total_equity=10000.0, excess_liquidity=10000.0))
    unr = apply_open_shorts_to_metrics(
        portfolio, [{"ticker": "BTC/USD", "quantity": 0.015, "price": 98000.0}], {"BTC/USD": 96000.0}
    )
    assert unr == pytest.approx(30.0)
    assert portfolio.metrics.total_equity == pytest.approx(10030.0)


@pytest.mark.asyncio
async def test_execute_short_entry_and_cover_fractional_with_reasoning_trace():
    """Fractional BTC short entry/cover forwards float quantity and reasoning_trace to RPCs."""
    client = MagicMock()
    portfolio = MagicMock(id="pf-btc-1", owner_id="live-btc-trader", cash_balance=10000.0)

    client.rpc.return_value.execute.return_value = MagicMock(
        data={"ok": True, "already": False, "trade_id": "short-btc-1", "cash_balance": 10000.0, "reserved": 2500.0}
    )
    trade_id = await execute_short_entry(
        client,
        portfolio,
        ticker="BTC/USD",
        quantity=0.025,
        price=100000.0,
        reason="Breakdown below VWAP",
        reasoning_source="live_intraday",
        reasoning_trace="Full chain of thought",
        skip_alpaca_mirror=True,
    )
    assert trade_id == "short-btc-1"
    rpc_name, params = client.rpc.call_args.args
    assert rpc_name == "open_system_short"
    assert params["p_quantity"] == pytest.approx(0.025)
    assert params["p_alpaca_status"] == "NO_MIRROR"
    assert params["p_reasoning_trace"] == "Full chain of thought"

    open_short = OpenShort(trade_id="short-btc-1", ticker="BTC/USD", quantity=0.025, entry_price=100000.0)
    client.rpc.return_value.execute.return_value = MagicMock(
        data={"ok": True, "already": False, "trade_id": "cover-btc-1", "realized_pnl": 50.0, "cash_balance": 10050.0}
    )
    cover_id = await execute_short_cover(
        client,
        portfolio,
        open_short=open_short,
        price=98000.0,
        reason="Reclaimed EMA-20",
        reasoning_source="live_intraday",
        reasoning_trace="Cover trace",
        skip_alpaca_mirror=True,
    )
    assert cover_id == "cover-btc-1"
    rpc_name, params = client.rpc.call_args.args
    assert rpc_name == "close_system_short"
    assert params["p_quantity"] == pytest.approx(0.025)
    assert params["p_reasoning_trace"] == "Cover trace"


@pytest.mark.asyncio
async def test_execute_short_entry_and_cover_attest_and_settle_cash():
    """execute_short_entry respects gross cap and attests; execute_short_cover settles realized PnL."""
    client = MagicMock()
    portfolio = MagicMock(
        id="pf-short-1",
        owner_id="sys-sentiment-fader",
        cash_balance=10000.0,
        metrics=MagicMock(total_equity=10000.0, excess_liquidity=10000.0),
    )

    # Exceeding deployable cash must reject via atomic RPC
    client.rpc.return_value.execute.return_value = MagicMock(
        data={"ok": False, "reason": "insufficient_deployable_cash", "available": 10000.0, "notional": 12500.0}
    )
    rejected = await execute_short_entry(
        client,
        portfolio,
        ticker="SPY",
        quantity=25,
        price=500.0,
        open_shorts=[],
    )
    assert rejected is None

    with (
        patch("execution.system_shorts.ALPACA_ENABLED", True),
        patch(
            "execution.system_shorts.attest_trade", new_callable=AsyncMock, return_value={"status": "SUBMITTED"}
        ) as mock_attest,
    ):
        client.rpc.return_value.execute.return_value = MagicMock(
            data={"ok": True, "already": False, "trade_id": "short-rpc-1", "cash_balance": 10000.0, "reserved": 5000.0}
        )
        trade_id = await execute_short_entry(
            client,
            portfolio,
            ticker="SPY",
            quantity=10,
            price=500.0,
            reason="Euphoria short",
            now=datetime(2026, 12, 11, 15, 0, 0, tzinfo=UTC),
            open_shorts=[],
        )
        assert trade_id == "short-rpc-1"
        assert mock_attest.await_args.kwargs["signal"] == "SHORT"

        # Mark-to-market equity rises when SPY drops to $480
        open_short = OpenShort(trade_id=trade_id, ticker="SPY", quantity=10, entry_price=500.0)
        unr = apply_open_shorts_to_metrics(portfolio, [open_short], {"SPY": 480.0})
        assert unr == 200.0
        assert portfolio.metrics.total_equity == 10200.0

        client.rpc.return_value.execute.return_value = MagicMock(
            data={
                "ok": True,
                "already": False,
                "trade_id": "cover-rpc-1",
                "realized_pnl": 200.0,
                "cash_balance": 10200.0,
            }
        )
        cover_id = await execute_short_cover(
            client,
            portfolio,
            open_short=open_short,
            price=480.0,
            reason="Take profit",
            now=datetime(2026, 12, 11, 16, 0, 0, tzinfo=UTC),
        )
        assert cover_id == "cover-rpc-1"
        assert portfolio.cash_balance == 10200.0
        assert mock_attest.await_args.kwargs["signal"] == "COVER"


def test_sentiment_fader_short_exit_and_cooldown():
    """Sentiment fader shorts euphoria, covers on panic/stop, and blocks same-tick flip."""
    short_holding = {
        "ticker": "SPY",
        "side": "SHORT",
        "trade_id": "t1",
        "entry_price": 500.0,
        "shares": 10,
        "current_price": 508.0,
    }
    # +1.6% adverse rise triggers 1.5% short stop
    should_exit, reason = evaluate_sentiment_holding_exit(short_holding, current_price=508.0, days_held=0)
    assert should_exit is True
    assert "Adverse short stop loss" in reason

    # Panic P/C >= 1.30 triggers short take profit
    should_tp, reason_tp = evaluate_sentiment_holding_exit(
        {"ticker": "SPY", "side": "SHORT", "entry_price": 500.0},
        current_price=495.0,
        current_sentiment={"pv_ratio": 1.35},
        days_held=0,
    )
    assert should_tp is True
    assert "Extreme put panic detected on short" in reason_tp

    # Same-tick close LONG on SPY blocks opening SHORT on SPY in the same tick
    plan = compute_sentiment_fader_rebalance_orders(
        current_holdings=[{"ticker": "SPY", "shares": 10, "cost_basis": 500.0, "current_price": 505.0}],
        holding_evaluations={"SPY": {"should_exit": True, "reason": "Extreme call euphoria detected"}},
        qualified_candidates=[
            {"ticker": "SPY", "signal": "SHORT", "price": 505.0, "pv_ratio": 0.50},
            {"ticker": "QQQ", "signal": "SHORT", "price": 450.0, "pv_ratio": 0.48},
        ],
        available_cash=4950.0,
        max_holdings=2,
        slippage_bps=1.0,
    )
    assert [s["ticker"] for s in plan["sales"]] == ["SPY"]
    assert [s["ticker"] for s in plan["shorts"]] == ["QQQ"]


def test_max_pain_short_exit_and_order_math():
    """Max Pain short covers when session_low pins strike or adverse rise hits 1%."""
    short_holding = {"ticker": "SPY", "side": "SHORT", "trade_id": "t-mp", "entry_price": 565.0, "target_strike": 560.0}
    should_pin, reason_pin = evaluate_max_pain_holding_exit(
        short_holding, current_price=562.0, session_low=560.1, target_proximity_pct=0.05
    )
    assert should_pin is True
    assert "pin achieved" in reason_pin

    should_stop, reason_stop = evaluate_max_pain_holding_exit(short_holding, current_price=571.0, stop_loss_pct=1.0)
    assert should_stop is True
    assert "Adverse short stop loss" in reason_stop

    plan = compute_max_pain_rebalance_orders(
        current_holdings=[
            {
                "ticker": "SPY",
                "side": "SHORT",
                "trade_id": "t-mp",
                "shares": 10,
                "current_price": 562.0,
                "cost_basis": 565.0,
                "entry_price": 565.0,
                "target_strike": 560.0,
            }
        ],
        holding_evaluations={"SPY": {"should_exit": True, "reason": "Target strike $560.00 reached (pin achieved)"}},
        qualified_candidates=[
            {
                "ticker": "QQQ",
                "signal": "SHORT",
                "price": 500.0,
                "max_pain_strike": 495.0,
                "discount_pct": -1.0,
                "jev_confidence": 85.0,
            }
        ],
        available_cash=4350.0,
        max_holdings=2,
        slippage_bps=1.0,
    )
    assert len(plan["covers"]) == 1
    assert round(plan["covers"][0]["execution_price"], 4) == round(560.0 * (1.0 + 0.0001), 4)
    assert len(plan["shorts"]) == 1
    assert plan["shorts"][0]["ticker"] == "QQQ"


@pytest.mark.asyncio
async def test_max_pain_task_screens_above_strike_as_short():
    """Spot 0.25%-2.50% above Max Pain strike produces a SHORT entry in run_max_pain_task."""
    from tasks.max_pain_task import run_max_pain_task

    mock_portfolio = MagicMock(id="mock-mp-id", cash_balance=10000.0, positions={})
    mock_portfolio.initialize = AsyncMock()
    metrics = {"max_pain": 550.0, "expiration": None, "put_call_oi_ratio": 0.85}
    jev = {"is_qualified": True, "choice": "QUALIFIED", "confidence": 82.0}

    with (
        patch("tasks.max_pain_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=metrics),
        patch("tasks.max_pain_task.fetch_current_price", return_value=555.0),
        patch("tasks.max_pain_task.evaluate_candidate_with_jev", new_callable=AsyncMock, return_value=jev),
    ):
        res = await run_max_pain_task(dry_run=True, action="entry", tickers=["SPY"])

    assert res["status"] == "success"
    assert res["buys"] == []
    assert len(res["shorts"]) == 1
    assert res["shorts"][0]["ticker"] == "SPY"


def test_pead_drift_short_trailing_stop_and_mixed_ranking():
    """PEAD drift evaluates short trailing stop from trough and ranks mixed BUY/SHORT by |SUE|."""
    should_exit, reason = evaluate_holding_exit(
        {"ticker": "BAD1", "side": "SHORT", "holding_days": 5, "entry_price": 100.0, "trough_price": 90.0},
        current_price=95.0,
        trailing_stop_pct=5.0,
    )
    assert should_exit is True
    assert "Trailing short stop" in reason

    plan = compute_pead_rebalance_orders(
        current_holdings=[],
        holding_evaluations={},
        qualified_candidates=[
            {"ticker": "GOOD1", "signal": "BUY", "price": 100.0, "sue_score": 2.5, "jev_confidence": 80.0},
            {"ticker": "BAD1", "signal": "SHORT", "price": 50.0, "sue_score": -4.2, "jev_confidence": 85.0},
        ],
        available_cash=10000.0,
        max_holdings=2,
        slippage_bps=5.0,
    )
    assert [b["ticker"] for b in plan["buys"]] == ["GOOD1"]
    assert [s["ticker"] for s in plan["shorts"]] == ["BAD1"]


@pytest.mark.asyncio
async def test_pead_drift_task_live_short_and_cover_execution(tmp_path):
    """PEAD drift task fetches negative-SUE short candidates and executes SHORT/COVER trades live."""
    from tasks.pead_drift_task import run_pead_drift_task

    mock_db = MagicMock()
    mock_portfolio = MagicMock(
        id="pf-pead-1",
        owner_id="sys-pead-drift",
        cash_balance=10000.0,
        sma=10000.0,
        positions={},
        metrics=MagicMock(buying_power=10000.0, realized=10000.0, total_equity=10000.0, excess_liquidity=10000.0),
    )
    mock_portfolio.initialize = AsyncMock()
    mock_portfolio.save_metrics = AsyncMock()

    open_short = OpenShort(
        trade_id="s-old", ticker="OLDSHORT", quantity=10, entry_price=100.0, executed_at="2026-10-01T14:00:00Z"
    )
    short_candidates = [{"ticker": "BADCO", "sue_score": -4.5, "report_date": "2026-12-10"}]
    jev_eval = {"is_qualified": True, "choice": "QUALIFIED", "confidence": 85.0}

    with (
        patch("tasks.pead_drift_task.PEAD_RUN_STATE_PATH", tmp_path / "pead.date"),
        patch("tasks.pead_drift_task.get_db_client", return_value=mock_db),
        patch("tasks.pead_drift_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.pead_drift_task.load_open_shorts", return_value=[open_short]),
        patch("tasks.pead_drift_task._refresh_pead_history", new_callable=AsyncMock),
        patch("tasks.pead_drift_task.fetch_pead_candidates_for_evaluation", return_value=[]),
        patch("tasks.pead_drift_task.fetch_pead_short_candidates_for_evaluation", return_value=short_candidates),
        patch("tasks.pead_drift_task.evaluate_candidate_with_jev", new_callable=AsyncMock, return_value=jev_eval),
        patch("tasks.pead_drift_task.fetch_current_price", side_effect=[90.0, 50.0]),
        patch("tasks.pead_drift_task.execute_short_cover", new_callable=AsyncMock, return_value="cov-1") as mock_cover,
        patch("tasks.pead_drift_task.execute_short_entry", new_callable=AsyncMock, return_value="sh-1") as mock_short,
    ):
        res = await run_pead_drift_task(
            dry_run=False, max_holding_days=30, now=datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
        )

    assert res["status"] == "success"
    assert len(res["covers"]) == 1
    assert len(res["shorts"]) == 1
    mock_cover.assert_awaited_once()
    mock_short.assert_awaited_once()


@pytest.mark.asyncio
async def test_execute_short_cover_preserves_cash_on_db_error_and_stamps_short_row():
    """COVER routes through atomic close_system_short RPC and leaves cash untouched on DB failure."""
    client = MagicMock()
    client.rpc.return_value.execute.side_effect = RuntimeError("db write failed")
    portfolio = MagicMock(id="pf-err", owner_id="sys-max-pain", cash_balance=10000.0)
    short_lot = OpenShort(trade_id="short-row-1", ticker="SPY", quantity=10, entry_price=500.0)

    res = await execute_short_cover(
        client,
        portfolio,
        open_short=short_lot,
        price=480.0,
        reason="Test failure",
        skip_alpaca_mirror=True,
    )
    assert res is None
    assert portfolio.cash_balance == 10000.0
    assert client.rpc.call_args[0][0] == "close_system_short"
    assert client.rpc.call_args[0][1]["p_short_trade_id"] == "short-row-1"
    assert client.table.call_count == 0


@pytest.mark.asyncio
async def test_failed_cover_aborts_entries_and_buy_enforces_short_reserve():
    """Failed COVER aborts dependent BUY/SHORT orders; BUY exceeding cash minus short reserve is skipped."""
    from tasks.max_pain_task import _execute_max_pain_plan
    from tasks.pead_drift_task import _execute_pead_plan
    from tasks.sentiment_fader_task import _execute_rebalance_plan

    open_short = OpenShort(trade_id="sh-1", ticker="SPY", quantity=10, entry_price=600.0)  # reserves 6000

    # 1. Failed COVER must abort entries in both Max Pain and PEAD
    mp_portfolio = MagicMock(
        id="pf-mp", cash_balance=10000.0, positions={}, sma=10000.0, metrics=None, total_equity=10000.0
    )
    mp_portfolio.execute_trade = AsyncMock()
    mp_portfolio.save_metrics = AsyncMock()
    mp_plan = {
        "sales": [],
        "covers": [{"ticker": "SPY", "execution_price": 595.0, "reason": "Exit"}],
        "buys": [{"ticker": "QQQ", "shares": 5, "execution_price": 400.0, "target_strike": 405.0}],
        "shorts": [{"ticker": "QQQ", "shares": 5, "execution_price": 400.0, "target_strike": 395.0}],
    }
    with (
        patch("tasks.max_pain_task.execute_short_cover", new_callable=AsyncMock, return_value=None),
        patch("tasks.max_pain_task.execute_short_entry", new_callable=AsyncMock) as mp_short,
        patch("tasks.max_pain_task._record_history"),
        patch("tasks.max_pain_task.get_db_client", return_value=None),
    ):
        await _execute_max_pain_plan(
            mp_portfolio,
            MagicMock(),
            mp_plan,
            [open_short],
            {"SPY": 595.0},
            [],
            action="entry",
            today_et="2026-12-11",
            now_et=datetime(2026, 12, 11, 10, 0, tzinfo=UTC),
        )
    mp_portfolio.execute_trade.assert_not_awaited()
    mp_short.assert_not_awaited()

    pead_portfolio = MagicMock(
        id="pf-pead", cash_balance=10000.0, positions={}, sma=10000.0, metrics=None, total_equity=10000.0
    )
    pead_portfolio.execute_trade = AsyncMock()
    pead_portfolio.save_metrics = AsyncMock()
    pead_plan = {
        "sales": [],
        "covers": [{"ticker": "SPY", "execution_price": 595.0, "reason": "Trailing stop"}],
        "buys": [{"ticker": "AAPL", "shares": 5, "execution_price": 200.0, "sue_score": 3.0}],
        "shorts": [{"ticker": "BAD", "shares": 5, "execution_price": 100.0, "sue_score": -3.0}],
    }
    with (
        patch("tasks.pead_drift_task.execute_short_cover", new_callable=AsyncMock, return_value=None),
        patch("tasks.pead_drift_task.execute_short_entry", new_callable=AsyncMock) as pead_short,
    ):
        await _execute_pead_plan(MagicMock(), pead_portfolio, pead_plan, [open_short], {"SPY": 595.0})
    pead_portfolio.execute_trade.assert_not_awaited()
    pead_short.assert_not_awaited()

    # 2. Direct BUY exceeding deployable cash (10000 - 6000 = 4000) is blocked across all three tasks
    oversized_buy_mp = {
        "sales": [],
        "covers": [],
        "buys": [{"ticker": "QQQ", "shares": 11, "execution_price": 500.0, "target_strike": 505.0}],
        "shorts": [],
    }
    with (
        patch("tasks.max_pain_task._record_history"),
        patch("tasks.max_pain_task.get_db_client", return_value=None),
    ):
        await _execute_max_pain_plan(
            mp_portfolio,
            MagicMock(),
            oversized_buy_mp,
            [open_short],
            {"SPY": 600.0},
            [],
            action="entry",
            today_et="2026-12-11",
            now_et=datetime(2026, 12, 11, 10, 0, tzinfo=UTC),
        )
    mp_portfolio.execute_trade.assert_not_awaited()

    oversized_buy_pead = {
        "sales": [],
        "covers": [],
        "buys": [{"ticker": "AAPL", "shares": 25, "execution_price": 200.0, "sue_score": 3.0}],
        "shorts": [],
    }
    await _execute_pead_plan(MagicMock(), pead_portfolio, oversized_buy_pead, [open_short], {"SPY": 600.0})
    pead_portfolio.execute_trade.assert_not_awaited()

    fader_portfolio = MagicMock(
        id="pf-fader",
        cash_balance=10000.0,
        metrics=MagicMock(buying_power=10000.0, realized=10000.0, total_equity=10000.0, excess_liquidity=10000.0),
    )
    fader_portfolio.execute_trade = AsyncMock()
    fader_portfolio.save_metrics = AsyncMock()
    fader_portfolio.record_performance_snapshot = AsyncMock()
    fader_plan = {
        "sales": [],
        "covers": [],
        "buys": [{"ticker": "QQQ", "shares": 10, "execution_price": 500.0, "pv_ratio": 1.4}],
        "shorts": [],
    }
    with patch("tasks.sentiment_fader_task.get_db_client", return_value=MagicMock()):
        errs = await _execute_rebalance_plan(fader_portfolio, fader_plan, {"SPY": 600.0}, open_shorts=[open_short])
    fader_portfolio.execute_trade.assert_not_awaited()
    assert any("exceeds deployable cash" in e for e in errs)


@pytest.mark.asyncio
async def test_fader_and_max_pain_live_short_cover_dispatch():
    """Dry-run=False routes through live SHORT and COVER paths in sentiment_fader_task and max_pain_task."""
    from tasks.max_pain_task import run_max_pain_task
    from tasks.sentiment_fader_task import run_sentiment_fader_task

    open_spy = OpenShort(
        trade_id="fader-sh-1", ticker="SPY", quantity=10, entry_price=600.0, executed_at="2026-12-01T14:30:00Z"
    )
    fader_pf = MagicMock(
        id="pf-fader-live",
        owner_id="sys-sentiment-fader",
        cash_balance=10000.0,
        positions={},
        sma=10000.0,
        metrics=MagicMock(buying_power=10000.0, realized=10000.0, total_equity=10000.0, excess_liquidity=10000.0),
    )
    fader_pf.initialize = AsyncMock()
    fader_pf.save_metrics = AsyncMock()
    fader_pf.record_performance_snapshot = AsyncMock()

    with (
        patch("tasks.sentiment_fader_task.get_db_client", return_value=MagicMock()),
        patch("tasks.sentiment_fader_task.Portfolio", return_value=fader_pf),
        patch("tasks.sentiment_fader_task.load_open_shorts", return_value=[open_spy]),
        patch("tasks.sentiment_fader_task._load_recent_trade_state", new_callable=AsyncMock, return_value=({}, set())),
        patch(
            "tasks.sentiment_fader_task._gather_universe_data",
            new_callable=AsyncMock,
            return_value=(
                {"SPY": 580.0, "QQQ": 500.0},
                {
                    "SPY": {"pv_ratio": 1.40, "put_call_volume_ratio": 1.40},
                    "QQQ": {"pv_ratio": 0.50, "put_call_volume_ratio": 0.50},
                },
            ),
        ),
        patch("tasks.sentiment_fader_task.execute_short_cover", new_callable=AsyncMock, return_value="cov-f1") as f_cov,
        patch("tasks.sentiment_fader_task.execute_short_entry", new_callable=AsyncMock, return_value="sh-f1") as f_sh,
    ):
        fader_res = await run_sentiment_fader_task(dry_run=False, tickers=["SPY", "QQQ"])

    assert fader_res["status"] == "success"
    f_cov.assert_awaited_once()
    f_sh.assert_awaited_once()

    mp_pf = MagicMock(
        id="pf-mp-live",
        owner_id="sys-max-pain",
        cash_balance=10000.0,
        positions={},
        sma=10000.0,
        metrics=MagicMock(buying_power=10000.0, realized=10000.0, total_equity=10000.0, excess_liquidity=10000.0),
    )
    mp_pf.initialize = AsyncMock()
    mp_pf.save_metrics = AsyncMock()
    mp_open = OpenShort(
        trade_id="mp-sh-1", ticker="QQQ", quantity=10, entry_price=505.0, executed_at="2026-12-11T14:30:00Z"
    )
    mp_qqq_metrics = {"max_pain": 500.0, "expiration": None, "put_call_oi_ratio": 0.85}
    mp_spy_metrics = {"max_pain": 550.0, "expiration": None, "put_call_oi_ratio": 0.85}
    jev = {"is_qualified": True, "choice": "QUALIFIED", "confidence": 85.0}

    with (
        patch("tasks.max_pain_task.get_db_client", return_value=MagicMock()),
        patch("tasks.max_pain_task.Portfolio", return_value=mp_pf),
        patch("tasks.max_pain_task.load_open_shorts", return_value=[mp_open]),
        patch(
            "tasks.max_pain_task.fetch_max_pain_snapshot",
            new_callable=AsyncMock,
            side_effect=[mp_qqq_metrics, mp_spy_metrics],
        ),
        patch(
            "tasks.max_pain_task.fetch_quote_snapshot",
            return_value={"price": 495.0, "day_high": 506.0, "day_low": 495.0},
        ),
        patch("tasks.max_pain_task.fetch_current_price", side_effect=[555.0]),
        patch("tasks.max_pain_task.has_entered_today", return_value=False),
        patch("tasks.max_pain_task.evaluate_candidate_with_jev", new_callable=AsyncMock, return_value=jev),
        patch("tasks.max_pain_task.execute_short_cover", new_callable=AsyncMock, return_value="cov-m1") as mp_cov,
        patch("tasks.max_pain_task.execute_short_entry", new_callable=AsyncMock, return_value="sh-m1") as mp_sh,
        patch("tasks.max_pain_task._record_history"),
    ):
        mp_res = await run_max_pain_task(dry_run=False, action="entry", tickers=["SPY"])

    assert mp_res["status"] == "success"
    mp_cov.assert_awaited_once()
    mp_sh.assert_awaited_once()


@pytest.mark.asyncio
async def test_execute_short_entry_and_cover_use_atomic_rpcs_and_handle_races():
    """execute_short_entry and execute_short_cover use atomic Postgres RPCs, allowing negative cash and rejecting double-cover."""
    client = MagicMock()
    portfolio = MagicMock(
        id="pf-rpc-1",
        owner_id="sys-sentiment-fader",
        cash_balance=1000.0,
    )

    # 1. open_system_short rejects when deployable cash is insufficient under lock
    client.rpc.return_value.execute.return_value = MagicMock(
        data={"ok": False, "reason": "insufficient_deployable_cash", "available": 200.0, "notional": 5000.0}
    )
    rejected = await execute_short_entry(
        client,
        portfolio,
        ticker="SPY",
        quantity=10,
        price=500.0,
        skip_alpaca_mirror=True,
    )
    assert rejected is None
    assert client.rpc.call_args[0][0] == "open_system_short"

    # 2. open_system_short succeeds atomically and returns the trade_id
    client.rpc.return_value.execute.return_value = MagicMock(
        data={"ok": True, "already": False, "trade_id": "rpc-short-1", "cash_balance": 1000.0, "reserved": 500.0}
    )
    opened = await execute_short_entry(
        client,
        portfolio,
        ticker="SPY",
        quantity=1,
        price=500.0,
        skip_alpaca_mirror=True,
    )
    assert opened == "rpc-short-1"

    # 3. close_system_short settles a loss larger than cash without clamping to zero
    lot = OpenShort(trade_id="rpc-short-1", ticker="SPY", quantity=10, entry_price=100.0)
    client.rpc.return_value.execute.return_value = MagicMock(
        data={"ok": True, "already": False, "trade_id": "rpc-cover-1", "realized_pnl": -1500.0, "cash_balance": -500.0}
    )
    covered = await execute_short_cover(
        client,
        portfolio,
        open_short=lot,
        price=250.0,
        skip_alpaca_mirror=True,
    )
    assert covered == "rpc-cover-1"
    assert portfolio.cash_balance == -500.0
    assert client.rpc.call_args[0][0] == "close_system_short"

    # 4. Concurrent double-cover returns None cleanly without mutating cash
    client.rpc.return_value.execute.return_value = MagicMock(
        data={"ok": False, "reason": "already_closed", "trade_id": "rpc-short-1", "cash_balance": -500.0}
    )
    dup = await execute_short_cover(
        client,
        portfolio,
        open_short=lot,
        price=250.0,
        skip_alpaca_mirror=True,
    )
    assert dup is None
    assert portfolio.cash_balance == -500.0
