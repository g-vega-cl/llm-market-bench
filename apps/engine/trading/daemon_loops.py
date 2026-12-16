"""Systematic hooks, market-data marks, and daily-SPY session scheduling loops."""

from __future__ import annotations

import argparse
import asyncio
import os
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from core.config import logger
from trading.market_calendar import get_market_calendar, hooks_tick_seconds, session_bounds
from trading.tape_stream import TapeBroadcaster

# 09:31 entry / 15:57 exit need minute precision; the 300s hooks loop would drift.
DAILY_SESSION_INTERVAL_SECONDS = 30


def build_runner_arg_parser(default_strata_url: str, default_cheap_proxy_url: str) -> argparse.ArgumentParser:
    """Build the CLI parser for the intraday daemon runner."""
    parser = argparse.ArgumentParser(description="Live Intraday SPY Trader Daemon")
    parser.add_argument("--loop", action="store_true", help="Run continuously as background daemon")
    parser.add_argument("--once", action="store_true", help="Run a single trading turn and exit")
    parser.add_argument("--ticker", default="SPY", help="Ticker symbol to trade (default: SPY)")
    parser.add_argument("--interval", type=int, default=300, help="Cadence in seconds (default: 300)")
    parser.add_argument("--tape-interval", type=int, default=10, help="Tape polling cadence in seconds (default: 10)")
    parser.add_argument(
        "--news-interval", type=int, default=1800, help="Cadence for AI news synthesis in seconds (default: 1800)"
    )
    parser.add_argument(
        "--marks-interval", type=int, default=900, help="Cadence for portfolio quotes/marks in seconds (default: 900)"
    )
    parser.add_argument(
        "--history-interval",
        type=int,
        default=1800,
        help="Cadence for benchmark/macro history refresh in seconds (default: 1800)",
    )
    parser.add_argument("--tape-port", type=int, default=8090, help="Port for SSE tape server (default: 8090)")
    parser.add_argument("--no-tape-server", action="store_true", help="Disable the SSE tape server")
    parser.add_argument(
        "--no-24-7", action="store_true", help="Disable 24/7 off-hours loop (sleep when regular market closes)"
    )
    parser.add_argument(
        "--strata-url", default=os.getenv("STRATA_BASE_URL", default_strata_url), help="Tier 1 Strata LLM endpoint"
    )
    parser.add_argument(
        "--cheap-proxy-url",
        default=os.getenv("FREE_LLM_PROXY_URL", default_cheap_proxy_url),
        help="Tier 2 Centralized CLVG fallback endpoint",
    )
    return parser


def format_agent_turn_broadcast(turn_result: dict[str, Any]) -> dict[str, Any]:
    """Format a daemon turn outcome into the SSE agent-turn payload."""
    action = turn_result.get("action", "HOLD")
    return {
        "action": action,
        "conviction": turn_result.get("conviction", 50),
        "thought": turn_result.get("thought", ""),
        "marketDirection": "BULLISH" if action == "BUY" else "BEARISH" if action == "SELL" else "NEUTRAL",
        "sentimentLabel": "Accumulating Dips"
        if action == "BUY"
        else "Defensive Cash"
        if action == "HOLD"
        else "Reducing Risk",
        "lastUpdated": datetime.now(ZoneInfo("America/New_York")).strftime("%H:%M ET"),
        "technicals": turn_result.get("technicals"),
        "portfolio": turn_result.get("portfolio"),
    }


def is_hooks_window(now_dt: datetime | None = None) -> bool:
    """True inside the regular session plus the 5-minute closing-print tail."""
    now_dt = now_dt or datetime.now(ZoneInfo("America/New_York"))
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=ZoneInfo("America/New_York"))
    session = get_market_calendar().session_for(now_dt.date())
    if session is None:
        return False
    open_at, close_at = session
    return open_at <= now_dt <= close_at + timedelta(minutes=5)


