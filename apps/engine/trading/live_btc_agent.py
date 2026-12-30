"""24/7 live intraday Bitcoin trader running dual auto + Jev portfolios."""

from __future__ import annotations

import asyncio
import os
import time
from datetime import UTC, datetime
from typing import Any

import httpx

from analysis.intraday_news_aggregator import aggregate_crypto_news
from core.config import (
    AUTO_MODEL,
    FMP_API_KEY,
    JEV_MODEL,
    MASSIVE_API_KEY,
    OPENROUTER_API_KEY,
    logger,
)
from core.db import get_db_client
from core.llm.openrouter_calls import post_decisions
from core.prompt_safety import sanitize_prompt_field, sanitize_prompt_source
from trading.community_signal import recent_community_claims, render_community_block
from trading.intraday_llm import (
    DEFAULT_CHEAP_PROXY_URL,
    DEFAULT_STRATA_URL,
    TRADER_LLM_TIMEOUT_SECONDS,
    _extract_json_decision,
    calculate_technical_snapshot,
    query_multi_tier_llm_raw,
    truncate_reasoning_trace,
)
from trading.intraday_news_store import persist_intraday_news
from trading.intraday_portfolio import (
    LIVE_BTC_JEV_OWNER_ID,
    LIVE_BTC_TRADER_OWNER_ID,
    execute_intraday_portfolio_turn,
    get_live_trader_open_shorts,
    get_live_trader_position,
    get_or_create_live_trader_portfolio,
    summarize_open_shorts,
)
from trading.intraday_tape import (
    NEWS_STAGE_TIMEOUT_SECONDS,
    fetch_crypto_intraday_bars,
)
from trading.live_prompt_store import (
    JEV_BTC_DEFAULT_CRITERIA,
    get_live_btc_jev_criteria_with_tag,
    get_live_btc_system_prompt_with_tag,
)
from trading.read_only_retriever import (
    format_read_only_grounding,
    retrieve_read_only_market_data,
)

BTC_TICKER = "BTC/USD"
JEV_DECISIONS_URL = "https://openrouter.ai/api/alpha/decisions"
JEV_BTC_QUESTION_KEY = "action"
JEV_BTC_VALID_ACTIONS = frozenset({"BUY", "SELL", "SHORT", "COVER", "HOLD"})
JEV_BTC_INSTRUCTIONS = (
    "Choose the immediate 5-minute intraday action (BUY, SELL, SHORT, COVER, or HOLD) for a 24/7 BTC/USD "
    "paper portfolio (+25% equity on BUY when flat or auto-covering an open short, no top-ups while long; "
    "100% long exit on SELL; -25% equity on SHORT when flat or auto-flattening an open long, no top-ups "
    "while short; 100% short cover on COVER) given live tape technicals, crypto/macro news, and current exposure."
)


def _format_jev_thought(choice: str, probabilities: dict[str, Any]) -> str:
    ranked = sorted(
        ((str(k).upper(), float(v)) for k, v in probabilities.items() if str(k).upper() in JEV_BTC_VALID_ACTIONS),
        key=lambda item: item[1],
        reverse=True,
    )
    if ranked:
        parts = " / ".join(f"{round(p * 100 if p <= 1.0 else p)}% {label}" for label, p in ranked)
        return f"Jev BTC/USD classification: {choice} ({parts})."
    return f"Jev BTC/USD classification: {choice}."


