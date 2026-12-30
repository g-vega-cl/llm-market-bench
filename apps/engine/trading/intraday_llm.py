"""LLM client routing, technical snapshot calculation, and response parsing helpers."""

from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

from core.config import AUTO_MODEL, logger

DEFAULT_STRATA_URL = os.getenv("STRATA_BASE_URL", "http://localhost:8080/v1")
DEFAULT_CHEAP_PROXY_URL = os.getenv("FREE_LLM_PROXY_URL", "https://llm.clvg.uk/v1")
TRADER_LLM_TIMEOUT_SECONDS = float(os.getenv("TRADER_LLM_TIMEOUT_SECONDS", "240"))
MAX_REASONING_TRACE_CHARS = 16000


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

    k20 = 2.0 / (20.0 + 1.0)
    ema_20 = closes[0]
    for c in closes[1:]:
        ema_20 = (c * k20) + (ema_20 * (1.0 - k20))
    ema_20 = round(ema_20, 2)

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
                logger.debug("Nested regex JSON extraction failed", exc_info=True)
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
    strata_url: str = DEFAULT_STRATA_URL,  # Kept for signature compatibility; bypassed for auto
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    fallback_api_key: str | None = None,
    http_client: httpx.AsyncClient | None = None,
    max_tokens: int = 32768,
    reasoning_budget_tokens: int | None = 12288,  # Unused for auto; kept for caller compatibility
    strata_timeout: float = 45.0,
    # Must exceed the proxy's per-candidate wall clock (CLOUD_REQUEST_TIMEOUT_SECONDS,
    # default 90s) with room for one failover, or the caller hangs up mid-chain.
    fallback_timeout: float = 200.0,
    purpose: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Query free-llm-proxy directly using the auto routing alias and keep the whole message."""
    _ = (strata_url, reasoning_budget_tokens, strata_timeout)
    should_close = False
    if http_client is None:
        http_client = httpx.AsyncClient(timeout=fallback_timeout)
        should_close = True

    try:
        try:
            url_proxy = f"{cheap_proxy_url.rstrip('/')}/chat/completions"
            payload: dict[str, Any] = {
                "model": model if model is not None else os.getenv("FREE_PROXY_MODEL", AUTO_MODEL),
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
            logger.warning(
                f"auto routing alias returned status {resp.status_code}: {resp.text[:120]} (purpose={purpose})"
            )
        except Exception as e:
            logger.warning("auto routing alias proxy call failed: %r", e)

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
    strata_url: str = DEFAULT_STRATA_URL,
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    fallback_api_key: str | None = None,
    http_client: httpx.AsyncClient | None = None,
    max_tokens: int = 32768,
    reasoning_budget_tokens: int | None = 12288,
    strata_timeout: float = 45.0,
    fallback_timeout: float = 200.0,
    purpose: str | None = None,
    model: str | None = None,
) -> str:
    """Query free-llm-proxy directly using the auto routing alias and return only the content string."""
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
        model=model,
    )
    return str(message.get("content") or "")
