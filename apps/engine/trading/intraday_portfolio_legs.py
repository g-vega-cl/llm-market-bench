"""Atomic RPC leg executors, short-position snapshots, and Alpaca mirroring for live intraday traders."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from core.config import logger
from execution.system_shorts import OpenShort, load_open_shorts

LIVE_TRADER_SLIPPAGE_PER_UNIT = 0.03


def is_crypto_ticker(ticker: str) -> bool:
    """Return True for spot crypto pair symbols like BTC/USD."""
    return "/" in (ticker or "")


def apply_execution_slippage(reference_price: float, signal: str) -> float:
    """Apply fixed adverse per-unit slippage to BUY/COVER (+$0.03) and SELL/SHORT (-$0.03)."""
    signal_clean = (signal or "").strip().upper()
    if signal_clean not in ("BUY", "SELL", "SHORT", "COVER") or reference_price <= 0:
        return reference_price
    slippage = Decimal(str(LIVE_TRADER_SLIPPAGE_PER_UNIT))
    reference = Decimal(str(reference_price))
    adjusted = reference + slippage if signal_clean in ("BUY", "COVER") else reference - slippage
    return float(max(adjusted, Decimal("0")))


def get_live_trader_open_shorts(
    sb_client: Any,
    portfolio_id: str,
    ticker: str = "SPY",
    *,
    fail_closed: bool = False,
) -> list[OpenShort]:
    """Fetch open FIFO SHORT lots for ticker from the trades ledger.

    When ``fail_closed=True`` (execution and MTM writes), propagate read errors so a
    transient DB failure aborts the turn rather than opening a simultaneous opposite leg
    or overwriting MTM equity without open-short P&L.
    """
    target = (ticker or "").upper().strip()
    try:
        return [s for s in load_open_shorts(sb_client, portfolio_id) if s.ticker == target]
    except Exception:
        logger.exception("Error querying live trader open shorts for %s", target)
        if fail_closed:
            raise
        return []


def summarize_open_shorts(
    open_shorts: list[OpenShort],
    current_price: float,
    *,
    fractional: bool,
) -> tuple[int | float, float, float, float]:
    """Return (short_qty, avg_entry_price, gross_market_value, unrealized_pnl)."""
    if not open_shorts:
        return (0.0 if fractional else 0), 0.0, 0.0, 0.0
    total_qty = round(sum(float(s.quantity) for s in open_shorts), 8)
    qty: int | float = total_qty if fractional else int(round(total_qty))
    if qty <= 0:
        return (0.0 if fractional else 0), 0.0, 0.0, 0.0
    total_entry = sum(float(s.quantity) * float(s.entry_price) for s in open_shorts)
    avg_entry = total_entry / float(qty)
    mark_px = current_price if current_price > 0 else avg_entry
    market_val = float(qty) * mark_px
    unrealized = sum((float(s.entry_price) - mark_px) * float(s.quantity) for s in open_shorts)
    return qty, avg_entry, market_val, unrealized


def build_position_snapshot(
    *,
    cash_balance: float,
    long_shares: int | float,
    long_cost_basis: float,
    open_shorts: list[OpenShort],
    current_price: float,
    fractional: bool,
) -> dict[str, Any]:
    """Build normalized LONG/SHORT/FLAT snapshot with signed position_shares and MTM equity."""
    short_qty, short_avg_entry, short_mv, short_unr = summarize_open_shorts(
        open_shorts, current_price, fractional=fractional
    )
    long_mark_px = current_price if current_price > 0 else long_cost_basis
    long_mv = float(long_shares) * long_mark_px if long_shares > 0 else 0.0
    total_equity = float(cash_balance + long_mv + short_unr)

    if long_shares > 0:
        return {
            "position_side": "LONG",
            "position_shares": long_shares,
            "position_cost_basis": long_cost_basis,
            "position_market_value": long_mv,
            "unrealized_pnl": (current_price - long_cost_basis) * float(long_shares) if current_price > 0 else 0.0,
            "short_unrealized": short_unr,
            "total_equity": total_equity,
        }
    if short_qty > 0:
        return {
            "position_side": "SHORT",
            "position_shares": -short_qty,
            "position_cost_basis": short_avg_entry,
            "position_market_value": short_mv,
            "unrealized_pnl": short_unr if current_price > 0 else 0.0,
            "short_unrealized": short_unr,
            "total_equity": total_equity,
        }
    return {
        "position_side": "FLAT",
        "position_shares": 0.0 if fractional else 0,
        "position_cost_basis": 0.0,
        "position_market_value": 0.0,
        "unrealized_pnl": 0.0,
        "short_unrealized": 0.0,
        "total_equity": total_equity,
    }


def _extract_rpc_dict(rpc_res: Any) -> dict[str, Any]:
    data = getattr(rpc_res, "data", None)
    if isinstance(data, list):
        data = data[0] if data else None
    return data if isinstance(data, dict) else {}


def _broker_position_note(broker: Any, ticker: str, quantity: int | float, signal: str) -> str | None:
    """Flag a SELL the broker cannot cover, without changing what gets submitted."""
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


def _write_trade_columns(sb_client: Any, trade_id: str, payload: dict[str, Any]) -> bool:
    """Best-effort row update; never raises (the ledger is already committed)."""
    try:
        sb_client.table("trades").update(payload).eq("id", trade_id).execute()
        return True
    except Exception:
        logger.exception("Could not write %s on trade %s", sorted(payload), trade_id)
        return False


async def mirror_to_alpaca(
    sb_client: Any,
    broker: Any,
    trade_id: str | None,
    ticker: str,
    quantity: int | float,
    signal: str,
    owner_id: str,
    *,
    reference_price: float | None = None,
) -> tuple[str | None, str | None]:
    """Mirror a committed ledger trade to Alpaca purely for external audit evidence."""
    if not trade_id:
        return None, None

    position_note = await asyncio.to_thread(_broker_position_note, broker, ticker, quantity, signal)

    if broker is None:
        _write_trade_columns(sb_client, trade_id, {"alpaca_status": "DISABLED"})
        logger.warning("Alpaca broker not wired; trade %s recorded as DISABLED", trade_id)
        return None, "DISABLED"

    submit_kwargs: dict[str, Any] = {
        "trade_id": trade_id,
        "ticker": ticker,
        "quantity": quantity,
        "signal": signal,
        "agent_id": owner_id,
        "guard_sells": False,
    }
    if reference_price is not None and is_crypto_ticker(ticker):
        submit_kwargs["reference_price"] = reference_price

    try:
        result = await broker.submit_market_order(**submit_kwargs)
    except Exception:
        logger.exception("Alpaca mirror raised for %s %s %s", signal, quantity, ticker)
        return None, "ERROR"

    status = (result or {}).get("status") or "ERROR"
    order_id = (result or {}).get("order_id")

    if status == "DISABLED":
        _write_trade_columns(sb_client, trade_id, {"alpaca_status": "DISABLED"})

    if (result or {}).get("persisted") is False:
        payload = {"alpaca_status": status, "alpaca_submitted_at": datetime.now(UTC).isoformat()}
        if order_id:
            payload["alpaca_order_id"] = str(order_id)
        if not _write_trade_columns(sb_client, trade_id, payload):
            status = "ERROR"

    if position_note and status not in ("ERROR", "REJECTED"):
        _write_trade_columns(sb_client, trade_id, {"alpaca_note": position_note})

    return (str(order_id) if order_id else None), status


async def execute_long_rpc_leg(
    *,
    sb_client: Any,
    alpaca_broker: Any,
    portfolio_id: str,
    owner_id: str,
    ticker: str,
    signal: str,
    shares: int | float,
    current_price: float,
    thought: str,
    reasoning_trace: str,
    use_fractional: bool,
    reasoning_source: str = "live_intraday",
    skip_alpaca_mirror: bool = False,
) -> dict[str, Any]:
    """Execute a BUY or SELL leg via execute_portfolio_trade and mirror to Alpaca."""
    execution_price = apply_execution_slippage(current_price, signal)
    idem_key = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"intraday:{portfolio_id}:{ticker}:{signal}:{shares}:{datetime.now(UTC).strftime('%Y%m%dT%H%M')}",
        )
    )
    rpc_params: dict[str, Any] = {
        "p_portfolio_id": portfolio_id,
        "p_ticker": ticker,
        "p_signal": signal,
        "p_quantity": shares,
        "p_price": execution_price,
        "p_reason": thought,
        "p_reasoning_trace": reasoning_trace,
        "p_reasoning_source": reasoning_source,
        "p_idempotency_key": idem_key,
        "p_mark_prices": {ticker: current_price},
    }
    if skip_alpaca_mirror:
        rpc_params["p_alpaca_status"] = "NO_MIRROR"
    rpc_res = sb_client.rpc("execute_portfolio_trade", rpc_params).execute()
    rpc_payload = _extract_rpc_dict(rpc_res)
    trade_id = str(rpc_payload.get("trade_id")) if rpc_payload.get("trade_id") is not None else None
    ok = trade_id is not None
    new_cash = float(rpc_payload["cash_balance"]) if rpc_payload.get("cash_balance") is not None else None
    if rpc_payload.get("position_quantity") is not None:
        new_shares: int | float | None = (
            float(rpc_payload["position_quantity"]) if use_fractional else int(float(rpc_payload["position_quantity"]))
        )
    elif ok and signal == "SELL":
        new_shares = 0.0 if use_fractional else 0
    else:
        new_shares = None
    if rpc_payload.get("position_avg_cost") is not None:
        new_basis: float | None = float(rpc_payload["position_avg_cost"])
    elif ok and signal == "SELL":
        new_basis = 0.0
    else:
        new_basis = None
    realized = float(rpc_payload["realized_pnl"]) if rpc_payload.get("realized_pnl") is not None else 0.0
    if skip_alpaca_mirror:
        if trade_id:
            _write_trade_columns(sb_client, trade_id, {"alpaca_status": "NO_MIRROR"})
        order_id, alpaca_status = None, "NO_MIRROR" if trade_id else None
    else:
        order_id, alpaca_status = await mirror_to_alpaca(
            sb_client, alpaca_broker, trade_id, ticker, shares, signal, owner_id, reference_price=current_price
        )
    return {
        "ok": ok,
        "trade_id": trade_id,
        "execution_price": execution_price,
        "cash_balance": new_cash,
        "position_shares": new_shares,
        "position_avg_cost": new_basis,
        "realized_pnl": realized,
        "order_id": order_id,
        "alpaca_status": alpaca_status,
    }


async def execute_open_short_leg(
    *,
    sb_client: Any,
    alpaca_broker: Any,
    portfolio_id: str,
    owner_id: str,
    ticker: str,
    shares: int | float,
    current_price: float,
    thought: str,
    reasoning_trace: str,
    reasoning_source: str = "live_intraday",
    skip_alpaca_mirror: bool = False,
) -> dict[str, Any]:
    """Open a SHORT leg via open_system_short; mirror SPY to Alpaca, mark BTC or swarm NO_MIRROR."""
    execution_price = apply_execution_slippage(current_price, "SHORT")
    skip_mirror = skip_alpaca_mirror or is_crypto_ticker(ticker)
    now_utc = datetime.now(UTC)
    trade_id = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"intraday:{portfolio_id}:{ticker}:SHORT:{shares}:{now_utc.strftime('%Y%m%dT%H%M')}",
        )
    )
    rpc_res = sb_client.rpc(
        "open_system_short",
        {
            "p_portfolio_id": portfolio_id,
            "p_trade_id": trade_id,
            "p_ticker": ticker.upper(),
            "p_quantity": shares,
            "p_price": execution_price,
            "p_executed_at": now_utc.isoformat(),
            "p_alpaca_status": "NO_MIRROR" if skip_mirror else None,
            "p_reasoning": thought,
            "p_reasoning_source": reasoning_source,
            "p_reasoning_trace": reasoning_trace,
        },
    ).execute()
    payload = _extract_rpc_dict(rpc_res)
    if not payload.get("ok"):
        logger.warning("Intraday SHORT rejected for %s %s: %s", owner_id, ticker, payload.get("reason"))
        return {"ok": False, "execution_price": execution_price}

    resolved_id = str(payload.get("trade_id") or trade_id)
    if skip_mirror:
        order_id, alpaca_status = None, "NO_MIRROR"
    elif payload.get("already"):
        order_id, alpaca_status = None, None
    else:
        order_id, alpaca_status = await mirror_to_alpaca(
            sb_client, alpaca_broker, resolved_id, ticker, shares, "SHORT", owner_id
        )

    return {
        "ok": True,
        "trade_id": resolved_id,
        "execution_price": execution_price,
        "order_id": order_id,
        "alpaca_status": alpaca_status,
        "open_short": OpenShort(
            trade_id=resolved_id,
            ticker=ticker.upper(),
            quantity=shares,
            entry_price=execution_price,
            executed_at=now_utc.isoformat(),
        ),
    }


async def execute_cover_short_legs(
    *,
    sb_client: Any,
    alpaca_broker: Any,
    portfolio_id: str,
    owner_id: str,
    ticker: str,
    open_shorts: list[OpenShort],
    cash_balance: float,
    current_price: float,
    thought: str,
    reasoning_trace: str,
    reasoning_source: str = "live_intraday",
    skip_alpaca_mirror: bool = False,
) -> dict[str, Any]:
    """Close all open SHORT lots for ticker via close_system_short."""
    execution_price = apply_execution_slippage(current_price, "COVER")
    skip_mirror = skip_alpaca_mirror or is_crypto_ticker(ticker)
    now_utc = datetime.now(UTC)
    remaining: list[OpenShort] = []
    updated_cash = float(cash_balance)
    total_realized = 0.0
    covered_qty = 0.0
    last_trade_id: str | None = None
    last_order_id: str | None = None
    last_alpaca_status: str | None = None

    for short_lot in open_shorts:
        cover_id = str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"intraday:{portfolio_id}:{ticker}:COVER:{short_lot.trade_id}:{now_utc.strftime('%Y%m%dT%H%M')}",
            )
        )
        rpc_res = sb_client.rpc(
            "close_system_short",
            {
                "p_portfolio_id": portfolio_id,
                "p_cover_trade_id": cover_id,
                "p_short_trade_id": str(short_lot.trade_id),
                "p_ticker": short_lot.ticker,
                "p_quantity": short_lot.quantity,
                "p_price": execution_price,
                "p_executed_at": now_utc.isoformat(),
                "p_alpaca_status": "NO_MIRROR" if skip_mirror else None,
                "p_reasoning": thought,
                "p_reasoning_source": reasoning_source,
                "p_reasoning_trace": reasoning_trace,
            },
        ).execute()
        payload = _extract_rpc_dict(rpc_res)
        if not payload.get("ok"):
            logger.warning(
                "Intraday COVER skipped for %s %s (%s): %s",
                owner_id,
                ticker,
                short_lot.trade_id,
                payload.get("reason"),
            )
            remaining.append(short_lot)
            continue

        lot_pnl = (
            float(payload["realized_pnl"])
            if payload.get("realized_pnl") is not None
            else (float(short_lot.entry_price) - execution_price) * float(short_lot.quantity)
        )
        total_realized += lot_pnl
        covered_qty += float(short_lot.quantity)
        if payload.get("cash_balance") is not None:
            updated_cash = float(payload["cash_balance"])
        else:
            updated_cash += lot_pnl
        last_trade_id = str(payload.get("trade_id") or cover_id)
        if skip_mirror:
            last_order_id, last_alpaca_status = None, "NO_MIRROR"
        elif not payload.get("already"):
            last_order_id, last_alpaca_status = await mirror_to_alpaca(
                sb_client, alpaca_broker, last_trade_id, ticker, short_lot.quantity, "COVER", owner_id
            )

    return {
        "all_closed": len(remaining) == 0,
        "any_closed": covered_qty > 0,
        "covered_qty": covered_qty,
        "remaining_shorts": remaining,
        "cash_balance": updated_cash,
        "realized_pnl": total_realized,
        "execution_price": execution_price,
        "trade_id": last_trade_id,
        "order_id": last_order_id,
        "alpaca_status": last_alpaca_status,
    }
