"""Unit tests for intraday SHORT/COVER sizing, slippage, auto-flatten flips, and BTC NO_MIRROR."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from trading.intraday_portfolio import (
    LIVE_TRADER_OWNER_ID,
    apply_execution_slippage,
    compute_intraday_trade_sizing,
    execute_intraday_portfolio_turn,
)


def _broker(result: dict | None = None):
    broker = MagicMock()
    broker.submit_market_order = AsyncMock(return_value=result or {"status": "SUBMITTED", "order_id": "alpaca-1"})
    return broker


def test_apply_execution_slippage_handles_short_and_cover():
    """SHORT sells 3 cents lower and COVER buys 3 cents higher."""
    assert apply_execution_slippage(500.0, "SHORT") == 499.97
    assert apply_execution_slippage(500.0, "COVER") == 500.03
    assert apply_execution_slippage(100000.0, "SHORT") == 99999.97
    assert apply_execution_slippage(100000.0, "COVER") == 100000.03


def test_compute_trade_sizing_short_and_cover_spy_and_btc():
    """SHORT targets 25% equity (integer SPY / fractional BTC); COVER closes 100%."""
    spy_short = compute_intraday_trade_sizing(
        cash_balance=10000.0,
        current_shares=0,
        current_price=500.0,
        action="SHORT",
    )
    assert spy_short["signal"] == "SHORT"
    assert spy_short["shares"] == 5

    # Already at 25% short -> HOLD
    spy_at_cap = compute_intraday_trade_sizing(
        cash_balance=10000.0,
        current_shares=0,
        current_price=500.0,
        action="SHORT",
        short_shares=5,
        short_entry_price=500.0,
    )
    assert spy_at_cap["signal"] == "HOLD"
    assert spy_at_cap["shares"] == 0

    # Fractional BTC short
    btc_short = compute_intraday_trade_sizing(
        cash_balance=10000.0,
        current_shares=0.0,
        current_price=100000.0,
        action="SHORT",
        fractional=True,
    )
    assert btc_short["signal"] == "SHORT"
    assert btc_short["shares"] == pytest.approx(0.025, rel=1e-6)

    # COVER liquidates 100% of open short
    btc_cover = compute_intraday_trade_sizing(
        cash_balance=10000.0,
        current_shares=0.0,
        current_price=98000.0,
        action="COVER",
        fractional=True,
        short_shares=0.025,
        short_entry_price=100000.0,
    )
    assert btc_cover["signal"] == "COVER"
    assert btc_cover["shares"] == pytest.approx(0.025, rel=1e-6)

    # COVER when flat -> HOLD
    flat_cover = compute_intraday_trade_sizing(
        cash_balance=10000.0,
        current_shares=0,
        current_price=500.0,
        action="COVER",
    )
    assert flat_cover["signal"] == "HOLD"
    assert flat_cover["shares"] == 0


def _build_short_capable_sb_client(
    *,
    cash: float = 10000.0,
    long_shares: int | float = 0,
    long_avg_cost: float = 500.0,
    open_short_rows: list[dict] | None = None,
    fail_close_short: bool = False,
):
    """Stateful fake Supabase client supporting long RPCs + open/close_system_short RPCs."""
    state = {
        "cash": float(cash),
        "long_shares": long_shares,
        "long_avg_cost": float(long_avg_cost) if long_shares else 0.0,
        "short_rows": list(open_short_rows or []),
        "rpc_calls": [],
    }

    mock_port_table = MagicMock()
    mock_port_table.select.return_value.eq.return_value.execute.side_effect = lambda: MagicMock(
        data=[
            {
                "id": "port-123",
                "owner_id": LIVE_TRADER_OWNER_ID,
                "cash_balance": state["cash"],
                "total_equity": state["cash"],
            }
        ]
    )

    mock_pos_table = MagicMock()
    mock_pos_table.select.return_value.eq.return_value.eq.return_value.execute.side_effect = lambda: MagicMock(
        data=(
            [{"quantity": state["long_shares"], "average_cost_basis": state["long_avg_cost"]}]
            if state["long_shares"] > 0
            else []
        )
    )

    mock_trades_table = MagicMock()
    q = mock_trades_table.select.return_value.eq.return_value.in_.return_value.order.return_value
    q.order.return_value.range.return_value.execute.side_effect = lambda: MagicMock(data=list(state["short_rows"]))

    mock_sb = MagicMock()
    mock_sb.table.side_effect = lambda name: {
        "portfolios": mock_port_table,
        "portfolio_positions": mock_pos_table,
        "trades": mock_trades_table,
    }.get(name, MagicMock())

    def _rpc_router(fn_name: str, params: dict):
        state["rpc_calls"].append((fn_name, dict(params)))
        res = MagicMock()
        if fn_name == "execute_portfolio_trade":
            qty = float(params["p_quantity"])
            price = float(params["p_price"])
            sig = params["p_signal"]
            if sig == "BUY":
                state["cash"] -= qty * price
                state["long_shares"] += qty
                state["long_avg_cost"] = price
                realized = None
            else:
                realized = (price - state["long_avg_cost"]) * qty
                state["cash"] += qty * price
                state["long_shares"] = 0
                state["long_avg_cost"] = 0.0
            res.execute.return_value = MagicMock(
                data={
                    "trade_id": f"long-{sig.lower()}-1",
                    "cash_balance": state["cash"],
                    "position_quantity": state["long_shares"],
                    "position_avg_cost": state["long_avg_cost"],
                    "realized_pnl": realized,
                }
            )
            return res

        if fn_name == "open_system_short":
            qty = float(params["p_quantity"])
            price = float(params["p_price"])
            tid = str(params["p_trade_id"])
            state["short_rows"].append(
                {
                    "id": tid,
                    "ticker": params["p_ticker"],
                    "signal": "SHORT",
                    "quantity": qty,
                    "price": price,
                    "realized_pnl": None,
                    "executed_at": params["p_executed_at"],
                }
            )
            res.execute.return_value = MagicMock(
                data={
                    "ok": True,
                    "already": False,
                    "trade_id": tid,
                    "cash_balance": state["cash"],
                    "reserved": qty * price,
                }
            )
            return res

        if fn_name == "close_system_short":
            if fail_close_short:
                res.execute.return_value = MagicMock(data={"ok": False, "reason": "already_closed"})
                return res
            target_id = str(params["p_short_trade_id"])
            cover_id = str(params["p_cover_trade_id"])
            price = float(params["p_price"])
            short_row = next(r for r in state["short_rows"] if str(r["id"]) == target_id)
            pnl = (float(short_row["price"]) - price) * float(short_row["quantity"])
            short_row["realized_pnl"] = pnl
            state["cash"] += pnl
            state["short_rows"].append(
                {
                    "id": cover_id,
                    "ticker": params["p_ticker"],
                    "signal": "COVER",
                    "quantity": short_row["quantity"],
                    "price": price,
                    "realized_pnl": pnl,
                    "executed_at": params["p_executed_at"],
                }
            )
            res.execute.return_value = MagicMock(
                data={
                    "ok": True,
                    "already": False,
                    "trade_id": cover_id,
                    "realized_pnl": pnl,
                    "cash_balance": state["cash"],
                }
            )
            return res

        raise AssertionError(f"Unexpected RPC {fn_name}")

    mock_sb.rpc.side_effect = _rpc_router
    return mock_sb, state


@pytest.mark.asyncio
async def test_execute_spy_short_mirrors_to_alpaca_and_tracks_short_mtm():
    """SPY SHORT opens via open_system_short, mirrors to Alpaca, and marks negative position_shares."""
    mock_sb, state = _build_short_capable_sb_client(cash=10000.0)
    broker = _broker({"status": "SUBMITTED", "order_id": "alpaca-short-1"})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="SHORT",
        current_price=500.0,
        is_market_open=True,
        thought="Breakdown below VWAP",
        reasoning_trace="Detailed short trace",
        alpaca_broker=broker,
        ticker="SPY",
    )

    assert summary["status"] == "EXECUTED"
    assert summary["signal"] == "SHORT"
    assert summary["shares"] == 5
    assert summary["price"] == 499.97
    assert summary["position_side"] == "SHORT"
    assert summary["position_shares"] == -5
    assert summary["position_cost_basis"] == pytest.approx(499.97)
    # Unrealized PnL right after fill = (499.97 - 500.0) * 5 = -0.15
    assert summary["unrealized_pnl"] == pytest.approx(-0.15)
    assert summary["total_equity"] == pytest.approx(9999.85)
    assert summary["alpaca_status"] == "SUBMITTED"
    assert summary["order_id"] == "alpaca-short-1"

    assert [name for name, _ in state["rpc_calls"]] == ["open_system_short"]
    assert state["rpc_calls"][0][1]["p_reasoning_trace"] == "Detailed short trace"
    assert state["rpc_calls"][0][1]["p_alpaca_status"] is None
    assert broker.submit_market_order.await_args.kwargs["signal"] == "SHORT"


@pytest.mark.asyncio
async def test_execute_btc_short_and_cover_are_fractional_and_no_mirror():
    """BTC/USD SHORT and COVER use fractional NUMERIC quantities and NO_MIRROR without calling Alpaca."""
    mock_sb, state = _build_short_capable_sb_client(cash=10000.0)
    broker = _broker({"status": "SUBMITTED", "order_id": "should-not-be-called"})

    short_summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="SHORT",
        current_price=100000.0,
        is_market_open=True,
        thought="BTC rejection",
        alpaca_broker=broker,
        ticker="BTC/USD",
        owner_id="live-btc-trader",
        fractional=True,
    )

    assert short_summary["status"] == "EXECUTED"
    assert short_summary["signal"] == "SHORT"
    assert short_summary["shares"] == pytest.approx(0.025, rel=1e-6)
    assert short_summary["position_side"] == "SHORT"
    assert short_summary["position_shares"] == pytest.approx(-0.025, rel=1e-6)
    assert short_summary["alpaca_status"] == "NO_MIRROR"
    assert short_summary["order_id"] is None
    assert state["rpc_calls"][0][1]["p_alpaca_status"] == "NO_MIRROR"
    broker.submit_market_order.assert_not_awaited()

    cover_summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="COVER",
        current_price=96000.0,
        is_market_open=True,
        thought="Taking short profit",
        alpaca_broker=broker,
        ticker="BTC/USD",
        owner_id="live-btc-trader",
        fractional=True,
    )

    assert cover_summary["status"] == "EXECUTED"
    assert cover_summary["signal"] == "COVER"
    assert cover_summary["position_side"] == "FLAT"
    assert cover_summary["position_shares"] == 0.0
    # Entry 99999.97, Cover 96000.03 -> profit 3999.94 * 0.025 = 99.9985
    assert cover_summary["realized_pnl"] == pytest.approx((99999.97 - 96000.03) * 0.025, rel=1e-6)
    assert cover_summary["cash_balance"] == pytest.approx(10000.0 + cover_summary["realized_pnl"], rel=1e-6)
    assert cover_summary["alpaca_status"] == "NO_MIRROR"
    broker.submit_market_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_execute_short_while_long_auto_flattens_then_shorts_in_one_turn():
    """SHORT while holding a long liquidates the long via SELL then opens a 25% short."""
    mock_sb, state = _build_short_capable_sb_client(cash=7500.0, long_shares=5, long_avg_cost=500.0)
    broker = _broker({"status": "SUBMITTED", "order_id": "alpaca-leg"})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="SHORT",
        current_price=510.0,
        is_market_open=True,
        thought="Bearish reversal flip",
        alpaca_broker=broker,
        ticker="SPY",
    )

    assert summary["status"] == "EXECUTED"
    assert summary["signal"] == "SHORT"
    assert summary["position_side"] == "SHORT"
    assert summary["position_shares"] == -4  # Equity ~10049.85 -> 25% = 2512.46 / 510 = 4 shares
    assert summary["realized_pnl"] == pytest.approx((509.97 - 500.0) * 5, rel=1e-6)
    assert [name for name, _ in state["rpc_calls"]] == ["execute_portfolio_trade", "open_system_short"]
    assert state["rpc_calls"][0][1]["p_signal"] == "SELL"
    assert broker.submit_market_order.await_count == 2
    signals = [call.kwargs["signal"] for call in broker.submit_market_order.await_args_list]
    assert signals == ["SELL", "SHORT"]


@pytest.mark.asyncio
async def test_execute_buy_while_short_auto_covers_then_buys_in_one_turn():
    """BUY while holding a short covers 100% of the short then buys up to 25% long."""
    mock_sb, state = _build_short_capable_sb_client(
        cash=10000.0,
        open_short_rows=[
            {
                "id": "s-1",
                "ticker": "SPY",
                "signal": "SHORT",
                "quantity": 5,
                "price": 500.0,
                "realized_pnl": None,
                "executed_at": "2026-12-27T14:30:00Z",
            }
        ],
    )
    broker = _broker({"status": "SUBMITTED", "order_id": "alpaca-leg"})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="BUY",
        current_price=490.0,
        is_market_open=True,
        thought="Bullish reversal flip",
        alpaca_broker=broker,
        ticker="SPY",
    )

    assert summary["status"] == "EXECUTED"
    assert summary["signal"] == "BUY"
    assert summary["position_side"] == "LONG"
    assert summary["position_shares"] == 5
    assert summary["realized_pnl"] == pytest.approx((500.0 - 490.03) * 5, rel=1e-6)
    assert [name for name, _ in state["rpc_calls"]] == ["close_system_short", "execute_portfolio_trade"]
    assert state["rpc_calls"][1][1]["p_signal"] == "BUY"
    signals = [call.kwargs["signal"] for call in broker.submit_market_order.await_args_list]
    assert signals == ["COVER", "BUY"]


@pytest.mark.asyncio
async def test_execute_buy_while_short_aborts_long_if_cover_fails():
    """If auto-cover fails, BUY must not open a simultaneous long leg."""
    mock_sb, state = _build_short_capable_sb_client(
        cash=10000.0,
        open_short_rows=[
            {
                "id": "s-1",
                "ticker": "SPY",
                "signal": "SHORT",
                "quantity": 5,
                "price": 500.0,
                "realized_pnl": None,
                "executed_at": "2026-12-27T14:30:00Z",
            }
        ],
        fail_close_short=True,
    )
    broker = _broker({"status": "SUBMITTED", "order_id": "alpaca-leg"})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="BUY",
        current_price=490.0,
        is_market_open=True,
        alpaca_broker=broker,
        ticker="SPY",
    )

    assert summary["status"] == "NO_OP"
    assert summary["position_side"] == "SHORT"
    assert summary["position_shares"] == -5
    assert [name for name, _ in state["rpc_calls"]] == ["close_system_short"]
    broker.submit_market_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_execute_turn_fails_closed_when_open_shorts_query_errors():
    """Transient DB errors reading open shorts must abort the turn without trading or overwriting MTM."""
    mock_sb, state = _build_short_capable_sb_client(cash=10000.0)
    trades_tbl = mock_sb.table("trades")
    q = trades_tbl.select.return_value.eq.return_value.in_.return_value.order.return_value
    q.order.return_value.range.return_value.execute.side_effect = RuntimeError("502 Bad Gateway")
    broker = _broker({"status": "SUBMITTED", "order_id": "should-not-run"})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="BUY",
        current_price=500.0,
        is_market_open=True,
        alpaca_broker=broker,
        ticker="SPY",
    )

    assert summary["status"] == "ERROR"
    assert summary["signal"] == "HOLD"
    assert state["rpc_calls"] == []
    mock_sb.table("portfolios").update.assert_not_called()
    broker.submit_market_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_execute_short_while_long_aborts_if_flatten_rpc_returns_empty_payload():
    """If auto-flatten SELL returns an empty/malformed payload, SHORT must not open a simultaneous leg."""
    mock_sb, state = _build_short_capable_sb_client(cash=7500.0, long_shares=5, long_avg_cost=500.0)

    def _empty_sell_rpc(fn_name: str, params: dict):
        state["rpc_calls"].append((fn_name, dict(params)))
        res = MagicMock()
        res.execute.return_value = MagicMock(data={})
        return res

    mock_sb.rpc.side_effect = _empty_sell_rpc
    broker = _broker({"status": "SUBMITTED", "order_id": "should-not-run"})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="SHORT",
        current_price=510.0,
        is_market_open=True,
        alpaca_broker=broker,
        ticker="SPY",
    )

    assert summary["status"] == "NO_OP"
    assert summary["position_side"] == "LONG"
    assert summary["position_shares"] == 5
    assert [name for name, _ in state["rpc_calls"]] == ["execute_portfolio_trade"]
    broker.submit_market_order.assert_not_awaited()


def test_compute_trade_sizing_short_while_already_short_below_cap_holds():
    """SHORT while already holding a smaller short position returns HOLD (no drift top-up)."""
    spy_partial_short = compute_intraday_trade_sizing(
        cash_balance=10000.0,
        current_shares=0,
        current_price=500.0,
        action="SHORT",
        short_shares=2,  # $1,000 short, well below 25% ($2,500)
        short_entry_price=500.0,
    )
    assert spy_partial_short["signal"] == "HOLD"
    assert spy_partial_short["shares"] == 0
    assert "Already short" in spy_partial_short["reason"]

    # Reproduces live-btc-jev dust top-up: BTC drops from $49,055 to $48,620
    btc_drift_short = compute_intraday_trade_sizing(
        cash_balance=10013.26,
        current_shares=0.0,
        current_price=48620.62,
        action="SHORT",
        fractional=True,
        short_shares=0.05103051,
        short_entry_price=49055.21,
    )
    assert btc_drift_short["signal"] == "HOLD"
    assert btc_drift_short["shares"] == 0.0
    assert "Already short" in btc_drift_short["reason"]


@pytest.mark.asyncio
async def test_execute_short_while_already_short_after_price_drop_is_noop():
    """Repeated SHORT on live-btc-jev after BTC drops emits NO_OP with zero RPC or Alpaca calls."""
    mock_sb, state = _build_short_capable_sb_client(
        cash=10013.26,
        open_short_rows=[
            {
                "id": "s-btc-jev-1",
                "ticker": "BTC/USD",
                "signal": "SHORT",
                "quantity": 0.05103051,
                "price": 49055.21,
                "realized_pnl": None,
                "executed_at": "2026-12-28T01:22:53Z",
            }
        ],
    )
    broker = _broker({"status": "SUBMITTED", "order_id": "should-not-run"})

    summary = await execute_intraday_portfolio_turn(
        sb_client=mock_sb,
        action="SHORT",
        current_price=48620.62,
        is_market_open=True,
        alpaca_broker=broker,
        ticker="BTC/USD",
        owner_id="live-btc-jev",
        fractional=True,
    )

    assert summary["status"] == "NO_OP"
    assert summary["signal"] == "HOLD"
    assert summary["shares"] == 0.0
    assert summary["position_side"] == "SHORT"
    assert summary["position_shares"] == pytest.approx(-0.05103051)
    assert state["rpc_calls"] == []
    broker.submit_market_order.assert_not_awaited()
