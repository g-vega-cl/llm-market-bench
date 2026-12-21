"""The receipt sweep loop: one sender, 30 s cadence, session-bounded."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from core.config import logger
from trading.tape_stream import TapeBroadcaster

RECEIPT_INTERVAL_SECONDS = 30
# Inside the 150 s flatten window the idle sleep is the difference between one pass and
# two: a pass is bounded by the venue calls, so re-enter as soon as it finishes.
FLATTEN_INTERVAL_SECONDS = 5


async def run_receipt_loop(
    interval_seconds: int = 30,
    broadcaster: TapeBroadcaster | None = None,
) -> None:
    """The single owner of receipts: sweep, retry, flatten, alert.

    One actor by design. Two would race the 60 s grace and put a second order on the
    venue for one trade, which is the failure this whole change exists to remove.
    """
    from core.db import get_db_client
    from execution.attestation import (
        alert_unmirrored_session,
        drain_pending_receipts,
        drain_unattested_trades,
        flatten_receipts,
        in_flatten_window,
    )
    from execution.flatten import FLATTEN_CLOSE_MARGIN_SECONDS
    from trading.market_calendar import get_market_calendar

    logger.info(f"Starting receipt loop (interval={interval_seconds}s)")
    while True:
        now_et = datetime.now(ZoneInfo("America/New_York"))
        in_window = False
        try:
            session = get_market_calendar().session_for(now_et.date())
            close_et = session[1] if session else None
            in_window = close_et is not None and in_flatten_window(now_et, close_et)
            if in_window and close_et is not None:
                # Drain only current-session NULL/ERROR unattested legs before the pre-close
                # margin (close - 5s) so failed 15:57 exits don't deadlock overnight, while
                # never sending stale PENDING_OPEN/EXPIRED/CANCELED retries before flatten.
                if now_et < close_et - timedelta(seconds=FLATTEN_CLOSE_MARGIN_SECONDS):
                    await drain_unattested_trades(statuses=(None, "ERROR"), close_et=close_et)
                await flatten_receipts(close_et=close_et)
            else:
                await drain_unattested_trades()
                await drain_pending_receipts()
            # One bounded tail after the close: the sweep names post-cutoff legs, but it
            # is not a loop-forever check (2026-12-14: four lanes re-alerted per tick).
            if close_et is not None and close_et - timedelta(seconds=90) <= now_et < close_et + timedelta(minutes=15):
                sb = get_db_client()
                await asyncio.to_thread(alert_unmirrored_session, sb)
            if broadcaster:
                broadcaster.record_loop_ok("receipts", interval_seconds)
        except Exception as exc:
            logger.exception("Receipt loop failed")
            if broadcaster:
                broadcaster.record_loop_error("receipts", type(exc).__name__, interval_seconds)
        await asyncio.sleep(min(interval_seconds, FLATTEN_INTERVAL_SECONDS) if in_window else interval_seconds)
