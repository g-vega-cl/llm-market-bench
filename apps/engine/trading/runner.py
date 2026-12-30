"""Continuous runner and daemon coordinator for the autonomous intraday trader."""

from __future__ import annotations

import asyncio
import os
from datetime import datetime
from typing import Any

import httpx

from anchoring.anchor_loop import ANCHOR_INTERVAL_SECONDS, run_anchor_loop
from core.config import (
    ALPACA_API_KEY,
    ALPACA_ENABLED,
    ALPACA_SECRET_KEY,
    AUTO_MODEL,
    logger,
)
from core.db import get_db_client
from execution.alpaca_broker import AlpacaBroker
from execution.etoro_loop import ETORO_INTERVAL_SECONDS, run_etoro_mirror_loop
from execution.receipt_loop import RECEIPT_INTERVAL_SECONDS, run_receipt_loop
from trading import live_intraday_agent as _live_agent
from trading.daemon_loops import (
    DAILY_SESSION_INTERVAL_SECONDS,
    OPEN_SNAPSHOT_INTERVAL_SECONDS,
    build_runner_arg_parser,
    daily_session_phase,
    is_hooks_window,
    is_open_snapshot_window,
    run_agent_loop_impl,
    run_daily_spy_session_loop_impl,
    run_market_data_loop_impl,
    run_open_snapshot_loop_impl,
    run_systematic_hooks_loop_impl,
)
from trading.intraday_portfolio import LIVE_BTC_TRADER_OWNER_ID
from trading.intraday_tape import fetch_crypto_intraday_bars
from trading.live_btc_agent import BTC_TICKER, execute_live_btc_step
from trading.live_intraday_agent import (
    DEFAULT_CHEAP_PROXY_URL,
    DEFAULT_STRATA_URL,
    execute_intraday_agent_step,
    fetch_active_candle,
    query_multi_tier_llm,
    set_latest_news_synthesis,
)
from trading.live_trader_bars import (
    BTC_HISTORY_BACKFILL_BARS,
    SPY_HISTORY_BACKFILL_BARS,
    upsert_live_trader_bars,
)
from trading.market_calendar import configure_market_calendar, get_market_calendar
from trading.news_synthesis import (
    run_news_synthesis_worker_loop_impl,
    synthesize_recent_news_impl,
)
from trading.qa_loop import run_qa_worker_loop
from trading.tape_stream import (
    TapeBroadcaster,
    seed_broadcaster_from_db,
    start_tape_server,
    update_latest_tape_in_db,
)


def is_market_session_active(now_dt: datetime | None = None) -> bool:
    """Check if the current time falls within US regular equity market hours."""
    return get_market_calendar().is_open(now_dt)


def calculate_seconds_to_market_open(now_dt: datetime | None = None) -> float:
    """Seconds until the next regular session open (holiday-aware when wired)."""
    return get_market_calendar().seconds_to_next_open(now_dt)


async def run_daemon_turn(
    alpaca_data_client: Any = None,
    alpaca_broker: Any = None,
    sb_client: Any = None,
    http_client: httpx.AsyncClient | None = None,
    ticker: str = "SPY",
    strata_url: str = DEFAULT_STRATA_URL,
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    is_market_open: bool = True,
) -> dict[str, Any]:
    """Execute a single intraday agent cycle: active candle poll + trading step."""
    active_candle = await fetch_active_candle(alpaca_data_client, ticker=ticker)
    step_result = await execute_intraday_agent_step(
        alpaca_data_client=alpaca_data_client,
        alpaca_broker=alpaca_broker,
        sb_client=sb_client,
        http_client=http_client,
        ticker=ticker,
        strata_url=strata_url,
        cheap_proxy_url=cheap_proxy_url,
        is_market_open=is_market_open,
    )
    return {**step_result, "active_candle": active_candle}


def _create_clients() -> tuple[Any, Any, Any]:
    """Instantiate the Alpaca data client, paper broker, and Supabase client."""
    data_client = None
    trading_client = None

    if ALPACA_API_KEY and ALPACA_SECRET_KEY:
        try:
            from alpaca.data.historical import StockHistoricalDataClient

            data_client = StockHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY)
        except Exception:
            logger.exception("Failed to initialize Alpaca data client")

        if ALPACA_ENABLED:
            try:
                from alpaca.trading.client import TradingClient

                trading_client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=True)
            except Exception:
                logger.exception("Failed to initialize Alpaca trading client; mirror will report DISABLED")

    sb_client = get_db_client()
    return data_client, AlpacaBroker(client=trading_client, sb_client=sb_client), sb_client


