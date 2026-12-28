"""Workstation Agent-Reach CLI ingestion into research_runs, intraday_news_raw, and intraday_market_news."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from analysis.research_ingest import ingest_research_payload
from core.config import FIRECRAWL_BASE_URL, logger
from ingest.firecrawl_client import firecrawl_scrape

DEFAULT_TIMEOUT_S = 45
DEFAULT_LIMIT = 5
DEFAULT_MAX_TOKENS = 1200
_TICKER_RE = re.compile(r"\b(SPY|QQQ|IWM|TLT|GLD|NVDA|AAPL|MSFT|AMZN|GOOGL|META|TSLA)\b")


@dataclass(frozen=True)
class SourceTarget:
    """One Agent-Reach channel target to poll."""

    channel: str
    query: str
    label: str


DEFAULT_TARGETS: tuple[SourceTarget, ...] = (
    SourceTarget(
        channel="rss.feed",
        query="https://www.federalreserve.gov/feeds/press_all.xml",
        label="Federal Reserve Press Releases",
    ),
    SourceTarget(
        channel="rss.feed",
        query="https://www.sec.gov/news/pressreleases.rss",
        label="SEC Press Releases",
    ),
    SourceTarget(
        channel="rss.feed",
        query="https://feeds.bbci.co.uk/news/world/rss.xml",
        label="BBC World News (Geopolitics)",
    ),
    SourceTarget(
        channel="rss.feed",
        query="https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
        label="NYT World News (Geopolitics)",
    ),
    SourceTarget(
        channel="rss.feed",
        query="https://www.cnbc.com/id/100727362/device/rss/rss.html",
        label="CNBC World News (Geopolitics)",
    ),
)


def run_agent_reach_command(
    target: str,
    query: str,
    *,
    limit: int = DEFAULT_LIMIT,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    timeout_s: int = DEFAULT_TIMEOUT_S,
) -> dict[str, Any]:
    """Execute `agent-reach get` and return a normalized dict with ok/error/items."""
    cmd = [
        "agent-reach",
        "get",
        target,
        query,
        "--limit",
        str(limit),
        "--max-tokens",
        str(max_tokens),
        "--json",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
    except FileNotFoundError:
        logger.warning("agent-reach binary not found on PATH")
        return {"ok": False, "error": "binary_not_found", "items": []}
    except subprocess.TimeoutExpired:
        logger.warning("agent-reach timed out for %s %s", target, query)
        return {"ok": False, "error": "timeout", "items": []}

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:160]
        return {"ok": False, "error": f"exit_{proc.returncode}:{err}", "items": []}

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return {"ok": False, "error": f"invalid_json:{exc}", "items": []}

    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return {"ok": False, "error": "missing_items", "items": []}
    return {"ok": True, "error": None, "items": items}


def _extract_tickers(text: str) -> list[str]:
    found = sorted(set(_TICKER_RE.findall(text or "")))
    return found or ["SPY"]


async def _enrich_items_full_text(items: list[dict[str, Any]], base_url: str) -> None:
    """Fetch full article Markdown via Firecrawl /v2/scrape for RSS items when configured."""
    if not base_url or not items:
        return
    sem = asyncio.Semaphore(3)

    async def _fetch_one(item: dict[str, Any]) -> None:
        url = (item.get("url") or "").strip()
        if not url:
            return
        async with sem:
            doc = await firecrawl_scrape(url, base_url=base_url)
        if doc and doc.get("markdown"):
            item["body"] = doc["markdown"]

    await asyncio.gather(*[_fetch_one(it) for it in items], return_exceptions=True)


def ingest_agent_reach_sources(
    *,
    targets: tuple[SourceTarget, ...] | list[SourceTarget] = DEFAULT_TARGETS,
    dry_run: bool = False,
    sb_client: Any = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Poll Agent-Reach targets, distil claims/receipts, and persist via ingest_research_payload."""
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    source_status: dict[str, str] = {}
    items: list[dict[str, Any]] = []
    claims: list[dict[str, Any]] = []
    brief_lines: list[str] = []

    for tgt in targets:
        res = run_agent_reach_command(tgt.channel, tgt.query)
        source_status[tgt.channel] = "ok" if res["ok"] else "error"
        if not res["ok"]:
            logger.warning("Agent-Reach target %s (%s) failed: %s", tgt.label, tgt.channel, res["error"])
            continue

        for raw in res["items"]:
            url = (raw.get("url") or "").strip()
            title = (raw.get("title") or "").strip()
            body = (raw.get("text") or title).strip()
            if not title or not url:
                continue
            items.append(
                {
                    "source": tgt.label,
                    "url": url,
                    "author": (raw.get("author") or "").strip(),
                    "title": title,
                    "body": body,
                    "published_at": raw.get("published_at") or moment.isoformat(),
                }
            )
            summary = body[:300]
            claims.append(
                {
                    "text": title,
                    "summary": summary,
                    "tickers": _extract_tickers(f"{title} {summary}"),
                    "relevance": 75,
                    "source": tgt.label,
                    "support_urls": [url],
                }
            )
            brief_lines.append(f"- [{tgt.label}] {title} ({url})")

    if dry_run:
        return {
            "status": "dry-run",
            "source_status": source_status,
            "items_count": len(items),
            "claims_count": len(claims),
        }

    if FIRECRAWL_BASE_URL and items:
        asyncio.run(_enrich_items_full_text(items, FIRECRAWL_BASE_URL))

    status = "ok" if items else ("failed" if all(v == "error" for v in source_status.values()) else "empty")
    payload = {
        "run_id": f"{moment.strftime('%Y-%m-%dT%H:%MZ')}-agent-reach",
        "slot": moment.strftime("%H:%M"),
        "topic": "Agent-Reach zero-cookie macro & institutional feeds",
        "status": status,
        "started_at": moment.isoformat(),
        "brief_markdown": "\n".join(brief_lines) or "No items collected.",
        "source_status": source_status,
        "plan": {"targets": [{"channel": t.channel, "label": t.label} for t in targets]},
        "claims": claims,
        "items": items,
    }
    return ingest_research_payload(payload, sb_client=sb_client)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Run one Agent-Reach ingestion cycle")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and parse without writing to DB")
    args = parser.parse_args()
    if not args.once:
        parser.error("Pass --once to run a single cycle")
    result = ingest_agent_reach_sources(dry_run=args.dry_run)
    print(f"agent_reach_ingest: {result}")
    return 0 if result.get("status") in ("ok", "empty", "dry-run") else 1


if __name__ == "__main__":
    raise SystemExit(main())
