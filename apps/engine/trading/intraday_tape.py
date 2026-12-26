"""Intraday Alpaca bar fetching and session-state context builders."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from core.config import logger

# A turn must land roughly every 5 minutes. News vetting is non-critical and the LLM has its
# own failover chain, so both stages get a hard ceiling instead of consuming the next slots.
NEWS_STAGE_TIMEOUT_SECONDS = float(os.getenv("INTRADAY_NEWS_STAGE_TIMEOUT_SECONDS", "90"))

ET_TZ = ZoneInfo("America/New_York")
REGULAR_SESSION_OPEN_MINUTES = 9 * 60 + 30

STALE_TAPE_SYSTEM_RULE = (
    "The regular market session is closed, so the tape below is a stale closing print, not a live quote.\n"
    "Treat every price level as static reference only; never read live momentum, breakout, or reversal intent into it.\n"
    "Real order routing is gated to regular session hours, so a BUY or SELL here is a paper-only annotation.\n"
    "Default to HOLD unless genuinely new news or memory changes the thesis.\n"
    "COMMUNITY SIGNAL is unverified retail opinion: it may color sentiment but never substitutes "
    "for a confirmed catalyst.\n"
)


def _extract_ticker_bars(resp: Any, ticker: str) -> list[Any]:
    if hasattr(resp, "data") and isinstance(resp.data, dict):
        return resp.data.get(ticker, [])
    if isinstance(resp, dict) or hasattr(resp, "get"):
        return resp.get(ticker, [])
    if hasattr(resp, "__getitem__"):
        try:
            return resp[ticker]
        except Exception:
            logger.debug("Ticker %s lookup failed on Alpaca response", ticker, exc_info=True)
            return []
    return []


async def fetch_crypto_intraday_bars(
    alpaca_crypto_client: Any, ticker: str = "BTC/USD", window_minutes: int = 60
) -> list[dict[str, Any]]:
    """Fetch rolling 1m real-time crypto bars from Alpaca 24/7."""
    if not alpaca_crypto_client:
        return []
    try:
        from alpaca.common.enums import Sort
        from alpaca.data.requests import CryptoBarsRequest
        from alpaca.data.timeframe import TimeFrame

        now_utc = datetime.now(UTC)
        lookback_hours = max(3, (window_minutes // 30) + 2)
        req = CryptoBarsRequest(
            symbol_or_symbols=ticker,
            timeframe=TimeFrame.Minute,
            start=now_utc - timedelta(hours=lookback_hours),
            sort=Sort.DESC,
            limit=window_minutes,
        )
        loop = asyncio.get_running_loop()
        resp = await loop.run_in_executor(None, alpaca_crypto_client.get_crypto_bars, req)
        bars = _extract_ticker_bars(resp, ticker)
        parsed = [
            {
                "time": b.timestamp.isoformat() if hasattr(b.timestamp, "isoformat") else str(b.timestamp),
                "open": float(b.open),
                "high": float(b.high),
                "low": float(b.low),
                "close": float(b.close),
                "volume": float(b.volume),
            }
            for b in bars
        ]
        parsed.reverse()
        return parsed[-window_minutes:]
    except Exception:
        logger.exception(f"Failed to fetch crypto intraday bars for {ticker}")
        return []


async def fetch_crypto_active_candle(alpaca_crypto_client: Any, ticker: str = "BTC/USD") -> dict[str, Any] | None:
    """Fetch the active forming 1m crypto candle from Alpaca 24/7."""
    if not alpaca_crypto_client:
        return None
    try:
        from alpaca.common.enums import Sort
        from alpaca.data.requests import CryptoBarsRequest
        from alpaca.data.timeframe import TimeFrame

        now_utc = datetime.now(UTC)
        req = CryptoBarsRequest(
            symbol_or_symbols=ticker,
            timeframe=TimeFrame.Minute,
            start=now_utc - timedelta(hours=1),
            sort=Sort.DESC,
            limit=1,
        )
        loop = asyncio.get_running_loop()
        resp = await loop.run_in_executor(None, alpaca_crypto_client.get_crypto_bars, req)
        bars = _extract_ticker_bars(resp, ticker)
        if not bars:
            return None
        b = bars[0]
        return {
            "time": b.timestamp.isoformat() if hasattr(b.timestamp, "isoformat") else str(b.timestamp),
            "open": float(b.open),
            "high": float(b.high),
            "low": float(b.low),
            "close": float(b.close),
            "volume": float(b.volume),
        }
    except Exception:
        logger.exception(f"Failed to fetch crypto active candle for {ticker}")
        return None


async def fetch_intraday_bars(
    alpaca_data_client: Any, ticker: str = "SPY", window_minutes: int = 60
) -> list[dict[str, Any]]:
    """Fetch rolling 60m 1m real-time bars from Alpaca (routes crypto pairs to CryptoBarsRequest)."""
    if not alpaca_data_client:
        return []
    if "/" in (ticker or ""):
        return await fetch_crypto_intraday_bars(alpaca_data_client, ticker=ticker, window_minutes=window_minutes)
    try:
        from alpaca.common.enums import Sort
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame

        now_utc = datetime.now(UTC)
        req = StockBarsRequest(
            symbol_or_symbols=ticker,
            timeframe=TimeFrame.Minute,
            start=now_utc - timedelta(days=5),
            sort=Sort.DESC,
            limit=window_minutes,
            feed=DataFeed.IEX,
        )
        loop = asyncio.get_running_loop()
        resp = await loop.run_in_executor(None, alpaca_data_client.get_stock_bars, req)
        bars = _extract_ticker_bars(resp, ticker)
        parsed = [
            {
                "time": b.timestamp.isoformat() if hasattr(b.timestamp, "isoformat") else str(b.timestamp),
                "open": float(b.open),
                "high": float(b.high),
                "low": float(b.low),
                "close": float(b.close),
                "volume": float(b.volume),
            }
            for b in bars
        ]
        parsed.reverse()
        return parsed[-window_minutes:]
    except Exception:
        logger.exception(f"Failed to fetch intraday bars for {ticker}")
        return []


async def fetch_active_candle(alpaca_data_client: Any, ticker: str = "SPY") -> dict[str, Any] | None:
    """Fetch the active forming 1m candle from Alpaca (routes crypto pairs to CryptoBarsRequest)."""
    if not alpaca_data_client:
        return None
    if "/" in (ticker or ""):
        return await fetch_crypto_active_candle(alpaca_data_client, ticker=ticker)
    try:
        from alpaca.common.enums import Sort
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame

        now_utc = datetime.now(UTC)
        req = StockBarsRequest(
            symbol_or_symbols=ticker,
            timeframe=TimeFrame.Minute,
            start=now_utc - timedelta(hours=1),
            sort=Sort.DESC,
            limit=1,
            feed=DataFeed.IEX,
        )
        loop = asyncio.get_running_loop()
        resp = await loop.run_in_executor(None, alpaca_data_client.get_stock_bars, req)
        bars = _extract_ticker_bars(resp, ticker)
        if not bars:
            return None
        b = bars[0]
        return {
            "time": b.timestamp.isoformat() if hasattr(b.timestamp, "isoformat") else str(b.timestamp),
            "open": float(b.open),
            "high": float(b.high),
            "low": float(b.low),
            "close": float(b.close),
            "volume": float(b.volume),
        }
    except Exception:
        logger.exception(f"Failed to fetch active candle for {ticker}")
        return None


def _parse_tape_time(raw: Any) -> datetime | None:
    """Parse an Alpaca bar timestamp string into an aware UTC datetime."""
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _format_session_moment(moment: datetime) -> str:
    """Render an ET datetime as 'Saturday, Nov 21 2026, 14:25 ET' (no zero padding)."""
    return f"{moment:%A, %b} {moment.day} {moment:%Y, %H:%M} ET"


def _format_tape_age(minutes: float) -> str:
    """Render a tape age in the coarsest useful unit: 47m, 18h 26m, 2d 4h."""
    total = max(0, int(round(minutes)))
    if total < 60:
        return f"{total}m"
    hours, mins = divmod(total, 60)
    if hours < 48:
        return f"{hours}h {mins}m"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h"


def _next_regular_open(now_et: datetime) -> datetime:
    """Return the next 09:30 ET weekday open strictly after now_et."""
    for offset in range(8):
        candidate = (now_et + timedelta(days=offset)).replace(hour=9, minute=30, second=0, microsecond=0)
        if candidate.weekday() < 5 and candidate > now_et:
            return candidate
    return now_et + timedelta(days=1)


def build_session_context(
    bars: list[dict[str, Any]] | None,
    is_market_open: bool,
    now_et: datetime | None = None,
) -> dict[str, Any]:
    """Describe whether this turn sees a live tape or a stale closing print."""
    moment = (now_et or datetime.now(ET_TZ)).astimezone(ET_TZ)
    last_print = _parse_tape_time(bars[-1].get("time")) if bars else None
    age_minutes = (
        round((moment - last_print.astimezone(ET_TZ)).total_seconds() / 60.0, 1) if last_print is not None else None
    )
    minutes_now = moment.hour * 60 + moment.minute

    if is_market_open:
        phase = "regular_session"
    elif moment.weekday() >= 5:
        phase = "weekend"
    elif minutes_now < REGULAR_SESSION_OPEN_MINUTES:
        phase = "pre_market"
    else:
        phase = "after_hours"

    next_open = _next_regular_open(moment)
    context: dict[str, Any] = {
        "state": "OPEN" if is_market_open else "CLOSED",
        "phase": phase,
        "label": _format_session_moment(moment),
        "tape_age_minutes": age_minutes,
        "last_print": _format_session_moment(last_print.astimezone(ET_TZ)) if last_print is not None else None,
        "next_open": _format_session_moment(next_open),
        "block": None,
    }
    if is_market_open:
        return context

    if phase == "weekend":
        headline = (
            f"- Regular market session is CLOSED. Today is {context['label']}, a weekend day; "
            f"the next regular session opens {context['next_open']}."
        )
    elif phase == "pre_market":
        headline = (
            f"- Regular market session is CLOSED. It is {context['label']}, before today's open; "
            f"the next regular session opens {context['next_open']}."
        )
    else:
        headline = (
            f"- Regular market session is CLOSED. It is {context['label']}, after the close; "
            f"the next regular session opens {context['next_open']}."
        )

    if last_print is not None and age_minutes is not None:
        tape_line = (
            f"- Latest tape print: {context['last_print']} — {_format_tape_age(age_minutes)} old "
            f"({age_minutes:.0f} minutes)."
        )
    else:
        tape_line = (
            "- No tape data is available for this turn; the technical snapshot below is a neutral "
            "placeholder with no real price levels."
        )

    context["block"] = (
        "### SESSION STATE\n"
        f"{headline}\n"
        f"{tape_line}\n"
        "- These prices are static closing prints, not live quotes. No price discovery is happening, "
        "and the tape will not move again until the next session opens.\n"
        "- Do not extrapolate intraday momentum, breakouts, or reversals from a stale tape; read the "
        "levels as static reference only.\n"
        "- A BUY or SELL decided here cannot execute — order routing is gated to regular session hours "
        "— so HOLD is preferred unless genuinely new news or memory changes the thesis."
    )
    return context
