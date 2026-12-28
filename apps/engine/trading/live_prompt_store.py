"""Runtime prompt and Jev criteria loader for live intraday traders (SPY + BTC).

Reads active variants from ``prompt_experiments`` behind a 60s in-process TTL cache,
re-wrapping mutable strategy text with frozen engine identity headers, stale-tape rules,
and the required JSON output schema. Fails soft to exact hardcoded defaults on missing
rows or database errors so the 5-minute live loops never stall.
"""

from __future__ import annotations

import json
import time
from typing import Any

from core.config import logger
from trading.intraday_portfolio import (
    LIVE_BTC_JEV_OWNER_ID,
    LIVE_BTC_TRADER_OWNER_ID,
    LIVE_TRADER_OWNER_ID,
)
from trading.intraday_tape import STALE_TAPE_SYSTEM_RULE

LIVE_SPY_PROMPT_NAME = "LIVE_SPY_TRADER_PROMPT"
LIVE_BTC_PROMPT_NAME = "LIVE_BTC_TRADER_PROMPT"
LIVE_BTC_JEV_PROMPT_NAME = "LIVE_BTC_JEV_CRITERIA"

LIVE_SPY_TRACK_ID = LIVE_TRADER_OWNER_ID
LIVE_BTC_TRACK_ID = LIVE_BTC_TRADER_OWNER_ID
LIVE_BTC_JEV_TRACK_ID = LIVE_BTC_JEV_OWNER_ID

LIVE_SPY_HEADER = "You are an autonomous intraday quantitative trader managing a paper portfolio in SPY.\n"
LIVE_SPY_DEFAULT_MUTABLE = (
    "Analyze the technical tape, news catalysts, past memories, and read-only market data to form your stance."
)

LIVE_BTC_HEADER = (
    "You are an autonomous 24/7 intraday quantitative trader managing a paper spot portfolio in BTC/USD.\n"
)
LIVE_BTC_DEFAULT_MUTABLE = (
    "Analyze the 1-minute crypto tape, breaking Bitcoin/macro news, past memories, and read-only market data."
)

LIVE_TRADER_JSON_FOOTER = (
    "Respond ONLY with valid JSON strictly matching this schema:\n"
    "{\n"
    '  "action": "BUY" | "SELL" | "SHORT" | "COVER" | "HOLD",\n'
    '  "conviction": 0-100,\n'
    '  "thought": "2-3 concise sentences detailing your quantitative rationale.",\n'
    '  "allocation_pct": integer 0-25,\n'
    '  "memories_consulted": ["mem_id_1"]\n'
    "}"
)

_JSON_SCHEMA_MARKER = "Respond ONLY with valid JSON strictly matching this schema:"
_STALE_RULE_STRIP = STALE_TAPE_SYSTEM_RULE.strip()

JEV_BTC_ACTION_KEYS = ("BUY", "SELL", "SHORT", "COVER", "HOLD")

JEV_BTC_DEFAULT_CRITERIA: dict[str, str] = {
    "BUY": (
        "BTC/USD shows constructive intraday trend (price holding above VWAP and EMA-20 with "
        "non-overbought RSI) or a fresh bullish crypto/macro catalyst, and portfolio is currently "
        "flat or short (opens +25% long, auto-covering any open short first; no top-ups while long)."
    ),
    "SELL": (
        "BTC/USD weakens below VWAP or EMA-20 or hits risk/profit targets while currently holding "
        "a long BTC position that should be flattened back to cash."
    ),
    "SHORT": (
        "BTC/USD breaks down decisively below VWAP and EMA-20 with bearish momentum or faces an "
        "acute negative crypto/macro shock, and portfolio is currently flat or long (opens -25% short, "
        "auto-flattening any open long first; no top-ups while short)."
    ),
    "COVER": (
        "BTC/USD stabilizes, reclaims EMA-20/VWAP, or hits profit/risk targets while currently "
        "holding a short BTC position that should be closed back to cash."
    ),
    "HOLD": (
        "Mixed or choppy tape near VWAP without clear directional edge, no fresh catalyst, "
        "or already holding the same-side position (long on bullish bias or short on bearish bias)."
    ),
}

