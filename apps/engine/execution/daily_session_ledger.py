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


def ledger_marker(trade: dict[str, Any]) -> Any:
    """Read crash-recovery markers from ledger_note, falling back to legacy reasoning."""
    return trade.get("ledger_note") or trade.get("reasoning")


def _clean_rationale(value: Any) -> str | None:
    """Drop blank strings and legacy session-* ops markers before copying onto an exit row."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or text.startswith("session-"):
        return None
    return text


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
    parsed = parse_credit_marker(ledger_marker(trade))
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


def _rpc_payload(response: Any) -> dict[str, Any]:
    """PostgREST returns the function's jsonb as a dict (or a one-row list)."""
    data = getattr(response, "data", None)
    if isinstance(data, list):
        data = data[0] if data else None
    return data if isinstance(data, dict) else {}


def _call_rpc(client: Any, name: str, params: dict[str, Any]) -> dict[str, Any]:
    """Call one of the atomic leg functions, naming the migration when it is missing."""
    try:
        return _rpc_payload(client.rpc(name, params).execute())
    except Exception as exc:
        text = str(exc)
        if "PGRST202" in text or "42883" in text or "does not exist" in text:
            raise RuntimeError(
                f"{name} is not installed on this database: apply "
                "db/migrations/20261204190000_atomic_daily_session_legs.sql"
            ) from exc
        raise


def _entry_marker_text(cash_after: float) -> str:
    return f"{_ENTRY}:{cash_after:.2f}"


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
    client.table("trades").update({"ledger_note": CREDIT_DONE}).eq("id", trade_id).execute()


def open_leg(
    lane: Any,
    client: Any,
    portfolio: dict[str, Any],
    signal: str,
    quantity: int,
    price: float,
    stamp: str,
    trade_id: str,
    day: date,
    reasoning: str | None = None,
    reasoning_source: str | None = None,
) -> str:
    """Insert the entry, debit the cash and create the position in one transaction.

    Returns the alpaca status the row was written with. The broker receipt is still the
    caller's job: it is evidence about the venue, not part of the book.
    """
    # Only the lane decides this now: a SHORT on a mirroring lane is a real receipt on the
    # secondary account, so stamping NO_MIRROR on it would claim we skipped an order we
    # actually send. The broker's own write supersedes this once the venue answers.
    status = "NO_MIRROR" if not lane.mirror else None
    result = _call_rpc(
        client,
        "open_daily_session_leg",
        {
            "p_portfolio_id": str(portfolio["id"]),
            "p_trade_id": trade_id,
            "p_ticker": lane.ticker,
            "p_signal": signal,
            "p_quantity": int(quantity),
            "p_price": float(price),
            "p_executed_at": stamp,
            "p_alpaca_status": status,
            "p_perf_date": day.isoformat(),
            "p_reasoning": reasoning,
            "p_reasoning_source": reasoning_source,
        },
    )
    portfolio["cash_balance"] = result.get("cash_balance", portfolio.get("cash_balance"))
    return status or "SUBMITTED"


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
    reasoning: str | None = None,
    reasoning_source: str | None = None,
) -> tuple[float, str, bool]:
    """Sell the long in one transaction: SELL row, cash, entry stamp, position.

    The four writes commit together (see 20261204190000_atomic_daily_session_legs), so
    there is no interrupted state to recover — either the leg is still open, or it is
    closed and the proceeds are in the balance.
    """
    qty = int(position["quantity"])
    realized = (price - float(position["average_cost_basis"])) * qty
    trade_id = trade_id or str(uuid4())
    entry_reason = _clean_rationale((entry_trade or {}).get("reasoning"))
    reason = reasoning or entry_reason or f"Session close exit ({day.isoformat()})"
    source = reasoning_source or ("daily_prediction" if entry_reason else "system_op")
    result = _call_rpc(
        client,
        "close_daily_session_leg",
        {
            "p_portfolio_id": str(portfolio["id"]),
            "p_trade_id": trade_id,
            "p_entry_id": (entry_trade or {}).get("id"),
            "p_ticker": lane.ticker,
            "p_signal": "SELL",
            "p_quantity": qty,
            "p_price": float(price),
            "p_realized": realized,
            "p_credit": qty * price,
            "p_executed_at": stamp,
            "p_alpaca_status": None if lane.mirror else "NO_MIRROR",
            "p_perf_date": day.isoformat(),
            "p_clear_position": True,
            "p_reasoning": reason,
            "p_reasoning_source": source,
        },
    )
    portfolio["cash_balance"] = result.get("cash_balance", portfolio.get("cash_balance"))
    return float(result.get("realized_pnl", realized)), trade_id, True


