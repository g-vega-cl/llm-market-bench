"""Leg identity, session-day scoping and stamps for the weekly sector lane.

The lane used to stamp every row with a fixed UTC literal (`13:30:00Z` for
entries, `20:00:00Z` for exits) and key its idempotency on that exact value.
Those literals are 09:30/16:00 ET only under EDT: in winter the rows read as a
pre-market entry and a 15:00 exit. And a whole-cycle guard keyed on one stamp
means a crash after three of eight legs strands the rest of the cycle forever.

So this module owns the two things the lane needs as values rather than
literals:

* the stamp is the instant the cycle decided (`decision_stamp`), and
* the idempotency claim is the leg itself — ``uuid5(portfolio, day, ticker,
  signal)`` — so a rerun completes the legs still missing and cannot
  double-book a leg that already landed.

``booked_legs`` reads the session day back instead of trusting a stamp, which is
what makes a legacy row (13:30Z) and a new row (now) the same claim on the
transition session.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from core.time_utils import EASTERN_TZ

NO_VENUE_EVIDENCE = "NO_MIRROR"
ENTRY_SIGNALS = ("BUY", "SHORT")
EXIT_SIGNALS = ("SELL", "COVER")

# A PostgREST read may be capped (hosted Supabase defaults to 1000 rows) and a
# capped read must never be mistaken for the whole ledger. 16 rows a week means
# years of headroom; below the ceiling the derivation is exact, at or above it the
# caller falls back to incrementing the stored balance instead of overwriting it.
LEDGER_ROW_CEILING = 1000


def decision_stamp(now: datetime | None = None) -> str:
    """UTC ISO stamp of the instant the cycle decided (second resolution)."""
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).replace(microsecond=0).isoformat()


def leg_id(portfolio_id: Any, session_day: str, ticker: str, signal: str) -> str:
    """Deterministic id for one leg of one session: the idempotency claim."""
    key = f"sector:{portfolio_id}:{str(session_day)[:10]}:{str(ticker).upper()}:{str(signal).upper()}"
    return str(uuid5(NAMESPACE_URL, key))


def exit_leg_id(portfolio_id: Any, entry_trade_id: Any) -> str:
    """Deterministic id for the exit that closes one entry row.

    Keyed on the entry, not on ``(day, ticker, signal)``: one ticker can hold two
    open entries at once (a leg left open by an unpriced quote, then a new cycle),
    and only an entry-keyed id lets both close without a duplicate-key abort.
    """
    return str(uuid5(NAMESPACE_URL, f"sector-exit:{portfolio_id}:{entry_trade_id}"))


def session_day_bounds_utc(session_day: str) -> tuple[str, str]:
    """``[00:00, 24:00)`` *Eastern* for a session day, as UTC ISO strings.

    ET, not UTC: an entry stamped 00:30Z belongs to the previous ET session, and a
    UTC-midnight window would leave it outside its own day.
    """
    day = datetime.fromisoformat(str(session_day)[:10]).replace(tzinfo=EASTERN_TZ)
    return day.astimezone(UTC).isoformat(), (day + timedelta(days=1)).astimezone(UTC).isoformat()


def session_day_of(stamp: Any) -> str | None:
    """ET session date for a stored ``executed_at``, or None when unparseable."""
    if not stamp:
        return None
    try:
        moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(EASTERN_TZ).date().isoformat()


def booked_legs(
    client: Any,
    portfolio_id: Any,
    session_day: str,
    signals: tuple[str, ...],
) -> set[tuple[str, str]]:
    """``(ticker, signal)`` legs already booked for this portfolio that session.

    Scoped to the ET session day rather than to a stamp, so the legacy literals
    (``13:30:00Z`` / ``20:00:00Z``) and the new stamps are the same claim. A failed
    read raises: booking over an unknown ledger is how a leg gets counted twice.
    """
    start, end = session_day_bounds_utc(session_day)
    res = (
        client.table("trades")
        .select("ticker,signal")
        .eq("portfolio_id", str(portfolio_id))
        .in_("signal", list(signals))
        .gte("executed_at", start)
        .lt("executed_at", end)
        .execute()
    )
    rows = getattr(res, "data", None) or []
    return {
        (str(row.get("ticker") or "").upper(), str(row.get("signal") or "").upper())
        for row in rows
        if row.get("ticker") and row.get("signal")
    }


def ledger_cash(rows: list[dict[str, Any]], initial_cash: float) -> float:
    """Cash a portfolio's trade rows imply, from the rows alone.

    The exit path credits cash once, after its loop. A crash between the last exit
    insert and that write used to lose the run's proceeds for good: the exit's
    deterministic id keeps the entry out of the next ``plan_exits``, so no rerun
    ever adds them back. Deriving the figure from the ledger makes a rerun repair
    an interrupted cycle instead of inheriting it.

    Only ``BUY`` moves cash out and only ``SELL`` moves it in; ``SHORT``/``COVER``
    legs are paper shorts whose effect on cash is their realized PnL.
    """
    cash = float(initial_cash)
    for row in rows:
        signal = str(row.get("signal") or "").upper()
        cost = row.get("total_cost")
        if cost is None:
            cost = float(row.get("price") or 0.0) * float(row.get("quantity") or 0.0)
        if signal == "BUY":
            cash -= float(cost)
        elif signal == "SELL":
            cash += float(cost)
        elif signal == "COVER":
            cash += float(row.get("realized_pnl") or 0.0)
    return cash
