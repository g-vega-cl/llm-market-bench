"""30-minute breaking news and community-claim synthesis worker helpers."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from analysis.research_ingest import CLAIM_CHOICE as RESEARCH_CLAIM_CHOICE
from core.config import logger
from core.prompt_safety import sanitize_prompt_field, sanitize_prompt_source
from ingest.firecrawl_bodies import EXCERPT_CHARS, fetch_body_excerpts
from ingest.monid_news import run_monid_stage
from ingest.treg_news import run_treg_stage
from trading.intraday_portfolio import LIVE_TRADER_OWNER_ID
from trading.live_intraday_agent import DEFAULT_CHEAP_PROXY_URL, DEFAULT_STRATA_URL
from trading.tape_stream import TapeBroadcaster

NEWS_DETAIL_MAX_CHARS = 240


async def synthesize_recent_news_impl(
    sb_client: Any = None,
    http_client: httpx.AsyncClient | None = None,
    strata_url: str = DEFAULT_STRATA_URL,
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    limit: int = 15,
    *,
    get_db_fn: Callable[[], Any],
    query_llm_fn: Callable[..., Awaitable[str]],
    set_synthesis_fn: Callable[[str | None], None],
) -> str | None:
    """Synthesize recent breaking news items into a concise market intelligence brief."""
    sb = sb_client or get_db_fn()
    if not sb:
        return None

    try:
        resp = (
            sb.table("intraday_market_news")
            .select("headline, source, event_timestamp, url, summary")
            .eq("jev_choice", "MARKET_MOVING")
            .order("event_timestamp", desc=True)
            .limit(limit)
            .execute()
        )
        news_rows = resp.data or []
    except Exception as e:
        logger.warning(f"Failed to fetch recent intraday news for synthesis: {e}")
        return None

    news_urls = [u for u in (str(r.get("url") or "").strip() for r in news_rows) if u]
    try:
        excerpts = await fetch_body_excerpts(news_urls) if news_urls else {}
    except Exception as e:
        logger.warning(f"Firecrawl body enrichment failed for news synthesis: {e}")
        excerpts = {}

    try:
        claim_since = (datetime.now(ZoneInfo("America/New_York")) - timedelta(hours=24)).isoformat()
        claim_resp = (
            sb.table("intraday_market_news")
            .select("headline, source, event_timestamp")
            .eq("jev_choice", RESEARCH_CLAIM_CHOICE)
            .gte("event_timestamp", claim_since)
            .order("event_timestamp", desc=True)
            .limit(5)
            .execute()
        )
        claim_rows = claim_resp.data or []
    except Exception as e:
        logger.warning(f"Failed to fetch research claims for synthesis: {e}")
        claim_rows = []

    if not news_rows and not claim_rows:
        return None

    def _news_bullet(row: dict[str, Any]) -> str:
        excerpt = excerpts.get(str(row.get("url") or "").strip(), "")
        if excerpt:
            # Scraped page text is untrusted: flatten and strip structure markers like any wire string.
            detail = sanitize_prompt_field(excerpt, limit=EXCERPT_CHARS)
        else:
            detail = sanitize_prompt_field(row.get("summary") or "", limit=NEWS_DETAIL_MAX_CHARS)
        suffix = f" — {detail}" if detail else ""
        return (
            f"- [{sanitize_prompt_source(row.get('source', 'Wire'))}] "
            f"{sanitize_prompt_field(row.get('headline'))}{suffix}"
        )

    bullets = "\n".join(_news_bullet(r) for r in news_rows if r.get("headline"))
    claim_bullets = "\n".join(
        f"- [{sanitize_prompt_source(c.get('source', 'community'))}] {sanitize_prompt_field(c.get('headline'))}"
        for c in claim_rows
        if c.get("headline")
    )
    if not bullets and not claim_bullets:
        return None

    claim_section = (
        f"### COMMUNITY CLAIMS (unverified retail opinion, not news):\n{claim_bullets}\n\n" if claim_bullets else ""
    )

    prompt = (
        "You are an institutional macro research analyst. "
        "Synthesize the following recent breaking market news and macro headlines into a concise 2-3 sentence "
        "intelligence summary highlighting dominant market themes, sector rotation, or immediate risk catalysts. "
        "Treat COMMUNITY CLAIMS as sentiment evidence only, never as confirmed catalysts. "
        "Avoid fluff or buzzwords; be direct, factual, and quantitative.\n\n"
        f"### BREAKING HEADLINES (LAST 30 MINUTES):\n{bullets or '- none'}\n\n"
        f"{claim_section}"
        "Summary:"
    )

    summary_text = await query_llm_fn(
        messages=[
            {"role": "system", "content": "You are a concise institutional market analyst."},
            {"role": "user", "content": prompt},
        ],
        strata_url=strata_url,
        cheap_proxy_url=cheap_proxy_url,
        http_client=http_client,
        max_tokens=4096,
        purpose="homepage-news-synthesis",
    )

    clean_summary = summary_text.strip().strip('"').strip("'")
    if not clean_summary or "All LLM endpoints currently unavailable" in clean_summary:
        return None

    set_synthesis_fn(clean_summary)

    try:
        latest_feeling = (
            sb.table("market_feeling")
            .select("id")
            .eq("ticker", "SPY")
            .eq("owner_id", LIVE_TRADER_OWNER_ID)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        if latest_feeling.data:
            fid = latest_feeling.data[0]["id"]
            sb.table("market_feeling").update({"news_summary": clean_summary}).eq("id", fid).execute()
            logger.info(f"Updated market_feeling id={fid} with fresh 30m AI news synthesis.")
    except Exception as e:
        logger.warning(f"Failed to update latest market_feeling with news summary: {e}")

    return clean_summary


async def run_news_synthesis_worker_loop_impl(
    sb_client: Any,
    strata_url: str = DEFAULT_STRATA_URL,
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    interval_seconds: int = 1800,
    broadcaster: TapeBroadcaster | None = None,
    timeout_seconds: float = 120.0,
    *,
    synthesize_fn: Callable[..., Awaitable[str | None]],
    sleep_fn: Callable[[float], Awaitable[Any]] = asyncio.sleep,
) -> None:
    """Run the 30-minute background worker synthesizing recent breaking news using the free LLM proxy's auto routing alias."""
    logger.info(f"Starting 30-minute AI News Synthesis worker loop (interval={interval_seconds}s)")
    async with httpx.AsyncClient(timeout=90.0) as http_client:
        while True:
            await run_monid_stage(broadcaster, interval_seconds)
            await run_treg_stage(broadcaster, interval_seconds)
            try:
                if sb_client:
                    summary = await asyncio.wait_for(
                        synthesize_fn(
                            sb_client=sb_client,
                            http_client=http_client,
                            strata_url=strata_url,
                            cheap_proxy_url=cheap_proxy_url,
                        ),
                        timeout=timeout_seconds,
                    )
                    if summary:
                        logger.info(f"AI News Synthesis complete: {summary[:80]}...")
                if broadcaster:
                    broadcaster.record_loop_ok("news", interval_seconds)
            except Exception as exc:
                logger.exception("Unexpected error in news synthesis worker loop")
                if broadcaster:
                    broadcaster.record_loop_error("news", type(exc).__name__, interval_seconds)
            await sleep_fn(float(interval_seconds))
