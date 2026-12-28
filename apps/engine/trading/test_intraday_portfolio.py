"""Unit tests for intraday portfolio sizing, execution, and persistence."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from trading.intraday_portfolio import (
    LIVE_TRADER_OWNER_ID,
    apply_execution_slippage,
    compute_intraday_trade_sizing,
    execute_intraday_portfolio_turn,
)


def test_compute_trade_sizing_empty_portfolio_buy():
    """Empty portfolio with $10,000 cash buys up to 20% target equity ($2,000)."""
    # 20% of 10,000 is 2,000. Price is 500.0 -> 4 shares.
    result = compute_intraday_trade_sizing(
        cash_balance=10000.0,
        current_shares=0,
        current_price=500.0,
        action="BUY",
        target_pct=0.20,
    )
    assert result["signal"] == "BUY"
    assert result["shares"] == 4
    assert result["target_allocation_dollars"] == 2000.0


def test_compute_trade_sizing_already_at_target_buy():
    """Portfolio already holding a long position does not buy more."""
    # 4 shares @ 500 = $2,000. Cash = $8,000. Total equity = $10,000.
    result = compute_intraday_trade_sizing(
        cash_balance=8000.0,
        current_shares=4,
        current_price=500.0,
        action="BUY",
        target_pct=0.20,
    )
    assert result["signal"] == "HOLD"
    assert result["shares"] == 0
    assert "Already long" in result["reason"]


def test_compute_trade_sizing_partial_fill_buy():
    """Portfolio already holding 10% long treats repeated BUY as HOLD (no top-ups)."""
    # 2 shares @ 500 = $1,000. Cash = $9,000. Total equity = $10,000.
    result = compute_intraday_trade_sizing(
        cash_balance=9000.0,
        current_shares=2,
        current_price=500.0,
        action="BUY",
        target_pct=0.20,
    )
    assert result["signal"] == "HOLD"
    assert result["shares"] == 0
    assert "Already long" in result["reason"]


@pytest.mark.asyncio
async def test_execute_buy_while_already_long_below_target_is_noop():
    """BUY while already holding a smaller fractional BTC long does not top up."""
    mock_sb, mocks = _build_sb_client(cash=8000.0, shares=0.04)
    broker = _broker({"status": "SUBMITTED", "order_id": "should-not-run"})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="BUY",
        current_price=48000.0,  # Position value = $1,920, well below 25% of $9,920 ($2,480)
        is_market_open=True,
        alpaca_broker=broker,
        ticker="BTC/USD",
        owner_id="live-btc-trader",
        fractional=True,
    )

    assert summary["status"] == "NO_OP"
    assert summary["signal"] == "HOLD"
    assert summary["shares"] == 0.0
    assert summary["position_shares"] == pytest.approx(0.04)
    mocks["rpc"].assert_not_called()
    broker.submit_market_order.assert_not_awaited()


def test_compute_trade_sizing_sell_liquidates_all():
    """SELL signal liquidates 100% of current shares."""
    result = compute_intraday_trade_sizing(
        cash_balance=8000.0,
        current_shares=4,
        current_price=505.0,
        action="SELL",
        target_pct=0.20,
    )
    assert result["signal"] == "SELL"
    assert result["shares"] == 4


def test_compute_trade_sizing_sell_with_zero_shares():
    """SELL signal with 0 shares is a no-op HOLD."""
    result = compute_intraday_trade_sizing(
        cash_balance=10000.0,
        current_shares=0,
        current_price=505.0,
        action="SELL",
        target_pct=0.20,
    )
    assert result["signal"] == "HOLD"
    assert result["shares"] == 0


def test_compute_trade_sizing_hold_signal():
    """HOLD signal never buys or sells."""
    result = compute_intraday_trade_sizing(
        cash_balance=8000.0,
        current_shares=4,
        current_price=500.0,
        action="HOLD",
        target_pct=0.20,
    )
    assert result["signal"] == "HOLD"
    assert result["shares"] == 0


def test_compute_trade_sizing_invalid_price():
    """Price <= 0 produces a HOLD."""
    result = compute_intraday_trade_sizing(
        cash_balance=10000.0,
        current_shares=0,
        current_price=0.0,
        action="BUY",
        target_pct=0.20,
    )
    assert result["signal"] == "HOLD"
    assert result["shares"] == 0


def test_apply_execution_slippage_is_adverse_three_cents():
    """BUY pays 3 cents more per unit and SELL receives 3 cents less."""
    assert apply_execution_slippage(500.0, "BUY") == 500.03
    assert apply_execution_slippage(500.0, "SELL") == 499.97
    assert apply_execution_slippage(49382.203, "BUY") == 49382.233
    assert apply_execution_slippage(49382.203, "SELL") == 49382.173
    assert apply_execution_slippage(500.0, "HOLD") == 500.0


def test_compute_trade_sizing_defaults_to_25_pct_target():
    """Default sizing targets 25% of equity, not 20%."""
    result = compute_intraday_trade_sizing(
        cash_balance=10000.0,
        current_shares=0,
        current_price=500.0,
        action="BUY",
    )
    assert result["signal"] == "BUY"
    assert result["target_allocation_dollars"] == 2500.0
    assert result["shares"] == 5


# ---------------------------------------------------------------------------
# Execution turn — ledger first, Alpaca mirror reported honestly
# ---------------------------------------------------------------------------


def _build_sb_client(cash: float = 10000.0, shares: int | None = None):
    """Mocked Supabase client with table routing for a single portfolio turn."""
    mock_port_table = MagicMock()
    mock_port_table.select.return_value.eq.return_value.execute.return_value = MagicMock(
        data=[{"id": "port-123", "owner_id": LIVE_TRADER_OWNER_ID, "cash_balance": cash, "total_equity": cash}]
    )

    mock_pos_table = MagicMock()
    position_rows = [{"quantity": shares, "average_cost_basis": 500.0}] if shares else []
    mock_pos_table.select.return_value.eq.return_value.eq.return_value.execute.return_value = MagicMock(
        data=position_rows
    )

    mock_trades_table = MagicMock()
    mock_trades_table.insert.return_value.execute.return_value = MagicMock(data=[{"id": "trade-abc-1"}])

    mock_sb = MagicMock()
    mock_sb.table.side_effect = lambda name: {
        "portfolios": mock_port_table,
        "portfolio_positions": mock_pos_table,
        "trades": mock_trades_table,
    }.get(name, MagicMock())

    def _rpc_router(fn_name: str, params: dict):
        assert fn_name == "execute_portfolio_trade"
        raw_qty = params["p_quantity"]
        qty = float(raw_qty) if isinstance(raw_qty, float) else int(raw_qty)
        price = float(params["p_price"])
        sig = params["p_signal"]
        if sig == "BUY":
            new_cash = cash - qty * price
            cur_shares = shares or 0
            new_shares = cur_shares + qty
            avg_cost = price
            realized = None
        else:
            new_cash = cash + qty * price
            new_shares = 0
            avg_cost = 0.0
            realized = (price - 500.0) * qty
        res = MagicMock()
        res.execute.return_value = MagicMock(
            data={
                "trade_id": "trade-abc-1",
                "cash_balance": new_cash,
                "position_quantity": new_shares,
                "position_avg_cost": avg_cost,
                "realized_pnl": realized,
            }
        )
        return res

    mock_sb.rpc.side_effect = _rpc_router

    return mock_sb, {"trades": mock_trades_table, "positions": mock_pos_table, "rpc": mock_sb.rpc}


def _broker(result: dict | None = None):
    broker = MagicMock()
    broker.submit_market_order = AsyncMock(return_value=result or {"status": "SUBMITTED", "order_id": "alpaca-1"})
    return broker


@pytest.mark.asyncio
async def test_execute_intraday_portfolio_turn_market_closed():
    """Off-hours turn does not mutate positions or submit orders."""
    mock_sb, _ = _build_sb_client()
    broker = _broker()

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="BUY",
        current_price=500.0,
        is_market_open=False,
        alpaca_broker=broker,
    )

    assert summary["status"] == "MARKET_CLOSED"
    assert summary["signal"] == "HOLD"
    assert summary["alpaca_status"] is None
    broker.submit_market_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_execute_intraday_portfolio_turn_buy_success():
    """Market open BUY executes in the DB and mirrors to Alpaca."""
    mock_sb, mocks = _build_sb_client()
    broker = _broker({"status": "SUBMITTED", "order_id": "alpaca-buy-999"})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="BUY",
        current_price=500.0,
        is_market_open=True,
        thought="RSI oversold rebound",
        alpaca_broker=broker,
    )

    assert summary["status"] == "EXECUTED"
    assert summary["signal"] == "BUY"
    assert summary["shares"] == 5
    assert summary["price"] == 500.03
    assert summary["cash_balance"] == 7499.85
    assert summary["total_equity"] == 9999.85
    assert summary["order_id"] == "alpaca-buy-999"
    assert summary["alpaca_status"] == "SUBMITTED"
    assert mock_sb.rpc.called
    rpc_fn, rpc_params = mock_sb.rpc.call_args[0]
    assert rpc_fn == "execute_portfolio_trade"
    assert rpc_params["p_price"] == 500.03
    assert rpc_params["p_mark_prices"] == {"SPY": 500.0}
    assert rpc_params["p_reasoning_trace"] == ""
    assert rpc_params["p_idempotency_key"]

    kwargs = broker.submit_market_order.await_args.kwargs
    assert kwargs["signal"] == "BUY"
    assert kwargs["quantity"] == 5
    assert kwargs["ticker"] == "SPY"
    assert kwargs["agent_id"] == LIVE_TRADER_OWNER_ID
    assert kwargs["guard_sells"] is False


@pytest.mark.asyncio
async def test_buy_mirror_error_keeps_ledger_trade():
    """A rejected Alpaca order leaves the ledger intact but is recorded as ERROR."""
    mock_sb, _ = _build_sb_client()
    broker = _broker({"status": "ERROR", "order_id": None})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="BUY",
        current_price=500.0,
        is_market_open=True,
        alpaca_broker=broker,
    )

    assert summary["status"] == "EXECUTED"
    assert summary["cash_balance"] == 7499.85
    assert summary["order_id"] is None
    assert summary["alpaca_status"] == "ERROR"


@pytest.mark.asyncio
async def test_sell_is_attempted_without_broker_position_guard():
    """SELL mirrors the full ledger quantity even when the broker holds nothing."""
    mock_sb, _ = _build_sb_client(cash=8000.0, shares=2)
    broker = _broker({"status": "SUBMITTED", "order_id": "alpaca-sell-1"})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="SELL",
        current_price=500.0,
        is_market_open=True,
        alpaca_broker=broker,
    )

    assert summary["status"] == "EXECUTED"
    assert summary["signal"] == "SELL"
    assert summary["shares"] == 2
    assert summary["price"] == 499.97
    assert summary["cash_balance"] == 8999.94
    assert summary["realized_pnl"] == pytest.approx(-0.06, abs=1e-9)
    assert summary["alpaca_status"] == "SUBMITTED"
    rpc_params = mock_sb.rpc.call_args[0][1]
    assert rpc_params["p_price"] == 499.97
    assert rpc_params["p_mark_prices"] == {"SPY": 500.0}

    kwargs = broker.submit_market_order.await_args.kwargs
    assert kwargs["signal"] == "SELL"
    assert kwargs["quantity"] == 2
    assert kwargs["guard_sells"] is False


@pytest.mark.asyncio
async def test_sell_records_broker_position_mismatch():
    """A SELL larger than the broker holding is mirrored, but the divergence is stamped."""
    mock_sb, mocks = _build_sb_client(cash=8000.0, shares=2)
    broker = _broker({"status": "SUBMITTED", "order_id": "alpaca-sell-2"})
    broker.try_get_alpaca_position.return_value = 1.0

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="SELL",
        current_price=500.0,
        is_market_open=True,
        alpaca_broker=broker,
    )

    assert summary["status"] == "EXECUTED"
    notes = [call.args[0].get("alpaca_note") for call in mocks["trades"].update.call_args_list if call.args]
    assert any(note and "BROKER_POSITION_MISMATCH" in note for note in notes)


@pytest.mark.asyncio
async def test_missing_broker_records_disabled_mirror():
    """With no broker wired, the trade row records that mirroring was disabled."""
    mock_sb, mocks = _build_sb_client()

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="BUY",
        current_price=500.0,
        is_market_open=True,
        alpaca_broker=None,
    )

    assert summary["status"] == "EXECUTED"
    assert summary["alpaca_status"] == "DISABLED"
    update_payload = mocks["trades"].update.call_args[0][0]
    assert update_payload["alpaca_status"] == "DISABLED"
    mocks["trades"].update.return_value.eq.assert_called_once_with("id", "trade-abc-1")


@pytest.mark.asyncio
async def test_broker_without_client_records_disabled_mirror():
    """A broker whose Alpaca client is absent (missing keys) still stamps DISABLED."""
    mock_sb, mocks = _build_sb_client()
    broker = _broker({"status": "DISABLED", "order_id": None})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="BUY",
        current_price=500.0,
        is_market_open=True,
        alpaca_broker=broker,
    )

    assert summary["status"] == "EXECUTED"
    assert summary["alpaca_status"] == "DISABLED"
    update_payload = mocks["trades"].update.call_args[0][0]
    assert update_payload["alpaca_status"] == "DISABLED"


@pytest.mark.asyncio
async def test_retry_after_failed_row_write_records_submitted_at():
    """A retried mirror write must carry alpaca_submitted_at, or the row can never reconcile."""
    mock_sb, mocks = _build_sb_client()
    broker = _broker({"status": "SUBMITTED", "order_id": "alpaca-9", "persisted": False})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="BUY",
        current_price=500.0,
        is_market_open=True,
        alpaca_broker=broker,
    )

    assert summary["status"] == "EXECUTED"
    assert summary["alpaca_status"] == "SUBMITTED"

    retries = [
        call.args[0]
        for call in mocks["trades"].update.call_args_list
        if call.args and call.args[0].get("alpaca_status") == "SUBMITTED" and "alpaca_order_id" in call.args[0]
    ]
    assert retries, "the failed write was never retried"
    assert retries[0]["alpaca_order_id"] == "alpaca-9"
    assert retries[0]["alpaca_submitted_at"], "retried SUBMITTED row has no submission timestamp"


@pytest.mark.asyncio
async def test_unknown_broker_position_is_not_recorded_as_mismatch():
    """A failed position read must leave the row unflagged instead of claiming a 0-share book."""
    mock_sb, mocks = _build_sb_client(cash=8000.0, shares=2)
    broker = _broker({"status": "SUBMITTED", "order_id": "alpaca-sell-3"})
    broker.try_get_alpaca_position.return_value = None

    await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="SELL",
        current_price=500.0,
        is_market_open=True,
        alpaca_broker=broker,
    )

    notes = [call.args[0].get("alpaca_note") for call in mocks["trades"].update.call_args_list if call.args]
    assert not any(notes), f"unexpected mismatch note from an unreadable position: {notes}"


def test_compute_trade_sizing_fractional_btc_buy_and_sell():
    """Fractional sizing allocates 20% equity in BTC instead of rounding to 0."""
    buy = compute_intraday_trade_sizing(
        cash_balance=10000.0,
        current_shares=0.0,
        current_price=50000.0,
        action="BUY",
        target_pct=0.20,
        fractional=True,
    )
    assert buy["signal"] == "BUY"
    assert buy["shares"] == pytest.approx(0.04, rel=1e-6)

    sell = compute_intraday_trade_sizing(
        cash_balance=8000.0,
        current_shares=0.04,
        current_price=51000.0,
        action="SELL",
        target_pct=0.20,
        fractional=True,
    )
    assert sell["signal"] == "SELL"
    assert sell["shares"] == pytest.approx(0.04, rel=1e-6)


@pytest.mark.asyncio
async def test_execute_intraday_portfolio_turn_fractional_btc():
    """BTC/USD turn executes fractional NUMERIC quantity and preserves float position."""
    mock_sb, mocks = _build_sb_client(cash=10000.0, shares=None)
    broker = _broker({"status": "SUBMITTED", "order_id": "alpaca-btc-1"})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="BUY",
        current_price=50000.0,
        is_market_open=True,
        alpaca_broker=broker,
        ticker="BTC/USD",
        owner_id="live-btc-trader",
        fractional=True,
    )

    assert summary["status"] == "EXECUTED"
    assert summary["shares"] == pytest.approx(0.05, rel=1e-6)
    assert summary["price"] == pytest.approx(50000.03, rel=1e-9)
    assert summary["cash_balance"] == pytest.approx(7499.9985, rel=1e-9)
    assert summary["position_shares"] == pytest.approx(0.05, rel=1e-6)
    rpc_args = mocks["rpc"].call_args[0][1]
    assert rpc_args["p_ticker"] == "BTC/USD"
    assert rpc_args["p_price"] == pytest.approx(50000.03, rel=1e-9)
    assert rpc_args["p_mark_prices"] == {"BTC/USD": 50000.0}
    assert rpc_args["p_quantity"] == pytest.approx(0.05, rel=1e-6)
    broker.submit_market_order.assert_awaited_once()
