"""Hermetic TDD tests for Firecrawl client, web_search upgrade, and Firecrawl news lane."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest


def _mock_transport(handler):
    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_firecrawl_search_returns_normalized_results():
    from ingest.firecrawl_client import firecrawl_search

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v2/search"
        body = json.loads(request.content.decode())
        assert body["query"] == "Fed rate decision"
        assert body["limit"] == 3
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "web": [
                        {
                            "title": "Fed Holds Rates Steady",
                            "url": "https://www.reuters.com/markets/fed-holds-rates",
                            "description": "The Federal Reserve kept its benchmark rate unchanged.",
                            "markdown": "# Fed Holds Rates Steady\n\nFull article body.",
                            "metadata": {"publishedTime": "2026-12-09T14:00:00Z"},
                        }
                    ]
                },
            },
        )

    async with httpx.AsyncClient(transport=_mock_transport(handler)) as client:
        results = await firecrawl_search(
            "Fed rate decision",
            base_url="http://localhost:3002",
            limit=3,
            http_client=client,
        )

    assert len(results) == 1
    assert results[0]["title"] == "Fed Holds Rates Steady"
    assert results[0]["url"] == "https://www.reuters.com/markets/fed-holds-rates"
    assert "Full article body." in results[0]["markdown"]
    assert results[0]["published_at"] == "2026-12-09T14:00:00Z"


@pytest.mark.asyncio
async def test_firecrawl_search_returns_empty_when_unconfigured():
    from ingest.firecrawl_client import firecrawl_search

    results = await firecrawl_search("SPY", base_url="")
    assert results == []


@pytest.mark.asyncio
async def test_firecrawl_scrape_returns_markdown():
    from ingest.firecrawl_client import firecrawl_scrape

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v2/scrape"
        body = json.loads(request.content.decode())
        assert body["url"] == "https://example.com/macro"
        assert body["formats"] == ["markdown"]
        assert body["onlyMainContent"] is True
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "markdown": "Yields fell 5 bps after CPI.",
                    "metadata": {
                        "title": "Treasury Yields Slide",
                        "publishedTime": "2026-12-09T13:30:00Z",
                    },
                },
            },
        )

    async with httpx.AsyncClient(transport=_mock_transport(handler)) as client:
        doc = await firecrawl_scrape(
            "https://example.com/macro",
            base_url="http://localhost:3002",
            http_client=client,
        )

    assert doc is not None
    assert doc["title"] == "Treasury Yields Slide"
    assert doc["markdown"] == "Yields fell 5 bps after CPI."


@pytest.mark.asyncio
async def test_execute_web_search_tool_uses_firecrawl_when_configured():
    from tools import news_memories

    fc_results = [
        {
            "title": "CPI Cools to 2.4%",
            "url": "https://example.com/cpi",
            "snippet": "Core inflation eased in November.",
            "markdown": "",
            "published_at": None,
        }
    ]
    with (
        patch.object(news_memories, "FIRECRAWL_BASE_URL", "http://localhost:3002"),
        patch("tools.news_memories.firecrawl_search", new_callable=AsyncMock, return_value=fc_results) as mock_fc,
        patch("tools.news_memories._search_duckduckgo_html", new_callable=AsyncMock) as mock_ddg,
    ):
        output = await news_memories.execute_web_search_tool("US CPI report", max_results=3)

    mock_fc.assert_awaited_once()
    mock_ddg.assert_not_awaited()
    assert "CPI Cools to 2.4%" in output
    assert "https://example.com/cpi" in output


@pytest.mark.asyncio
async def test_execute_web_search_tool_falls_back_to_duckduckgo_on_empty_firecrawl():
    from tools import news_memories

    ddg_results = [{"title": "DDG Fallback Hit", "snippet": "Fallback snippet", "url": "https://ddg.example/hit"}]
    with (
        patch.object(news_memories, "FIRECRAWL_BASE_URL", "http://localhost:3002"),
        patch("tools.news_memories.firecrawl_search", new_callable=AsyncMock, return_value=[]),
        patch(
            "tools.news_memories._search_duckduckgo_html", new_callable=AsyncMock, return_value=ddg_results
        ) as mock_ddg,
    ):
        output = await news_memories.execute_web_search_tool("SPY outlook", max_results=3)

    mock_ddg.assert_awaited_once()
    assert "DDG Fallback Hit" in output


@pytest.mark.asyncio
async def test_firecrawl_news_filters_junk_stale_and_caps_summary():
    from ingest.firecrawl_news import MAX_SUMMARY_CHARS, ingest_firecrawl_news

    now = datetime(2026, 12, 9, 18, 0, 0, tzinfo=UTC)
    fresh_ts = (now - timedelta(hours=2)).isoformat()
    stale_ts = (now - timedelta(hours=30)).isoformat()
    future_ts = (now + timedelta(minutes=20)).isoformat()
    long_md = "x" * 5000

    search_hits = [
        {
            "title": "Economic Calendar",
            "url": "https://uk.investing.com/economic-calendar/cpi",
            "snippet": "cal",
            "markdown": "cal",
            "published_at": fresh_ts,
        },
        {
            "title": "Old Story",
            "url": "https://example.com/old",
            "snippet": "old",
            "markdown": "old",
            "published_at": stale_ts,
        },
        {
            "title": "Future Story",
            "url": "https://example.com/future",
            "snippet": "fut",
            "markdown": "fut",
            "published_at": future_ts,
        },
        {
            "title": "Fed Signals Patience on Cuts",
            "url": "https://www.bloomberg.com/news/fed-cuts",
            "snippet": "Short",
            "markdown": long_md,
            "published_at": fresh_ts,
        },
    ]

    captured = {}

    async def fake_persist(items, sb_client=None, only_choices=None):
        captured["items"] = items
        captured["only_choices"] = only_choices
        return len(items)

    with (
        patch("ingest.firecrawl_news.firecrawl_search", new_callable=AsyncMock, return_value=search_hits),
        patch("ingest.firecrawl_news.persist_intraday_news", side_effect=fake_persist),
    ):
        stats = await ingest_firecrawl_news(
            base_url="http://localhost:3002",
            queries=("Federal Reserve policy",),
            sb_client=MagicMock(),
            now=now,
        )

    assert stats["filtered_shape"] == 1
    assert stats["dropped_stale"] == 2
    assert stats["stored"] == 1
    assert captured["only_choices"] == ("MARKET_MOVING",)
    assert len(captured["items"]) == 1
    item = captured["items"][0]
    assert item["source"] == "Firecrawl (bloomberg.com)"
    assert len(item["summary"]) == MAX_SUMMARY_CHARS


@pytest.mark.asyncio
async def test_firecrawl_news_archives_full_markdown_to_intraday_news_raw():
    from ingest.firecrawl_news import ingest_firecrawl_news

    now = datetime(2026, 12, 9, 18, 0, 0, tzinfo=UTC)
    fresh_ts = (now - timedelta(hours=1)).isoformat()
    long_md = "Full article paragraph. " * 250  # 6,000 chars (> 2,000 summary cap)
    search_hits = [
        {
            "title": "Treasury Auction Demand Surges",
            "url": "https://www.reuters.com/markets/treasury-auction",
            "snippet": "Short snippet",
            "markdown": long_md,
            "published_at": fresh_ts,
        }
    ]

    captured_raw = {}

    def fake_raw_archive(run_id, topic, items, sb_client=None):
        captured_raw["run_id"] = run_id
        captured_raw["items"] = items
        return len(items)

    with (
        patch("ingest.firecrawl_news.firecrawl_search", new_callable=AsyncMock, return_value=search_hits),
        patch("ingest.firecrawl_news.persist_intraday_news", new_callable=AsyncMock, return_value=1),
        patch("ingest.firecrawl_news.persist_raw_articles", side_effect=fake_raw_archive),
    ):
        stats = await ingest_firecrawl_news(
            base_url="http://localhost:3002",
            queries=("Treasury yields",),
            sb_client=MagicMock(),
            now=now,
        )

    assert stats["raw_stored"] == 1
    assert len(captured_raw["items"]) == 1
    assert len(captured_raw["items"][0]["body"]) == len(long_md.strip())


@pytest.mark.asyncio
async def test_firecrawl_news_skips_when_unconfigured():
    from ingest.firecrawl_news import ingest_firecrawl_news

    stats = await ingest_firecrawl_news(base_url="")
    assert stats["skipped_unconfigured"] == 1
    assert stats["stored"] == 0
