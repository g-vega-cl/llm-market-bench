"""The Conversational Desk QA background loop."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from core.config import logger
from trading.conversational_explainer import process_pending_queue_item
from trading.live_intraday_agent import DEFAULT_CHEAP_PROXY_URL, DEFAULT_STRATA_URL
from trading.tape_stream import TapeBroadcaster


async def run_qa_worker_loop(
    sb_client: Any,
    strata_url: str = DEFAULT_STRATA_URL,
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    interval_seconds: int = 300,
    broadcaster: TapeBroadcaster | None = None,
) -> None:
    """Run the 5-minute background worker answering audience questions with conversational explainer."""
    logger.info(f"Starting Conversational Desk QA worker loop (interval={interval_seconds}s)")
    async with httpx.AsyncClient(timeout=120.0) as http_client:
        while True:
            try:
                if sb_client:
                    result = await process_pending_queue_item(
                        sb_client=sb_client,
                        http_client=http_client,
                        strata_url=strata_url,
                        cheap_proxy_url=cheap_proxy_url,
                    )
                    if result:
                        logger.info(
                            f"Answered audience inquiry from @{result.get('author')}: {result.get('message', '')[:60]}"
                        )
                if broadcaster:
                    broadcaster.record_loop_ok("qa", interval_seconds)
            except Exception as exc:
                logger.exception("Unexpected error in QA worker loop")
                if broadcaster:
                    broadcaster.record_loop_error("qa", type(exc).__name__, interval_seconds)

            await asyncio.sleep(float(interval_seconds))
