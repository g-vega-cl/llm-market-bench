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
