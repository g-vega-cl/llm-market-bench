"""Intraday portfolio management, position sizing, and trade execution island.

Manages the persistent paper portfolio for the live intraday homepage trader:
- Target exposure: 25% of total portfolio equity in SPY on BUY.
- Sell: 100% liquidation of SPY position back to cash.
- Hold: no position modification.
- Slippage: fixed $0.03/unit adverse to the reference price on BUY and SELL fills.
- Session gating: real executions occur strictly during regular market hours.
- Dual execution: records into Supabase ledger and mirrors to Alpaca paper account.
"""

import asyncio
import math
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from core.config import logger
from core.time_utils import EASTERN_TZ

LIVE_TRADER_OWNER_ID = "live-spy-trader"
LIVE_BTC_TRADER_OWNER_ID = "live-btc-trader"
LIVE_BTC_JEV_OWNER_ID = "live-btc-jev"
INITIAL_PORTFOLIO_CASH = 10000.0
TARGET_ALLOCATION_PCT = 0.25
LIVE_TRADER_SLIPPAGE_PER_UNIT = 0.03
MIN_FRACTIONAL_ORDER_USD = 1.0
FRACTIONAL_QTY_SCALE = 10**8


def is_crypto_ticker(ticker: str) -> bool:
    """Return True for spot crypto pair symbols like BTC/USD."""
    return "/" in (ticker or "")


def apply_execution_slippage(reference_price: float, signal: str) -> float:
    """Apply fixed adverse per-unit slippage to BUY/SELL execution prices."""
    signal_clean = (signal or "").strip().upper()
    if signal_clean not in ("BUY", "SELL") or reference_price <= 0:
        return reference_price
    slippage = Decimal(str(LIVE_TRADER_SLIPPAGE_PER_UNIT))
    reference = Decimal(str(reference_price))
    adjusted = reference + slippage if signal_clean == "BUY" else reference - slippage
    return float(max(adjusted, Decimal("0")))