def _create_crypto_data_client() -> Any:
    """Instantiate Alpaca CryptoHistoricalDataClient (24/7 BTC/USD 1m bars)."""
    try:
        from alpaca.data.historical import CryptoHistoricalDataClient

        return CryptoHistoricalDataClient()
    except Exception:
        logger.exception("Failed to initialize Alpaca CryptoHistoricalDataClient")
        return None


async def run_btc_tape_poller_loop(
    crypto_data_client: Any,
    sb_client: Any,
    broadcaster: TapeBroadcaster,
    ticker: str = BTC_TICKER,
    tape_interval_seconds: int = 10,
) -> None:
    """Continuously poll 24/7 BTC/USD 1m bars, publish to SSE broadcaster, and update DB."""
    logger.info("Starting 24/7 BTC tape poller loop for %s (interval=%ss)", ticker, tape_interval_seconds)
    if sb_client:
        try:
            await seed_broadcaster_from_db(sb_client, broadcaster, ticker=ticker, owner_id=LIVE_BTC_TRADER_OWNER_ID)
        except Exception:
            logger.debug("Initial BTC tape broadcaster DB seed failed", exc_info=True)
    if crypto_data_client and sb_client:
        try:
            history_bars = await fetch_crypto_intraday_bars(
                crypto_data_client, ticker=ticker, window_minutes=BTC_HISTORY_BACKFILL_BARS
            )
            if history_bars:
                await upsert_live_trader_bars(sb_client, ticker, history_bars)
        except Exception:
            logger.exception("Initial BTC live_trader_bars backfill failed")

    while True:
        try:
            if crypto_data_client:
                bars = await fetch_crypto_intraday_bars(crypto_data_client, ticker=ticker, window_minutes=60)
                if bars:
                    broadcaster.publish_bars(bars, ticker=ticker)
                    await update_latest_tape_in_db(sb_client, bars, ticker=ticker, owner_id=LIVE_BTC_TRADER_OWNER_ID)
                    await upsert_live_trader_bars(sb_client, ticker, bars)
            elif not broadcaster.get_latest_bars(ticker) and sb_client:
                await seed_broadcaster_from_db(sb_client, broadcaster, ticker=ticker, owner_id=LIVE_BTC_TRADER_OWNER_ID)
            broadcaster.record_loop_ok("btc_tape", tape_interval_seconds)
        except Exception as exc:
            logger.exception("Error in BTC tape poller loop")
            broadcaster.record_loop_error("btc_tape", type(exc).__name__, tape_interval_seconds)
        await asyncio.sleep(float(tape_interval_seconds))


async def run_btc_agent_loop(
    interval_seconds: int,
    strata_url: str,
    cheap_proxy_url: str,
    crypto_data_client: Any,
    broker: Any,
    sb_client: Any,
    broadcaster: TapeBroadcaster | None = None,
    ticker: str = BTC_TICKER,
) -> None:
    """Continuously run 24/7 5-minute BTC/USD turns (live-btc-trader + live-btc-jev)."""
    logger.info("Starting 24/7 BTC live agent loop for %s (interval=%ss)", ticker, interval_seconds)
    async with httpx.AsyncClient(timeout=90.0) as http_client:
        while True:
            try:
                result = await execute_live_btc_step(
                    alpaca_crypto_client=crypto_data_client,
                    alpaca_broker=broker,
                    sb_client=sb_client,
                    http_client=http_client,
                    ticker=ticker,
                    strata_url=strata_url,
                    cheap_proxy_url=cheap_proxy_url,
                )
                if broadcaster:
                    broadcaster.publish_agent_turn(
                        {
                            "ticker": ticker,
                            "owner_id": LIVE_BTC_TRADER_OWNER_ID,
                            "action": result.get("action") or "HOLD",
                            "conviction": int(result.get("conviction") or 50),
                            "thought": result.get("thought") or "",
                            "marketDirection": (
                                "BULLISH"
                                if result.get("action") == "BUY"
                                else "BEARISH"
                                if result.get("action") == "SELL"
                                else "NEUTRAL"
                            ),
                            "modelUsed": os.getenv("FREE_PROXY_MODEL", AUTO_MODEL),
                            "technicals": result.get("technicals"),
                            "portfolio": result.get("portfolio"),
                            "jevStance": result.get("jev_stance"),
                        },
                        ticker=ticker,
                    )
                    broadcaster.record_loop_ok("btc_agent", interval_seconds)
            except Exception as exc:
                logger.exception("Error in BTC live agent loop")
                if broadcaster:
                    broadcaster.record_loop_error("btc_agent", type(exc).__name__, interval_seconds)
            await asyncio.sleep(float(interval_seconds))


