"""Money-moving primitives for the daily session lanes.

Split out of `daily_session_orders` because these are the writes where ordering is the
whole design. PostgREST gives us no transaction, so every intermediate state has to be
*decidable* by the next tick rather than guessed at.

The markers carry both numbers the decision needs:

    session-exit:pending:<cash_after>:<proceeds>    on a SELL/COVER row
    session-entry:cash:<cash_after_the_debit>       on a BUY row

A bare "pending" flag cannot answer the only question the recovery asks — did the money
move? — because a crash after the cash write and a crash before it leave the same flag.
With both figures on the row, the next tick compares the portfolio's balance and lands on
one of three answers: at the post-credit figure (done), at the pre-credit figure (finish
it), or neither (do not guess — leave it visible).
"""

from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4

from core.config import logger

CREDIT_DONE = "session-exit:credited"
_PENDING = "session-exit:pending"
_ENTRY = "session-entry:cash"
_TOLERANCE = 0.01


def credit_marker(cash_after: float, proceeds: float, entry_id: str | None = None) -> str:
    tail = f":{entry_id}" if entry_id else ""
    return f"{_PENDING}:{cash_after:.2f}:{proceeds:.2f}{tail}"


def parse_credit_marker(reasoning: Any) -> tuple[float, float | None, str | None] | None:
    """`(cash_after, proceeds_or_None)` from a pending marker, or None.

    The first version of this protocol wrote only the balance. Those rows are still in the
    table if anything crashed under it, so a one-number marker parses with `None` for the
    proceeds and the caller derives them from the row's quantity and price. The trailing
    entry id, when present, says exactly which leg this exit closed.
    """
    text = str(reasoning or "")
    if not text.startswith(f"{_PENDING}:"):
        return None
    parts = text.split(":")
    try:
        if len(parts) >= 4:
            return float(parts[2]), float(parts[3]), (parts[4] if len(parts) > 4 else None)
        if len(parts) == 3:
            return float(parts[2]), None, None
    except ValueError:
        return None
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
    """`done`, `credit` or `unknown`, from the two balances the row recorded.

    - at the post-credit figure (or above it): the credit landed;
    - at the pre-credit figure: it did not, finish it;
    - neither: something else moved the balance. Guessing here is how a recovery either
      pays twice or silently drops the proceeds, so it refuses and says so.

    A row with no marker predates this protocol: its writer credited before recording
    anything, so the only safe reading is "done" — the opposite would re-pay every
    historical exit the first time it was inspected.
    """
    parsed = parse_credit_marker(trade.get("reasoning"))
    if parsed is None:
        return "done"
    after, proceeds, _entry_id = parsed
    if proceeds is None:
        proceeds = float(trade.get("quantity") or 0.0) * float(trade.get("price") or 0.0)
    # Two equality tests, never a >=: a losing exit credits a negative amount, so the
    # pre-credit balance sits *above* the post-credit one and an inequality reads it as
    # already paid — the loss would then never be posted.
    if abs(cash_now - after) <= _TOLERANCE:
        return "done"
    if abs(cash_now - (after - proceeds)) <= _TOLERANCE:
        return "credit"
    return "unknown"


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


def set_cash_only(client: Any, portfolio: dict[str, Any], cash: float) -> None:
    """Move cash without touching equity: at entry the position carries the rest of the book.

    Writing `total_equity = cash` here is a regression the first version shipped with: the
    portfolio then reports equity equal to its residual cash for the whole session, and a
    failed exit freezes that understated figure into the day's performance row.
    """
    client.table("portfolios").update(
        {
            "cash_balance": cash,
            "buying_power": cash,
            "excess_liquidity": cash,
            "last_updated_at": datetime.now(UTC).isoformat(),
        }
    ).eq("id", str(portfolio["id"])).execute()


