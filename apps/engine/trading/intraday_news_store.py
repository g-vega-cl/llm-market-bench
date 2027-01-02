"""Vetted, deduplicated persistence of intraday news into public.intraday_market_news."""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from analysis.intraday_news import evaluate_news_with_jev, get_recent_vetted_news
from analysis.intraday_news_aggregator import (
    deduplicate_news,
    generate_source_id_hash,
    is_scheduled_macro_release,
)
from core.config import logger
from core.db import get_db_client
from core.prompt_safety import sanitize_prompt_field, sanitize_prompt_source
from ingest.firecrawl_bodies import EXCERPT_CHARS, fetch_body_excerpts

RECENT_WINDOW_HOURS = 24
RECENT_HEADLINE_LIMIT = 500
EVAL_CONCURRENCY = 3
NEWS_BULLET_SUMMARY_MAX_CHARS = 240
NEWS_EXCERPT_LIMIT = 2
NEWS_EXCERPT_TIMEOUT_SECONDS = 8.0
_BTC_NEWS_TOKENS = frozenset({"BTC", "BTC/USD", "BTCUSD", "BTC-USD", "X:BTCUSD", "BITCOIN", "CRYPTO"})
_BTC_HEADLINE_RE = re.compile(r"\b(?:btc|bitcoin|crypto|ethereum|eth)\b", re.IGNORECASE)

Evaluator = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


def _stored_hashes(sb: Any, hashes: list[str]) -> set[str]:
    try:
        resp = sb.table("intraday_market_news").select("source_id_hash").in_("source_id_hash", hashes).execute()
        return {r["source_id_hash"] for r in (resp.data or [])}
    except Exception:
        logger.exception("Could not check existing intraday news hashes")
        return set()


def _recent_headlines(sb: Any) -> list[str]:
    since = (datetime.now(UTC) - timedelta(hours=RECENT_WINDOW_HOURS)).isoformat()
    try:
        resp = (
            sb.table("intraday_market_news")
            .select("headline")
            .gte("event_timestamp", since)
            .limit(RECENT_HEADLINE_LIMIT)
            .execute()
        )
        return [r["headline"] for r in (resp.data or []) if r.get("headline")]
    except Exception:
        logger.exception("Could not load recent intraday news headlines")
        return []


async def persist_intraday_news(
    news_items: list[dict[str, Any]],
    sb_client: Any = None,
    evaluate: Evaluator = evaluate_news_with_jev,
    only_choices: tuple[str, ...] | None = None,
    forced_choice: str | None = None,
) -> int:
    """Upsert new, non-duplicate, Jev-vetted MARKET_MOVING items; return the number stored.

    ``only_choices`` is a positive allowlist for callers that must not publish a given
    lot of rows (the Monid lane stores `MARKET_MOVING` only). It is applied to the
    `UNVETTED` branch too: with Jev vetting switched off every row would otherwise
    arrive as `UNVETTED`, which the web renders as a catalyst.

    ``forced_choice`` persists every survivor under one fixed `jev_choice` without calling
    Jev at all. The Monid papers lane uses it for a knowledge corpus: an academic paper is
    not an intraday catalyst, so the market-moving sieve has nothing to say about it, and
    a paper must never reach the fifteen-row brief as if it were today's news.
    """
    if not news_items:
        return 0

    sb = sb_client or get_db_client()
    if not sb:
        return 0

    candidates: list[dict[str, Any]] = []
    for item in news_items:
        headline = (item.get("headline") or "").strip()
        if not headline:
            continue
        source = item.get("source", "Unknown")
        pub_time = item.get("published_at") or datetime.now(UTC).isoformat()
        candidates.append(
            {
                "headline": headline,
                "summary": item.get("summary") or "",
                "source": source,
                "url": item.get("url"),
                "tickers": item.get("tickers") or [],
                "event_timestamp": pub_time,
                "source_id_hash": item.get("source_id_hash") or generate_source_id_hash(headline, source, pub_time),
            }
        )
    if not candidates:
        return 0

    known = _stored_hashes(sb, [c["source_id_hash"] for c in candidates])
    fresh = [c for c in candidates if c["source_id_hash"] not in known]

    # Cross-cycle / cross-source dedupe: placeholders for stored headlines come first so they win.
    recent = _recent_headlines(sb)
    if recent and fresh:
        marked = [{"headline": h, "_stored": True} for h in recent] + fresh
        fresh = [i for i in deduplicate_news(marked) if not i.get("_stored")]
    if not fresh:
        return 0

    if forced_choice is not None:
        forced = [{**c, "jev_choice": forced_choice, "jev_confidence": 0.0} for c in fresh]
        logger.info("Intraday news: storing %d items as %s without Jev vetting", len(forced), forced_choice)
        return _upsert(sb, forced)

    if not _vetting_enabled():
        unvetted = _apply_only_choices(
            [{**c, "jev_choice": "UNVETTED", "jev_confidence": 0.0} for c in fresh], only_choices
        )
        logger.info("Intraday news: Jev vetting disabled, storing %d items as UNVETTED", len(unvetted))
        return _upsert(sb, unvetted)

    sem = asyncio.Semaphore(EVAL_CONCURRENCY)

    async def _vet(c: dict[str, Any]) -> dict[str, Any] | None:
        async with sem:
            res = await evaluate({**c, "context": c["summary"][:200]})
        if res.get("confidence", 0.0) <= 0.0:
            return None
        choice = "MARKET_MOVING" if res.get("is_market_moving") else "NOISE"
        return {**c, "jev_choice": choice, "jev_confidence": res["confidence"]}

    # Scheduled macro prints with a released actual are market-moving by construction; skip
    # the LLM sieve so a 69-vs-70 confidence wobble cannot hide a PCE or Fed print.
    pinned = [
        {**c, "jev_choice": "MARKET_MOVING", "jev_confidence": 100.0} for c in fresh if is_scheduled_macro_release(c)
    ]
    to_evaluate = [c for c in fresh if not is_scheduled_macro_release(c)]

    results = await asyncio.gather(*[_vet(c) for c in to_evaluate], return_exceptions=True)
    to_insert = pinned + [r for r in results if isinstance(r, dict)]
    kept = sum(1 for r in to_insert if r["jev_choice"] == "MARKET_MOVING")
    filtered = _apply_only_choices(to_insert, only_choices)
    dropped = len(to_insert) - len(filtered)
    # One line per cycle: grep "Jev calls" to total OpenRouter usage over several days.
    logger.info(
        "Intraday news Jev calls: %d, market-moving kept: %d, noise stored: %d, "
        "macro releases pinned: %d, dropped by choice filter: %d",
        len(to_evaluate),
        kept,
        len(filtered) - kept,
        len(pinned),
        dropped,
    )
    return _upsert(sb, filtered)