async def run_tape_poller_loop(
    alpaca_data_client: Any,
    sb_client: Any,
    broadcaster: TapeBroadcaster,
    ticker: str = "SPY",
    tape_interval_seconds: int = 10,
) -> None:
    """Continuously poll active tape from Alpaca, push to broadcaster, and update DB."""
    logger.info(f"Starting tape poller loop for {ticker} (interval={tape_interval_seconds}s)")
    if sb_client:
        try:
            await seed_broadcaster_from_db(sb_client, broadcaster)
        except Exception:
            logger.debug("Initial tape broadcaster DB seed failed", exc_info=True)
    if alpaca_data_client and sb_client:
        try:
            history_bars = await _live_agent.fetch_intraday_bars(
                alpaca_data_client, ticker=ticker, window_minutes=SPY_HISTORY_BACKFILL_BARS
            )
            if history_bars:
                await upsert_live_trader_bars(sb_client, ticker, history_bars)
        except Exception:
            logger.exception("Initial live_trader_bars backfill failed")

    while True:
        try:
            if alpaca_data_client and await asyncio.to_thread(is_market_session_active):
                bars = await _live_agent.fetch_intraday_bars(alpaca_data_client, ticker=ticker, window_minutes=60)
                if bars:
                    broadcaster.publish_bars(bars)
                    await update_latest_tape_in_db(sb_client, bars)
                    await upsert_live_trader_bars(sb_client, ticker, bars)
            elif not broadcaster.latest_bars and sb_client:
                await seed_broadcaster_from_db(sb_client, broadcaster)
            broadcaster.record_loop_ok("tape", tape_interval_seconds)
        except Exception as exc:
            logger.exception("Error in tape poller loop")
            broadcaster.record_loop_error("tape", type(exc).__name__, tape_interval_seconds)
        await asyncio.sleep(float(tape_interval_seconds))


async def _run_agent_loop(
    ticker: str,
    interval_seconds: int,
    strata_url: str,
    cheap_proxy_url: str,
    continuous_24_7: bool,
    data_client: Any,
    broker: Any,
    sb_client: Any,
    broadcaster: TapeBroadcaster | None = None,
) -> None:
    """Run the 5-minute autonomous LLM reasoning turn loop."""
    await run_agent_loop_impl(
        ticker=ticker,
        interval_seconds=interval_seconds,
        strata_url=strata_url,
        cheap_proxy_url=cheap_proxy_url,
        continuous_24_7=continuous_24_7,
        data_client=data_client,
        broker=broker,
        sb_client=sb_client,
        broadcaster=broadcaster,
        is_open_fn=is_market_session_active,
        secs_to_open_fn=calculate_seconds_to_market_open,
        run_turn_fn=run_daemon_turn,
        sleep_fn=asyncio.sleep,
    )


async def synthesize_recent_news(
    sb_client: Any = None,
    http_client: httpx.AsyncClient | None = None,
    strata_url: str = DEFAULT_STRATA_URL,
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    limit: int = 15,
) -> str | None:
    """Delegate news synthesis while honoring `trading.runner` test patch targets."""
    return await synthesize_recent_news_impl(
        sb_client=sb_client,
        http_client=http_client,
        strata_url=strata_url,
        cheap_proxy_url=cheap_proxy_url,
        limit=limit,
        get_db_fn=get_db_client,
        query_llm_fn=query_multi_tier_llm,
        set_synthesis_fn=set_latest_news_synthesis,
    )


async def run_news_synthesis_worker_loop(
    sb_client: Any,
    strata_url: str = DEFAULT_STRATA_URL,
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    interval_seconds: int = 1800,
    broadcaster: TapeBroadcaster | None = None,
) -> None:
    """Run the 30-minute news synthesis worker while preserving `runner` patch targets."""
    await run_news_synthesis_worker_loop_impl(
        sb_client=sb_client,
        strata_url=strata_url,
        cheap_proxy_url=cheap_proxy_url,
        interval_seconds=interval_seconds,
        broadcaster=broadcaster,
        synthesize_fn=synthesize_recent_news,
        sleep_fn=asyncio.sleep,
    )


