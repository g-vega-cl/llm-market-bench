"""Intraday portfolio management, position sizing, and trade execution island.

Manages the persistent paper portfolio for the live intraday homepage traders:
- Target exposure: +/-25% of total portfolio equity in SPY or BTC/USD.
- BUY: auto-covers any open short, then sizes up to 25% long.
- SELL: 100% liquidation of open long position back to cash.
- SHORT: auto-flattens any open long, then sizes up to 25% short.
- COVER: 100% close of open short lots, settling realized P&L into cash.
- Hold: no position modification.
- Slippage: fixed $0.03/unit adverse to the reference price on BUY/COVER and SELL/SHORT fills.
- Session gating: real executions occur strictly during regular market hours (24/7 for crypto).
- Dual execution: records into Supabase ledger and mirrors SPY trades (and BTC spot BUY/SELL)
  to Alpaca paper; BTC shorts record NO_MIRROR because Alpaca paper does not short spot crypto.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from core.config import logger
from core.time_utils import EASTERN_TZ
from trading.intraday_portfolio_legs import (
    LIVE_TRADER_SLIPPAGE_PER_UNIT,
    apply_execution_slippage,
    build_position_snapshot,
    execute_cover_short_legs,
    execute_long_rpc_leg,
    execute_open_short_leg,
    get_live_trader_open_shorts,
    is_crypto_ticker,
    mirror_to_alpaca,
    summarize_open_shorts,
)

LIVE_TRADER_OWNER_ID = "live-spy-trader"
LIVE_BTC_TRADER_OWNER_ID = "live-btc-trader"
LIVE_BTC_JEV_OWNER_ID = "live-btc-jev"
INITIAL_PORTFOLIO_CASH = 10000.0
TARGET_ALLOCATION_PCT = 0.25
MIN_FRACTIONAL_ORDER_USD = 1.0
FRACTIONAL_QTY_SCALE = 10**8

_mirror_to_alpaca = mirror_to_alpaca

__all__ = [
    "FRACTIONAL_QTY_SCALE",
    "INITIAL_PORTFOLIO_CASH",
    "LIVE_BTC_JEV_OWNER_ID",
    "LIVE_BTC_TRADER_OWNER_ID",
    "LIVE_TRADER_OWNER_ID",
    "LIVE_TRADER_SLIPPAGE_PER_UNIT",
    "MIN_FRACTIONAL_ORDER_USD",
    "TARGET_ALLOCATION_PCT",
    "_mirror_to_alpaca",
    "apply_execution_slippage",
    "compute_intraday_trade_sizing",
    "execute_intraday_portfolio_turn",
    "get_live_trader_open_shorts",
    "get_live_trader_position",
    "get_or_create_live_trader_portfolio",
    "is_crypto_ticker",
    "summarize_open_shorts",
]


def _size_units_for_dollars(dollars: float, current_price: float, fractional: bool) -> int | float:
    """Convert a positive dollar budget into integer shares or 8-decimal fractional units."""
    if dollars <= 0 or current_price <= 0:
        return 0.0 if fractional else 0
    if fractional:
        qty = math.floor((dollars / current_price) * FRACTIONAL_QTY_SCALE) / FRACTIONAL_QTY_SCALE
        return qty if qty > 0 and (qty * current_price) >= MIN_FRACTIONAL_ORDER_USD else 0.0
    return int(dollars // current_price)


def _sizing_result(
    signal: str,
    shares: int | float,
    target_equity: float,
    target_dollars: float,
    current_val: float,
    reason: str,
) -> dict[str, Any]:
    return {
        "signal": signal,
        "shares": shares,
        "target_equity": target_equity,
        "target_allocation_dollars": target_dollars,
        "current_position_value": current_val,
        "reason": reason,
    }


def compute_intraday_trade_sizing(
    cash_balance: float,
    current_shares: int | float,
    current_price: float,
    action: str,
    target_pct: float = TARGET_ALLOCATION_PCT,
    fractional: bool = False,
    *,
    short_shares: int | float = 0,
    short_entry_price: float = 0.0,
) -> dict[str, Any]:
    """Calculate target trade quantity based on +/-25% portfolio equity cap."""
    action_clean = (action or "HOLD").strip().upper()
    zero_qty: int | float = 0.0 if fractional else 0

    if current_price <= 0:
        return _sizing_result("HOLD", zero_qty, cash_balance, 0.0, 0.0, f"Invalid current price (${current_price:.2f})")

    held_qty: int | float = max(0.0, float(current_shares)) if fractional else max(0, int(current_shares))
    short_qty: int | float = max(0.0, float(short_shares)) if fractional else max(0, int(short_shares))
    current_val = float(held_qty * current_price)
    short_val = float(short_qty * current_price)
    short_unrealized = (
        float((short_entry_price - current_price) * short_qty) if short_qty > 0 and short_entry_price > 0 else 0.0
    )
    total_equity = float(cash_balance + current_val + short_unrealized)
    target_dollars = max(0.0, float(total_equity * target_pct))
    pct_label = int(target_pct * 100)

    if action_clean == "BUY":
        if short_qty > 0:
            qty = _size_units_for_dollars(min(target_dollars, max(0.0, total_equity)), current_price, fractional)
            return _sizing_result(
                "BUY",
                qty,
                total_equity,
                target_dollars,
                short_val,
                f"Auto-covering short and sizing up to {pct_label}% long",
            )
        if held_qty > 0:
            unit_label = f"{held_qty:.6f} units" if fractional else f"{held_qty} shares"
            return _sizing_result(
                "HOLD",
                zero_qty,
                total_equity,
                target_dollars,
                current_val,
                f"Already long ({unit_label}, ${current_val:.2f}); no top-ups while positioned",
            )
        budget = min(target_dollars, max(0.0, float(cash_balance)))
        qty = _size_units_for_dollars(budget, current_price, fractional)
        if qty > 0:
            unit_label = f"{qty:.6f} units" if fractional else f"{qty} shares"
            return _sizing_result(
                "BUY",
                qty,
                total_equity,
                target_dollars,
                current_val,
                f"Sizing up to {pct_label}% target equity ({unit_label} @ ${current_price:,.2f})",
            )
        reason = "Order size below minimum fractional order size" if fractional else "Insufficient cash for 1 share"
        return _sizing_result("HOLD", zero_qty, total_equity, target_dollars, current_val, reason)

    if action_clean == "SELL":
        if held_qty > 0:
            sell_qty: int | float = round(float(held_qty), 8) if fractional else int(held_qty)
            unit_label = f"{sell_qty:.6f} units" if fractional else f"{sell_qty} shares"
            return _sizing_result(
                "SELL",
                sell_qty,
                total_equity,
                0.0,
                current_val,
                f"Liquidating 100% position ({unit_label} @ ${current_price:.2f})",
            )
        return _sizing_result("HOLD", zero_qty, total_equity, 0.0, 0.0, "No position currently held to sell")

    if action_clean == "SHORT":
        if held_qty > 0:
            qty = _size_units_for_dollars(min(target_dollars, max(0.0, total_equity)), current_price, fractional)
            return _sizing_result(
                "SHORT",
                qty,
                total_equity,
                target_dollars,
                current_val,
                f"Auto-flattening long and sizing up to {pct_label}% short",
            )
        if short_qty > 0:
            unit_label = f"{short_qty:.6f} units" if fractional else f"{short_qty} shares"
            return _sizing_result(
                "HOLD",
                zero_qty,
                total_equity,
                target_dollars,
                short_val,
                f"Already short ({unit_label}, ${short_val:.2f}); no top-ups while positioned",
            )
        budget = min(target_dollars, max(0.0, float(cash_balance)))
        qty = _size_units_for_dollars(budget, current_price, fractional)
        if qty > 0:
            unit_label = f"{qty:.6f} units" if fractional else f"{qty} shares"
            return _sizing_result(
                "SHORT",
                qty,
                total_equity,
                target_dollars,
                short_val,
                f"Sizing short up to {pct_label}% target equity ({unit_label} @ ${current_price:,.2f})",
            )
        return _sizing_result(
            "HOLD",
            zero_qty,
            total_equity,
            target_dollars,
            short_val,
            "Order size below minimum fractional order size" if fractional else "Insufficient cash for 1 share",
        )

    if action_clean == "COVER":
        if short_qty > 0:
            cover_qty: int | float = round(float(short_qty), 8) if fractional else int(short_qty)
            unit_label = f"{cover_qty:.6f} units" if fractional else f"{cover_qty} shares"
            return _sizing_result(
                "COVER",
                cover_qty,
                total_equity,
                0.0,
                short_val,
                f"Covering 100% short position ({unit_label} @ ${current_price:.2f})",
            )
        return _sizing_result("HOLD", zero_qty, total_equity, 0.0, 0.0, "No short position currently held to cover")

    return _sizing_result(
        "HOLD",
        zero_qty,
        total_equity,
        target_dollars,
        current_val if held_qty > 0 else short_val,
        "Hold stance maintained",
    )


def get_or_create_live_trader_portfolio(
    sb_client: Any,
    owner_id: str = LIVE_TRADER_OWNER_ID,
) -> dict[str, Any]:
    """Retrieve existing portfolio record or seed new row with initial cash."""
    try:
        res = sb_client.table("portfolios").select("*").eq("owner_id", owner_id).execute()
        data = res.data if isinstance(getattr(res, "data", None), list) else []
        if data and isinstance(data[0], dict):
            return data[0]
    except Exception:
        logger.exception("Error checking portfolios table for live trader")

    init_row = {
        "owner_id": owner_id,
        "cash_balance": INITIAL_PORTFOLIO_CASH,
        "total_equity": INITIAL_PORTFOLIO_CASH,
        "buying_power": INITIAL_PORTFOLIO_CASH,
        "excess_liquidity": INITIAL_PORTFOLIO_CASH,
        "maintenance_margin": 0.0,
        "realized": INITIAL_PORTFOLIO_CASH,
        "sma": INITIAL_PORTFOLIO_CASH,
    }
    if str(owner_id or "").strip().lower().startswith("swarm-"):
        init_row["cohort"] = "swarm"
    try:
        insert_res = sb_client.table("portfolios").insert(init_row).execute()
        if (
            insert_res
            and isinstance(getattr(insert_res, "data", None), list)
            and insert_res.data
            and isinstance(insert_res.data[0], dict)
        ):
            return insert_res.data[0]
    except Exception:
        logger.exception("Error inserting initial live trader portfolio")

    return init_row


def get_live_trader_position(
    sb_client: Any,
    portfolio_id: str,
    ticker: str = "SPY",
) -> dict[str, Any]:
    """Fetch current position for ticker from portfolio_positions."""
    try:
        res = (
            sb_client.table("portfolio_positions")
            .select("*")
            .eq("portfolio_id", portfolio_id)
            .eq("ticker", ticker)
            .execute()
        )
        data = res.data if isinstance(getattr(res, "data", None), list) else []
        if data and isinstance(data[0], dict):
            return data[0]
    except Exception:
        logger.exception("Error querying live trader position")

    return {"portfolio_id": portfolio_id, "ticker": ticker, "quantity": 0, "average_cost_basis": 0.0}


def _turn_response(
    *,
    status: str,
    owner_id: str,
    portfolio_id: str,
    signal: str,
    shares: int | float,
    price: float,
    cash_balance: float,
    snap: dict[str, Any],
    realized_pnl: float = 0.0,
    order_id: str | None = None,
    alpaca_status: str | None = None,
    trade_id: str | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "owner_id": owner_id,
        "portfolio_id": portfolio_id,
        "signal": signal,
        "shares": shares,
        "price": price,
        "cash_balance": cash_balance,
        "total_equity": snap["total_equity"],
        "position_side": snap["position_side"],
        "position_shares": snap["position_shares"],
        "position_cost_basis": snap["position_cost_basis"],
        "position_market_value": snap["position_market_value"],
        "unrealized_pnl": snap["unrealized_pnl"],
        "realized_pnl": realized_pnl,
        "order_id": order_id,
        "alpaca_status": alpaca_status,
        "trade_id": trade_id,
    }


def _parse_portfolio_state(
    sb_client: Any,
    owner_id: str,
    ticker: str,
    use_fractional: bool,
) -> tuple[str, float, int | float, float, list[Any]]:
    """Load portfolio id, cash balance, long quantity/basis, and open short lots."""
    portfolio = get_or_create_live_trader_portfolio(sb_client, owner_id=owner_id)
    portfolio_id = str(portfolio.get("id", "live-trader-portfolio-id"))

    try:
        raw_cash = portfolio.get("cash_balance")
        cash_balance = float(raw_cash) if raw_cash is not None else INITIAL_PORTFOLIO_CASH
    except (TypeError, ValueError):
        cash_balance = INITIAL_PORTFOLIO_CASH

    position_record = get_live_trader_position(sb_client, portfolio_id=portfolio_id, ticker=ticker)
    try:
        raw_shares = position_record.get("quantity")
        current_shares: int | float = (
            float(raw_shares)
            if (raw_shares is not None and use_fractional)
            else (int(float(raw_shares)) if raw_shares is not None else (0.0 if use_fractional else 0))
        )
    except (TypeError, ValueError):
        current_shares = 0.0 if use_fractional else 0

    try:
        raw_basis = position_record.get("average_cost_basis")
        cost_basis = float(raw_basis) if raw_basis is not None else 0.0
    except (TypeError, ValueError):
        cost_basis = 0.0

    open_shorts = get_live_trader_open_shorts(sb_client, portfolio_id=portfolio_id, ticker=ticker, fail_closed=True)
    return portfolio_id, cash_balance, current_shares, cost_basis, open_shorts


def _apply_long_leg_to_state(state: dict[str, Any], leg: dict[str, Any], signal: str, qty: int | float) -> None:
    state["executed_any"] = True
    state["trade_signal"] = signal
    state["shares"] = qty
    state["execution_price"] = leg["execution_price"]
    state["trade_id"] = leg["trade_id"]
    state["order_id"] = leg["order_id"]
    state["alpaca_status"] = leg["alpaca_status"]
    state["realized_pnl"] += leg["realized_pnl"]
    if leg["cash_balance"] is not None:
        state["cash_balance"] = leg["cash_balance"]
    if leg["position_shares"] is not None:
        state["current_shares"] = leg["position_shares"]
    if leg["position_avg_cost"] is not None:
        state["cost_basis"] = leg["position_avg_cost"]


def _apply_cover_leg_to_state(state: dict[str, Any], cover: dict[str, Any], use_fractional: bool) -> None:
    state["open_shorts"] = cover["remaining_shorts"]
    state["cash_balance"] = cover["cash_balance"]
    state["realized_pnl"] += cover["realized_pnl"]
    if cover["any_closed"]:
        state["executed_any"] = True
        state["trade_signal"] = "COVER"
        state["shares"] = round(cover["covered_qty"], 8) if use_fractional else int(round(cover["covered_qty"]))
        state["execution_price"] = cover["execution_price"]
        state["trade_id"] = cover["trade_id"]
        state["order_id"] = cover["order_id"]
        state["alpaca_status"] = cover["alpaca_status"]


async def _auto_flatten_opposite_leg(
    state: dict[str, Any],
    *,
    sb_client: Any,
    alpaca_broker: Any,
    portfolio_id: str,
    owner_id: str,
    ticker: str,
    action_clean: str,
    current_price: float,
    thought: str,
    reasoning_trace: str,
    use_fractional: bool,
    reasoning_source: str = "live_intraday",
    skip_alpaca_mirror: bool = False,
) -> bool:
    """Close opposite exposure before flipping; return True if new entry must abort."""
    if action_clean == "SHORT" and state["current_shares"] > 0:
        sell_qty: int | float = (
            round(float(state["current_shares"]), 8) if use_fractional else int(state["current_shares"])
        )
        flat = await execute_long_rpc_leg(
            sb_client=sb_client,
            alpaca_broker=alpaca_broker,
            portfolio_id=portfolio_id,
            owner_id=owner_id,
            ticker=ticker,
            signal="SELL",
            shares=sell_qty,
            current_price=current_price,
            thought=thought,
            reasoning_trace=reasoning_trace,
            use_fractional=use_fractional,
            reasoning_source=reasoning_source,
            skip_alpaca_mirror=skip_alpaca_mirror,
        )
        if not flat.get("ok"):
            logger.error("Auto-flatten SELL returned invalid payload for %s %s; aborting SHORT", owner_id, ticker)
            return True
        _apply_long_leg_to_state(state, flat, "SELL", sell_qty)
        return state["current_shares"] > 0

    if action_clean == "BUY" and state["open_shorts"]:
        cover = await execute_cover_short_legs(
            sb_client=sb_client,
            alpaca_broker=alpaca_broker,
            portfolio_id=portfolio_id,
            owner_id=owner_id,
            ticker=ticker,
            open_shorts=state["open_shorts"],
            cash_balance=state["cash_balance"],
            current_price=current_price,
            thought=thought,
            reasoning_trace=reasoning_trace,
            reasoning_source=reasoning_source,
            skip_alpaca_mirror=skip_alpaca_mirror,
        )
        _apply_cover_leg_to_state(state, cover, use_fractional)
        return not cover["all_closed"]

    return False


async def _execute_primary_leg(
    state: dict[str, Any],
    *,
    sb_client: Any,
    alpaca_broker: Any,
    portfolio_id: str,
    owner_id: str,
    ticker: str,
    action_clean: str,
    current_price: float,
    target_pct: float,
    thought: str,
    reasoning_trace: str,
    use_fractional: bool,
    reasoning_source: str = "live_intraday",
    skip_alpaca_mirror: bool = False,
) -> None:
    short_qty, short_avg_entry, _, _ = summarize_open_shorts(
        state["open_shorts"], current_price, fractional=use_fractional
    )
    sizing = compute_intraday_trade_sizing(
        cash_balance=state["cash_balance"],
        current_shares=state["current_shares"],
        current_price=current_price,
        action=action_clean,
        target_pct=target_pct,
        fractional=use_fractional,
        short_shares=short_qty,
        short_entry_price=short_avg_entry,
    )
    planned_signal, planned_shares = sizing["signal"], sizing["shares"]

    if planned_signal in ("BUY", "SELL") and planned_shares > 0:
        leg = await execute_long_rpc_leg(
            sb_client=sb_client,
            alpaca_broker=alpaca_broker,
            portfolio_id=portfolio_id,
            owner_id=owner_id,
            ticker=ticker,
            signal=planned_signal,
            shares=planned_shares,
            current_price=current_price,
            thought=thought,
            reasoning_trace=reasoning_trace,
            use_fractional=use_fractional,
            reasoning_source=reasoning_source,
            skip_alpaca_mirror=skip_alpaca_mirror,
        )
        _apply_long_leg_to_state(state, leg, planned_signal, planned_shares)
    elif planned_signal == "SHORT" and planned_shares > 0:
        short_leg = await execute_open_short_leg(
            sb_client=sb_client,
            alpaca_broker=alpaca_broker,
            portfolio_id=portfolio_id,
            owner_id=owner_id,
            ticker=ticker,
            shares=planned_shares,
            current_price=current_price,
            thought=thought,
            reasoning_trace=reasoning_trace,
            reasoning_source=reasoning_source,
            skip_alpaca_mirror=skip_alpaca_mirror,
        )
        if short_leg.get("ok"):
            state["executed_any"] = True
            state["trade_signal"] = "SHORT"
            state["shares"] = planned_shares
            state["execution_price"] = short_leg["execution_price"]
            state["trade_id"] = short_leg["trade_id"]
            state["order_id"] = short_leg["order_id"]
            state["alpaca_status"] = short_leg["alpaca_status"]
            state["open_shorts"].append(short_leg["open_short"])
    elif planned_signal == "COVER" and state["open_shorts"]:
        cover_leg = await execute_cover_short_legs(
            sb_client=sb_client,
            alpaca_broker=alpaca_broker,
            portfolio_id=portfolio_id,
            owner_id=owner_id,
            ticker=ticker,
            open_shorts=state["open_shorts"],
            cash_balance=state["cash_balance"],
            current_price=current_price,
            thought=thought,
            reasoning_trace=reasoning_trace,
            reasoning_source=reasoning_source,
            skip_alpaca_mirror=skip_alpaca_mirror,
        )
        _apply_cover_leg_to_state(state, cover_leg, use_fractional)


async def execute_intraday_portfolio_turn(
    sb_client: Any,
    action: str,
    current_price: float,
    is_market_open: bool,
    thought: str = "",
    reasoning_trace: str = "",
    alpaca_broker: Any = None,
    ticker: str = "SPY",
    owner_id: str = LIVE_TRADER_OWNER_ID,
    target_pct: float = TARGET_ALLOCATION_PCT,
    fractional: bool | None = None,
    reasoning_source: str = "live_intraday",
    skip_alpaca_mirror: bool = False,
) -> dict[str, Any]:
    """Execute intraday portfolio turn with +/-25% target allocation and auto-flip rules."""
    use_fractional = is_crypto_ticker(ticker) if fractional is None else fractional
    try:
        portfolio_id, cash_balance, current_shares, cost_basis, open_shorts = _parse_portfolio_state(
            sb_client, owner_id, ticker, use_fractional
        )
    except Exception:
        logger.exception("Aborting intraday portfolio turn for %s %s: could not read open shorts", owner_id, ticker)
        return {
            "status": "ERROR",
            "owner_id": owner_id,
            "portfolio_id": None,
            "signal": "HOLD",
            "shares": 0,
            "price": current_price,
            "cash_balance": INITIAL_PORTFOLIO_CASH,
            "total_equity": INITIAL_PORTFOLIO_CASH,
            "position_side": "FLAT",
            "position_shares": 0.0 if use_fractional else 0,
            "position_cost_basis": 0.0,
            "position_market_value": 0.0,
            "unrealized_pnl": 0.0,
            "realized_pnl": 0.0,
            "order_id": None,
            "alpaca_status": None,
            "trade_id": None,
        }

    if not is_market_open or current_price <= 0:
        snap = build_position_snapshot(
            cash_balance=cash_balance,
            long_shares=current_shares,
            long_cost_basis=cost_basis,
            open_shorts=open_shorts,
            current_price=current_price if current_price > 0 else 0.0,
            fractional=use_fractional,
        )
        return _turn_response(
            status="MARKET_CLOSED" if not is_market_open else "INVALID_PRICE",
            owner_id=owner_id,
            portfolio_id=portfolio_id,
            signal="HOLD",
            shares=0,
            price=current_price,
            cash_balance=cash_balance,
            snap=snap,
        )

    action_clean = (action or "HOLD").strip().upper()
    state: dict[str, Any] = {
        "cash_balance": cash_balance,
        "current_shares": current_shares,
        "cost_basis": cost_basis,
        "open_shorts": open_shorts,
        "executed_any": False,
        "trade_signal": "HOLD",
        "shares": 0.0 if use_fractional else 0,
        "execution_price": current_price,
        "trade_id": None,
        "order_id": None,
        "alpaca_status": None,
        "realized_pnl": 0.0,
    }

    abort_entry = await _auto_flatten_opposite_leg(
        state,
        sb_client=sb_client,
        alpaca_broker=alpaca_broker,
        portfolio_id=portfolio_id,
        owner_id=owner_id,
        ticker=ticker,
        action_clean=action_clean,
        current_price=current_price,
        thought=thought,
        reasoning_trace=reasoning_trace,
        use_fractional=use_fractional,
        reasoning_source=reasoning_source,
        skip_alpaca_mirror=skip_alpaca_mirror,
    )
    if not abort_entry:
        await _execute_primary_leg(
            state,
            sb_client=sb_client,
            alpaca_broker=alpaca_broker,
            portfolio_id=portfolio_id,
            owner_id=owner_id,
            ticker=ticker,
            action_clean=action_clean,
            current_price=current_price,
            target_pct=target_pct,
            thought=thought,
            reasoning_trace=reasoning_trace,
            use_fractional=use_fractional,
            reasoning_source=reasoning_source,
            skip_alpaca_mirror=skip_alpaca_mirror,
        )

    today_str = datetime.now(EASTERN_TZ).date().isoformat()
    snap = build_position_snapshot(
        cash_balance=state["cash_balance"],
        long_shares=state["current_shares"],
        long_cost_basis=state["cost_basis"],
        open_shorts=state["open_shorts"],
        current_price=current_price,
        fractional=use_fractional,
    )
    cash_only = max(0.0, state["cash_balance"])

    sb_client.table("portfolios").update(
        {
            "cash_balance": state["cash_balance"],
            "total_equity": snap["total_equity"],
            "buying_power": cash_only,
            "excess_liquidity": cash_only + snap["short_unrealized"],
            "last_updated_at": datetime.now(UTC).isoformat(),
        }
    ).eq("id", portfolio_id).execute()

    try:
        sb_client.table("portfolio_performance").upsert(
            {
                "portfolio_id": portfolio_id,
                "total_equity": snap["total_equity"],
                "cash_balance": state["cash_balance"],
                "buying_power": cash_only,
                "sma": cash_only,
                "date": today_str,
            },
            on_conflict="portfolio_id,date",
        ).execute()
    except Exception:
        logger.exception("Failed to upsert portfolio_performance snapshot for live trader")

    return _turn_response(
        status="EXECUTED" if state["executed_any"] else "NO_OP",
        owner_id=owner_id,
        portfolio_id=portfolio_id,
        signal=state["trade_signal"],
        shares=state["shares"],
        price=state["execution_price"],
        cash_balance=state["cash_balance"],
        snap=snap,
        realized_pnl=state["realized_pnl"],
        order_id=state["order_id"],
        alpaca_status=state["alpaca_status"],
        trade_id=state["trade_id"],
    )
