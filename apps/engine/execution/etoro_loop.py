"""Continuous daemon loop for the eToro 2-sleeve mirror (MiniPC single-writer)."""

from __future__ import annotations

import asyncio

from core.config import logger
from execution.etoro_mirror import (
    ETORO_ENABLED,
    ETORO_MODE,
    build_etoro_client,
    mirror_recent_trades,
    reconcile_pending_orders,
)
from trading.tape_stream import TapeBroadcaster

ETORO_INTERVAL_SECONDS = 20


async def run_etoro_mirror_loop(
    interval_seconds: int = ETORO_INTERVAL_SECONDS,
    broadcaster: TapeBroadcaster | None = None,
) -> None:
    """Single-writer loop mirroring allowlisted Benchify trades to eToro during RTH."""
    from core.db import get_db_client
    from trading.market_calendar import get_market_calendar

    client = build_etoro_client()
    if client is None or not ETORO_ENABLED:
        logger.info("[eToro] Mirror loop idle (disabled or keys missing).")
        return

    logger.info("[eToro] Starting mirror loop (mode=%s, interval=%ss)", ETORO_MODE, interval_seconds)
    try:
        while True:
            try:
                sb = get_db_client()
                rec = await asyncio.to_thread(reconcile_pending_orders, sb, client)
                if rec["filled"] or rec["rejected"]:
                    logger.info("[eToro:%s] Reconciled pending orders: %s", client.mode, rec)

                if await asyncio.to_thread(get_market_calendar().is_open):
                    mir = await asyncio.to_thread(mirror_recent_trades, sb, client)
                    if mir["submitted"] or mir["skipped"] or mir["errors"]:
                        logger.info("[eToro:%s] Mirror tick: %s", client.mode, mir)

                if broadcaster:
                    broadcaster.record_loop_ok("etoro", interval_seconds)
            except Exception as exc:
                logger.exception("[eToro] Mirror loop tick failed")
                if broadcaster:
                    broadcaster.record_loop_error("etoro", type(exc).__name__, interval_seconds)
            await asyncio.sleep(float(interval_seconds))
    finally:
        client.close()
