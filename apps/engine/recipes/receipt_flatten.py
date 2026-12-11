"""Receipt-book upkeep: the session-close flatten and the venue cache refresh.

The receipt book drifts by one share per trade, so it is returned to flat once per
session inside ``[close - 150s, close)`` — from 15:57:30, after the intraday family's
15:57 exits. The window is not a convenience: a DAY
market order submitted after the bell is accepted by Alpaca and fills at the next
open, which would drift the account overnight while the ledger looked flat.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from core.config import logger
from core.time_utils import EASTERN_TZ
from execution.attestation import (
    FLATTEN_LEAD_SECONDS,
    FLATTEN_PREFIX,
    flatten_receipts,
    in_flatten_window,
    trading_day_start_utc_iso,
)
from trading.market_calendar import get_market_calendar

# States already logged per session-day: the maintenance loop ticks every 30 s inside the
# closing ten minutes, so an unconditioned log would bury the one line that matters. Only the
# once-per-day notices live here — the post-close verdict reads the receipt book instead,
# because a restart wipes this dict and would otherwise report a healthy session as missed.
_window_states: dict[str, set[str]] = {}


def _say_once(day: str, state: str, level: int, message: str, *args: Any) -> None:
    """Log ``message`` once per session-day per state, keeping only recent days."""
    states = _window_states.setdefault(day, set())
    if state in states:
        return
    states.add(state)
    for stale in [d for d in _window_states if d < day]:
        del _window_states[stale]
    logger.log(level, message, *args)


def _flatten_rows_today(sb_client: Any, now: datetime) -> int | None:
    """Today's flatten receipts, or None when the book cannot be read."""
    try:
        res = (
            sb_client.table("order_attestations")
            .select("client_order_id", count="exact")
            .eq("kind", FLATTEN_PREFIX)
            .gte("submitted_at", trading_day_start_utc_iso(now))
            .limit(1)
            .execute()
        )
    except Exception:
        # The caller reports "unverified" once; a traceback here would print every 300 s.
        return None
    total = getattr(res, "count", None)
    if isinstance(total, int):
        return total
    # No Content-Range means no count: `len(rows)` of a limit(1) select is 1, not the total.
    return None


async def flatten_receipt_book_if_due(sb_client: Any, *, now: datetime | None = None) -> list[dict[str, Any]]:
    """Flatten every non-zero venue position once the closing window opens.

    Every close-band decline is named. Until 2026-12-11 this function returned ``[]`` silently
    whenever it was outside the window, so two sessions with zero flatten rows looked identical
    to two sessions with nothing to flatten and nobody could tell which branch had run.
    """
    now = now or datetime.now(UTC)
    now_et = now.astimezone(EASTERN_TZ)
    day = now_et.date().isoformat()
    try:
        session = await asyncio.to_thread(get_market_calendar().session_for, now_et.date())
    except Exception:
        logger.exception("Market calendar lookup failed; skipping receipt flatten")
        return []
    if session is None:
        # A weekend or a holiday is not a fault: note it once, at INFO.
        _say_once(day, "no-session", logging.INFO, "Flatten skipped: no trading session on %s", day)
        return []
    close_et = session[1]
    if in_flatten_window(now_et, close_et):
        _say_once(
            day,
            "window",
            logging.INFO,
            "Flatten window open at %s ET; flattening every receipt position",
            now_et.strftime("%H:%M:%S"),
        )
    elif now_et >= close_et:
        # Judge the day by the receipt book, not by this process's memory: a worker that
        # restarted after the bell has no memory of a window it did enter, and one that did
        # enter can prove it with a row. The count includes rows whose submit failed, so a
        # flatten that fired and errored is the close check's positions half, not this line's.
        rows = _flatten_rows_today(sb_client, now)
        if rows == 0:
            _say_once(
                day,
                "window-missed",
                logging.WARNING,
                "Flatten window missed for %s: no flatten receipt exists and no tick landed in [%s, %s) ET",
                day,
                (close_et - timedelta(seconds=FLATTEN_LEAD_SECONDS)).strftime("%H:%M:%S"),
                close_et.strftime("%H:%M:%S"),
            )
        elif rows is None:
            _say_once(
                day,
                "window-unverified",
                logging.INFO,
                "Flatten for %s could not be verified: today's flatten row count is unreadable",
                day,
            )
        return []
    else:
        return []
    results = await flatten_receipts(sb=sb_client, now_utc=now)
    if results:
        logger.info("Receipt flatten submitted %d order(s)", len(results))
    return results


