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
) -> ExitPlan:
    """Entries still open in this portfolio, keyed to the id that would close each."""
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
    ]
    return ExitPlan(
        open_entries=open_entries,
        exit_id_by_entry=exit_id_by_entry,
        entries_by_id={str(t["id"]): t for t in entry_rows},
        exits_by_id={str(t["id"]): t for t in exit_rows},
    )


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
