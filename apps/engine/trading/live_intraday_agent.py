"""Live autonomous intraday agent trader and multi-tier LLM execution engine."""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

import httpx

from analysis.intraday_news_aggregator import aggregate_intraday_news
from core.config import (
    AUTO_MODEL,
    FMP_API_KEY,
    MASSIVE_API_KEY,
    logger,
)
from core.db import get_db_client
from core.prompt_safety import sanitize_prompt_field, sanitize_prompt_source
from trading.community_signal import (
    recent_community_claims,
    render_community_block,
)
from trading.intraday_llm import (
    DEFAULT_CHEAP_PROXY_URL,
    DEFAULT_STRATA_URL,
    MAX_REASONING_TRACE_CHARS,
    TRADER_LLM_TIMEOUT_SECONDS,
    _extract_json_decision,
    _extract_reasoning_tokens,
    _get_free_proxy_master_key,
    calculate_technical_snapshot,
    query_multi_tier_llm,
    query_multi_tier_llm_raw,
    truncate_reasoning_trace,
)
from trading.intraday_news_store import persist_intraday_news
from trading.intraday_portfolio import (
    LIVE_TRADER_OWNER_ID,
    execute_intraday_portfolio_turn,
    get_live_trader_open_shorts,
    get_live_trader_position,
    get_or_create_live_trader_portfolio,
    summarize_open_shorts,
)
from trading.intraday_tape import (
    ET_TZ,
    NEWS_STAGE_TIMEOUT_SECONDS,
    REGULAR_SESSION_OPEN_MINUTES,
    STALE_TAPE_SYSTEM_RULE,
    _format_session_moment,
    _format_tape_age,
    _next_regular_open,
    _parse_tape_time,
    build_session_context,
    fetch_active_candle,
    fetch_intraday_bars,
)
from trading.live_prompt_store import get_live_spy_system_prompt_with_tag
from trading.read_only_retriever import (
    format_read_only_grounding,
    retrieve_read_only_market_data,
)

__all__ = [
    "DEFAULT_CHEAP_PROXY_URL",
    "DEFAULT_STRATA_URL",
    "ET_TZ",
    "MAX_REASONING_TRACE_CHARS",
    "NEWS_STAGE_TIMEOUT_SECONDS",
    "REGULAR_SESSION_OPEN_MINUTES",
    "STALE_TAPE_SYSTEM_RULE",
    "TRADER_LLM_TIMEOUT_SECONDS",
    "_extract_json_decision",
    "_extract_reasoning_tokens",
    "_format_session_moment",
    "_format_tape_age",
    "_get_free_proxy_master_key",
    "_next_regular_open",
    "_parse_tape_time",
    "build_session_context",
    "calculate_technical_snapshot",
    "execute_intraday_agent_step",
    "fetch_active_candle",
    "fetch_intraday_bars",
    "get_latest_news_synthesis",
    "query_multi_tier_llm",
    "query_multi_tier_llm_raw",
    "set_latest_news_synthesis",
    "truncate_reasoning_trace",
]

_LATEST_NEWS_SYNTHESIS: str | None = None


def get_latest_news_synthesis() -> str | None:
    """Return the most recently generated 30-minute AI news synthesis."""
    return _LATEST_NEWS_SYNTHESIS


def set_latest_news_synthesis(summary: str | None) -> None:
    """Cache the most recently generated 30-minute AI news synthesis."""
    global _LATEST_NEWS_SYNTHESIS
    _LATEST_NEWS_SYNTHESIS = summary