async def refresh_receipt_cache(sb_client: Any) -> dict[str, int]:
    """Copy both accounts' orders and fills into `order_attestations` (300 s cadence).

    The public endpoint reads that table, so it never calls Alpaca on a request path.
    Each account is read with its own credentials: the activities endpoint is scoped to
    the key that calls it, so a single read would silently miss the other account's fills.
    """
    from audit.attestation_reconciler import refresh_attestations
    from core.config import (
        ALPACA_API_KEY,
        ALPACA_API_KEY_ACC0002,
        ALPACA_SECRET_KEY,
        ALPACA_SECRET_KEY_ACC0002,
    )
    from execution.alpaca_broker import AlpacaBroker
    from execution.venue_side import PRIMARY, SECONDARY

    broker = AlpacaBroker()
    try:
        # Resolves both account numbers once per cycle; without this the cache rows below
        # are written with venue_account NULL, which is the column the acceptance query
        # reads. One get_account per account every 300 s, not per order.
        await broker.verify_accounts()
    except Exception:
        logger.exception("Receipt cache: account verification failed; rows may land unstamped")
    pairs = {
        PRIMARY: (ALPACA_API_KEY, ALPACA_SECRET_KEY),
        SECONDARY: (ALPACA_API_KEY_ACC0002, ALPACA_SECRET_KEY_ACC0002),
    }
    totals: dict[str, int] = {}
    for label, client in broker.clients.items():
        key, secret = pairs.get(label, (None, None))
        if not key or not secret:
            logger.warning("Receipt cache: no credentials for the %s account; skipping", label)
            continue
        account = broker.account_for_side("buy" if label == PRIMARY else "sell")
        counts = await asyncio.to_thread(
            refresh_attestations,
            sb_client,
            client,
            venue_account=account,
            key=key,
            secret=secret,
        )
        for name, value in counts.items():
            totals[name] = totals.get(name, 0) + int(value)
    return totals


async def drain_receipts(sb_client: Any) -> int:
    """Attest today's unmirrored legs, submit parked receipts, retry dropped ones."""
    from execution.alpaca_broker import AlpacaBroker
    from execution.attestation import drain_pending_receipts, drain_unattested_trades

    broker = AlpacaBroker()
    try:
        # Once per cycle, not per order: this is what makes `venue_account` storable on
        # the receipt rows this drain writes.
        await broker.verify_accounts()
    except Exception:
        logger.exception("Receipt drain: account verification failed; rows may land unstamped")
    newly = await drain_unattested_trades(sb=sb_client, broker=broker)
    retried = await drain_pending_receipts(sb=sb_client, broker=broker)
    return newly + retried


async def drain_receipts_safely(sb_client: Any) -> int:
    """`drain_receipts`, but a failure is logged instead of aborting the lane tick."""
    try:
        return await drain_receipts(sb_client)
    except Exception:
        logger.exception("Receipt drain failed; retrying next tick")
        return 0


DRAIN_INTERVAL_SECONDS = 30

# The flatten's window is 150 s wide, so a 300 s maintenance cadence samples it about half
# the time and misses it outright on the rest — leaving both accounts holding positions
# overnight. Inside the closing ten minutes the loop ticks at this cadence instead.
MAINTENANCE_INTERVAL_SECONDS = 300
CLOSING_TICK_SECONDS = 30
CLOSING_WINDOW_MINUTES = 10


def maintenance_tick_seconds(now_et: datetime, interval: float = MAINTENANCE_INTERVAL_SECONDS) -> float:
    """How long the maintenance loop should sleep after this tick.

    ``interval`` is the caller's normal cadence, so a caller (or a test) that owns that
    number keeps owning it.
    """
    try:
        session = get_market_calendar().session_for(now_et.date())
        if session is not None:
            close_et = session[1]
            if close_et - timedelta(minutes=CLOSING_WINDOW_MINUTES) <= now_et < close_et:
                return CLOSING_TICK_SECONDS
    except Exception:
        logger.exception("Maintenance tick could not read the session; using the long interval")
    return interval


async def maybe_drain_receipts(state: Any, sb_client: Any, now_utc: datetime) -> None:
    """Throttled receipt drain for the 5 s lane: one cheap SELECT, then submit if needed."""
    last = getattr(state, "last_drain_utc", None)
    if last is not None and (now_utc - last).total_seconds() < DRAIN_INTERVAL_SECONDS:
        return
    state.last_drain_utc = now_utc
    await drain_receipts_safely(sb_client)