_CACHE_TTL_SECONDS = 60.0
_live_prompt_cache: dict[str, tuple[float, str | None, str | None]] = {}


def clear_live_prompt_cache() -> None:
    """Clear the in-process active prompt cache for live intraday traders."""
    _live_prompt_cache.clear()


def build_live_trader_system_prompt(
    header: str,
    mutable_strategy: str,
    *,
    include_stale_rule: bool = False,
) -> str:
    """Assemble the complete system prompt with frozen header, optional stale rule, and JSON footer."""
    body = (mutable_strategy or "").strip()
    stale_block = STALE_TAPE_SYSTEM_RULE if include_stale_rule else ""
    return f"{header}{body}\n{stale_block}{LIVE_TRADER_JSON_FOOTER}"


def split_live_trader_prompt(
    prompt_text: str | None,
    *,
    header: str,
    default_mutable: str,
) -> tuple[str, str, str]:
    """Split a live trader prompt into (frozen_header, mutable_strategy, frozen_footer)."""
    raw = (prompt_text or "").strip()
    if not raw:
        return header, default_mutable, LIVE_TRADER_JSON_FOOTER

    if _JSON_SCHEMA_MARKER in raw:
        raw = raw.split(_JSON_SCHEMA_MARKER, 1)[0].strip()

    stripped_header = header.strip()
    if raw.startswith(stripped_header):
        raw = raw[len(stripped_header) :].strip()

    if _STALE_RULE_STRIP and _STALE_RULE_STRIP in raw:
        raw = raw.replace(_STALE_RULE_STRIP, "").strip()

    mutable = raw if raw else default_mutable
    return header, mutable, LIVE_TRADER_JSON_FOOTER


def format_jev_btc_criteria(criteria: dict[str, str]) -> str:
    """Serialize Jev BTC BUY/SELL/SHORT/COVER/HOLD criteria as canonical JSON for prompt_experiments."""
    clean = {
        key: str(criteria.get(key) or JEV_BTC_DEFAULT_CRITERIA[key]).strip() or JEV_BTC_DEFAULT_CRITERIA[key]
        for key in JEV_BTC_ACTION_KEYS
    }
    return json.dumps(clean, indent=2)


def _parse_jev_btc_criteria_checked(prompt_content: str | None) -> tuple[dict[str, str], bool]:
    """Parse Jev BTC criteria JSON and report whether at least one custom criterion was loaded."""
    if not prompt_content:
        return dict(JEV_BTC_DEFAULT_CRITERIA), False
    try:
        parsed = json.loads(prompt_content)
    except (json.JSONDecodeError, TypeError):
        logger.warning("Invalid JSON in live-btc-jev prompt_content; falling back to default criteria.")
        return dict(JEV_BTC_DEFAULT_CRITERIA), False

    if not isinstance(parsed, dict):
        return dict(JEV_BTC_DEFAULT_CRITERIA), False

    source = parsed.get("criteria") if isinstance(parsed.get("criteria"), dict) else parsed
    resolved: dict[str, str] = {}
    used_custom = False
    for key, default_val in JEV_BTC_DEFAULT_CRITERIA.items():
        val = source.get(key)
        if isinstance(val, str) and val.strip():
            resolved[key] = val.strip()
            used_custom = True
        else:
            resolved[key] = default_val
    return resolved, used_custom


def parse_jev_btc_criteria(prompt_content: str | None) -> dict[str, str]:
    """Parse Jev BTC criteria JSON from prompt_experiments, filling missing keys from defaults."""
    criteria, _ = _parse_jev_btc_criteria_checked(prompt_content)
    return criteria