def _vetting_enabled() -> bool:
    """Kill switch: set INTRADAY_NEWS_JEV_VETTING=false to stop all Jev calls from news ingest."""
    return os.getenv("INTRADAY_NEWS_JEV_VETTING", "true").lower() == "true"


def _apply_only_choices(rows: list[dict[str, Any]], only_choices: tuple[str, ...] | None) -> list[dict[str, Any]]:
    """Keep only the requested `jev_choice` values; `None` means no filtering."""
    if only_choices is None:
        return rows
    return [row for row in rows if row.get("jev_choice") in only_choices]


def _upsert(sb: Any, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    try:
        sb.table("intraday_market_news").upsert(rows, on_conflict="source_id_hash").execute()
        return len(rows)
    except Exception:
        logger.exception("Failed to upsert intraday news to database")
        return 0


def _is_btc_relevant_news(item: dict[str, Any]) -> bool:
    """True when a vetted news row is tagged with or mentions BTC/crypto."""
    raw_tickers = item.get("tickers") or []
    if isinstance(raw_tickers, (list, tuple, set)):
        for t in raw_tickers:
            if str(t).strip().upper() in _BTC_NEWS_TOKENS:
                return True
    return bool(_BTC_HEADLINE_RE.search(str(item.get("headline") or "")))


async def load_vetted_intraday_news(
    sb_client: Any = None,
    *,
    ticker: str = "SPY",
    limit: int = 5,
    fetch_excerpts: bool = True,
    http_client: Any = None,
) -> list[dict[str, Any]]:
    """Return recent Jev-vetted MARKET_MOVING items enriched with Firecrawl body excerpts.

    Strictly returns vetted ``MARKET_MOVING`` rows from ``intraday_market_news`` (never
    falls back to un-vetted or ``NOISE`` headlines). For BTC/USD, crypto-matching items
    rank ahead of general macro catalysts while preserving recency within each group.
    """
    if limit <= 0:
        return []
    sb = sb_client or get_db_client()
    if not sb:
        return []

    raw_rows = await get_recent_vetted_news(limit=max(limit * 4, 20), sb_client=sb)
    rows = [r for r in raw_rows if isinstance(r, dict) and r.get("headline")] if isinstance(raw_rows, list) else []
    if not rows:
        return []

    if ticker.strip().upper() in _BTC_NEWS_TOKENS:
        btc_rows = [r for r in rows if _is_btc_relevant_news(r)]
        macro_rows = [r for r in rows if not _is_btc_relevant_news(r)]
        selected = (btc_rows + macro_rows)[:limit]
    else:
        selected = rows[:limit]

    excerpts: dict[str, str] = {}
    if fetch_excerpts:
        urls = [u for u in (str(r.get("url") or "").strip() for r in selected) if u]
        if urls:
            try:
                excerpts = await fetch_body_excerpts(
                    urls,
                    http_client=http_client,
                    limit=NEWS_EXCERPT_LIMIT,
                    timeout_s=NEWS_EXCERPT_TIMEOUT_SECONDS,
                )
            except Exception as exc:
                logger.warning("Firecrawl body excerpt fetch failed for live news: %s", exc)
                excerpts = {}

    enriched: list[dict[str, Any]] = []
    for row in selected:
        url = str(row.get("url") or "").strip()
        excerpt = excerpts.get(url, "") if url else ""
        enriched.append({**row, "body_excerpt": excerpt} if excerpt else dict(row))
    return enriched


def format_news_item_line(item: dict[str, Any]) -> str:
    """Format one vetted news row as a sanitized ``[source] headline — detail`` line."""
    headline = sanitize_prompt_field(item.get("headline"))
    if not headline:
        return ""
    source = sanitize_prompt_source(item.get("source"))
    excerpt = sanitize_prompt_field(item.get("body_excerpt") or "", limit=EXCERPT_CHARS)
    detail = excerpt or sanitize_prompt_field(item.get("summary") or "", limit=NEWS_BULLET_SUMMARY_MAX_CHARS)
    suffix = f" — {detail}" if detail else ""
    return f"[{source}] {headline}{suffix}"


def format_vetted_news_bullets(items: list[dict[str, Any]], *, empty_label: str = "- No breaking news") -> str:
    """Format vetted news rows into sanitized markdown bullets."""
    lines = [f"- {line}" for n in items if (line := format_news_item_line(n))]
    return "\n".join(lines) or empty_label
