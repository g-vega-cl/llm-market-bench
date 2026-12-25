"""The pending-exit sweep: finish any close that left a balance behind.

Split from `daily_session_orders` for the 800-LOC ceiling. This is the one recovery
mechanism the lane has, so it is worth reading on its own.
"""

from datetime import date
from typing import Any

from core.config import logger
from execution import daily_session_reads as reads
from execution.daily_session_ledger import (
    CREDIT_DONE,
    credit_state,
    ledger_marker,
    mark_credited,
    parse_credit_marker,
    set_portfolio_cash,
)


def stamp_leg(client: Any, portfolio_id: str, trade_id: str, pnl: float | None) -> None:
    """Stamp one named leg — the one the exit row says it closed.

    Filtered by portfolio as well as id, so a marker naming another portfolio's trade is a
    no-op rather than a cross-book write, and by `realized_pnl IS NULL` so an already
    stamped leg is never overwritten.
    """
    if pnl is None:
        return
    client.table("trades").update({"realized_pnl": pnl}).eq("id", trade_id).eq("portfolio_id", portfolio_id).is_(
        "realized_pnl", "null"
    ).execute()


def stamp_open_short(client: Any, portfolio_id: str, lane: Any, pnl: float | None) -> None:
    """Carry a cover's PnL onto the short it closed, so the leg stops being 'open'.

    `open_short` finds legs by `realized_pnl IS NULL`; a cover that credited the cash but
    crashed before stamping leaves the leg visible and it gets covered a second time.
    """
    if pnl is None:
        return
    short = reads.open_short(client, portfolio_id, lane)
    if short is not None:
        client.table("trades").update({"realized_pnl": pnl}).eq("id", short["id"]).execute()


def reconcile_pending(client: Any, portfolio: dict[str, Any], lane: Any, day: date) -> tuple[int, list[str]]:
    """Finish any exit whose cash write did not land, whatever session it belongs to.

    The one mechanism the per-path recoveries kept missing. An interrupted COVER stamps its
    short before the cash lands, and an interrupted orphan writes a SELL that hides its BUY
    — in both shapes the leg queries can no longer see the leg, but the exit row still
    records both balances. Sweeping those rows first makes every close self-healing instead
    of needing a third recovery branch per shape.
    """
    completed = 0
    unresolved: list[str] = []
    portfolio_id = str(portfolio["id"])
    for row in reads.pending_exits(client, portfolio_id):
        if row.get("ledger_note") == CREDIT_DONE:
            continue
        cash_now = float(portfolio.get("cash_balance") or 0.0)
        state = credit_state(row, cash_now)
        if state == "unknown":
            logger.error(
                f"[daily-session] {portfolio['owner_id']}: exit {row['id']} is pending but the "
                f"balance matches neither side of it. Leaving it; this needs a human."
            )
            unresolved.append(str(row["id"]))
            continue
        if state == "credit":
            parsed = parse_credit_marker(ledger_marker(row))
            if parsed is None:  # pragma: no cover - credit_state implies a parse
                unresolved.append(str(row["id"]))
                continue
            logger.warning(f"[daily-session] completing the cash side of exit {row['id']} for {portfolio['owner_id']}")
            if not set_portfolio_cash(client, portfolio, parsed[0], day, expected=cash_now):
                # Someone else moved the balance between the read and the write. Leave the
                # row pending; the next tick re-reads it against the new figure.
                unresolved.append(str(row["id"]))
                continue
            completed += 1
        # Close the ledger side too: an exit that is paid but whose entry is still stamped
        # NULL keeps the leg visible to the next close, which would pay it a second time.
        # The marker names the leg when it can; stamping "the oldest open one" marks the
        # wrong trade when two are open and leaves the real one visible to a second close.
        named = (parse_credit_marker(ledger_marker(row)) or (None, None, None))[2]
        if named:
            stamp_leg(client, portfolio_id, str(named), row.get("realized_pnl"))
        elif row.get("signal") == "COVER":
            stamp_open_short(client, portfolio_id, lane, row.get("realized_pnl"))
        else:
            stamp_entry_pnl(
                client, portfolio_id, date.fromisoformat(str(row["executed_at"])[:10]), row.get("realized_pnl")
            )
        mark_credited(client, row["id"])
    return completed, unresolved


def stamp_entry_pnl(client: Any, portfolio_id: str, day: date, pnl: float | None) -> None:
    """Carry the realized PnL onto the entry row, which the audit reads."""
    if pnl is None:
        return
    entry = reads.entry_for_day(client, portfolio_id, day, "BUY")
    if entry is None:
        entry = reads.latest_trade(client, portfolio_id, "BUY")
    if entry is None or entry.get("realized_pnl") is not None:
        return
    client.table("trades").update({"realized_pnl": pnl}).eq("id", entry["id"]).execute()