def get_active_live_prompt_entry(
    prompt_name: str,
    track_id: str,
    sb_client: Any = None,
    *,
    ttl_seconds: float = _CACHE_TTL_SECONDS,
) -> tuple[str | None, str | None]:
    """Fetch active (prompt_content, variant_tag) atomically with TTL caching.

    Returns (None, None) when absent or on DB error. Only successful reads populate the cache so
    transient DB outages never lock in a fallback for the full TTL.
    """
    cache_key = f"{prompt_name}:{track_id}"
    now = time.monotonic()
    cached = _live_prompt_cache.get(cache_key)
    if cached is not None and (now - cached[0]) < ttl_seconds:
        return cached[1], cached[2]

    if sb_client is None:
        return None, None

    try:
        res = (
            sb_client.table("prompt_experiments")
            .select("prompt_content, variant_tag")
            .eq("status", "active")
            .eq("prompt_name", prompt_name)
            .eq("track_id", track_id)
            .eq("is_backtest", False)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
    except Exception:
        logger.exception("Failed to read active live prompt (%s / %s); using default", prompt_name, track_id)
        return None, None

    rows = getattr(res, "data", None)
    if not isinstance(rows, list):
        return None, None

    content: str | None = None
    variant_tag: str | None = None
    if rows and isinstance(rows[0], dict):
        raw_content = rows[0].get("prompt_content")
        if isinstance(raw_content, str) and raw_content.strip():
            content = raw_content
            raw_tag = rows[0].get("variant_tag")
            if isinstance(raw_tag, str) and raw_tag.strip():
                variant_tag = raw_tag.strip()

    _live_prompt_cache[cache_key] = (now, content, variant_tag)
    return content, variant_tag


def get_live_spy_system_prompt_with_tag(
    sb_client: Any = None, *, include_stale_rule: bool = False
) -> tuple[str, str | None]:
    """Return active (system_prompt, variant_tag) atomically for live-spy-trader."""
    stored, variant_tag = get_active_live_prompt_entry(LIVE_SPY_PROMPT_NAME, LIVE_SPY_TRACK_ID, sb_client=sb_client)
    _, mutable, _ = split_live_trader_prompt(stored, header=LIVE_SPY_HEADER, default_mutable=LIVE_SPY_DEFAULT_MUTABLE)
    return build_live_trader_system_prompt(LIVE_SPY_HEADER, mutable, include_stale_rule=include_stale_rule), variant_tag


def get_live_spy_system_prompt(sb_client: Any = None, *, include_stale_rule: bool = False) -> str:
    """Return the active live-spy-trader system prompt (with frozen header/footer and stale rule)."""
    prompt, _ = get_live_spy_system_prompt_with_tag(sb_client=sb_client, include_stale_rule=include_stale_rule)
    return prompt


def get_live_btc_system_prompt_with_tag(sb_client: Any = None) -> tuple[str, str | None]:
    """Return active (system_prompt, variant_tag) atomically for live-btc-trader."""
    stored, variant_tag = get_active_live_prompt_entry(LIVE_BTC_PROMPT_NAME, LIVE_BTC_TRACK_ID, sb_client=sb_client)
    _, mutable, _ = split_live_trader_prompt(stored, header=LIVE_BTC_HEADER, default_mutable=LIVE_BTC_DEFAULT_MUTABLE)
    return build_live_trader_system_prompt(LIVE_BTC_HEADER, mutable, include_stale_rule=False), variant_tag


def get_live_btc_system_prompt(sb_client: Any = None) -> str:
    """Return the active live-btc-trader system prompt (with frozen header/footer)."""
    prompt, _ = get_live_btc_system_prompt_with_tag(sb_client=sb_client)
    return prompt


def get_live_btc_jev_criteria_with_tag(sb_client: Any = None) -> tuple[dict[str, str], str | None]:
    """Return active (criteria_dict, variant_tag) atomically for live-btc-jev (None tag on fallback)."""
    stored, variant_tag = get_active_live_prompt_entry(
        LIVE_BTC_JEV_PROMPT_NAME, LIVE_BTC_JEV_TRACK_ID, sb_client=sb_client
    )
    criteria, used_custom = _parse_jev_btc_criteria_checked(stored)
    return criteria, (variant_tag if used_custom else None)


def get_live_btc_jev_criteria(sb_client: Any = None) -> dict[str, str]:
    """Return the active live-btc-jev BUY/SELL/HOLD classification criteria dict."""
    criteria, _ = get_live_btc_jev_criteria_with_tag(sb_client=sb_client)
    return criteria