def _is_hooks_window(now_dt: datetime | None = None) -> bool:
    return is_hooks_window(now_dt)


def _is_price_refresh_window(now_dt: datetime | None = None) -> bool:
    return _is_hooks_window(now_dt)


def _is_open_snapshot_window(now_dt: datetime | None = None) -> bool:
    return is_open_snapshot_window(now_dt)


def _daily_session_phase(now_dt: datetime | None = None) -> str | None:
    return daily_session_phase(now_dt)


async def run_systematic_hooks_loop(
    interval_seconds: int = 300,
    strategy_lock: asyncio.Lock | None = None,
    broadcaster: TapeBroadcaster | None = None,
) -> None:
    from scripts.update_prices import run_systematic_strategy_hooks

    await run_systematic_hooks_loop_impl(
        interval_seconds=interval_seconds,
        strategy_lock=strategy_lock,
        broadcaster=broadcaster,
        hooks_fn=run_systematic_strategy_hooks,
        is_hooks_window_fn=_is_hooks_window,
        sleep_fn=asyncio.sleep,
    )


async def run_market_data_loop(
    interval_seconds: int = 900,
    history_interval_seconds: int = 1800,
    strategy_lock: asyncio.Lock | None = None,
    broadcaster: TapeBroadcaster | None = None,
) -> None:
    from execution.market_data import MarketDataManager
    from scripts.update_prices import fetch_benchmark_history, refresh_portfolio_marks

    await run_market_data_loop_impl(
        interval_seconds=interval_seconds,
        history_interval_seconds=history_interval_seconds,
        strategy_lock=strategy_lock,
        broadcaster=broadcaster,
        get_db_fn=get_db_client,
        mdm_cls=MarketDataManager,
        refresh_marks_fn=refresh_portfolio_marks,
        fetch_history_fn=fetch_benchmark_history,
        is_price_window_fn=_is_price_refresh_window,
        sleep_fn=asyncio.sleep,
    )


async def run_open_snapshot_loop(
    interval_seconds: int = OPEN_SNAPSHOT_INTERVAL_SECONDS,
    strategy_lock: asyncio.Lock | None = None,
    broadcaster: TapeBroadcaster | None = None,
) -> None:
    from execution.market_data import MarketDataManager
    from scripts.update_prices import capture_open_equity

    await run_open_snapshot_loop_impl(
        interval_seconds=interval_seconds,
        strategy_lock=strategy_lock,
        broadcaster=broadcaster,
        get_db_fn=get_db_client,
        mdm_cls=MarketDataManager,
        capture_open_fn=capture_open_equity,
        is_open_window_fn=_is_open_snapshot_window,
        sleep_fn=asyncio.sleep,
    )


async def run_daily_spy_session_loop(
    interval_seconds: int = DAILY_SESSION_INTERVAL_SECONDS,
    strategy_lock: asyncio.Lock | None = None,
    broadcaster: TapeBroadcaster | None = None,
) -> None:
    await run_daily_spy_session_loop_impl(
        interval_seconds=interval_seconds,
        strategy_lock=strategy_lock,
        broadcaster=broadcaster,
        phase_fn=_daily_session_phase,
        sleep_fn=asyncio.sleep,
    )