def close_short(
    lane: Any,
    client: Any,
    portfolio: dict[str, Any],
    short_trade: dict[str, Any],
    price: float,
    day: date,
    stamp: str,
    trade_id: str | None = None,
    reasoning: str | None = None,
    reasoning_source: str | None = None,
) -> tuple[float, str, bool]:
    """Cover the short in one transaction: COVER row, cash delta, entry stamp."""
    qty = int(short_trade["quantity"])
    entry_price = float(short_trade["price"])
    realized = (entry_price - price) * qty
    trade_id = trade_id or str(uuid4())
    short_reason = _clean_rationale(short_trade.get("reasoning"))
    reason = reasoning or short_reason or f"Session close cover ({day.isoformat()})"
    source = reasoning_source or ("daily_prediction" if short_reason else "system_op")
    result = _call_rpc(
        client,
        "close_daily_session_leg",
        {
            "p_portfolio_id": str(portfolio["id"]),
            "p_trade_id": trade_id,
            "p_entry_id": short_trade.get("id"),
            "p_ticker": lane.ticker,
            "p_signal": "COVER",
            "p_quantity": qty,
            "p_price": float(price),
            "p_realized": realized,
            "p_credit": realized,
            "p_executed_at": stamp,
            "p_alpaca_status": None if lane.mirror else "NO_MIRROR",
            "p_perf_date": day.isoformat(),
            "p_clear_position": False,
            "p_reasoning": reason,
            "p_reasoning_source": source,
        },
    )
    portfolio["cash_balance"] = result.get("cash_balance", portfolio.get("cash_balance"))
    return float(result.get("realized_pnl", realized)), trade_id, True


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
    """Close a BUY that has no position row and no exit — in one transaction.

    Two shapes reach here: the retired pre-market path (a trade row, no cash debit, no
    position) and a crash from before the atomic close existed. They differ in one fact,
    whether the cost was ever paid, and the entry marker records the balance the debit
    should have produced:

    - no marker -> written before the protocol -> never paid, credit the PnL;
    - cash at the recorded balance -> paid, return the full proceeds;
    - cash at that figure plus the notional -> the debit never ran, credit the PnL only;
    - anything else -> the cost basis is unprovable, so refuse rather than guess.
    """
    qty = int(buy["quantity"])
    entry_price = float(buy["price"])
    realized = (price - entry_price) * qty
    cash_now = float(portfolio.get("cash_balance") or 0.0)
    notional = qty * entry_price

    paid = False
    recorded = parse_entry_marker(ledger_marker(buy))
    if recorded is not None:
        if abs(cash_now - recorded) <= _TOLERANCE:
            paid = True
        elif abs(cash_now - (recorded + notional)) <= _TOLERANCE:
            paid = False
        else:
            logger.error(
                f"[daily-session] orphan {lane.ticker} BUY for {portfolio['owner_id']}: cash "
                f"{cash_now:.2f} matches neither {recorded:.2f} nor {recorded + notional:.2f}; "
                f"not settling it"
            )
            return 0.0, trade_id, False

    credit = qty * price if paid else realized
    result = _call_rpc(
        client,
        "close_daily_session_leg",
        {
            "p_portfolio_id": str(portfolio["id"]),
            "p_trade_id": trade_id,
            "p_entry_id": buy.get("id"),
            "p_ticker": lane.ticker,
            "p_signal": "SELL",
            "p_quantity": qty,
            "p_price": float(price),
            "p_realized": realized,
            "p_credit": credit,
            "p_executed_at": stamp,
            "p_alpaca_status": None if lane.mirror else "NO_MIRROR",
            "p_perf_date": day.isoformat(),
            "p_clear_position": False,
            "p_reasoning": f"Stale orphan BUY settlement ({day.isoformat()})",
            "p_reasoning_source": "system_op",
        },
    )
    portfolio["cash_balance"] = result.get("cash_balance", portfolio.get("cash_balance"))

    logger.warning(
        f"[daily-session] settled an orphan {lane.ticker} BUY for {portfolio['owner_id']} "
        f"({qty} @ {entry_price:.2f} on {str(buy['executed_at'])[:10]}, "
        f"{'paid' if paid else 'unpaid'} row) at {price:.2f}: pnl {realized:+.2f}, credited {credit:+.2f}"
    )
    return realized, trade_id, True