def set_portfolio_cash(
    client: Any,
    portfolio: dict[str, Any],
    value: float,
    day: date,
    *,
    expected: float | None = None,
) -> bool:
    """Set a flat balance, optionally only if it still holds `expected` (compare-and-set).

    Every write here is read-modify-write on an absolute figure, so without the conditional
    a second writer — the daemon and a manual `daily-trade` in the same window — can clobber
    a balance that moved between the read and the write. Filtering on the expected value
    makes the write lose cleanly instead, and the caller leaves its marker pending for the
    next tick to re-read.

    The value is NOT clamped at zero: a loss larger than the residual cash is normal (the
    entry invests `cash // price`), and clamping stored a balance the row's own marker could
    never match again.
    """
    portfolio_id = str(portfolio["id"])
    query = (
        client.table("portfolios")
        .update(
            {
                "cash_balance": value,
                "total_equity": value,
                "realized": value,
                "buying_power": value,
                "excess_liquidity": value,
                "last_updated_at": datetime.now(UTC).isoformat(),
            }
        )
        .eq("id", str(portfolio_id))
    )
    if expected is not None:
        query = query.eq("cash_balance", expected)
    written = getattr(query.execute(), "data", None)

    # The client sends `Prefer: return=representation`, so the PATCH reports the rows it
    # actually matched. A filtered update that matched nothing returns an empty list — the
    # CAS outcome, without a second read that a third writer could falsify.
    if expected is not None:
        if written is not None:
            landed = bool(written)
        else:  # pragma: no cover - only if the client stops echoing rows
            fresh = (
                client.table("portfolios").select("cash_balance").eq("id", str(portfolio_id)).limit(1).execute()
            ).data or []
            landed = bool(fresh) and abs(float(fresh[0].get("cash_balance") or 0.0) - value) <= _TOLERANCE
        if not landed:
            logger.warning(
                f"[daily-session] cash write for {portfolio_id} did not land: the balance is no "
                f"longer {expected!r}, so another writer moved it"
            )
            return False
    try:
        write_performance(client, portfolio_id, day, value)
    except Exception:
        # The balance is already correct; a lost snapshot is repaired by the next close or
        # by the auditor, and must not roll back the money that just moved.
        logger.exception(f"[daily-session] cash set for {portfolio_id} but the {day} snapshot failed")
    portfolio["cash_balance"] = value
    return True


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
) -> tuple[float, str, bool]:
    """Sell the long: SELL row (carrying both balances), cash, entry stamp, position.

    The SELL row goes first because it is the record the recovery reads. If the cash write
    never happens the row still says where the balance should be and where it is now, so
    the next tick finishes it; if it does happen the two agree and only the position is
    left. The position goes last: a crash there leaves a sale that is booked and paid —
    visible and repairable — rather than proceeds that vanish.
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
        "reasoning": credit_marker(cash_before + qty * price, qty * price, (entry_trade or {}).get("id")),
    }
    if not lane.mirror:
        # A NULL status would be picked up by the Alpaca NULL-repair pass and queried
        # against a broker this lane never called.
        payload["alpaca_status"] = "NO_MIRROR"
    client.table("trades").insert(payload).execute()

    if not set_portfolio_cash(client, portfolio, cash_before + qty * price, day, expected=cash_before):
        # The balance moved under us. Leave the marker pending; the next tick re-reads it.
        logger.warning(f"[daily-session] close of {portfolio_id} deferred: cash moved during the write")
        return realized, trade_id, False

    if entry_trade and entry_trade.get("realized_pnl") is None:
        client.table("trades").update({"realized_pnl": realized, "realized_pnl_pct": pct}).eq(
            "id", entry_trade["id"]
        ).execute()

    mark_credited(client, trade_id)
    client.table("portfolio_positions").delete().eq("portfolio_id", portfolio_id).eq("ticker", lane.ticker).execute()
    return realized, trade_id, True


def close_short(
    lane: Any,
    client: Any,
    portfolio: dict[str, Any],
    short_trade: dict[str, Any],
    price: float,
    day: date,
    stamp: str,
    trade_id: str | None = None,
) -> tuple[float, str, bool]:
    """Cover the short: COVER row, cash, then stamp the entry.

    The entry stamp comes last on purpose: `open_short` finds legs by `realized_pnl IS
    NULL`, so stamping it before the cash moves hides a leg that has not been paid.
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
            "reasoning": credit_marker(cash_before + realized, realized, short_trade.get("id")),
        }
    ).execute()

    if not set_portfolio_cash(client, portfolio, cash_before + realized, day, expected=cash_before):
        logger.warning(f"[daily-session] cover of {portfolio_id} deferred: cash moved during the write")
        return realized, trade_id, False
    client.table("trades").update({"realized_pnl": realized, "realized_pnl_pct": pct}).eq(
        "id", short_trade["id"]
    ).execute()
    mark_credited(client, trade_id)
    return realized, trade_id, True


def settle_orphan_buy(
    lane: Any,
    client: Any,
    portfolio: dict[str, Any],
    buy: dict[str, Any],
    price: float,
    stamp: str,
    trade_id: str,
    day: date,
) -> tuple[float, str, bool]:
    """Close a BUY that has no position row and no exit — a leg nothing else can see.

    Two shapes reach here: the retired pre-market path (a trade row, no cash debit, no
    position — the 2026-12-02..04 TLT rows) and a crash between the lane's trade insert and
    its cash write. They differ in exactly one fact, whether the cost was ever paid, and the
    entry marker records the balance the debit should have produced:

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
        if abs(cash_now - recorded) <= _TOLERANCE:
            paid = True
        elif abs(cash_now - (recorded + notional)) <= _TOLERANCE:
            paid = False
        else:
            # Neither figure matches, so whether the cost was paid is unknown. Crediting
            # the PnL only would drop a paid leg's notional; crediting the proceeds would
            # invent one that was never paid. Neither is a guess worth making: leave the
            # BUY open, say so, and let a human look.
            logger.error(
                f"[daily-session] orphan {lane.ticker} BUY for {portfolio['owner_id']}: cash "
                f"{cash_now:.2f} matches neither {recorded:.2f} nor {recorded + notional:.2f}; "
                f"not settling it"
            )
            return 0.0, trade_id, False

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
            "reasoning": credit_marker(cash_now + credit, credit, buy["id"]),
        }
    ).execute()
    if not set_portfolio_cash(client, portfolio, cash_now + credit, day, expected=cash_now):
        logger.warning(f"[daily-session] orphan settlement for {portfolio_id} deferred: cash moved")
        return realized, trade_id, False
    client.table("trades").update({"realized_pnl": realized, "realized_pnl_pct": pct}).eq("id", buy["id"]).execute()
    mark_credited(client, trade_id)

    logger.warning(
        f"[daily-session] settled an orphan {lane.ticker} BUY for {portfolio['owner_id']} "
        f"({qty} @ {entry_price:.2f} on {str(buy['executed_at'])[:10]}, "
        f"{'paid' if paid else 'unpaid'} row) at {price:.2f}: pnl {realized:+.2f}, credited {credit:+.2f}"
    )
    return realized, trade_id, True
