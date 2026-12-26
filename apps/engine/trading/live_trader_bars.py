"""Persist live-trader 1-minute bars for the scrollable candle-history chart."""

from __future__ import annotations

import asyncio
from typing import Any

from core.config import logger
from trading.tape_stream import normalize_stream_ticker

UPSERT_CHUNK_SIZE = 500
SPY_HISTORY_BACKFILL_BARS = 2000
BTC_HISTORY_BACKFILL_BARS = 1440


def build_live_trader_bar_rows(ticker: str, bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize raw Alpaca bar dicts into unique DB rows keyed by bar time."""
    normalized_ticker = normalize_stream_ticker(ticker)
    rows_by_time: dict[str, dict[str, Any]] = {}
    for bar in bars:
        raw_time = bar.get("time")
        if not raw_time:
            continue
        try:
            row = {
                "ticker": normalized_ticker,
                "bar_time": str(raw_time),
                "open": float(bar.get("open", 0.0)),
                "high": float(bar.get("high", 0.0)),
                "low": float(bar.get("low", 0.0)),
                "close": float(bar.get("close", 0.0)),
                "volume": float(bar.get("volume") or 0.0),
            }
        except (TypeError, ValueError):
            continue
        rows_by_time[row["bar_time"]] = row
    return list(rows_by_time.values())


def _sync_upsert_rows(sb_client: Any, rows: list[dict[str, Any]]) -> int:
    written = 0
    try:
        for start in range(0, len(rows), UPSERT_CHUNK_SIZE):
            chunk = rows[start : start + UPSERT_CHUNK_SIZE]
            sb_client.table("live_trader_bars").upsert(chunk, on_conflict="ticker,bar_time").execute()
            written += len(chunk)
    except Exception:
        logger.exception("Failed to upsert %d live_trader_bars rows", len(rows))
    return written


async def upsert_live_trader_bars(sb_client: Any, ticker: str, bars: list[dict[str, Any]]) -> int:
    """Upsert bars into live_trader_bars; returns number of rows persisted."""
    if not sb_client or not bars:
        return 0
    rows = build_live_trader_bar_rows(ticker, bars)
    if not rows:
        return 0
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _sync_upsert_rows, sb_client, rows)