async def execute_intraday_agent_step(
    alpaca_data_client: Any = None,
    alpaca_broker: Any = None,
    sb_client: Any = None,
    http_client: httpx.AsyncClient | None = None,
    ticker: str = "SPY",
    strata_url: str = DEFAULT_STRATA_URL,
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    news_summary: str | None = None,
    is_market_open: bool = True,
    community_claims: list[dict[str, Any]] | None = None,
    news_stage_timeout_seconds: float = NEWS_STAGE_TIMEOUT_SECONDS,
    llm_timeout_seconds: float = TRADER_LLM_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Execute one 5-minute autonomous trading and reasoning turn."""
    sb = sb_client or get_db_client()
    stage_timings_ms: dict[str, int] = {}
    turn_started = time.monotonic()

    def _mark(name: str, started: float) -> None:
        stage_timings_ms[name] = int((time.monotonic() - started) * 1000)

    started = time.monotonic()
    bars = await fetch_intraday_bars(alpaca_data_client, ticker=ticker, window_minutes=120)
    technicals = calculate_technical_snapshot(bars)
    session_context = build_session_context(bars=bars, is_market_open=is_market_open)
    _mark("tape_ms", started)

    started = time.monotonic()

    async def _collect_and_persist_news() -> list[dict[str, Any]]:
        items = await aggregate_intraday_news(
            alpaca_client=alpaca_data_client,
            http_client=http_client,
            massive_api_key=MASSIVE_API_KEY,
            fmp_api_key=FMP_API_KEY,
            symbols=ticker,
            limit_per_source=5,
        )
        if items:
            await persist_intraday_news(items, sb_client=sb)
        return items

    try:
        news_items = await asyncio.wait_for(_collect_and_persist_news(), timeout=news_stage_timeout_seconds)
    except TimeoutError:
        logger.warning(
            "Intraday news stage exceeded %.0fs; continuing without news this turn", news_stage_timeout_seconds
        )
        news_items = []
    _mark("news_ms", started)

    started = time.monotonic()
    claims = community_claims if community_claims is not None else await recent_community_claims(sb)
    _mark("community_ms", started)
    if claims:
        logger.info("Community signal: %d research claim(s) in prompt", len(claims))

    started = time.monotonic()
    grounding_data = await retrieve_read_only_market_data(
        sb_client=sb,
        query="",
        ticker=ticker,
        limit_per_domain=3,
    )
    grounding_summary = format_read_only_grounding(grounding_data, max_items_per_section=3)
    _mark("grounding_ms", started)

    started = time.monotonic()
    strategy_line = (
        "- Target Strategy: BUY opens +25% long when flat or short (auto-covers any short; no top-ups while long); "
        "SELL liquidates 100% long; SHORT opens -25% short when flat or long (auto-flattens any long; no top-ups while short); "
        "COVER closes 100% short; HOLD maintains."
    )
    try:
        portfolio_rec = get_or_create_live_trader_portfolio(sb)
        portfolio_id = str(portfolio_rec.get("id", ""))
        pos_rec = get_live_trader_position(sb, portfolio_id=portfolio_id, ticker=ticker)
        current_shares = int(pos_rec.get("quantity") or 0)
        cost_basis = float(pos_rec.get("average_cost_basis") or 0.0)
        cash_balance = float(portfolio_rec.get("cash_balance") or 10000.0)
        open_shorts = get_live_trader_open_shorts(sb, portfolio_id=portfolio_id, ticker=ticker)
        last_px = float(technicals["last_close"] or 0.0)
        short_qty, short_avg, short_mv, short_unr = summarize_open_shorts(open_shorts, last_px, fractional=False)
        pos_val = current_shares * (last_px or cost_basis)
        total_eq = cash_balance + pos_val + short_unr
        if short_qty > 0:
            alloc_pct = (short_mv / total_eq * 100.0) if total_eq > 0 else 0.0
            position_line = (
                f"- Current Position: SHORT {short_qty} shares @ ${short_avg:.2f} "
                f"(${short_mv:,.2f}, -{alloc_pct:.1f}% exposure, uPnL ${short_unr:+,.2f})\n"
            )
        else:
            alloc_pct = (pos_val / total_eq * 100.0) if total_eq > 0 else 0.0
            position_line = (
                f"- Current Position: {current_shares} shares @ ${cost_basis:.2f} "
                f"(${pos_val:,.2f}, {alloc_pct:.1f}% exposure)\n"
            )
        portfolio_context = (
            f"### CURRENT LIVE PORTFOLIO STATE ({ticker}):\n"
            f"- Total Equity: ${total_eq:,.2f} | Cash: ${cash_balance:,.2f}\n"
            f"{position_line}"
            f"{strategy_line}"
        )
    except Exception:
        logger.exception("Failed to query live portfolio for prompt grounding")
        portfolio_context = strategy_line
    _mark("portfolio_ms", started)

    news_bullets = (
        "\n".join(
            f"- [{sanitize_prompt_source(n.get('source'))}] {sanitize_prompt_field(n.get('headline'))}"
            for n in news_items[:5]
        )
        or "- No breaking news"
    )
    community_block = render_community_block(claims)

    system_prompt, prompt_variant_tag = get_live_spy_system_prompt_with_tag(
        sb_client=sb, include_stale_rule=bool(session_context["block"])
    )

    session_preamble = f"{session_context['block']}\n\n" if session_context["block"] else ""
    user_prompt = (
        f"{session_preamble}"
        f"### {ticker} 120-MINUTE TAPE SNAPSHOT:\n"
        f"- Last Price: ${technicals['last_close']:.2f} | VWAP: ${technicals['vwap']:.2f}\n"
        f"- RSI(14): {technicals['rsi_14']} | Trend: {technicals['trend']}\n\n"
        f"{portfolio_context}\n\n"
        f"### BREAKING HEADLINES:\n{news_bullets}\n\n"
        f"{community_block}"
        f"{grounding_summary}\n\n"
        "Decide your action, conviction, and reasoning."
    )

    started = time.monotonic()
    try:
        llm_message = await asyncio.wait_for(
            query_multi_tier_llm_raw(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                strata_url=strata_url,
                cheap_proxy_url=cheap_proxy_url,
                http_client=http_client,
                purpose="live-spy-trader",
                model=AUTO_MODEL,
            ),
            timeout=llm_timeout_seconds,
        )
    except TimeoutError:
        logger.warning("Trader LLM call exceeded %.0fs; defaulting to HOLD this turn", llm_timeout_seconds)
        llm_message = {}
    _mark("llm_ms", started)
    raw_output = llm_message.get("content") or ""
    reasoning_trace = truncate_reasoning_trace(llm_message.get("reasoning"))
    reasoning_tokens = llm_message.get("reasoning_tokens")
    decision = _extract_json_decision(raw_output)

    started = time.monotonic()
    portfolio_summary = await execute_intraday_portfolio_turn(
        sb_client=sb,
        action=decision.get("action", "HOLD"),
        current_price=technicals.get("last_close") or 0.0,
        is_market_open=is_market_open,
        thought=decision.get("thought", ""),
        reasoning_trace=reasoning_trace,
        alpaca_broker=alpaca_broker,
        ticker=ticker,
    )
    _mark("execute_ms", started)
    order_id = portfolio_summary.get("order_id")

    action_clean = str(decision.get("action") or "HOLD").upper()
    sentiment_label = (
        "Accumulating Dips"
        if action_clean == "BUY"
        else "Shorting Breakdowns"
        if action_clean == "SHORT"
        else "Covering Shorts"
        if action_clean == "COVER"
        else "Defensive Cash"
        if action_clean == "HOLD"
        else "Reducing Risk"
    )
    market_direction = (
        "BULLISH" if action_clean in ("BUY", "COVER") else "BEARISH" if action_clean in ("SELL", "SHORT") else "NEUTRAL"
    )

    stage_timings_ms["total_ms"] = int((time.monotonic() - turn_started) * 1000)

    trades_payload = {
        "action": decision.get("action"),
        "allocation_pct": decision.get("allocation_pct"),
        "prompt_variant_tag": prompt_variant_tag,
        "order_id": str(order_id) if order_id else None,
        "alpaca_status": portfolio_summary.get("alpaca_status"),
        "technicals": technicals,
        "memories_consulted": decision.get("memories_consulted", []),
        "reasoning_trace": reasoning_trace,
        "reasoning_tokens": reasoning_tokens,
        "news_count": len(news_items),
        "community_claims": len(claims),
        "stage_timings_ms": stage_timings_ms,
        "bars_count": len(bars),
        "bars": bars,
        "session_state": session_context["state"],
        "session_phase": session_context["phase"],
        "session_label": session_context["label"],
        "tape_age_minutes": session_context["tape_age_minutes"],
        "last_tape_print": session_context["last_print"],
        "queue_item_id": None,
        "audience_question": None,
        "portfolio": portfolio_summary,
    }

    try:
        feeling_insert = {
            "ticker": ticker,
            "owner_id": LIVE_TRADER_OWNER_ID,
            "sentiment_label": sentiment_label,
            "sentiment_emoji": "⚡",
            "confidence_score": int(decision.get("conviction", 50)),
            "why_explanation": decision.get("thought", ""),
            "market_direction": market_direction,
            "primary_concern": f"RSI: {technicals['rsi_14']} | Trend: {technicals['trend']}",
            "secondary_concern": f"VWAP: ${technicals['vwap']:.2f}",
            "trades_summary": trades_payload,
            "model_used": os.getenv("FREE_PROXY_MODEL", AUTO_MODEL),
        }
        effective_summary = news_summary or get_latest_news_synthesis()
        if effective_summary:
            feeling_insert["news_summary"] = effective_summary

        sb.table("market_feeling").insert(feeling_insert).execute()
    except Exception:
        logger.exception("Failed to persist intraday agent thought to market_feeling")

    return {
        "action": decision.get("action", "HOLD"),
        "conviction": int(decision.get("conviction", 50)),
        "thought": decision.get("thought", ""),
        "prompt_variant_tag": prompt_variant_tag,
        "reasoning_trace": reasoning_trace,
        "reasoning_tokens": reasoning_tokens,
        "order_id": str(order_id) if order_id else None,
        "alpaca_status": portfolio_summary.get("alpaca_status"),
        "technicals": technicals,
        "session_state": session_context["state"],
        "session_phase": session_context["phase"],
        "tape_age_minutes": session_context["tape_age_minutes"],
        "news_count": len(news_items),
        "community_claims": len(claims),
        "stage_timings_ms": stage_timings_ms,
        "queue_item_id": None,
        "portfolio": portfolio_summary,
    }
