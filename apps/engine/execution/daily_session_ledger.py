"""Money-moving primitives for the daily session lanes.

Split out of `daily_session_orders` because these are the writes where ordering is the
whole design. PostgREST gives us no transaction, so every intermediate state has to be
*decidable* by the next tick rather than guessed at.

The markers carry the arithmetic, not just a state name:

    session-exit:pending:<cash_after>            on a SELL/COVER row
    session-entry:cash:<cash_after_the_debit>    on a BUY row

A bare "pending" flag cannot answer the only question the recovery asks — did the money
move? — because a crash after the cash write and a crash before it leave the same flag. With
the expected balance on the row, the next tick compares the portfolio's cash against it and
learns which side of the write it is on.
"""

from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4

from core.config import logger

CREDIT_DONE = "session-exit:credited"
_PENDING = "session-exit:pending"
_ENTRY = "session-entry:cash"
_TOLERANCE = 0.01


def credit_marker(cash_after: float) -> str:
    return f"{_PENDING}:{cash_after:.2f}"


def parse_credit_marker(reasoning: Any) -> float | None:
    text = str(reasoning or "")
    if not text.startswith(f"{_PENDING}:"):
        return None
    try:
        return float(text.rsplit(":", 1)[1])
    except ValueError:
        return None


def entry_marker(cash_after: float) -> str:
    return f"{_ENTRY}:{cash_after:.2f}"


def parse_entry_marker(reasoning: Any) -> float | None:
    text = str(reasoning or "")
    if not text.startswith(f"{_ENTRY}:"):
        return None
    try:
        return float(text.rsplit(":", 1)[1])
    except ValueError:
        return None


def credit_state(trade: dict[str, Any], cash_now: float) -> str:
    """`done` or `credit` — read from the balance the row expects.

    A row with no marker predates this protocol: its writer credited before recording
    anything, so the only safe reading is "done". Assuming the opposite would re-pay every
    historical exit the first time it was inspected.
    """
    expected = parse_credit_marker(trade.get("reasoning"))
    if expected is None:
        return "done"
    return "done" if abs(cash_now - expected) <= _TOLERANCE else "credit"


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


def set_portfolio_cash(client: Any, portfolio: dict[str, Any], value: float, day: date) -> float:
    """Set the balance to an absolute figure, so re-running the same step is a no-op."""
    portfolio_id = str(portfolio["id"])
    equity = max(0.0, value)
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
    """Sell the long: SELL row (carrying the expected balance), cash, entry stamp, position.

    The SELL row goes first because it carries the number the recovery needs. If the cash
    write never happens the row still says what the balance should be, so the next tick
    can finish it; if it does happen the two agree and only the position is left. The
    position goes last: a crash there leaves a sale that is booked and paid — visible and
    repairable — instead of proceeds that vanish.
    """
    portfolio_id = str(portfolio["id"])
    qty = int(position["quantity"])
    basis = float(position["average_cost_basis"])
    realized = (price - basis) * qty
    pct = ((price / basis) - 1.0) * 100.0 if basis else 0.0
    trade_id = trade_id or str(uuid4())
    cash_before = float(portfolio.get("cash_balance") or 0.0)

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
        "reasoning": credit_marker(cash_before + qty * price),
    }
    if not lane.mirror:
        # A NULL status would be picked up by the Alpaca NULL-repair pass and queried
        # against a broker this lane never called.
        payload["alpaca_status"] = "NO_MIRROR"
    client.table("trades").insert(payload).execute()

    set_portfolio_cash(client, portfolio, cash_before + qty * price, day)

    if entry_trade and entry_trade.get("realized_pnl") is None:
        client.table("trades").update({"realized_pnl": realized, "realized_pnl_pct": pct}).eq(
            "id", entry_trade["id"]
        ).execute()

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
    """Cover the short: COVER row, cash, then stamp the entry.

    The entry stamp comes last on purpose: `_open_short` finds legs by `realized_pnl IS
    NULL`, so stamping it before the cash moves would hide a leg that has not been paid.
    """
    portfolio_id = str(portfolio["id"])
    qty = int(short_trade["quantity"])
    entry_price = float(short_trade["price"])
    realized = (entry_price - price) * qty
    pct = ((entry_price - price) / entry_price) * 100.0 if entry_price else 0.0
    trade_id = trade_id or str(uuid4())
    cash_before = float(portfolio.get("cash_balance") or 0.0)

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
            "reasoning": credit_marker(cash_before + realized),
        }
    ).execute()

    set_portfolio_cash(client, portfolio, cash_before + realized, day)
    client.table("trades").update({"realized_pnl": realized, "realized_pnl_pct": pct}).eq(
        "id", short_trade["id"]
    ).execute()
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
    day: date,
) -> tuple[float, str, float]:
    """Close a BUY that has no position row and no exit — a leg nothing else can see.

    Two shapes reach here: the retired pre-market path (a trade row, no cash debit, no
    position — the 2026-12-02..04 TLT rows) and a crash between the lane's trade insert and
    its cash write. They differ in exactly one fact, whether the cost was ever paid, and the
    entry marker records the balance the debit should have produced. Comparing it with the
    real balance answers the question instead of guessing:

    - no marker -> written before the protocol existed -> never paid, credit the PnL;
    - cash at or below the recorded balance -> paid, return the full proceeds;
    - cash higher by the notional -> the debit never ran, credit the PnL only.

    Crediting proceeds on an unpaid leg invents the cost basis; crediting only the PnL on a
    paid one loses the money. Neither is acceptable as a guess.
    """
    portfolio_id = str(portfolio["id"])
    qty = int(buy["quantity"])
    entry_price = float(buy["price"])
    realized = (price - entry_price) * qty
    pct = ((price / entry_price) - 1.0) * 100.0 if entry_price else 0.0
    cash_now = float(portfolio.get("cash_balance") or 0.0)
    notional = qty * entry_price

    paid = False
    recorded = parse_entry_marker(buy.get("reasoning"))
    if recorded is not None:
        if cash_now <= recorded + _TOLERANCE:
            paid = True
        elif abs(cash_now - (recorded + notional)) <= _TOLERANCE:
            paid = False
        else:
            logger.warning(
                f"[daily-session] orphan {lane.ticker} BUY for {portfolio['owner_id']}: cash "
                f"{cash_now:.2f} matches neither {recorded:.2f} nor {recorded + notional:.2f}; "
                f"crediting PnL only and leaving the drift visible"
            )

    credit = qty * price if paid else realized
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
            "reasoning": credit_marker(cash_now + credit),
        }
    ).execute()
    set_portfolio_cash(client, portfolio, cash_now + credit, day)
    client.table("trades").update({"realized_pnl": realized, "realized_pnl_pct": pct}).eq("id", buy["id"]).execute()
    mark_credited(client, trade_id)

    logger.warning(
        f"[daily-session] settled an orphan {lane.ticker} BUY for {portfolio['owner_id']} "
        f"({qty} @ {entry_price:.2f} on {str(buy['executed_at'])[:10]}, "
        f"{'paid' if paid else 'unpaid'} row) at {price:.2f}: pnl {realized:+.2f}, credited {credit:+.2f}"
    )
    return realized, trade_id, credit
