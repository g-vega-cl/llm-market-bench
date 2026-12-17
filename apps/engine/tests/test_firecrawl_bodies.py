"""Hermetic tests for Firecrawl article-body excerpt enrichment."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, patch

import pytest

STORY_URL = "https://news.example/story"


@pytest.fixture(autouse=True)
def _clear_excerpt_cache():
    from ingest import firecrawl_bodies

    firecrawl_bodies.clear_excerpt_cache()
    yield
    firecrawl_bodies.clear_excerpt_cache()


@pytest.mark.asyncio
async def test_excerpts_clean_markdown_and_cache_repeated_urls():
    from ingest import firecrawl_bodies

    markdown = (
        "# Stocks Slide on Hot CPI\n\n"
        "![chart](https://img.example/c.png)\n\n"
        "[Treasury yields](https://t.example) jumped after the print.\n\n"
        "## Fed Watch\n\n"
        "Two cuts are now priced for 2027.\n"
    )
    doc = {"url": STORY_URL, "title": "Stocks Slide", "markdown": markdown, "published_at": None}
    with patch.object(firecrawl_bodies, "firecrawl_scrape", AsyncMock(return_value=doc)) as mock_scrape:
        first = await firecrawl_bodies.fetch_body_excerpts([STORY_URL], base_url="http://localhost:3002")
        second = await firecrawl_bodies.fetch_body_excerpts([STORY_URL], base_url="http://localhost:3002")

    assert first == {
        STORY_URL: (
            "Stocks Slide on Hot CPI Treasury yields jumped after the print. "
            "Fed Watch Two cuts are now priced for 2027."
        )
    }
    assert second == first
    assert mock_scrape.await_count == 1


@pytest.mark.asyncio
async def test_excerpts_cap_urls_truncate_on_word_boundary_and_fail_soft():
    from ingest import firecrawl_bodies

    calls: list[str] = []

    async def fake_scrape(url, *, base_url=None, http_client=None, timeout_s=None):
        calls.append(url)
        if url.endswith("/boom"):
            raise RuntimeError("firecrawl timeout")
        return {"url": url, "title": "", "markdown": "word " * 400, "published_at": None}

    urls = [
        "https://news.example/1",
        "https://news.example/boom",
        "https://news.example/3",
        "https://news.example/4",
    ]
    with patch.object(firecrawl_bodies, "firecrawl_scrape", side_effect=fake_scrape):
        out = await firecrawl_bodies.fetch_body_excerpts(urls, base_url="http://localhost:3002", max_chars=40)

    assert calls == urls[:3]
    assert set(out) == {"https://news.example/1", "https://news.example/3"}
    assert out["https://news.example/1"] == "word word word word word word word word"
    assert all(len(v) <= 40 for v in out.values())


@pytest.mark.asyncio
async def test_excerpts_anchor_on_substantive_heading_and_skip_site_chrome():
    from ingest import firecrawl_bodies

    markdown = (
        "[Skip to main content](https://fed.example/press#c)\n\n"
        "An official website of the United States Government\n\n"
        "### Press Release\n\n"
        "### Federal Reserve issues FOMC statement\n\n"
        "The Committee decided to raise the target range for the federal funds rate.\n"
    )
    doc = {"url": "https://fed.example/press", "title": "Federal Reserve issues FOMC statement", "markdown": markdown}
    with patch.object(firecrawl_bodies, "firecrawl_scrape", AsyncMock(return_value=doc)):
        out = await firecrawl_bodies.fetch_body_excerpts(
            ["https://fed.example/press"], base_url="http://localhost:3002"
        )

    assert out["https://fed.example/press"].startswith(
        "Federal Reserve issues FOMC statement The Committee decided to raise"
    )


@pytest.mark.asyncio
async def test_excerpts_ignore_a_deep_subheading_anchor():
    from ingest import firecrawl_bodies

    markdown = (
        "Fed raises rates, signals two more hikes coming in 2027.\n\n"
        f"{'filler article copy ' * 80}\n\n"
        "### Key consumer lending rates before the Fed's December decision\n\n"
        "More article copy.\n"
    )
    doc = {"url": "https://news.example/live", "title": "Live Fed updates", "markdown": markdown}
    with patch.object(firecrawl_bodies, "firecrawl_scrape", AsyncMock(return_value=doc)):
        out = await firecrawl_bodies.fetch_body_excerpts(["https://news.example/live"], base_url="http://x:3002")

    assert out["https://news.example/live"].startswith("Fed raises rates, signals two more hikes coming in 2027.")


@pytest.mark.asyncio
async def test_excerpts_handle_link_heavy_line_without_backtracking():
    from ingest import firecrawl_bodies

    markdown = " [a](https://x)" * 26 + " [unclosed"
    doc = {"url": "https://news.example/links", "title": "", "markdown": markdown}
    started = time.monotonic()
    with patch.object(firecrawl_bodies, "firecrawl_scrape", AsyncMock(return_value=doc)):
        out = await firecrawl_bodies.fetch_body_excerpts(["https://news.example/links"], base_url="http://x:3002")
    elapsed = time.monotonic() - started

    assert elapsed < 1.0
    assert "unclosed" in out["https://news.example/links"]


@pytest.mark.asyncio
async def test_excerpts_no_op_when_firecrawl_base_url_unset(monkeypatch):
    from ingest import firecrawl_bodies

    monkeypatch.setattr(firecrawl_bodies, "FIRECRAWL_BASE_URL", "")
    with patch.object(firecrawl_bodies, "firecrawl_scrape", AsyncMock()) as mock_scrape:
        out = await firecrawl_bodies.fetch_body_excerpts([STORY_URL])

    assert out == {}
    mock_scrape.assert_not_awaited()
