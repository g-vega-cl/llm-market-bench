"""Money-moving primitives for the daily session lanes.

Split out of `daily_session_orders` to keep both modules under the 800-LOC ceiling and
because these are the writes where ordering is the whole design: a crash between any two
of them must be *detectable* by the next tick, never silently absorbed.

The close sequence is SELL/COVER row -> entry-row PnL -> cash credit -> position cleared,
and the SELL row carries a marker while the credit is outstanding. That marker is what
makes the recovery branch safe: "a SELL exists and the position is still there" is
ambiguous on its own — it can mean the credit landed and the delete did not, or the SELL
landed and nothing after it did. Crediting again inflates equity; skipping the credit
destroys the proceeds. Only the marker distinguishes them.
"""

from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4

from core.config import logger

CREDIT_PENDING = "session-exit:credit-pending"
CREDIT_DONE = "session-exit:credited"


def write_performance(client: Any, portfolio_id: str, day: date, equity: float) -> None:
    client.table("portfolio_performance").upsert(
        {
            "portfolio_id": str(portfolio_id),
            "date": day.isoformat(),
            "total_equity": equity,
            "cash_balance": equity,
            "buying_power": equity,
            "sma": 0.0,
            "realized": equity,
        },
        on_conflict="portfolio_id,date",
    ).execute()


def update_portfolio_cash(client: Any, portfolio_id: str, equity: float) -> None:
    client.table("portfolios").update(
        {
            "cash_balance": equity,
            "total_equity": equity,
            "realized": equity,
            "buying_power": equity,
            "excess_liquidity": equity,
            "last_updated_at": datetime.now(UTC).isoformat(),
        }
    ).eq("id", str(portfolio_id)).execute()


def credit_and_report(client: Any, portfolio: dict[str, Any], proceeds: float, day: date) -> float:
    """Book a closed leg: equity = cash + proceeds, and snapshot the session."""
    portfolio_id = str(portfolio["id"])
    equity = max(0.0, float(portfolio.get("cash_balance") or 0.0) + proceeds)
    update_portfolio_cash(client, portfolio_id, equity)
    write_performance(client, portfolio_id, day, equity)
    return equity


def mark_credited(client: Any, trade_id: str) -> None:
    client.table("trades").update({"reasoning": CREDIT_DONE}).eq("id", trade_id).execute()


def close_long(
    lane: Any,
    client: Any,
    portfolio: dict[str, Any],
    position: dict[str, Any],
    price: float,
    day: date,
    entry_trade: dict[str, Any] | None,
    stamp: str,
    trade_id: str | None = None,
) -> tuple[float, str]:
    """Sell the long: SELL row, then cash, then clear the position.

    The order is chosen for its failure mode. A crash after the cash credit but before the
    delete leaves a visible double-book the auditor flags, recoverable by re-reading the
    marker; a crash after the delete but before the credit loses the proceeds silently and
    locks the portfolio out. Only the first is recoverable, so the position goes last.
    """
    portfolio_id = str(portfolio["id"])
    qty = int(position["quantity"])
    basis = float(position["average_cost_basis"])
    realized = (price - basis) * qty
    pct = ((price / basis) - 1.0) * 100.0 if basis else 0.0
    trade_id = trade_id or str(uuid4())

    payload: dict[str, Any] = {
        "id": trade_id,
        "portfolio_id": portfolio_id,
        "ticker": lane.ticker,
        "signal": "SELL",
        "quantity": qty,
        "price": price,
        "total_cost": qty * price,
        "realized_pnl": realized,
        "realized_pnl_pct": pct,
        "executed_at": stamp,
        "reasoning": CREDIT_PENDING,
    }
    if not lane.mirror:
        # A NULL status would be picked up by the Alpaca NULL-repair pass and queried
        # against a broker this lane never called.
        payload["alpaca_status"] = "NO_MIRROR"
    client.table("trades").insert(payload).execute()

    if entry_trade and entry_trade.get("realized_pnl") is None:
        client.table("trades").update({"realized_pnl": realized, "realized_pnl_pct": pct}).eq(
            "id", entry_trade["id"]
        ).execute()

    credit_and_report(client, portfolio, qty * price, day)
    mark_credited(client, trade_id)
    client.table("portfolio_positions").delete().eq("portfolio_id", portfolio_id).eq("ticker", lane.ticker).execute()
    return realized, trade_id