async def classify_btc_with_jev(
    state: dict[str, Any],
    api_key: str | None = None,
    model_name: str = JEV_MODEL,
    http_client: httpx.AsyncClient | None = None,
    criteria: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Classify BTC/USD intraday action (BUY/SELL/SHORT/COVER/HOLD) via OpenRouter Jev Decisions API."""
    key = OPENROUTER_API_KEY if api_key is None else api_key
    if not key:
        logger.warning("OPENROUTER_API_KEY is not set. Defaulting live-btc-jev to HOLD.")
        return {
            "action": "HOLD",
            "conviction": 50,
            "probabilities": {"BUY": 0.0, "HOLD": 1.0, "SELL": 0.0, "SHORT": 0.0, "COVER": 0.0},
            "thought": "OPENROUTER_API_KEY missing; live-btc-jev holding neutral.",
        }

    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    payload = {
        "model": model_name,
        "state": state,
        "questions": {
            JEV_BTC_QUESTION_KEY: {
                "type": "choice",
                "instructions": JEV_BTC_INSTRUCTIONS,
                "criteria": criteria or JEV_BTC_DEFAULT_CRITERIA,
            }
        },
    }

    should_close = http_client is None
    client = http_client or httpx.AsyncClient(timeout=20.0)
    try:
        resp = await post_decisions(
            client,
            url=JEV_DECISIONS_URL,
            headers=headers,
            payload=payload,
            model=model_name,
            purpose="engine:jev_decisions:live_btc_jev",
            preview=f"BTC/USD {state.get('last_price', '')}",
        )
        if resp.status_code != 200:
            logger.warning("Jev BTC Decisions API error %s: %s", resp.status_code, resp.text[:200])
            return {
                "action": "HOLD",
                "conviction": 50,
                "probabilities": {"BUY": 0.0, "HOLD": 1.0, "SELL": 0.0, "SHORT": 0.0, "COVER": 0.0},
                "thought": f"Jev Decisions API HTTP {resp.status_code}; holding neutral.",
            }
        data = resp.json()
    except Exception:
        logger.exception("Exception querying Jev Decisions API for live-btc-jev")
        return {
            "action": "HOLD",
            "conviction": 50,
            "probabilities": {"BUY": 0.0, "HOLD": 1.0, "SELL": 0.0, "SHORT": 0.0, "COVER": 0.0},
            "thought": "Jev Decisions API unavailable; holding neutral.",
        }
    finally:
        if should_close:
            await client.aclose()

    ans = (data.get("answers") or {}).get(JEV_BTC_QUESTION_KEY) or {}
    raw_choice = str(ans.get("choice", "HOLD")).upper().strip()
    choice = raw_choice if raw_choice in JEV_BTC_VALID_ACTIONS else "HOLD"
    raw_probs = ans.get("probabilities") or {}
    probs = {str(k).upper(): float(v) for k, v in raw_probs.items() if isinstance(v, (int, float))}
    raw_conf = float(probs.get(choice, ans.get("confidence", 0.5)))
    conviction = int(round(raw_conf * 100.0 if raw_conf <= 1.0 else raw_conf))
    conviction = max(0, min(100, conviction))

    return {
        "action": choice,
        "conviction": conviction,
        "probabilities": probs,
        "thought": _format_jev_thought(choice, probs),
    }


def _portfolio_prompt_block(sb: Any, owner_id: str, ticker: str, last_close: float) -> tuple[str, dict[str, Any]]:
    strategy_line = (
        "- Target Strategy: 24/7 BTC/USD. BUY opens +25% long when flat or short (auto-covers any short; no top-ups while long); "
        "SELL liquidates 100% long; SHORT opens -25% short when flat or long (auto-flattens any long; no top-ups while short); "
        "COVER closes 100% short; HOLD maintains."
    )
    try:
        portfolio_rec = get_or_create_live_trader_portfolio(sb, owner_id=owner_id)
        portfolio_id = str(portfolio_rec.get("id", ""))
        pos_rec = get_live_trader_position(sb, portfolio_id=portfolio_id, ticker=ticker)
        held_qty = float(pos_rec.get("quantity") or 0.0)
        cost_basis = float(pos_rec.get("average_cost_basis") or 0.0)
        cash_balance = float(portfolio_rec.get("cash_balance") or 10000.0)
        open_shorts = get_live_trader_open_shorts(sb, portfolio_id=portfolio_id, ticker=ticker)
        short_qty, short_avg, short_mv, short_unr = summarize_open_shorts(open_shorts, last_close, fractional=True)
        pos_val = held_qty * (last_close or cost_basis)
        total_eq = cash_balance + pos_val + short_unr
        if short_qty > 0:
            alloc_pct = (short_mv / total_eq * 100.0) if total_eq > 0 else 0.0
            position_line = (
                f"- Current Position: SHORT {short_qty:.6f} BTC @ ${short_avg:,.2f} "
                f"(${short_mv:,.2f}, -{alloc_pct:.1f}% exposure, uPnL ${short_unr:+,.2f})\n"
            )
            metrics: dict[str, Any] = {
                "total_equity": total_eq,
                "cash_balance": cash_balance,
                "position_side": "SHORT",
                "held_qty": -float(short_qty),
                "cost_basis": short_avg,
                "alloc_pct": round(-alloc_pct, 2),
                "unrealized_pnl": round(short_unr, 2),
            }
        else:
            alloc_pct = (pos_val / total_eq * 100.0) if total_eq > 0 else 0.0
            position_line = (
                f"- Current Position: {held_qty:.6f} BTC @ ${cost_basis:,.2f} "
                f"(${pos_val:,.2f}, {alloc_pct:.1f}% exposure)\n"
            )
            metrics = {
                "total_equity": total_eq,
                "cash_balance": cash_balance,
                "position_side": "LONG" if held_qty > 0 else "FLAT",
                "held_qty": held_qty,
                "cost_basis": cost_basis,
                "alloc_pct": round(alloc_pct, 2),
                "unrealized_pnl": round((last_close - cost_basis) * held_qty, 2)
                if held_qty > 0 and last_close > 0
                else 0.0,
            }
        block = (
            f"### CURRENT LIVE PORTFOLIO STATE ({ticker} — {owner_id}):\n"
            f"- Total Equity: ${total_eq:,.2f} | Cash: ${cash_balance:,.2f}\n"
            f"{position_line}"
            f"{strategy_line}"
        )
        return block, metrics
    except Exception:
        logger.exception("Failed to query live BTC portfolio %s for prompt grounding", owner_id)
        return (
            strategy_line,
            {
                "total_equity": 10000.0,
                "cash_balance": 10000.0,
                "position_side": "FLAT",
                "held_qty": 0.0,
                "cost_basis": 0.0,
                "alloc_pct": 0.0,
                "unrealized_pnl": 0.0,
            },
        )


def _sentiment_and_direction(action: str) -> tuple[str, str]:
    clean = (action or "HOLD").upper()
    if clean == "BUY":
        return "Accumulating Dips", "BULLISH"
    if clean == "SHORT":
        return "Shorting Breakdowns", "BEARISH"
    if clean == "COVER":
        return "Covering Shorts", "BULLISH"
    if clean == "SELL":
        return "Reducing Risk", "BEARISH"
    return "Defensive Cash", "NEUTRAL"


async def execute_live_btc_step(
    alpaca_crypto_client: Any = None,
    alpaca_broker: Any = None,
    sb_client: Any = None,
    http_client: httpx.AsyncClient | None = None,
    ticker: str = BTC_TICKER,
    strata_url: str = DEFAULT_STRATA_URL,
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    news_stage_timeout_seconds: float = NEWS_STAGE_TIMEOUT_SECONDS,
    llm_timeout_seconds: float = TRADER_LLM_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Execute one 5-minute 24/7 BTC/USD turn for both live-btc-trader (auto) and live-btc-jev (Jev)."""
    sb = sb_client or get_db_client()
    stage_timings_ms: dict[str, int] = {}
    turn_started = time.monotonic()

    def _mark(name: str, started: float) -> None:
        stage_timings_ms[name] = int((time.monotonic() - started) * 1000)

    started = time.monotonic()
    bars = await fetch_crypto_intraday_bars(alpaca_crypto_client, ticker=ticker, window_minutes=120)
    technicals = calculate_technical_snapshot(bars)
    _mark("tape_ms", started)

    started = time.monotonic()

    async def _collect_and_persist_news() -> list[dict[str, Any]]:
        items = await aggregate_crypto_news(
            http_client=http_client,
            massive_api_key=MASSIVE_API_KEY,
            fmp_api_key=FMP_API_KEY,
            symbol=ticker,
            limit_per_source=5,
        )
        if items:
            await persist_intraday_news(items, sb_client=sb)
        return items

    try:
        news_items = await asyncio.wait_for(_collect_and_persist_news(), timeout=news_stage_timeout_seconds)
    except TimeoutError:
        logger.warning("BTC news stage exceeded %.0fs; continuing without news this turn", news_stage_timeout_seconds)
        news_items = []
    _mark("news_ms", started)

    started = time.monotonic()
    claims = await recent_community_claims(sb)
    grounding_data = await retrieve_read_only_market_data(sb_client=sb, query="", ticker=ticker, limit_per_domain=3)
    grounding_summary = format_read_only_grounding(grounding_data, max_items_per_section=3)
    _mark("grounding_ms", started)

    last_close = float(technicals.get("last_close") or 0.0)
    auto_go_port_block, _ = _portfolio_prompt_block(sb, LIVE_BTC_TRADER_OWNER_ID, ticker, last_close)
    _, jev_port_metrics = _portfolio_prompt_block(sb, LIVE_BTC_JEV_OWNER_ID, ticker, last_close)

    news_bullets = (
        "\n".join(
            f"- [{sanitize_prompt_source(n.get('source'))}] {sanitize_prompt_field(n.get('headline'))}"
            for n in news_items[:5]
        )
        or "- No breaking crypto news"
    )
    community_block = render_community_block(claims)

    system_prompt, btc_variant_tag = get_live_btc_system_prompt_with_tag(sb_client=sb)
    jev_criteria, jev_variant_tag = get_live_btc_jev_criteria_with_tag(sb_client=sb)
    user_prompt = (
        f"### {ticker} 120-MINUTE LIVE 24/7 TAPE SNAPSHOT:\n"
        f"- Last Price: ${last_close:,.2f} | VWAP: ${technicals['vwap']:,.2f}\n"
        f"- RSI(14): {technicals['rsi_14']} | EMA(20): ${technicals['ema_20']:,.2f} | Trend: {technicals['trend']}\n\n"
        f"{auto_go_port_block}\n\n"
        f"### BREAKING BITCOIN & MACRO HEADLINES:\n{news_bullets}\n\n"
        f"{community_block}"
        f"{grounding_summary}\n\n"
        "Decide your action, conviction, and reasoning."
    )

    jev_state = {
        "ticker": ticker,
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "last_price": last_close,
        "vwap": technicals["vwap"],
        "ema_20": technicals["ema_20"],
        "rsi_14": technicals["rsi_14"],
        "trend": technicals["trend"],
        "portfolio": jev_port_metrics,
        "headlines": [sanitize_prompt_field(n.get("headline")) for n in news_items[:5]],
    }

    async def _run_auto() -> dict[str, Any]:
        try:
            return await asyncio.wait_for(
                query_multi_tier_llm_raw(
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    strata_url=strata_url,
                    cheap_proxy_url=cheap_proxy_url,
                    http_client=http_client,
                    purpose="live-btc-trader",
                    model=AUTO_MODEL,
                ),
                timeout=llm_timeout_seconds,
            )
        except TimeoutError:
            logger.warning("BTC auto routing alias LLM call exceeded %.0fs; defaulting to HOLD", llm_timeout_seconds)
            return {}

    started = time.monotonic()
    llm_message, jev_decision = await asyncio.gather(
        _run_auto(),
        classify_btc_with_jev(jev_state, http_client=http_client, criteria=jev_criteria),
    )
    _mark("llm_ms", started)

    raw_output = llm_message.get("content") or ""
    reasoning_trace = truncate_reasoning_trace(llm_message.get("reasoning"))
    reasoning_tokens = llm_message.get("reasoning_tokens")
    decision = _extract_json_decision(raw_output)

    started = time.monotonic()
    auto_go_portfolio = await execute_intraday_portfolio_turn(
        sb_client=sb,
        action=decision.get("action", "HOLD"),
        current_price=last_close,
        is_market_open=True,
        thought=decision.get("thought", ""),
        reasoning_trace=reasoning_trace,
        alpaca_broker=alpaca_broker,
        ticker=ticker,
        owner_id=LIVE_BTC_TRADER_OWNER_ID,
        fractional=True,
    )
    jev_portfolio = await execute_intraday_portfolio_turn(
        sb_client=sb,
        action=jev_decision.get("action", "HOLD"),
        current_price=last_close,
        is_market_open=True,
        thought=jev_decision.get("thought", ""),
        reasoning_trace="",
        alpaca_broker=alpaca_broker,
        ticker=ticker,
        owner_id=LIVE_BTC_JEV_OWNER_ID,
        fractional=True,
    )
    _mark("execute_ms", started)
    stage_timings_ms["total_ms"] = int((time.monotonic() - turn_started) * 1000)

    jev_stance = {
        "owner_id": LIVE_BTC_JEV_OWNER_ID,
        "model_used": JEV_MODEL,
        "prompt_variant_tag": jev_variant_tag,
        "action": jev_decision["action"],
        "conviction": jev_decision["conviction"],
        "probabilities": jev_decision["probabilities"],
        "thought": jev_decision["thought"],
        "order_id": str(jev_portfolio["order_id"]) if jev_portfolio.get("order_id") else None,
        "alpaca_status": jev_portfolio.get("alpaca_status"),
        "portfolio": jev_portfolio,
    }

    auto_sentiment, auto_direction = _sentiment_and_direction(decision.get("action", "HOLD"))
    jev_sentiment, jev_direction = _sentiment_and_direction(jev_decision["action"])

    auto_payload = {
        "ticker": ticker,
        "owner_id": LIVE_BTC_TRADER_OWNER_ID,
        "prompt_variant_tag": btc_variant_tag,
        "action": decision.get("action", "HOLD"),
        "allocation_pct": decision.get("allocation_pct"),
        "order_id": str(auto_go_portfolio["order_id"]) if auto_go_portfolio.get("order_id") else None,
        "alpaca_status": auto_go_portfolio.get("alpaca_status"),
        "technicals": technicals,
        "memories_consulted": decision.get("memories_consulted", []),
        "reasoning_trace": reasoning_trace,
        "reasoning_tokens": reasoning_tokens,
        "news_count": len(news_items),
        "community_claims": len(claims),
        "stage_timings_ms": stage_timings_ms,
        "bars_count": len(bars),
        "bars": bars[-60:],
        "session_state": "OPEN",
        "session_phase": "crypto_24_7",
        "portfolio": auto_go_portfolio,
        "jev_stance": jev_stance,
    }

    jev_payload = {
        "ticker": ticker,
        "owner_id": LIVE_BTC_JEV_OWNER_ID,
        "prompt_variant_tag": jev_variant_tag,
        "action": jev_decision["action"],
        "probabilities": jev_decision["probabilities"],
        "order_id": jev_stance["order_id"],
        "alpaca_status": jev_stance["alpaca_status"],
        "technicals": technicals,
        "news_count": len(news_items),
        "bars_count": len(bars),
        "session_state": "OPEN",
        "session_phase": "crypto_24_7",
        "portfolio": jev_portfolio,
    }

    try:
        sb.table("market_feeling").insert(
            {
                "ticker": ticker,
                "owner_id": LIVE_BTC_TRADER_OWNER_ID,
                "sentiment_label": auto_sentiment,
                "sentiment_emoji": "₿",
                "confidence_score": int(decision.get("conviction", 50)),
                "why_explanation": decision.get("thought", ""),
                "market_direction": auto_direction,
                "primary_concern": f"RSI: {technicals['rsi_14']} | Trend: {technicals['trend']}",
                "secondary_concern": f"VWAP: ${technicals['vwap']:,.2f}",
                "trades_summary": auto_payload,
                "model_used": os.getenv("FREE_PROXY_MODEL", AUTO_MODEL),
            }
        ).execute()
        sb.table("market_feeling").insert(
            {
                "ticker": ticker,
                "owner_id": LIVE_BTC_JEV_OWNER_ID,
                "sentiment_label": jev_sentiment,
                "sentiment_emoji": "⚡",
                "confidence_score": int(jev_decision["conviction"]),
                "why_explanation": jev_decision["thought"],
                "market_direction": jev_direction,
                "primary_concern": f"RSI: {technicals['rsi_14']} | Trend: {technicals['trend']}",
                "secondary_concern": f"VWAP: ${technicals['vwap']:,.2f}",
                "trades_summary": jev_payload,
                "model_used": JEV_MODEL,
            }
        ).execute()
    except Exception:
        logger.exception("Failed to persist BTC intraday agent turns to market_feeling")

    return {
        "ticker": ticker,
        "owner_id": LIVE_BTC_TRADER_OWNER_ID,
        "prompt_variant_tag": btc_variant_tag,
        "action": decision.get("action", "HOLD"),
        "conviction": int(decision.get("conviction", 50)),
        "thought": decision.get("thought", ""),
        "reasoning_trace": reasoning_trace,
        "reasoning_tokens": reasoning_tokens,
        "order_id": auto_payload["order_id"],
        "alpaca_status": auto_payload["alpaca_status"],
        "technicals": technicals,
        "session_state": "OPEN",
        "session_phase": "crypto_24_7",
        "news_count": len(news_items),
        "stage_timings_ms": stage_timings_ms,
        "portfolio": auto_go_portfolio,
        "jev_stance": jev_stance,
    }
