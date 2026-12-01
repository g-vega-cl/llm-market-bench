"""Live autonomous intraday agent trader and multi-tier LLM execution engine.

Pulls real-time 1m tape from Alpaca, calculates rolling technical snapshots (VWAP, RSI, EMA),
aggregates cross-source deduplicated news, pulls episodic memories, and queries local Strata
with automatic fallback to the CLVG free proxy.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from analysis.intraday_news import get_recent_community_claims
from analysis.intraday_news_aggregator import aggregate_intraday_news
from core.config import (
    FMP_API_KEY,
    MASSIVE_API_KEY,
    logger,
)
from core.db import get_supabase_client
from trading.intraday_news_store import persist_intraday_news
from trading.intraday_portfolio import (
    execute_intraday_portfolio_turn,
    get_live_trader_position,
    get_or_create_live_trader_portfolio,
)
from trading.read_only_retriever import (
    format_read_only_grounding,
    retrieve_read_only_market_data,
)

DEFAULT_STRATA_URL = os.getenv("STRATA_BASE_URL", "http://localhost:8080/v1")
DEFAULT_CHEAP_PROXY_URL = os.getenv("FREE_LLM_PROXY_URL", "https://llm.clvg.uk/v1")

# A turn must land roughly every 5 minutes. News vetting is non-critical and the LLM has its
# own failover chain, so both stages get a hard ceiling instead of consuming the next slots.
NEWS_STAGE_TIMEOUT_SECONDS = float(os.getenv("INTRADAY_NEWS_STAGE_TIMEOUT_SECONDS", "90"))
TRADER_LLM_TIMEOUT_SECONDS = float(os.getenv("TRADER_LLM_TIMEOUT_SECONDS", "240"))
COMMUNITY_CLAIM_LIMIT = 3
COMMUNITY_CACHE_TTL_SECONDS = 300.0
_community_cache: tuple[float, list[dict[str, Any]]] = (0.0, [])


def reset_community_claim_cache() -> None:
    """Drop the in-process claim cache (tests, and after a research run writes)."""
    global _community_cache
    _community_cache = (0.0, [])


async def _recent_community_claims(sb: Any) -> list[dict[str, Any]]:
    """Newest research claims, cached: they change 4x/day, not once per turn."""
    global _community_cache
    cached_at, cached = _community_cache
    if time.monotonic() - cached_at < COMMUNITY_CACHE_TTL_SECONDS:
        return cached
    claims = await get_recent_community_claims(limit=COMMUNITY_CLAIM_LIMIT, sb_client=sb)
    _community_cache = (time.monotonic(), claims)
    return claims


_LATEST_NEWS_SYNTHESIS: str | None = None


def get_latest_news_synthesis() -> str | None:
    """Return the most recently generated 30-minute AI news synthesis."""
    return _LATEST_NEWS_SYNTHESIS


def set_latest_news_synthesis(summary: str | None) -> None:
    """Cache the most recently generated 30-minute AI news synthesis."""
    global _LATEST_NEWS_SYNTHESIS
    _LATEST_NEWS_SYNTHESIS = summary


def _get_free_proxy_master_key() -> str:
    """Retrieve master API key for the free LLM proxy."""
    key = os.getenv("FREE_PROXY_MASTER_KEY", "").strip().strip('"').strip("'")
    if not key:
        for env_path in ("apps/free_llm_proxy/.env", "../../apps/free_llm_proxy/.env"):
            if os.path.exists(env_path):
                try:
                    with open(env_path) as f:
                        for line in f:
                            if line.startswith("FREE_PROXY_MASTER_KEY="):
                                return line.split("=", 1)[1].strip().strip('"').strip("'")
                except Exception:
                    logger.debug("Failed reading %s", env_path, exc_info=True)
    return key


def calculate_technical_snapshot(bars: list[dict[str, Any]]) -> dict[str, Any]:
    """Calculate rolling VWAP, RSI-14, and EMA-20/50 from intraday 1m bars."""
    if not bars:
        return {
            "vwap": 0.0,
            "rsi_14": 50.0,
            "ema_20": 0.0,
            "ema_50": 0.0,
            "last_close": 0.0,
            "trend": "NEUTRAL",
        }

    # 1. VWAP
    cum_vol = 0.0
    cum_pv = 0.0
    closes = []
    for b in bars:
        c = float(b["close"])
        h = float(b["high"])
        low_val = float(b["low"])
        v = float(b["volume"])
        typ = (h + low_val + c) / 3.0
        cum_pv += typ * v
        cum_vol += v
        closes.append(c)

    vwap = round(cum_pv / cum_vol, 2) if cum_vol > 0 else round(closes[-1], 2)
    last_close = closes[-1]

    # 2. RSI (14 periods)
    rsi_14 = 50.0
    if len(closes) >= 15:
        deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
        gains = [d if d > 0 else 0.0 for d in deltas[-14:]]
        losses = [-d if d < 0 else 0.0 for d in deltas[-14:]]
        avg_gain = sum(gains) / 14.0
        avg_loss = sum(losses) / 14.0
        if avg_loss == 0.0:
            rsi_14 = 100.0 if avg_gain > 0 else 50.0
        else:
            rs = avg_gain / avg_loss
            rsi_14 = round(100.0 - (100.0 / (1.0 + rs)), 1)

    # 3. EMA 20
    k20 = 2.0 / (20.0 + 1.0)
    ema_20 = closes[0]
    for c in closes[1:]:
        ema_20 = (c * k20) + (ema_20 * (1.0 - k20))
    ema_20 = round(ema_20, 2)

    # Trend classification
    trend = "NEUTRAL"
    if last_close > vwap and last_close > ema_20:
        trend = "BULLISH"
    elif last_close < vwap and last_close < ema_20:
        trend = "BEARISH"

    return {
        "vwap": vwap,
        "rsi_14": rsi_14,
        "ema_20": ema_20,
        "last_close": last_close,
        "trend": trend,
    }


def _extract_json_decision(raw_text: str | None) -> dict[str, Any]:
    """Parse JSON trading decision from raw LLM output."""
    if not raw_text:
        return {"action": "HOLD", "conviction": 50, "thought": "No LLM output received.", "allocation_pct": 0}
    clean = raw_text.strip()
    if clean.startswith("```"):
        match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", clean)
        if match:
            clean = match.group(1).strip()

    try:
        return json.loads(clean)
    except Exception:
        match = re.search(r"(\{[\s\S]*\})", clean)
        if match:
            try:
                return json.loads(match.group(1))
            except Exception:
                pass
    # If JSON parse failed, try extracting thought string rather than dumping raw JSON
    thought_match = re.search(r'"thought"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)', clean)
    extracted_thought = (
        thought_match.group(1).replace('\\"', '"').replace("\\n", " ").strip()
        if thought_match
        else "Technical tape evaluated; maintaining disciplined position."
    )
    return {
        "action": "HOLD",
        "conviction": 50,
        "thought": extracted_thought[:250],
        "allocation_pct": 0,
    }


MAX_REASONING_TRACE_CHARS = 16000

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


def _extract_reasoning_tokens(data: dict[str, Any]) -> int | None:
    """Pull the billed reasoning-token count out of an OpenAI-style usage block."""
    usage = data.get("usage") or {}
    details = usage.get("completion_tokens_details") or {}
    raw = details.get("reasoning_tokens")
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return raw
    return None


def truncate_reasoning_trace(trace: str | None, limit: int = MAX_REASONING_TRACE_CHARS) -> str:
    """Cap a stored chain of thought so a runaway model cannot bloat a JSONB payload."""
    if not trace:
        return ""
    return trace[:limit]


async def query_multi_tier_llm_raw(
    messages: list[dict[str, str]],
    strata_url: str = DEFAULT_STRATA_URL,  # Kept for signature compatibility; bypassed for auto-go
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    fallback_api_key: str | None = None,
    http_client: httpx.AsyncClient | None = None,
    max_tokens: int = 32768,
    reasoning_budget_tokens: int | None = 12288,  # Unused for auto-go; kept for caller compatibility
    strata_timeout: float = 45.0,
    # Must exceed the proxy's per-candidate wall clock (CLOUD_REQUEST_TIMEOUT_SECONDS,
    # default 90s) with room for one failover, or the caller hangs up mid-chain.
    fallback_timeout: float = 200.0,
    purpose: str | None = None,
) -> dict[str, Any]:
    """Query free-llm-proxy directly using auto-go and keep the whole message.

    Returns ``{"content", "reasoning", "reasoning_tokens"}``. Reasoning models
    return their chain of thought on ``message.reasoning`` (OpenRouter spelling),
    which the proxy forwards untouched; this variant preserves it so the live
    trader can persist why it traded instead of only the short thought summary.
    """
    _ = (strata_url, reasoning_budget_tokens, strata_timeout)
    should_close = False
    if http_client is None:
        http_client = httpx.AsyncClient(timeout=fallback_timeout)
        should_close = True

    try:
        try:
            url_proxy = f"{cheap_proxy_url.rstrip('/')}/chat/completions"
            payload: dict[str, Any] = {
                "model": os.getenv("FREE_PROXY_MODEL", "auto-go"),
                "messages": messages,
                "temperature": 0.3,
                "max_tokens": max_tokens,
            }
            master_key = fallback_api_key or _get_free_proxy_master_key()
            headers: dict[str, str] = {}
            if master_key:
                headers["Authorization"] = f"Bearer {master_key}"
            if purpose:
                headers["X-Purpose"] = purpose
            resp = await http_client.post(url_proxy, json=payload, headers=headers, timeout=fallback_timeout)
            if resp.status_code == 200:
                data = resp.json()
                choice_message = (data.get("choices") or [{}])[0].get("message") or {}
                reasoning = choice_message.get("reasoning") or choice_message.get("reasoning_content") or ""
                return {
                    "content": str(choice_message.get("content") or ""),
                    "reasoning": str(reasoning),
                    "reasoning_tokens": _extract_reasoning_tokens(data),
                }
            logger.warning(f"auto-go proxy returned status {resp.status_code}: {resp.text[:120]}")
        except Exception as e:
            logger.warning("auto-go proxy call failed: %r", e)

        # Default fallback decision
        return {
            "content": json.dumps(
                {
                    "action": "HOLD",
                    "conviction": 50,
                    "thought": "All LLM endpoints currently unavailable; holding neutral position.",
                    "memories_consulted": [],
                    "allocation_pct": 0,
                }
            ),
            "reasoning": "",
            "reasoning_tokens": None,
        }
    finally:
        if should_close:
            await http_client.aclose()


async def query_multi_tier_llm(
    messages: list[dict[str, str]],
    strata_url: str = DEFAULT_STRATA_URL,  # Kept for signature compatibility; bypassed for auto-go
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    fallback_api_key: str | None = None,
    http_client: httpx.AsyncClient | None = None,
    max_tokens: int = 32768,
    reasoning_budget_tokens: int | None = 12288,  # Unused for auto-go; kept for caller compatibility
    strata_timeout: float = 45.0,
    fallback_timeout: float = 200.0,
    purpose: str | None = None,
) -> str:
    """Query free-llm-proxy directly using auto-go and return only the content string."""
    message = await query_multi_tier_llm_raw(
        messages=messages,
        strata_url=strata_url,
        cheap_proxy_url=cheap_proxy_url,
        fallback_api_key=fallback_api_key,
        http_client=http_client,
        max_tokens=max_tokens,
        reasoning_budget_tokens=reasoning_budget_tokens,
        strata_timeout=strata_timeout,
        fallback_timeout=fallback_timeout,
        purpose=purpose,
    )
    return str(message.get("content") or "")


async def fetch_intraday_bars(
    alpaca_data_client: Any, ticker: str = "SPY", window_minutes: int = 60
) -> list[dict[str, Any]]:
    """Fetch rolling 60m 1m real-time bars from Alpaca using IEX feed."""
    if not alpaca_data_client:
        return []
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
        bars = []
        if hasattr(resp, "data") and isinstance(resp.data, dict):
            bars = resp.data.get(ticker, [])
        elif isinstance(resp, dict) or hasattr(resp, "get"):
            bars = resp.get(ticker, [])
        elif hasattr(resp, "__getitem__"):
            try:
                bars = resp[ticker]
            except Exception:
                bars = []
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
    """Fetch the active forming 1m candle from Alpaca using Sort.DESC and IEX feed."""
    if not alpaca_data_client:
        return None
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
        bars = []
        if hasattr(resp, "data") and isinstance(resp.data, dict):
            bars = resp.data.get(ticker, [])
        elif isinstance(resp, dict) or hasattr(resp, "get"):
            bars = resp.get(ticker, [])
        elif hasattr(resp, "__getitem__"):
            try:
                bars = resp[ticker]
            except Exception:
                bars = []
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
    """Describe whether this turn sees a live tape or a stale closing print.

    Every value is derived from the wall clock and the newest bar's own timestamp, so the
    wording re-computes itself on each turn and stays correct for any future weekend.
    """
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
    sb = sb_client or get_supabase_client()
    stage_timings_ms: dict[str, int] = {}
    turn_started = time.monotonic()

    def _mark(name: str, started: float) -> None:
        stage_timings_ms[name] = int((time.monotonic() - started) * 1000)

    # 1. Pull rolling 120m bars and calculate technical snapshot
    started = time.monotonic()
    bars = await fetch_intraday_bars(alpaca_data_client, ticker=ticker, window_minutes=120)
    technicals = calculate_technical_snapshot(bars)
    session_context = build_session_context(bars=bars, is_market_open=is_market_open)
    _mark("tape_ms", started)

    # 2. Gather deduplicated news and persist to database. News is not required for the trade
    # decision, so a slow wire or vetting pass gets a ceiling instead of the next turn slot.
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

    # 2b. Newest research claims (4 runs/day, cached): opinion lane, never mixed into headlines.
    started = time.monotonic()
    claims = community_claims if community_claims is not None else await _recent_community_claims(sb)
    _mark("community_ms", started)

    # 3. Fetch read-only market data grounding (memories, cause_and_effect, trades, decisions, barometer)
    started = time.monotonic()
    grounding_data = await retrieve_read_only_market_data(
        sb_client=sb,
        query="",
        ticker=ticker,
        limit_per_domain=3,
    )
    grounding_summary = format_read_only_grounding(grounding_data, max_items_per_section=3)
    _mark("grounding_ms", started)

    # 4. Fetch live portfolio positioning for model prompt context
    started = time.monotonic()
    try:
        portfolio_rec = get_or_create_live_trader_portfolio(sb)
        portfolio_id = str(portfolio_rec.get("id", ""))
        pos_rec = get_live_trader_position(sb, portfolio_id=portfolio_id, ticker=ticker)
        current_shares = int(pos_rec.get("quantity") or 0)
        cost_basis = float(pos_rec.get("average_cost_basis") or 0.0)
        cash_balance = float(portfolio_rec.get("cash_balance") or 10000.0)
        pos_val = current_shares * (technicals["last_close"] or cost_basis)
        total_eq = cash_balance + pos_val
        alloc_pct = (pos_val / total_eq * 100.0) if total_eq > 0 else 0.0
        portfolio_context = (
            f"### CURRENT LIVE PORTFOLIO STATE ({ticker}):\n"
            f"- Total Equity: ${total_eq:,.2f} | Cash: ${cash_balance:,.2f}\n"
            f"- Current Position: {current_shares} shares @ ${cost_basis:.2f} (${pos_val:,.2f}, {alloc_pct:.1f}% exposure)\n"
            "- Target Strategy: BUY targets 20% equity cap; SELL liquidates 100%; HOLD maintains."
        )
    except Exception:
        logger.exception("Failed to query live portfolio for prompt grounding")
        portfolio_context = "- Target Strategy: BUY targets 20% equity cap; SELL liquidates 100%; HOLD maintains."
    _mark("portfolio_ms", started)

    # 5. Formulate lean prompt with quantitative tape, news, and read-only context
    news_bullets = "\n".join([f"- [{n['source']}] {n['headline']}" for n in news_items[:5]]) or "- No breaking news"
    community_bullets = "\n".join(
        f"- [{c.get('source') or 'community'}] {c.get('headline', '')}" for c in claims[:COMMUNITY_CLAIM_LIMIT]
    )
    community_block = (
        "### COMMUNITY SIGNAL (unverified retail opinion, not fact — never a catalyst):\n" + community_bullets + "\n\n"
        if community_bullets
        else ""
    )

    system_prompt = (
        "You are an autonomous intraday quantitative trader managing a paper portfolio in SPY.\n"
        "Analyze the technical tape, news catalysts, past memories, and read-only market data to form your stance.\n"
        f"{STALE_TAPE_SYSTEM_RULE if session_context['block'] else ''}"
        "Respond ONLY with valid JSON strictly matching this schema:\n"
        "{\n"
        '  "action": "BUY" | "SELL" | "HOLD",\n'
        '  "conviction": 0-100,\n'
        '  "thought": "2-3 concise sentences detailing your quantitative rationale.",\n'
        '  "allocation_pct": integer 0-25,\n'
        '  "memories_consulted": ["mem_id_1"]\n'
        "}"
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

    # 6. Execute portfolio turn (20% cap on BUY, 100% liquidation on SELL, no-op on HOLD)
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

    # 7. Persist step into market_feeling table
    sentiment_label = (
        "Accumulating Dips"
        if decision.get("action") == "BUY"
        else "Defensive Cash"
        if decision.get("action") == "HOLD"
        else "Reducing Risk"
    )
    market_direction = (
        "BULLISH" if decision.get("action") == "BUY" else "BEARISH" if decision.get("action") == "SELL" else "NEUTRAL"
    )

    stage_timings_ms["total_ms"] = int((time.monotonic() - turn_started) * 1000)

    trades_payload = {
        "action": decision.get("action"),
        "allocation_pct": decision.get("allocation_pct"),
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
            "sentiment_label": sentiment_label,
            "sentiment_emoji": "⚡",
            "confidence_score": int(decision.get("conviction", 50)),
            "why_explanation": decision.get("thought", ""),
            "market_direction": market_direction,
            "primary_concern": f"RSI: {technicals['rsi_14']} | Trend: {technicals['trend']}",
            "secondary_concern": f"VWAP: ${technicals['vwap']:.2f}",
            "trades_summary": trades_payload,
            "model_used": os.getenv("FREE_PROXY_MODEL", "auto-go"),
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
