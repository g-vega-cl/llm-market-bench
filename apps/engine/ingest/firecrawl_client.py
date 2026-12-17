"""Async HTTP client for self-hosted Firecrawl (/v2/search and /v2/scrape)."""

from __future__ import annotations

from typing import Any

import httpx

from core.config import FIRECRAWL_BASE_URL, logger

DEFAULT_TIMEOUT_S = 30.0


async def _post_firecrawl(
    endpoint: str,
    payload: dict[str, Any],
    base_url: str | None = None,
    http_client: httpx.AsyncClient | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> dict[str, Any] | None:
    """POST to a Firecrawl endpoint and return the parsed JSON body, or None on failure."""
    resolved = (FIRECRAWL_BASE_URL if base_url is None else base_url).strip().rstrip("/")
    if not resolved:
        return None
    url = f"{resolved}{endpoint}"
    try:
        if http_client is not None:
            resp = await http_client.post(url, json=payload, timeout=timeout_s)
        else:
            async with httpx.AsyncClient(timeout=timeout_s) as client:
                resp = await client.post(url, json=payload)
        if resp.status_code != 200:
            logger.warning("Firecrawl %s returned HTTP %s: %s", endpoint, resp.status_code, resp.text[:200])
            return None
        body = resp.json()
        if not isinstance(body, dict) or not body.get("success"):
            logger.warning("Firecrawl %s returned unsuccessful payload", endpoint)
            return None
        return body
    except Exception as exc:
        logger.warning("Firecrawl %s request failed: %s", endpoint, exc)
        return None


async def firecrawl_search(
    query: str,
    *,
    base_url: str | None = None,
    limit: int = 5,
    scrape_markdown: bool = True,
    http_client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """Run a Firecrawl /v2/search query and normalize hits."""
    if not query or not query.strip():
        return []
    payload: dict[str, Any] = {"query": query.strip(), "limit": limit}
    if scrape_markdown:
        payload["scrapeOptions"] = {"formats": ["markdown"], "onlyMainContent": True}

    body = await _post_firecrawl("/v2/search", payload, base_url=base_url, http_client=http_client)
    raw_data = (body or {}).get("data")
    if isinstance(raw_data, dict):
        raw_items = [
            *(raw_data.get("web") or []),
            *(raw_data.get("news") or []),
        ]
    elif isinstance(raw_data, list):
        raw_items = raw_data
    else:
        return []

    results: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        url = (item.get("url") or "").strip()
        title = (item.get("title") or "").strip()
        if not url or not title:
            continue
        meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        results.append(
            {
                "title": title,
                "url": url,
                "snippet": (item.get("description") or item.get("snippet") or "").strip(),
                "markdown": (item.get("markdown") or "").strip(),
                "published_at": meta.get("publishedTime") or item.get("published_at"),
            }
        )
    return results


async def firecrawl_scrape(
    url: str,
    *,
    base_url: str | None = None,
    http_client: httpx.AsyncClient | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> dict[str, Any] | None:
    """Scrape a single URL via Firecrawl /v2/scrape into clean markdown."""
    if not url or not url.strip():
        return None
    payload = {"url": url.strip(), "formats": ["markdown"], "onlyMainContent": True}
    body = await _post_firecrawl("/v2/scrape", payload, base_url=base_url, http_client=http_client, timeout_s=timeout_s)
    data = (body or {}).get("data")
    if not isinstance(data, dict):
        return None
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    return {
        "url": url.strip(),
        "title": (meta.get("title") or "").strip(),
        "markdown": (data.get("markdown") or "").strip(),
        "published_at": meta.get("publishedTime"),
    }