def is_price_refresh_window(now_dt: datetime | None = None) -> bool:
    """Regular session plus the post-close print window, from the exchange calendar."""
    return is_hooks_window(now_dt)


# The opening auction prints settle within the first 30 seconds; retry only
# within a short window after the open so a delayed daemon cannot label a
# mid-morning equity as the open.
OPEN_SNAPSHOT_INTERVAL_SECONDS = 30
OPEN_SNAPSHOT_START_DELAY_SECONDS = 30
OPEN_SNAPSHOT_WINDOW_MINUTES = 3


def is_open_snapshot_window(now_dt: datetime | None = None) -> bool:
    """True from 30 seconds after the open until three minutes after it (ET)."""
    now_et = now_dt or datetime.now(ZoneInfo("America/New_York"))
    if now_et.tzinfo is None:
        now_et = now_et.replace(tzinfo=ZoneInfo("America/New_York"))
    session = get_market_calendar().session_for(now_et.date())
    if session is None:
        return False
    open_at, _ = session
    return (
        open_at + timedelta(seconds=OPEN_SNAPSHOT_START_DELAY_SECONDS)
        <= now_et
        < open_at + timedelta(minutes=OPEN_SNAPSHOT_WINDOW_MINUTES)
    )


def daily_session_phase(now_dt: datetime | None = None) -> str | None:
    """Return 'entry', 'exit', or None for the daily-SPY session lane at `now_dt`."""
    now_et = now_dt or datetime.now(ZoneInfo("America/New_York"))
    if now_et.tzinfo is None:
        now_et = now_et.replace(tzinfo=ZoneInfo("America/New_York"))
    session = session_bounds(now_et.date())
    if session is None:
        return None
    open_at, close_at = session
    if open_at + timedelta(minutes=1) <= now_et < open_at + timedelta(minutes=6):
        return "entry"
    if close_at - timedelta(minutes=11) <= now_et <= close_at:
        return "exit"
    return None


async def run_systematic_hooks_loop_impl(
    interval_seconds: int = 300,
    strategy_lock: asyncio.Lock | None = None,
    broadcaster: TapeBroadcaster | None = None,
    *,
    hooks_fn: Callable[[datetime], Awaitable[Any]],
    is_hooks_window_fn: Callable[[datetime], bool] = is_hooks_window,
    sleep_fn: Callable[[float], Awaitable[Any]] = asyncio.sleep,
) -> None:
    """Run every time-gated systematic strategy hook while the market is open."""
    lock = strategy_lock or asyncio.Lock()
    logger.info(f"Starting systematic strategy hooks loop (interval={interval_seconds}s)")
    while True:
        now_et = datetime.now(ZoneInfo("America/New_York"))
        try:
            if await asyncio.to_thread(is_hooks_window_fn, now_et):
                async with lock:
                    await hooks_fn(now_et)
            if broadcaster:
                broadcaster.record_loop_ok("hooks", interval_seconds)
        except Exception as exc:
            logger.exception("Systematic strategy hooks loop failed")
            if broadcaster:
                broadcaster.record_loop_error("hooks", type(exc).__name__, interval_seconds)
        await sleep_fn(hooks_tick_seconds(interval=interval_seconds))


