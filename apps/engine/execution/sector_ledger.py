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


async def attest_sector_trades(
    client: Any,
    lane: str,
    trades: list[dict[str, Any]],
    now: datetime | None = None,
) -> int:
    """Attest newly inserted sector entry/exit legs inline when Alpaca is enabled.

    Leaves legs as ``NO_MIRROR`` when ``ALPACA_ENABLED`` is false so offline/test
    runs never hit the ``NO_MIRROR -> DISABLED`` DB transition guard, and logs
    without raising so a broker failure never aborts ledger cash updates.
    """
    from core.config import ALPACA_ENABLED, logger

    if not ALPACA_ENABLED or not trades:
        return 0

    from execution.attestation import attest_trade

    attested = 0
    for trade in trades:
        trade_id = trade.get("trade_id") or trade.get("id")
        ticker = trade.get("ticker")
        signal = trade.get("signal") or ("BUY" if trade.get("side") == "LONG" else "SHORT")
        if not trade_id or not ticker or not signal:
            continue
        try:
            result = await attest_trade(
                lane=lane,
                ticker=str(ticker),
                signal=str(signal),
                trade_id=trade_id,
                sb=client,
                submitted_at=now,
            )
            if result.get("status") in ("SUBMITTED", "FILLED", "PENDING_OPEN"):
                attested += 1
        except Exception:
            logger.exception("Inline attestation failed for sector leg %s %s (%s)", lane, ticker, trade_id)
    return attested


def sized_legs(
    sectors: list[str],
    price_map: dict[str, float],
    per_alloc: float,
    slip_factor: float,
    side: str,
):
    """Yield ``(ticker, shares, entry_price)`` for the legs this cycle can size."""
    price_mult = (1.0 + slip_factor) if side == "LONG" else (1.0 - slip_factor)
    for ticker in sectors:
        p = price_map.get(ticker)
        if not p or p <= 0:
            continue
        entry_p = p * price_mult
        shares = int(per_alloc // entry_p) if entry_p > 0 else 0
        if shares <= 0:
            continue
        yield ticker, shares, entry_p


def enter_sector_legs(
    client: Any,
    portfolio_id: str,
    sized: list[tuple[str, int, float]],
    side: str,
    session_day: str,
    stamp: str,
    booked: set[tuple[str, str]],
    dry_run: bool,
    *,
    reasons_by_ticker: dict[str, str] | None = None,
    default_reason: str | None = None,
    reasoning_source: str | None = None,
) -> list[dict[str, Any]]:
    """Enter LONG or SHORT sector leg positions and record trades."""
    from core.config import logger

    entered = []
    is_long = side == "LONG"
    signal = "BUY" if is_long else "SHORT"

    for ticker, shares, entry_p in sized:
        if (ticker.upper(), signal) in booked:
            logger.info(f"Sector leg {ticker} {signal} already booked for {session_day}; skipping.")
            continue

        trade_id = leg_id(portfolio_id, session_day, ticker, signal)
        reason_text = (reasons_by_ticker or {}).get(ticker.upper()) or default_reason
        trade_record: dict[str, Any] = {
            "id": trade_id,
            "portfolio_id": portfolio_id,
            "ticker": ticker,
            "signal": signal,
            "quantity": shares,
            "price": entry_p,
            "total_cost": shares * entry_p,
            "executed_at": stamp,
            "alpaca_status": NO_VENUE_EVIDENCE,
            "reasoning": reason_text,
            "reasoning_source": reasoning_source,
        }
        if not dry_run:
            client.table("trades").insert(trade_record).execute()
            if is_long:
                client.table("portfolio_positions").upsert(
                    {
                        "portfolio_id": portfolio_id,
                        "ticker": ticker,
                        "quantity": shares,
                        "average_cost_basis": entry_p,
                        "last_updated_at": datetime.now(UTC).isoformat(),
                    },
                    on_conflict="portfolio_id,ticker",
                ).execute()
        entered.append(
            {
                "ticker": ticker,
                "side": side,
                "signal": signal,
                "shares": shares,
                "entry_price": entry_p,
                "trade_id": trade_id,
            }
        )
    return entered


def all_legs_booked(planned: list[tuple[str, str]], booked: set[tuple[str, str]]) -> bool:
    """True when every leg this cycle would write is already in the ledger."""
    return bool(planned) and all((ticker.upper(), signal) in booked for ticker, signal in planned)
