"""Daily Options Max Pain systematic portfolio execution logic.

Handles:
1. Evaluating holding exits (target strike touch within 0.05%, 3:50 PM MOC session close, 1.0% stop loss).
2. Sizing and capital allocation for 0DTE index convergence candidates admitted by Jev.
3. Generating execution rebalance orders with 0.01% (1 bps) friction.
"""

import asyncio
import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.config import FMP_API_KEY, logger

SYS_MAX_PAIN_OWNER_ID = "sys-max-pain"
DEFAULT_MAX_HOLDINGS = 2  # SPY and QQQ primary daily proxies
DEFAULT_MAX_PAIN_SLIPPAGE_BPS = 1.0  # 1 bps = 0.01% for deep liquid index ETFs
DEFAULT_TARGET_PROXIMITY_PCT = 0.05  # Within 0.05% of strike considered pinned
DEFAULT_ADVERSE_STOP_PCT = 1.0  # 1.0% drop from entry signifies gamma support breakdown
NAMESPACE_MAX_PAIN = uuid.UUID("6ba7b811-9dad-11d1-80b4-00c04fd430c8")  # namespace OID for max-pain rebalance keys
CENT = Decimal("0.01")


def _cents(value) -> Decimal:
    """Normalize a money input to cents, killing float representation dust."""
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def evaluate_max_pain_holding_exit(
    holding_info: dict[str, Any],
    current_price: float,
    session_high: float | None = None,
    session_low: float | None = None,
    is_market_close_window: bool = False,
    target_proximity_pct: float = DEFAULT_TARGET_PROXIMITY_PCT,
    stop_loss_pct: float = DEFAULT_ADVERSE_STOP_PCT,
) -> tuple[bool, str]:
    """Evaluate whether an existing Daily Max Pain long or short holding should be exited.

    Exit Triggers:
    1. Target Strike Pinning: Spot or intraday extreme reaches within target_proximity_pct of Max Pain strike.
    2. Session Close Liquidation: 3:50 PM ET market-on-close window reached (zero overnight hold).
    3. Adverse Stop Loss: Price moves more than stop_loss_pct against entry price.
    """
    side = str(holding_info.get("side") or "LONG").upper()
    target_strike = float(holding_info.get("target_strike", 0.0))
    entry_price = float(holding_info.get("entry_price", 0.0) or holding_info.get("cost_basis", 0.0))

    # 1. Target Strike Reached (Pin Achieved)
    if target_strike > 0:
        if side == "SHORT":
            low_p = float(session_low) if session_low is not None and session_low > 0 else current_price
            threshold = target_strike * (1.0 + target_proximity_pct / 100.0)
            if low_p <= threshold or current_price <= threshold:
                return True, f"Target strike ${target_strike:.2f} reached (pin achieved)"
        else:
            high_p = float(session_high) if session_high is not None and session_high > 0 else current_price
            threshold = target_strike * (1.0 - target_proximity_pct / 100.0)
            if high_p >= threshold or current_price >= threshold:
                return True, f"Target strike ${target_strike:.2f} reached (pin achieved)"

    # 2. Session Close Liquidation (MOC, zero overnight hold)
    if is_market_close_window:
        return True, "Session close liquidation (3:50 PM MOC)"

    # 3. Adverse Stop Loss (Gamma breakdown)
    if entry_price > 0 and current_price > 0:
        if side == "SHORT":
            adverse_pct = ((current_price - entry_price) / entry_price) * 100.0
            if adverse_pct >= stop_loss_pct:
                return True, f"Adverse short stop loss triggered (+{adverse_pct:.2f}% above entry ${entry_price:.2f})"
        else:
            drawdown_pct = ((entry_price - current_price) / entry_price) * 100.0
            if drawdown_pct >= stop_loss_pct:
                return True, f"Adverse stop loss triggered (-{drawdown_pct:.2f}% below entry ${entry_price:.2f})"

    return False, "Holding criteria healthy"