async def run_market_data_loop_impl(
    interval_seconds: int = 900,
    history_interval_seconds: int = 1800,
    strategy_lock: asyncio.Lock | None = None,
    broadcaster: TapeBroadcaster | None = None,
    *,
    get_db_fn: Callable[[], Any],
    mdm_cls: type[Any],
    refresh_marks_fn: Callable[[Any, Any], Awaitable[Any]],
    fetch_history_fn: Callable[[Any], Awaitable[Any]],
    is_price_window_fn: Callable[[datetime], bool] = is_price_refresh_window,
    sleep_fn: Callable[[float], Awaitable[Any]] = asyncio.sleep,
) -> None:
    """Refresh portfolio marks on every tick and benchmark/macro history less often."""
    lock = strategy_lock or asyncio.Lock()
    sb_client = get_db_fn()
    mdm = mdm_cls()
    last_history_at: float | None = None
    logger.info(f"Starting market data loop (marks={interval_seconds}s, history={history_interval_seconds}s)")
    while True:
        try:
            now_et = datetime.now(ZoneInfo("America/New_York"))
            if await asyncio.to_thread(is_price_window_fn, now_et):
                async with lock:
                    await refresh_marks_fn(sb_client, mdm)
                if last_history_at is None or (time.monotonic() - last_history_at) >= history_interval_seconds:
                    await fetch_history_fn(mdm)
                    last_history_at = time.monotonic()
            if broadcaster:
                broadcaster.record_loop_ok("marks", interval_seconds)
        except Exception as exc:
            logger.exception("Market data loop failed")
            if broadcaster:
                broadcaster.record_loop_error("marks", type(exc).__name__, interval_seconds)
        await sleep_fn(float(interval_seconds))


async def run_open_snapshot_loop_impl(
    interval_seconds: int = OPEN_SNAPSHOT_INTERVAL_SECONDS,
    strategy_lock: asyncio.Lock | None = None,
    broadcaster: TapeBroadcaster | None = None,
    *,
    get_db_fn: Callable[[], Any],
    mdm_cls: type[Any],
    capture_open_fn: Callable[[Any, Any], Awaitable[Any]],
    is_open_window_fn: Callable[[datetime], bool] = is_open_snapshot_window,
    sleep_fn: Callable[[float], Awaitable[Any]] = asyncio.sleep,
) -> None:
    """Persist every active portfolio's session-open equity once per trading day."""
    lock = strategy_lock or asyncio.Lock()
    sb_client = get_db_fn()
    mdm = mdm_cls()
    logger.info(f"Starting open snapshot loop (interval={interval_seconds}s)")
    while True:
        lapsed = False
        try:
            now_et = datetime.now(ZoneInfo("America/New_York"))
            if await asyncio.to_thread(is_open_window_fn, now_et):
                async with lock:
                    now_et = datetime.now(ZoneInfo("America/New_York"))
                    if await asyncio.to_thread(is_open_window_fn, now_et):
                        await capture_open_fn(sb_client, mdm)
                    else:
                        lapsed = True
                        logger.error(f"Open snapshot window lapsed waiting for the lock ({now_et:%H:%M:%S})")
            if broadcaster:
                if lapsed:
                    broadcaster.record_loop_error("open_snapshot", "WindowLapsed", interval_seconds)
                else:
                    broadcaster.record_loop_ok("open_snapshot", interval_seconds)
        except Exception as exc:
            logger.exception("Open snapshot loop failed")
            if broadcaster:
                broadcaster.record_loop_error("open_snapshot", type(exc).__name__, interval_seconds)
        await sleep_fn(float(interval_seconds))


