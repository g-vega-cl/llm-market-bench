"""Exit planning for the weekly sector lane: which entry legs are still owed.

Two decisions live here so the consensus and mechanical exits cannot drift apart:

* the exit row id is derived from the *entry* it closes (one ticker can hold two
  open entries, and a ``(day, ticker, signal)`` key would collide on the second),
* a leg is skipped only when its own exit row exists, or — on the transition
  session — when a legacy random-id exit row for that ticker already landed that
  ET day.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.config import logger
from execution.sector_ledger import EXIT_SIGNALS, exit_leg_id, session_day_of


@dataclass(frozen=True)
class ExitPlan:
    """The exit run's work list plus the evidence needed to repair it."""

    open_entries: list[dict[str, Any]]
    exit_id_by_entry: dict[str, str]
    entries_by_id: dict[str, dict[str, Any]]
    exits_by_id: dict[str, dict[str, Any]]


def plan_exits(
    all_trades: list[dict[str, Any]],
    portfolio_id: Any,
    session_day: str,
    entry_signals: tuple[str, ...],
    only_entry_ids: set[str] | None = None,
) -> ExitPlan:
    """Entries still open in this portfolio, keyed to the id that would close each.

    ``only_entry_ids`` narrows the work list to a caller's own selection. Without it
    the plan closes *every* open entry it finds, regardless of the date the caller
    asked about — which is why a settlement that identified one stranded cycle must
    pass the ids it found rather than let the exit re-plan the whole book.
    """
    existing_ids = {str(t["id"]) for t in all_trades if t.get("id")}
    entry_rows = [t for t in all_trades if t.get("id") and str(t.get("signal", "")).upper() in entry_signals]
    exit_rows = [t for t in all_trades if t.get("id") and str(t.get("signal", "")).upper() in EXIT_SIGNALS]
    exit_id_by_entry = {str(t["id"]): exit_leg_id(portfolio_id, t["id"]) for t in entry_rows}
    planned_exit_ids = set(exit_id_by_entry.values())
    legacy_exit_tickers = {
        str(t["ticker"]).upper()
        for t in exit_rows
        if session_day_of(t.get("executed_at")) == str(session_day)[:10] and str(t.get("id")) not in planned_exit_ids
    }

    open_entries = [
        t
        for t in entry_rows
        if t.get("realized_pnl") is None
        and exit_id_by_entry[str(t["id"])] not in existing_ids
        and str(t.get("ticker")).upper() not in legacy_exit_tickers
        and (only_entry_ids is None or str(t["id"]) in only_entry_ids)
    ]
    return ExitPlan(
        open_entries=open_entries,
        exit_id_by_entry=exit_id_by_entry,
        entries_by_id={str(t["id"]): t for t in entry_rows},
        exits_by_id={str(t["id"]): t for t in exit_rows},
    )


def _open_entries(
    client: Any,
    portfolio_id: Any,
    session_day: str,
    entry_signals: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Every entry row no exit row closes yet; callers choose the session scope."""
    res = (
        client.table("trades")
        .select("id, ticker, signal, quantity, price, executed_at, realized_pnl, realized_pnl_pct")
        .eq("portfolio_id", str(portfolio_id))
        .order("executed_at", desc=True)
        .execute()
    )
    return plan_exits(res.data or [], portfolio_id, session_day, entry_signals).open_entries


def open_entries_for(
    client: Any,
    portfolio_id: Any,
    session_day: str,
    entry_signals: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Open entry rows from a session *strictly earlier* than ``session_day``.

    A stranding is by definition a leg an earlier cycle left behind. Two rows must
    not be treated as one: legs stamped on ``session_day`` itself belong to the run
    in progress (a partial write whose rerun must still complete it, by leg id), and
    legs stamped *later* belong to a cycle that is already live — a backdated run
    (``--target-date``) must never hand those to an exit, which closes every open
    entry it is given regardless of date.

    The read is the same shape the exit path uses (full history, newest first); it
    is bounded by PostgREST's max-rows cap, which is ~1000 rows versus the ~110 this
    portfolio carries.
    """
    return [
        e
        for e in _open_entries(client, portfolio_id, session_day, entry_signals)
        if (session_day_of(e.get("executed_at")) or "") < str(session_day)[:10]
    ]


def refusal_for_open_legs(
    client: Any,
    portfolio_id: Any,
    session_day: str,
    entry_signals: tuple[str, ...],
    owner_id: str,
) -> dict[str, Any] | None:
    """Refuse a new cycle while any open leg is not this run's own, or None.

    The scope is ``!= session_day``, not "earlier": the write this guards is the
    ``portfolio_positions`` upsert on ``(portfolio_id, ticker)``, which replaces the
    row of a leg stamped *later* just as happily as an earlier one. A backdated run
    must be refused here, not merely kept away from the exit. Today's own legs are
    excluded because a partial write's rerun has to complete them by leg id.
    The caller settles the earlier cycles first; this is the guard that stops the
    write when settlement could not price a leg.
    """
    legs = [
        {
            "ticker": e.get("ticker"),
            "signal": e.get("signal"),
            "quantity": e.get("quantity"),
            "session": session_day_of(e.get("executed_at")),
        }
        for e in _open_entries(client, portfolio_id, session_day, entry_signals)
        if session_day_of(e.get("executed_at")) != str(session_day)[:10]
    ]
    if not legs:
        return None
    logger.error(
        f"{owner_id} still holds {len(legs)} open leg(s) from another session {legs}; refusing the "
        f"{session_day} entry rather than overwriting their position rows."
    )
    return {"status": "skipped", "reason": "Open legs from an earlier cycle", "open_legs": legs}


def repair_closed_entries(
    client: Any,
    exit_id_by_entry: dict[str, str],
    entries_by_id: dict[str, dict[str, Any]],
    exits_by_id: dict[str, dict[str, Any]],
) -> None:
    """Re-apply a landed exit row's PnL when the entry-stamp update failed.

    The exit row is the evidence that the leg closed; excluding the entry from
    every later run without repairing it would report an open trade forever.
    """
    for entry_id, exit_id in exit_id_by_entry.items():
        entry_row = entries_by_id.get(entry_id)
        exit_row = exits_by_id.get(exit_id)
        if not entry_row or not exit_row or entry_row.get("realized_pnl") is not None:
            continue
        if exit_row.get("realized_pnl") is None:
            continue
        try:
            client.table("trades").update(
                {
                    "realized_pnl": exit_row.get("realized_pnl"),
                    "realized_pnl_pct": exit_row.get("realized_pnl_pct"),
                }
            ).eq("id", entry_id).execute()
        except Exception as exc:
            logger.warning(f"Could not repair entry trade {entry_id} from its exit row: {exc}")