def compute_max_pain_rebalance_orders(
    current_holdings: list[dict[str, Any]],
    holding_evaluations: dict[str, dict[str, Any]],
    qualified_candidates: list[dict[str, Any]],
    available_cash: float,
    max_holdings: int = DEFAULT_MAX_HOLDINGS,
    slippage_bps: float = DEFAULT_MAX_PAIN_SLIPPAGE_BPS,
) -> dict[str, Any]:
    """Computes exact exits (SELL/COVER) and entries (BUY/SHORT) for the Daily Max Pain portfolio."""
    slip_factor = Decimal(str(slippage_bps)) / Decimal(10000)
    available_cash = _cents(available_cash)
    sales: list[dict[str, Any]] = []
    covers: list[dict[str, Any]] = []
    retained: list[dict[str, Any]] = []
    freed_cash = Decimal("0")
    freed_short_capital = Decimal("0")

    # 1. Process exits for holdings marked for liquidation
    for h in current_holdings:
        ticker = h["ticker"]
        side = str(h.get("side") or "LONG").upper()
        eval_res = holding_evaluations.get(ticker, {})
        if eval_res.get("should_exit", False):
            shares = int(h.get("shares", 0))
            raw_price = _cents(h.get("current_price", 0.0) or h.get("cost_basis", 0.0))
            entry_price = _cents(h.get("entry_price", 0.0) or h.get("cost_basis", 0.0))
            reason_str = str(eval_res.get("reason", "Exit rule satisfied"))
            target_strike = _cents(h.get("target_strike") or 0.0)
            if side == "SHORT":
                if "pin achieved" in reason_str.lower() and target_strike > 0:
                    raw_price = min(raw_price, target_strike)
                exec_price = raw_price * (Decimal(1) + slip_factor)
                realized_pnl = (Decimal(str(shares)) * (entry_price - exec_price)).quantize(CENT)
                freed_short_capital += (Decimal(str(shares)) * entry_price).quantize(CENT) + realized_pnl
                covers.append(
                    {
                        "ticker": ticker,
                        "shares": shares,
                        "execution_price": float(exec_price),
                        "realized_pnl": float(realized_pnl),
                        "reason": reason_str,
                        "trade_id": h.get("trade_id"),
                    }
                )
            else:
                if "pin achieved" in reason_str.lower() and target_strike > 0:
                    raw_price = max(raw_price, target_strike)
                exec_price = raw_price * (Decimal(1) - slip_factor)
                proceeds = (Decimal(str(shares)) * exec_price).quantize(CENT)
                freed_cash += proceeds
                sales.append(
                    {
                        "ticker": ticker,
                        "shares": shares,
                        "execution_price": float(exec_price),
                        "proceeds": float(proceeds),
                        "reason": reason_str,
                    }
                )
        else:
            retained.append(h)

    # 2. Determine open slots and candidate selection
    open_slots = max(0, max_holdings - len(retained))
    retained_tickers = {h["ticker"].upper() for h in retained}

    eligible_candidates = [c for c in qualified_candidates if c.get("ticker", "").upper() not in retained_tickers]
    eligible_candidates.sort(
        key=lambda c: abs(float(c.get("discount_pct", 0.0))),
        reverse=True,
    )
    selected_entries = eligible_candidates[:open_slots]

    buys: list[dict[str, Any]] = []
    shorts: list[dict[str, Any]] = []
    total_deployable_cash = max(Decimal("0"), Decimal(str(available_cash)) + freed_cash + freed_short_capital)
    remaining_cash = total_deployable_cash

    if selected_entries and total_deployable_cash > 0:
        alloc_per_entry = total_deployable_cash / Decimal(len(selected_entries))
        for cand in selected_entries:
            ticker = cand["ticker"].upper()
            signal = str(cand.get("signal") or "BUY").upper()
            raw_price = _cents(cand.get("price", 0.0))
            if raw_price <= 0:
                continue

            if signal == "SHORT":
                exec_price = raw_price * (Decimal(1) - slip_factor)
                shares = int(alloc_per_entry // exec_price)
                if shares <= 0:
                    continue
                cost = (Decimal(str(shares)) * exec_price).quantize(CENT)
                remaining_cash -= cost
                shorts.append(
                    {
                        "ticker": ticker,
                        "shares": shares,
                        "execution_price": float(exec_price),
                        "total_cost": float(cost),
                        "target_strike": cand.get("max_pain_strike"),
                        "discount_pct": cand.get("discount_pct"),
                        "jev_confidence": cand.get("jev_confidence"),
                    }
                )
            else:
                exec_price = raw_price * (Decimal(1) + slip_factor)
                shares = int(alloc_per_entry // exec_price)
                if shares <= 0:
                    continue
                cost = (Decimal(str(shares)) * exec_price).quantize(CENT)
                remaining_cash -= cost
                buys.append(
                    {
                        "ticker": ticker,
                        "shares": shares,
                        "execution_price": float(exec_price),
                        "total_cost": float(cost),
                        "target_strike": cand.get("max_pain_strike"),
                        "discount_pct": cand.get("discount_pct"),
                        "jev_confidence": cand.get("jev_confidence"),
                    }
                )

    logger.info(
        f"Computed Max Pain rebalance: {len(sales)} sales (freed ${freed_cash:,.2f}), "
        f"{len(covers)} covers, {len(retained)} retained, {len(buys)} buys, {len(shorts)} shorts "
        f"(cash remaining: ${remaining_cash:,.2f})"
    )

    return {
        "sales": sales,
        "covers": covers,
        "retained": retained,
        "buys": buys,
        "shorts": shorts,
        "freed_cash": float(freed_cash),
        "remaining_cash": float(remaining_cash),
    }


async def reconcile_unliquidated_max_pain_positions(
    portfolio_row: dict[str, Any],
    positions: list[dict[str, Any]],
    audit_date: str,
    client: Any,
    slippage_bps: float = DEFAULT_MAX_PAIN_SLIPPAGE_BPS,
) -> dict[str, Any]:
    """Exit unliquidated 0DTE positions through the canonical trade RPC at pass time.

    A live quote is used when available; the day's RTH close is the fallback. No
    synthetic BACKFILLED rows and no backdated timestamps: the ledger SELL is written
    now through the same execute_portfolio_trade RPC used by regular exits.
    """
    from tasks.evaluate_daily_predictions import fetch_intraday_prices

    portfolio_id = str(portfolio_row["id"])
    slip_factor = slippage_bps / 10000.0
    exited: list[dict[str, Any]] = []
    new_equity = float(portfolio_row.get("total_equity") or portfolio_row.get("cash_balance") or 0.0)

    for pos in positions:
        ticker = str(pos.get("ticker", "SPY")).upper()
        qty = int(pos.get("quantity") or 0)
        if qty <= 0:
            continue
        cost_basis = float(pos.get("average_cost_basis") or 0.0)

        price = 0.0
        exit_mode = "MODELED_CLOSE"
        try:
            import httpx

            from tasks.max_pain_task import fetch_quote_snapshot

            with httpx.Client(timeout=15.0) as http:
                quote = await asyncio.to_thread(fetch_quote_snapshot, http, ticker, FMP_API_KEY)
            price = float((quote or {}).get("price") or 0.0)
            if price > 0:
                exit_mode = "LIVE_QUOTE"
        except Exception:
            logger.exception(f"Max Pain live quote unavailable for {ticker}; falling back to RTH close")

        if price <= 0:
            _, _, _, close_p = await fetch_intraday_prices(ticker, audit_date)
            price = float(close_p) if close_p and float(close_p) > 0 else cost_basis
            exit_mode = "MODELED_CLOSE"

        if price <= 0:
            logger.error(f"Max Pain exit skipped for {ticker}: no usable price")
            continue

        exec_price = price * (1.0 - slip_factor)
        rpc_payload = {
            "p_portfolio_id": portfolio_id,
            "p_ticker": ticker,
            "p_signal": "SELL",
            "p_quantity": qty,
            "p_price": exec_price,
            "p_idempotency_key": str(uuid.uuid5(NAMESPACE_MAX_PAIN, f"{portfolio_id}|{ticker}|{audit_date}")),
            "p_mark_prices": {ticker: price},
            "p_reason": "Unliquidated 0DTE position exited on next pass",
            "p_reasoning_source": "mechanical",
        }
        try:
            rpc_res = client.rpc("execute_portfolio_trade", rpc_payload).execute()
            payload = rpc_res.data if isinstance(rpc_res.data, dict) else {}
            if payload.get("total_equity") is not None:
                new_equity = float(payload["total_equity"])
            elif payload.get("cash_balance") is not None:
                new_equity = float(payload["cash_balance"])
        except Exception:
            logger.exception(f"Max Pain exit RPC failed for {ticker}")
            continue

        trade_id = payload.get("trade_id") if isinstance(payload, dict) else None
        if trade_id:
            # Every writer owns its receipt; a mechanical exit is not exempt just because
            # it goes through the RPC instead of Portfolio.execute_trade.
            from execution.attestation import attest_trade

            try:
                await attest_trade(
                    lane=str(portfolio_row.get("owner_id") or "max-pain"),
                    ticker=str(ticker),
                    signal="SELL",
                    trade_id=str(trade_id),
                )
            except Exception:
                logger.exception(f"Max Pain receipt failed for {ticker}")

        exited.append(
            {
                "ticker": ticker,
                "shares": qty,
                "exit_price": exec_price,
                "reason": "Unliquidated 0DTE position exited on next pass",
                "exit_mode": exit_mode,
            }
        )
        logger.info(f"Max Pain live exit SELL {qty} {ticker} @ ${exec_price:.2f} ({exit_mode})")

    client.table("portfolio_performance").upsert(
        {
            "portfolio_id": portfolio_id,
            "date": audit_date,
            "total_equity": new_equity,
            "cash_balance": new_equity,
            "buying_power": new_equity,
            "sma": 0.0,
            "realized": new_equity,
        },
        on_conflict="portfolio_id,date",
    ).execute()

    modes = {item["exit_mode"] for item in exited}
    exit_mode = "LIVE_QUOTE" if modes == {"LIVE_QUOTE"} else ("MODELED_CLOSE" if modes else "NONE")
    return {"new_equity": new_equity, "exited": exited, "exit_mode": exit_mode}
