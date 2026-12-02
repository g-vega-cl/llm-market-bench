"""Receipt-book upkeep: the session-close flatten and the venue cache refresh.

The receipt book drifts by one share per trade, so it is returned to flat once per
session inside ``[close - 10min, close)``. The window is not a convenience: a DAY
market order submitted after the bell is accepted by Alpaca and fills at the next
open, which would drift the account overnight while the ledger looked flat.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from core.config import logger
from core.time_utils import EASTERN_TZ
from execution.attestation import flatten_receipts, in_flatten_window
from trading.market_calendar import get_market_calendar


async def flatten_receipt_book_if_due(sb_client: Any) -> list[dict[str, Any]]:
    """Flatten every non-zero venue position once the closing window opens."""
    now = datetime.now(UTC)
    now_et = now.astimezone(EASTERN_TZ)
    try:
        session = await asyncio.to_thread(get_market_calendar().session_for, now_et.date())
    except Exception:
        logger.exception("Market calendar lookup failed; skipping receipt flatten")
        return []
    if session is None or not in_flatten_window(now_et, session[1]):
        return []
    results = await flatten_receipts(sb=sb_client, now_utc=now)
    if results:
        logger.info("Receipt flatten submitted %d order(s)", len(results))
    return results


async def refresh_receipt_cache(sb_client: Any) -> dict[str, int]:
    """Copy the venue's orders and fills into `order_attestations` (300 s cadence).

    The public endpoint reads that table, so it never calls Alpaca on a request path.
    """
    from audit.attestation_reconciler import refresh_attestations
    from execution.alpaca_broker import AlpacaBroker

    client = AlpacaBroker().client
    if client is None:
        return {"venue_records": 0, "written": 0}
    return await asyncio.to_thread(refresh_attestations, sb_client, client)


async def drain_receipts(sb_client: Any) -> int:
    """Attest today's unmirrored legs, submit parked receipts, retry dropped ones."""
    from execution.alpaca_broker import AlpacaBroker
    from execution.attestation import drain_pending_receipts, drain_unattested_trades

    broker = AlpacaBroker()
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


async def maybe_drain_receipts(state: Any, sb_client: Any, now_utc: datetime) -> None:
    """Throttled receipt drain for the 5 s lane: one cheap SELECT, then submit if needed."""
    last = getattr(state, "last_drain_utc", None)
    if last is not None and (now_utc - last).total_seconds() < DRAIN_INTERVAL_SECONDS:
        return
    state.last_drain_utc = now_utc
    await drain_receipts_safely(sb_client)