async def run_loop(
    ticker: str = "SPY",
    interval_seconds: int = 300,
    tape_interval_seconds: int = 10,
    news_interval_seconds: int = 1800,
    marks_interval_seconds: int = 900,
    history_interval_seconds: int = 1800,
    tape_port: int = 8090,
    enable_tape_server: bool = True,
    strata_url: str = DEFAULT_STRATA_URL,
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    continuous_24_7: bool = True,
) -> None:
    """Run the continuous 24/7 daemon loop with all concurrent worker lanes."""
    logger.info(
        f"Starting Live SPY Trader Daemon (ticker={ticker}, interval={interval_seconds}s, tape_interval={tape_interval_seconds}s, 24/7={continuous_24_7})"
    )
    logger.info(f"LLM Inference: {cheap_proxy_url} (model={os.getenv('FREE_PROXY_MODEL', AUTO_MODEL)})")

    data_client, broker, sb_client = _create_clients()
    crypto_data_client = _create_crypto_data_client()
    verifier = getattr(broker, "verify_accounts", None)
    if asyncio.iscoroutinefunction(verifier):
        await verifier()
    configure_market_calendar(getattr(broker, "client", None))
    broadcaster = TapeBroadcaster()

    server = None
    if enable_tape_server:
        try:
            server, bound_port = await start_tape_server(broadcaster, host="0.0.0.0", port=tape_port)
            logger.info(f"Tape SSE server running on port {bound_port}")
        except Exception:
            logger.exception(f"Failed to start tape SSE server on port {tape_port}")

    try:
        strategy_lock = asyncio.Lock()
        tasks = [
            asyncio.create_task(
                run_tape_poller_loop(data_client, sb_client, broadcaster, ticker, tape_interval_seconds)
            ),
            asyncio.create_task(
                run_btc_tape_poller_loop(crypto_data_client, sb_client, broadcaster, BTC_TICKER, tape_interval_seconds)
            ),
            asyncio.create_task(
                _run_agent_loop(
                    ticker,
                    interval_seconds,
                    strata_url,
                    cheap_proxy_url,
                    continuous_24_7,
                    data_client,
                    broker,
                    sb_client,
                    broadcaster,
                )
            ),
            asyncio.create_task(
                run_btc_agent_loop(
                    interval_seconds,
                    strata_url,
                    cheap_proxy_url,
                    crypto_data_client,
                    broker,
                    sb_client,
                    broadcaster,
                    BTC_TICKER,
                )
            ),
            asyncio.create_task(
                run_qa_worker_loop(sb_client, strata_url, cheap_proxy_url, interval_seconds, broadcaster)
            ),
            asyncio.create_task(
                run_news_synthesis_worker_loop(
                    sb_client, strata_url, cheap_proxy_url, news_interval_seconds, broadcaster
                )
            ),
            asyncio.create_task(run_systematic_hooks_loop(interval_seconds, strategy_lock, broadcaster)),
            asyncio.create_task(
                run_market_data_loop(marks_interval_seconds, history_interval_seconds, strategy_lock, broadcaster)
            ),
            asyncio.create_task(run_open_snapshot_loop(OPEN_SNAPSHOT_INTERVAL_SECONDS, strategy_lock, broadcaster)),
            asyncio.create_task(run_daily_spy_session_loop(DAILY_SESSION_INTERVAL_SECONDS, strategy_lock, broadcaster)),
            asyncio.create_task(run_receipt_loop(interval_seconds=RECEIPT_INTERVAL_SECONDS, broadcaster=broadcaster)),
            asyncio.create_task(run_anchor_loop(interval_seconds=ANCHOR_INTERVAL_SECONDS, broadcaster=broadcaster)),
            asyncio.create_task(
                run_etoro_mirror_loop(interval_seconds=ETORO_INTERVAL_SECONDS, broadcaster=broadcaster)
            ),
        ]
        await asyncio.gather(*tasks)
    finally:
        if server:
            server.close()
            try:
                await server.wait_closed()
            except Exception:
                logger.debug("Error waiting for tape server close", exc_info=True)


def main() -> None:
    """CLI entrypoint for running the intraday agent trader."""
    parser = build_runner_arg_parser(DEFAULT_STRATA_URL, DEFAULT_CHEAP_PROXY_URL)
    args = parser.parse_args()

    if args.once:
        data_client, broker, sb_client = _create_clients()
        configure_market_calendar(getattr(broker, "client", None))
        result = asyncio.run(
            run_daemon_turn(
                alpaca_data_client=data_client,
                alpaca_broker=broker,
                sb_client=sb_client,
                ticker=args.ticker,
                strata_url=args.strata_url,
                cheap_proxy_url=args.cheap_proxy_url,
            )
        )
        print(
            f"Executed single turn for {args.ticker}: {result.get('action')} (Conviction: {result.get('conviction')}%)"
        )
    else:
        asyncio.run(
            run_loop(
                ticker=args.ticker,
                interval_seconds=args.interval,
                tape_interval_seconds=args.tape_interval,
                news_interval_seconds=args.news_interval,
                marks_interval_seconds=args.marks_interval,
                history_interval_seconds=args.history_interval,
                tape_port=args.tape_port,
                enable_tape_server=not args.no_tape_server,
                strata_url=args.strata_url,
                cheap_proxy_url=args.cheap_proxy_url,
                continuous_24_7=not args.no_24_7,
            )
        )


if __name__ == "__main__":
    main()
