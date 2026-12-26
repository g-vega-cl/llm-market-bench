"""Workstation Firecrawl news ingestion lane into public.intraday_market_news."""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

from analysis.research_ingest import canonical_url, persist_raw_articles
from core.config import FIRECRAWL_BASE_URL, logger
from ingest.firecrawl_client import firecrawl_search
from ingest.monid_url_shape import url_junk_reason
from trading.intraday_news_store import persist_intraday_news

MAX_SUMMARY_CHARS = 2000
MAX_AGE = timedelta(hours=24)
MAX_FUTURE_SKEW = timedelta(minutes=5)
DEFAULT_LIMIT_PER_QUERY = 5

FIRECRAWL_NEWS_QUERIES: tuple[str, ...] = (
    "US stock market SPY Treasury yields today",
    "Federal Reserve rate decision macro outlook",
    "US inflation CPI PCE economic release",
    "corporate earnings guidance S&P 500",
    "Bitcoin BTC crypto market catalyst ETF flows today",
)


def _parse_published_at(raw: Any, now: datetime) -> str | None:
    """Normalize ISO/RFC-2822 timestamps to UTC ISO; drop stale (>24h) or future (>5m) items."""
    if not raw or not isinstance(raw, str) or not raw.strip():
        return now.isoformat()
    text = raw.strip()
    dt: datetime | None = None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    dt_utc = dt.astimezone(UTC)
    if dt_utc < now - MAX_AGE or dt_utc > now + MAX_FUTURE_SKEW:
        return None
    return dt_utc.isoformat()


def _source_label(url: str) -> str:
    host = (urlsplit(url).netloc or "web").lower()
    if host.startswith("www."):
        host = host[4:]
    return f"Firecrawl ({host})"


async def ingest_firecrawl_news(
    *,
    base_url: str | None = None,
    queries: tuple[str, ...] = FIRECRAWL_NEWS_QUERIES,
    limit_per_query: int = DEFAULT_LIMIT_PER_QUERY,
    sb_client: Any = None,
    dry_run: bool = False,
    now: datetime | None = None,
) -> dict[str, int]:
    """Search Firecrawl for macro/market news, filter junk/stale items, and persist MARKET_MOVING."""
    resolved = (FIRECRAWL_BASE_URL if base_url is None else base_url).strip().rstrip("/")
    stats = {
        "searched": 0,
        "candidates": 0,
        "filtered_shape": 0,
        "dropped_stale": 0,
        "kept": 0,
        "stored": 0,
        "raw_stored": 0,
        "skipped_unconfigured": 0,
    }
    if not resolved:
        stats["skipped_unconfigured"] = 1
        return stats

    moment = now or datetime.now(UTC)
    seen_urls: set[str] = set()
    to_persist: list[dict[str, Any]] = []
    raw_items: list[dict[str, Any]] = []

    for query in queries:
        stats["searched"] += 1
        hits = await firecrawl_search(query, base_url=resolved, limit=limit_per_query, scrape_markdown=True)
        for hit in hits:
            stats["candidates"] += 1
            raw_url = (hit.get("url") or "").strip()
            if not raw_url or url_junk_reason(raw_url):
                stats["filtered_shape"] += 1
                continue
            canon = canonical_url(raw_url)
            if canon in seen_urls:
                continue
            seen_urls.add(canon)

            published_at = _parse_published_at(hit.get("published_at"), moment)
            if not published_at:
                stats["dropped_stale"] += 1
                continue

            full_body = (hit.get("markdown") or hit.get("snippet") or "").strip()
            source = _source_label(raw_url)
            to_persist.append(
                {
                    "headline": hit["title"],
                    "summary": full_body[:MAX_SUMMARY_CHARS],
                    "source": source,
                    "url": raw_url,
                    "tickers": [],
                    "published_at": published_at,
                }
            )
            if full_body:
                raw_items.append(
                    {
                        "source": source,
                        "url": raw_url,
                        "author": "",
                        "title": hit["title"],
                        "body": full_body,
                        "published_at": published_at,
                    }
                )

    stats["kept"] = len(to_persist)
    if not dry_run and to_persist:
        stats["stored"] = await persist_intraday_news(
            to_persist,
            sb_client=sb_client,
            only_choices=("MARKET_MOVING",),
        )
        if raw_items:
            stats["raw_stored"] = persist_raw_articles(
                f"{moment.strftime('%Y-%m-%dT%H:%MZ')}-firecrawl",
                "Firecrawl macro & market news full-text archive",
                raw_items,
                sb_client=sb_client,
            )
    logger.info("Firecrawl news lane: %s", stats)
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Run a single Firecrawl ingestion cycle")
    parser.add_argument("--dry-run", action="store_true", help="Search and filter without writing to DB")
    args = parser.parse_args()
    if not args.once:
        parser.error("Pass --once to run a single cycle")
    stats = asyncio.run(ingest_firecrawl_news(dry_run=args.dry_run))
    print(f"firecrawl_news: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