def compute_intraday_trade_sizing(
    cash_balance: float,
    current_shares: int | float,
    current_price: float,
    action: str,
    target_pct: float = TARGET_ALLOCATION_PCT,
    fractional: bool = False,
) -> dict[str, Any]:
    """Calculate target trade quantity based on 25% portfolio equity cap."""
    action_clean = (action or "HOLD").strip().upper()

    if current_price <= 0:
        return {
            "signal": "HOLD",
            "shares": 0.0 if fractional else 0,
            "target_equity": cash_balance,
            "target_allocation_dollars": 0.0,
            "current_position_value": 0.0,
            "reason": f"Invalid current price (${current_price:.2f})",
        }

    held_qty: int | float = max(0.0, float(current_shares)) if fractional else max(0, int(current_shares))
    current_val = float(held_qty * current_price)
    total_equity = float(cash_balance + current_val)
    target_allocation_dollars = float(total_equity * target_pct)

    if action_clean == "BUY":
        if current_val < target_allocation_dollars:
            dollars_to_allocate = min(target_allocation_dollars - current_val, max(0.0, float(cash_balance)))
            if fractional:
                qty_to_buy = (
                    math.floor((dollars_to_allocate / current_price) * FRACTIONAL_QTY_SCALE) / FRACTIONAL_QTY_SCALE
                )
                if qty_to_buy > 0 and (qty_to_buy * current_price) >= MIN_FRACTIONAL_ORDER_USD:
                    return {
                        "signal": "BUY",
                        "shares": qty_to_buy,
                        "target_equity": total_equity,
                        "target_allocation_dollars": target_allocation_dollars,
                        "current_position_value": current_val,
                        "reason": f"Sizing up to {int(target_pct * 100)}% target equity ({qty_to_buy:.6f} units @ ${current_price:,.2f})",
                    }
                return {
                    "signal": "HOLD",
                    "shares": 0.0,
                    "target_equity": total_equity,
                    "target_allocation_dollars": target_allocation_dollars,
                    "current_position_value": current_val,
                    "reason": "Target allocation reached or gap below minimum order size",
                }
            shares_to_buy = int(dollars_to_allocate // current_price)
            if shares_to_buy > 0:
                return {
                    "signal": "BUY",
                    "shares": shares_to_buy,
                    "target_equity": total_equity,
                    "target_allocation_dollars": target_allocation_dollars,
                    "current_position_value": current_val,
                    "reason": f"Sizing up to {int(target_pct * 100)}% target equity ({shares_to_buy} shares @ ${current_price:.2f})",
                }
            return {
                "signal": "HOLD",
                "shares": 0,
                "target_equity": total_equity,
                "target_allocation_dollars": target_allocation_dollars,
                "current_position_value": current_val,
                "reason": "Target 25% allocation reached or insufficient cash for 1 share",
            }
        return {
            "signal": "HOLD",
            "shares": 0.0 if fractional else 0,
            "target_equity": total_equity,
            "target_allocation_dollars": target_allocation_dollars,
            "current_position_value": current_val,
            "reason": f"Holding value (${current_val:.2f}) is already at or above {int(target_pct * 100)}% target (${target_allocation_dollars:.2f})",
        }

    if action_clean == "SELL":
        if held_qty > 0:
            sell_qty: int | float = round(float(held_qty), 8) if fractional else int(held_qty)
            unit_label = f"{sell_qty:.6f} units" if fractional else f"{sell_qty} shares"
            return {
                "signal": "SELL",
                "shares": sell_qty,
                "target_equity": total_equity,
                "target_allocation_dollars": 0.0,
                "current_position_value": current_val,
                "reason": f"Liquidating 100% position ({unit_label} @ ${current_price:.2f})",
            }
        return {
            "signal": "HOLD",
            "shares": 0.0 if fractional else 0,
            "target_equity": total_equity,
            "target_allocation_dollars": 0.0,
            "current_position_value": 0.0,
            "reason": "No position currently held to sell",
        }

    return {
        "signal": "HOLD",
        "shares": 0.0 if fractional else 0,
        "target_equity": total_equity,
        "target_allocation_dollars": target_allocation_dollars,
        "current_position_value": current_val,
        "reason": "Hold stance maintained",
    }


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


def _broker_position_note(broker: Any, ticker: str, quantity: int | float, signal: str) -> str | None:
    """Flag a SELL the broker cannot cover, without changing what gets submitted.

    Uses `try_get_alpaca_position`, which distinguishes "flat" from "could not
    ask": a failed position read must never be recorded as evidence.
    """
    if broker is None or signal.upper() != "SELL":
        return None
    probe = getattr(broker, "try_get_alpaca_position", None)
    if probe is None:
        return None
    try:
        raw = probe(ticker)
        broker_qty = None if raw is None else float(raw)
    except Exception:
        return None
    if broker_qty is None or broker_qty >= quantity:
        return None
    return f"BROKER_POSITION_MISMATCH (ledger {quantity}, broker {broker_qty:g})"


def _write_trade_columns(sb_client: Any, trade_id: str, payload: dict) -> bool:
    """Best-effort row update; never raises (the ledger is already committed)."""
    try:
        sb_client.table("trades").update(payload).eq("id", trade_id).execute()
        return True
    except Exception:
        logger.exception(f"Could not write {sorted(payload)} on trade {trade_id}")
        return False


async def _mirror_to_alpaca(
    sb_client: Any,
    broker: Any,
    trade_id: str | None,
    ticker: str,
    quantity: int | float,
    signal: str,
    owner_id: str,
) -> tuple[str | None, str | None]:
    """Mirror a ledger trade to Alpaca purely for external audit evidence.

    The ledger is already committed — this never raises and never alters it.
    Returns (alpaca_order_id, alpaca_status) so the caller can report the mirror
    outcome. Passes ``guard_sells=False``: the point of the mirror is to show the
    order was actually sent, so a broker rejection is the record we want.
    """
    if not trade_id:
        return None, None

    position_note = await asyncio.to_thread(_broker_position_note, broker, ticker, quantity, signal)

    if broker is None:
        _write_trade_columns(sb_client, trade_id, {"alpaca_status": "DISABLED"})
        logger.warning(f"Alpaca broker not wired; trade {trade_id} recorded as DISABLED")
        return None, "DISABLED"

    try:
        result = await broker.submit_market_order(
            trade_id=trade_id,
            ticker=ticker,
            quantity=quantity,
            signal=signal,
            agent_id=owner_id,
            guard_sells=False,
        )
    except Exception:
        logger.exception(f"Alpaca mirror raised for {signal} {quantity} {ticker}")
        return None, "ERROR"

    status = (result or {}).get("status") or "ERROR"
    order_id = (result or {}).get("order_id")

    if status == "DISABLED":
        # Broker object exists but has no client (missing keys / ALPACA_ENABLED off):
        # it returned before touching the trade row, so record it here.
        _write_trade_columns(sb_client, trade_id, {"alpaca_status": "DISABLED"})

    if (result or {}).get("persisted") is False:
        # The broker's own row write failed; retry once so an accepted order is
        # never left invisible to reconciliation. `alpaca_submitted_at` is part
        # of the payload: the reconciler filters on it, so a SUBMITTED row
        # without it could never advance to a terminal state.
        payload = {"alpaca_status": status, "alpaca_submitted_at": datetime.now(UTC).isoformat()}
        if order_id:
            payload["alpaca_order_id"] = str(order_id)
        if not _write_trade_columns(sb_client, trade_id, payload):
            status = "ERROR"

    if position_note and status not in ("ERROR", "REJECTED"):
        _write_trade_columns(sb_client, trade_id, {"alpaca_note": position_note})

    return (str(order_id) if order_id else None), status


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
) -> dict[str, Any]:
    """Execute intraday portfolio turn with 25% target allocation rules."""
    use_fractional = is_crypto_ticker(ticker) if fractional is None else fractional
    portfolio = get_or_create_live_trader_portfolio(sb_client, owner_id=owner_id)
    portfolio_id = str(portfolio.get("id", "live-trader-portfolio-id"))

    raw_cash = portfolio.get("cash_balance")
    try:
        cash_balance = float(raw_cash) if raw_cash is not None else INITIAL_PORTFOLIO_CASH
    except (TypeError, ValueError):
        cash_balance = INITIAL_PORTFOLIO_CASH

    position_record = get_live_trader_position(sb_client, portfolio_id=portfolio_id, ticker=ticker)

    raw_shares = position_record.get("quantity")
    try:
        current_shares: int | float = (
            float(raw_shares)
            if (raw_shares is not None and use_fractional)
            else (int(float(raw_shares)) if raw_shares is not None else (0.0 if use_fractional else 0))
        )
    except (TypeError, ValueError):
        current_shares = 0.0 if use_fractional else 0

    raw_basis = position_record.get("average_cost_basis")
    try:
        cost_basis = float(raw_basis) if raw_basis is not None else 0.0
    except (TypeError, ValueError):
        cost_basis = 0.0

    # 1. Off-hours gate
    if not is_market_open:
        pos_val = current_shares * current_price if current_price > 0 else current_shares * cost_basis
        total_equity = cash_balance + pos_val
        return {
            "status": "MARKET_CLOSED",
            "owner_id": owner_id,
            "portfolio_id": portfolio_id,
            "signal": "HOLD",
            "shares": 0,
            "price": current_price,
            "cash_balance": cash_balance,
            "total_equity": total_equity,
            "position_shares": current_shares,
            "position_cost_basis": cost_basis,
            "position_market_value": pos_val,
            "unrealized_pnl": (current_price - cost_basis) * current_shares
            if current_shares > 0 and current_price > 0
            else 0.0,
            "realized_pnl": 0.0,
            "order_id": None,
            "alpaca_status": None,
            "trade_id": None,
        }

    # 2. Invalid price guard
    if current_price <= 0:
        pos_val = current_shares * cost_basis
        return {
            "status": "INVALID_PRICE",
            "owner_id": owner_id,
            "portfolio_id": portfolio_id,
            "signal": "HOLD",
            "shares": 0,
            "price": current_price,
            "cash_balance": cash_balance,
            "total_equity": cash_balance + pos_val,
            "position_shares": current_shares,
            "position_cost_basis": cost_basis,
            "position_market_value": pos_val,
            "unrealized_pnl": 0.0,
            "realized_pnl": 0.0,
            "order_id": None,
            "alpaca_status": None,
            "trade_id": None,
        }

    # 3. Compute sizing
    sizing = compute_intraday_trade_sizing(
        cash_balance=cash_balance,
        current_shares=current_shares,
        current_price=current_price,
        action=action,
        target_pct=target_pct,
        fractional=use_fractional,
    )

    trade_signal = sizing["signal"]
    shares = sizing["shares"]
    execution_price = current_price
    trade_id = None
    order_id = None
    alpaca_status: str | None = None
    realized_pnl = 0.0

    today_str = datetime.now(EASTERN_TZ).date().isoformat()

    # 4. Handle BUY / SELL atomically via execute_portfolio_trade RPC
    if trade_signal in ("BUY", "SELL") and shares > 0:
        execution_price = apply_execution_slippage(current_price, trade_signal)
        idem_key = str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"intraday:{portfolio_id}:{ticker}:{trade_signal}:{shares}:{datetime.now(UTC).strftime('%Y%m%dT%H%M')}",
            )
        )
        rpc_res = sb_client.rpc(
            "execute_portfolio_trade",
            {
                "p_portfolio_id": portfolio_id,
                "p_ticker": ticker,
                "p_signal": trade_signal,
                "p_quantity": shares,
                "p_price": execution_price,
                "p_reason": thought,
                "p_reasoning_trace": reasoning_trace,
                "p_reasoning_source": "live_intraday",
                "p_idempotency_key": idem_key,
                "p_mark_prices": {ticker: current_price},
            },
        ).execute()
        rpc_payload = rpc_res.data[0] if isinstance(rpc_res.data, list) and rpc_res.data else (rpc_res.data or {})
        if isinstance(rpc_payload, dict) and rpc_payload:
            trade_id = str(rpc_payload.get("trade_id")) if rpc_payload.get("trade_id") is not None else None
            if rpc_payload.get("cash_balance") is not None:
                cash_balance = float(rpc_payload["cash_balance"])
            if rpc_payload.get("position_quantity") is not None:
                current_shares = (
                    float(rpc_payload["position_quantity"])
                    if use_fractional
                    else int(float(rpc_payload["position_quantity"]))
                )
            elif trade_signal == "SELL":
                current_shares = 0.0 if use_fractional else 0
            if rpc_payload.get("position_avg_cost") is not None:
                cost_basis = float(rpc_payload["position_avg_cost"])
            elif trade_signal == "SELL":
                cost_basis = 0.0
            if rpc_payload.get("realized_pnl") is not None:
                realized_pnl = float(rpc_payload["realized_pnl"])
        order_id, alpaca_status = await _mirror_to_alpaca(
            sb_client, alpaca_broker, trade_id, ticker, shares, trade_signal, owner_id
        )

    # 6. Mark to market & persist portfolio metrics

    pos_market_val = current_shares * current_price
    total_equity = cash_balance + pos_market_val
    unrealized_pnl = (current_price - cost_basis) * current_shares if current_shares > 0 else 0.0

    sb_client.table("portfolios").update(
        {
            "cash_balance": cash_balance,
            "total_equity": total_equity,
            "buying_power": cash_balance,
            "excess_liquidity": cash_balance,
            "last_updated_at": datetime.now(UTC).isoformat(),
        }
    ).eq("id", portfolio_id).execute()

    # Upsert daily performance snapshot so leaderboard immediately displays today's equity
    try:
        sb_client.table("portfolio_performance").upsert(
            {
                "portfolio_id": portfolio_id,
                "total_equity": total_equity,
                "cash_balance": cash_balance,
                "buying_power": cash_balance,
                "sma": cash_balance,
                "date": today_str,
            },
            on_conflict="portfolio_id,date",
        ).execute()
    except Exception:
        logger.exception("Failed to upsert portfolio_performance snapshot for live trader")

    status = "EXECUTED" if (trade_signal in ("BUY", "SELL") and shares > 0) else "NO_OP"

    return {
        "status": status,
        "owner_id": owner_id,
        "portfolio_id": portfolio_id,
        "signal": trade_signal,
        "shares": shares,
        "price": execution_price,
        "cash_balance": cash_balance,
        "total_equity": total_equity,
        "position_shares": current_shares,
        "position_cost_basis": cost_basis,
        "position_market_value": pos_market_val,
        "unrealized_pnl": unrealized_pnl,
        "realized_pnl": realized_pnl,
        "order_id": order_id,
        "alpaca_status": alpaca_status,
        "trade_id": trade_id,
    }