async def run_daily_spy_session_loop_impl(
    interval_seconds: int = DAILY_SESSION_INTERVAL_SECONDS,
    strategy_lock: asyncio.Lock | None = None,
    broadcaster: TapeBroadcaster | None = None,
    *,
    phase_fn: Callable[[datetime], str | None] = daily_session_phase,
    sleep_fn: Callable[[float], Awaitable[Any]] = asyncio.sleep,
) -> None:
    """Execute every daily session lane: entry at 09:31, exit at close-10/close-3."""
    from execution import daily_session_orders as session

    lock = strategy_lock or asyncio.Lock()
    lanes_label = ",".join(lane.key for lane in session.LANES)
    logger.info(f"Starting daily session loop (lanes={lanes_label}, interval={interval_seconds}s)")
    while True:
        try:
            tick = datetime.now(ZoneInfo("America/New_York"))
            due = await asyncio.to_thread(phase_fn, tick)
            if not due:
                broadcaster and broadcaster.record_loop_ok("daily_session", interval_seconds)
            else:
                async with lock:
                    now_et = datetime.now(ZoneInfo("America/New_York"))
                    phase = await asyncio.to_thread(phase_fn, now_et)
                    outcome = None
                    if phase is None:
                        logger.error(f"Daily session {due} window lapsed waiting for the lock ({now_et:%H:%M:%S})")
                        broadcaster and broadcaster.record_loop_error("daily_session", "WindowLapsed", interval_seconds)
                    else:
                        run = (
                            session.execute_daily_session_entry
                            if phase == "entry"
                            else session.execute_daily_session_exit
                        )
                        outcome = session.merge_session_outcomes(
                            [await run(now_et=now_et, lane=lane) for lane in session.LANES]
                        )
                reason = str((outcome or {}).get("reason") or "")
                if outcome is not None:
                    expected_idle = reason.startswith(("Not a US trading day", "After the session close"))
                    if outcome.get("status") == "success" or expected_idle:
                        broadcaster and broadcaster.record_loop_ok("daily_session", interval_seconds)
                    else:
                        logger.warning(f"Daily SPY session lane skipped: {reason}")
                        broadcaster and broadcaster.record_loop_error("daily_session", "Skipped", interval_seconds)
        except Exception as exc:
            logger.exception("Daily SPY session loop failed")
            if broadcaster:
                broadcaster.record_loop_error("daily_session", type(exc).__name__, interval_seconds)
        await sleep_fn(float(interval_seconds))


async def run_agent_loop_impl(
    ticker: str,
    interval_seconds: int,
    strata_url: str,
    cheap_proxy_url: str,
    continuous_24_7: bool,
    data_client: Any,
    broker: Any,
    sb_client: Any,
    broadcaster: TapeBroadcaster | None = None,
    *,
    is_open_fn: Callable[[], bool],
    secs_to_open_fn: Callable[[], float],
    run_turn_fn: Callable[..., Awaitable[dict[str, Any]]],
    sleep_fn: Callable[[float], Awaitable[Any]] = asyncio.sleep,
) -> None:
    """Run the 5-minute autonomous LLM reasoning turn loop."""
    async with httpx.AsyncClient(timeout=90.0) as http_client:
        while True:
            try:
                is_open = await asyncio.to_thread(is_open_fn)
                if not is_open and not continuous_24_7:
                    secs_to_open = await asyncio.to_thread(secs_to_open_fn)
                    sleep_dur = min(secs_to_open, 300.0)
                    logger.info(
                        f"Regular market closed. Sleeping {sleep_dur:.0f}s (next open in {secs_to_open / 3600:.1f}h)"
                    )
                    if broadcaster:
                        broadcaster.record_loop_ok("agent", sleep_dur)
                    await sleep_fn(sleep_dur)
                    continue

                effective_broker = broker if is_open else None
                mode_str = "Market open" if is_open else "24/7 Off-hours"
                logger.info(f"{mode_str}. Running evaluation turn for {ticker}...")
                turn_result = await run_turn_fn(
                    alpaca_data_client=data_client,
                    alpaca_broker=effective_broker,
                    sb_client=sb_client,
                    http_client=http_client,
                    ticker=ticker,
                    strata_url=strata_url,
                    cheap_proxy_url=cheap_proxy_url,
                    is_market_open=is_open,
                )
                logger.info(
                    f"Turn complete: Action={turn_result.get('action')} Conviction={turn_result.get('conviction')}%"
                )

                if broadcaster:
                    broadcaster.publish_agent_turn(format_agent_turn_broadcast(turn_result))
                    broadcaster.record_loop_ok("agent", interval_seconds)
            except Exception as exc:
                logger.exception("Unexpected error in daemon turn loop")
                if broadcaster:
                    broadcaster.record_loop_error("agent", type(exc).__name__, interval_seconds)

            await sleep_fn(float(interval_seconds))