def close_short(
    lane: Any,
    client: Any,
    portfolio: dict[str, Any],
    short_trade: dict[str, Any],
    price: float,
    day: date,
    stamp: str,
    trade_id: str | None = None,
) -> tuple[float, str]:
    portfolio_id = str(portfolio["id"])
    qty = int(short_trade["quantity"])
    entry_price = float(short_trade["price"])
    realized = (entry_price - price) * qty
    pct = ((entry_price - price) / entry_price) * 100.0 if entry_price else 0.0
    trade_id = trade_id or str(uuid4())

    client.table("trades").insert(
        {
            "id": trade_id,
            "portfolio_id": portfolio_id,
            "ticker": lane.ticker,
            "signal": "COVER",
            "quantity": qty,
            "price": price,
            "total_cost": qty * price,
            "realized_pnl": realized,
            "realized_pnl_pct": pct,
            "alpaca_status": "NO_MIRROR",
            "executed_at": stamp,
            "reasoning": CREDIT_PENDING,
        }
    ).execute()
    client.table("trades").update({"realized_pnl": realized, "realized_pnl_pct": pct}).eq(
        "id", short_trade["id"]
    ).execute()

    credit_and_report(client, portfolio, realized, day)
    mark_credited(client, trade_id)
    return realized, trade_id


def settle_orphan_buy(
    lane: Any,
    client: Any,
    portfolio: dict[str, Any],
    buy: dict[str, Any],
    price: float,
    stamp: str,
    trade_id: str,
) -> float:
    """Close a BUY that has no position row and no exit — a leg nothing else can see.

    Two ways to get here: the retired pre-market path (which wrote a trade and moved no
    cash at all — the 2026-12-02..04 TLT rows), or a crash between the lane's trade insert
    and its position upsert. They settle differently on purpose: the lane leg was paid for,
    so its full proceeds come back; the legacy row was never paid for, so only the PnL is
    real. Booking proceeds on a legacy row would manufacture the cost basis out of nothing.
    """
    from execution.daily_session_orders import leg_trade_id

    portfolio_id = str(portfolio["id"])
    qty = int(buy["quantity"])
    entry_price = float(buy["price"])
    realized = (price - entry_price) * qty
    pct = ((price / entry_price) - 1.0) * 100.0 if entry_price else 0.0
    buy_day = str(buy["executed_at"])[:10]
    legacy = buy["id"] != leg_trade_id(portfolio_id, buy_day, "BUY")

    client.table("trades").insert(
        {
            "id": trade_id,
            "portfolio_id": portfolio_id,
            "ticker": lane.ticker,
            "signal": "SELL",
            "quantity": qty,
            "price": price,
            "total_cost": qty * price,
            "realized_pnl": realized,
            "realized_pnl_pct": pct,
            "alpaca_status": "NO_MIRROR",
            "executed_at": stamp,
            "reasoning": CREDIT_DONE,
        }
    ).execute()
    client.table("trades").update({"realized_pnl": realized, "realized_pnl_pct": pct}).eq("id", buy["id"]).execute()

    proceeds = realized if legacy else qty * price
    credit_and_report(client, portfolio, proceeds, date.fromisoformat(buy_day))
    logger.warning(
        f"[daily-session] settled an orphan {lane.ticker} BUY for {portfolio['owner_id']} "
        f"({qty} @ {entry_price:.2f} on {buy_day}, {'legacy' if legacy else 'lane'} row) "
        f"at {price:.2f}: pnl {realized:+.2f}, credited {proceeds:+.2f}"
    )
    return realized


def already_credited(trade: dict[str, Any]) -> bool:
    return str(trade.get("reasoning") or "") == CREDIT_DONE
