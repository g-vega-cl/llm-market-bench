"""Exit planning for the weekly sector lane: which entry legs are still owed.

Two decisions live here so the consensus and mechanical exits cannot drift apart:

* the exit row id is derived from the *entry* it closes (one ticker can hold two
  open entries, and a ``(day, ticker, signal)`` key would collide on the second),
* a leg is skipped only when its own exit row exists, or — on the transition
  session — when a legacy random-id exit row for that ticker already landed that
  ET day.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from core.config import logger
from execution.sector_ledger import (
    EXIT_SIGNALS,
    LEDGER_ROW_CEILING,
    exit_leg_id,
    ledger_cash,
    session_day_of,
)

# The read is paged because a single response can be capped, and a cap below the page
# size returns a short first page that is indistinguishable from the last one.
SECTOR_PAGE_SIZE = 1000
SECTOR_READ_CAP = 20000

_COMPLETE = "complete"
_TRUNCATED = "truncated"
_UNVERIFIED = "unverified"
_BOUNDED = "bounded"

_OPEN_ENTRY_COLUMNS = "id, ticker, signal, quantity, price, executed_at, realized_pnl, realized_pnl_pct"
_PLAN_COLUMNS = "id, ticker, signal, quantity, price, total_cost, executed_at, realized_pnl, realized_pnl_pct, reasoning, reasoning_source"


class SectorReadIncomplete(RuntimeError):
    """The ledger read could not be shown to be whole."""

    def __init__(self, portfolio_id: Any, collected: int, expected: int | None, status: str) -> None:
        self.portfolio_id = portfolio_id
        self.collected = collected
        self.expected = expected
        self.status = status
        super().__init__(
            f"trades read for portfolio {portfolio_id} returned {collected} of "
            f"{expected if expected is not None else '?'} rows ({status})"
        )


def strict_reads() -> bool:
    """Whether an incomplete ledger read fails closed; read per call so a restart is enough."""
    return os.getenv("SECTOR_READ_STRICT", "").strip().lower() in {"1", "true", "yes"}


def read_trades(client: Any, portfolio_id: Any, columns: str) -> tuple[list[dict[str, Any]], str]:
    """Every trade row for one book, paged until the data is exhausted.

    Ordering is ``executed_at`` then ``id``: a cycle's legs share one decision stamp, and
    offset paging over a tied key can repeat or skip a row. The loop stops on an empty page
    or a satisfied exact count -- never on a short page, because a server cap below
    ``SECTOR_PAGE_SIZE`` returns a short first page that looks exactly like the end.
    """
    rows: list[dict[str, Any]] = []
    offset = 0
    expected: int | None = None
    while True:
        res = (
            client.table("trades")
            .select(columns, count="exact")
            .eq("portfolio_id", str(portfolio_id))
            .order("executed_at")
            .order("id")
            .range(offset, offset + SECTOR_PAGE_SIZE - 1)
            .execute()
        )
        raw = getattr(res, "data", None)
        # A client double whose response is a MagicMock would otherwise iterate forever.
        page = raw if isinstance(raw, list) else []
        reported = getattr(res, "count", None)
        if isinstance(reported, int):
            expected = reported
        rows.extend(page)
        if not page:
            break
        offset += len(page)
        if expected is not None and len(rows) >= expected:
            break
        if expected is None and len(page) < SECTOR_PAGE_SIZE:
            break
        if len(rows) >= SECTOR_READ_CAP:
            logger.error(f"Trade read for portfolio {portfolio_id} hit the {SECTOR_READ_CAP}-row bound.")
            return rows, _BOUNDED
    if expected is None:
        logger.error(f"Trade read for portfolio {portfolio_id} returned no count; completeness unverified.")
        return rows, _UNVERIFIED
    return (rows, _COMPLETE) if len(rows) == expected else (rows, _TRUNCATED)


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


def _open_entries_status(
    client: Any,
    portfolio_id: Any,
    session_day: str,
    entry_signals: tuple[str, ...],
) -> tuple[list[dict[str, Any]], str, int]:
    """Open entries, the read's completeness, and how many rows it collected."""
    rows, status = read_trades(client, portfolio_id, _OPEN_ENTRY_COLUMNS)
    if status != _COMPLETE:
        logger.error(f"Open-leg read for portfolio {portfolio_id} is {status} ({len(rows)} row(s)).")
    return plan_exits(rows, portfolio_id, session_day, entry_signals).open_entries, status, len(rows)


def _open_entries(
    client: Any,
    portfolio_id: Any,
    session_day: str,
    entry_signals: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Every entry row no exit row closes yet; callers choose the session scope.

    Raises ``SectorReadIncomplete`` when the read cannot be shown to be whole and strict
    mode is on. Log-only mode returns the rows it has and names the shortfall.
    """
    entries, status, collected = _open_entries_status(client, portfolio_id, session_day, entry_signals)
    if status != _COMPLETE and strict_reads():
        raise SectorReadIncomplete(portfolio_id, collected, None, status)
    return entries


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

    The read is paged to exhaustion and count-checked (``read_trades``), so it does not
    depend on a response cap existing. Measured 2026-12-09: no ``PGRST_DB_MAX_ROWS`` is
    configured, a plain unbounded GET returns 1942 rows, and the largest sector book holds
    113 rows with at most 5 open legs.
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
    entries, status, collected = _open_entries_status(client, portfolio_id, session_day, entry_signals)
    if status != _COMPLETE and strict_reads():
        logger.error(
            f"{owner_id}: ledger read is {status} ({collected} row(s)); refusing the {session_day} entry "
            "rather than writing a position over legs this run cannot see."
        )
        return {
            "status": "skipped",
            "reason": f"Ledger read {status}; open legs unknown",
            "open_legs": [],
        }
    legs = [
        {
            "ticker": e.get("ticker"),
            "signal": e.get("signal"),
            "quantity": e.get("quantity"),
            "session": session_day_of(e.get("executed_at")),
        }
        for e in entries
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


def reconcile_cash(client: Any, portfolio: Any, expected_cash: float) -> bool:
    """Write the ledger-derived cash figure when the portfolio row disagrees.

    Both exits credit cash once, after their loop, so a crash between the last
    exit insert and that write leaves the balance short of a leg that is already
    closed — and the next run cannot see the shortfall, because the exit row
    exists and ``plan_exits`` therefore treats the entry as done. Recomputing from
    the rows is what makes that cycle heal instead of staying lost.

    Called on the "no open entries" path too: every leg landing and the cash
    never landing is exactly the interrupted shape a rerun sees. ``total_equity``
    is left alone here — the marks loop owns it while a position is open.
    """
    current = float(getattr(portfolio, "cash_balance", 0.0) or 0.0)
    if abs(expected_cash - current) < 0.005:
        return False
    logger.warning(
        f"Cash for portfolio {getattr(portfolio, 'id', '?')} read {current:,.2f} but its ledger implies "
        f"{expected_cash:,.2f}; writing the ledger figure"
    )
    try:
        client.table("portfolios").update(
            {
                "cash_balance": expected_cash,
                "realized": expected_cash,
                "buying_power": expected_cash,
                "excess_liquidity": expected_cash,
                "last_updated_at": datetime.now(UTC).isoformat(),
            }
        ).eq("id", str(portfolio.id)).execute()
    except Exception:
        # A repair, not a precondition: the Friday exit must not abort because the
        # correcting write failed. The next run recomputes the same figure.
        logger.exception(f"Could not write the ledger-derived cash for portfolio {getattr(portfolio, 'id', '?')}")
        return False
    portfolio.cash_balance = expected_cash
    return True


def clear_closed_positions(client: Any, portfolio_id: Any, plan: ExitPlan) -> list[str]:
    """Drop ``portfolio_positions`` rows whose entry is closed and has no open leg.

    The exit loop clears the position of every leg it closes, so the one shape
    nothing repairs is the interrupted one: the exit row landed (``plan_exits``
    therefore never plans that entry again) while the position row still holds the
    shares. Once cash is derived from the ledger that leftover row is a *double
    count* — the proceeds in cash and the same lot in the mark — where it used to
    cancel an under-credited balance. Clearing it here is what keeps the repair
    from overstating equity.
    """
    # Classified from the whole book, never from `plan.open_entries`: that list is
    # narrowed by `only_entry_ids`, so reading "open" from it would delete the row
    # of a live leg the caller simply did not ask about.
    open_tickers: set[str] = set()
    closed_tickers: set[str] = set()
    for entry_id, entry in plan.entries_by_id.items():
        ticker = str(entry.get("ticker") or "").upper()
        if not ticker:
            continue
        closed = entry.get("realized_pnl") is not None or plan.exit_id_by_entry.get(entry_id) in plan.exits_by_id
        (closed_tickers if closed else open_tickers).add(ticker)
    cleared: list[str] = []
    for ticker in sorted(closed_tickers - open_tickers):
        try:
            client.table("portfolio_positions").delete().match(
                {"portfolio_id": str(portfolio_id), "ticker": ticker}
            ).execute()
        except Exception:
            # Same contract as the cash repair: a cleanup failure must not abort the
            # exit run and take the remaining legs' closes down with it.
            logger.exception(f"Could not clear the closed position row for {ticker}")
            continue
        cleared.append(ticker)
    if cleared:
        logger.warning(f"Cleared {len(cleared)} position row(s) whose exit had landed: {cleared}")
    return cleared


def load_exit_plan(
    client: Any,
    portfolio: Any,
    week_end_date: str,
    entry_signals: tuple[str, ...],
    only_entry_ids: set[str] | None,
    *,
    write: bool,
) -> tuple[list[dict[str, Any]], ExitPlan, str]:
    """Read the portfolio ledger, plan the exits, and repair the legs that landed.

    One read serves both the plan and the cash derivation, so a rerun decides from
    the same snapshot it credits from. The returned status is the read's completeness:
    in strict mode an incomplete read raises before ``if write:`` so no exit row lands
    without the cash credit that belongs to it.
    """
    rows, status = read_trades(client, portfolio.id, _PLAN_COLUMNS)
    if status != _COMPLETE:
        if strict_reads():
            raise SectorReadIncomplete(portfolio.id, len(rows), None, status)
        logger.error(
            f"Exit plan read for portfolio {portfolio.id} is {status} ({len(rows)} row(s)); "
            "cash will fall back to the stored figure."
        )
    plan = plan_exits(rows, portfolio.id, week_end_date, entry_signals, only_entry_ids=only_entry_ids)
    if write:
        # Repairing closed entries only touches pairs present in the read and is safe even
        # for a partial read; clearing positions is gated on a complete ledger below.
        repair_closed_entries(client, plan.exit_id_by_entry, plan.entries_by_id, plan.exits_by_id)
        if status == _COMPLETE:
            clear_closed_positions(client, portfolio.id, plan)
    return rows, plan, status


def apply_cash(
    client: Any,
    portfolio: Any,
    rows: list[dict[str, Any]],
    planned_exits: list[dict[str, Any]],
    initial_cash: float,
    *,
    write: bool,
    status: str | None = None,
) -> float:
    """Cash implied by the ledger after this run's exits, repaired when the read is whole.

    ``status`` is the read's completeness from ``load_exit_plan``. Only a complete read may
    be published as a balance: a prefix of the ledger is the one input that must never
    overwrite the stored figure, so anything else falls back to adding the planned movement
    onto it. ``status=None`` keeps the old length heuristic for callers that pass ``[]``.
    """
    if status == _COMPLETE:
        whole = True
    elif status is not None:
        # Explicit TRUNCATED/UNVERIFIED status must never authorize a durable cash overwrite,
        # even when the partial row count looks small.
        whole = False
    else:
        # Legacy callers that pass no status keep the old length heuristic.
        whole = len(rows) < LEDGER_ROW_CEILING
    if whole:
        expected = max(0.0, ledger_cash([*rows, *planned_exits], initial_cash))
        if write:
            reconcile_cash(client, portfolio, expected)
        return expected
    logger.error(
        f"Trade read for portfolio {getattr(portfolio, 'id', '?')} is {status or 'over the row ceiling'} "
        f"({len(rows)} row(s)); not deriving cash from a possibly partial ledger"
    )
    return max(0.0, ledger_cash(planned_exits, float(getattr(portfolio, "cash_balance", 0.0) or 0.0)))
