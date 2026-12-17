"""Article-body excerpts fetched through the self-hosted Firecrawl instance.

The 30-minute news synthesis loop receives wire headlines and a short wire summary;
this helper adds the opening paragraphs of the linked article so the brief can say
*why* the tape moved, not only what printed. Fail-soft by construction: unconfigured
Firecrawl, scrape errors and timeouts all degrade to no detail.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Iterable
from typing import Any

from core.config import FIRECRAWL_BASE_URL, logger
from ingest.firecrawl_client import firecrawl_scrape

EXCERPT_CHARS = 400
BODY_FETCH_LIMIT = 3
BODY_FETCH_TIMEOUT_S = 25.0
CACHE_TTL_SECONDS = 6 * 60 * 60
EMPTY_CACHE_TTL_SECONDS = 30 * 60
_CACHE_MAX_ENTRIES = 512

_EXCERPT_CACHE: dict[str, tuple[float, str]] = {}

_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_LIST_PREFIX_RE = re.compile(r"^\s*\d+\.\s+")
_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+")
_MARKER_RE = re.compile(r"^\s{0,3}(?:#{1,6}|>|[-*+]|\d+\.)\s+")
_NOISE_LINE_RE = re.compile(r"^share\s*(?:share\s*)?article via\b", re.IGNORECASE)
_TITLE_SPLIT_RE = re.compile(r"\s+[-|—]\s+")
_HEADING_ANCHOR_MAX_OFFSET = 800


def clear_excerpt_cache() -> None:
    """Drop every cached excerpt (tests and long-lived daemon resets)."""
    _EXCERPT_CACHE.clear()


def _is_link_only(line: str) -> bool:
    """True when a markdown line is only link(s) — nav rows, related-link lists.

    Deliberately string-based: a regex over arbitrary link rows backtracks
    catastrophically on untrusted scraped markdown.
    """
    remainder = _LINK_RE.sub("", line)
    remainder = _LIST_PREFIX_RE.sub("", remainder)
    return not remainder.strip(" \t*-+>")


def _excerpt(markdown: str, max_chars: int, title: str = "") -> str:
    """Reduce scraped markdown to one excerpt that starts at the article itself.

    Site chrome (skip links, link-only nav rows, share bars) is dropped; the excerpt
    anchors on the first substantive heading, then the article title, then offset 0.
    """
    text = _FENCE_RE.sub(" ", markdown or "")
    text = _IMAGE_RE.sub(" ", text)
    lines: list[str] = []
    heading_offset: int | None = None
    offset = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line or _is_link_only(line) or _NOISE_LINE_RE.match(line):
            continue
        is_heading = bool(_HEADING_RE.match(line))
        line = _MARKER_RE.sub("", line)
        line = _LINK_RE.sub(r"\1", line).replace("**", "").replace("`", "")
        line = " ".join(line.split())
        if (
            is_heading
            and heading_offset is None
            and offset <= _HEADING_ANCHOR_MAX_OFFSET
            and 5 <= len(line.split()) <= 25
        ):
            heading_offset = offset
        lines.append(line)
        offset += len(line) + 1

    joined = " ".join(lines)
    start = heading_offset or 0
    if start == 0 and title:
        for segment in sorted({title, *_TITLE_SPLIT_RE.split(title)}, key=len, reverse=True):
            needle = " ".join(segment.split()).lower()
            if len(needle.split()) >= 3:
                found = joined.lower().find(needle)
                if found > 0:
                    start = found
                    break

    body = joined[start:]
    if len(body) <= max_chars:
        return body
    cut = body[:max_chars]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-—")


def _prune_expired(now: float) -> None:
    if len(_EXCERPT_CACHE) <= _CACHE_MAX_ENTRIES:
        return
    for url in [u for u, (expires, _) in _EXCERPT_CACHE.items() if expires <= now]:
        _EXCERPT_CACHE.pop(url, None)


async def fetch_body_excerpts(
    urls: Iterable[str],
    *,
    base_url: str | None = None,
    http_client: Any = None,
    limit: int = BODY_FETCH_LIMIT,
    max_chars: int = EXCERPT_CHARS,
    timeout_s: float = BODY_FETCH_TIMEOUT_S,
) -> dict[str, str]:
    """Return ``{url: excerpt}`` for up to ``limit`` URLs, reusing cached excerpts.

    ``base_url=None`` resolves ``FIRECRAWL_BASE_URL``; an unset value no-ops to ``{}``.
    """
    resolved = (FIRECRAWL_BASE_URL if base_url is None else base_url).strip().rstrip("/")
    ordered = list(dict.fromkeys(u.strip() for u in urls if isinstance(u, str) and u.strip()))
    if not resolved or not ordered or limit <= 0:
        return {}

    now = time.monotonic()
    excerpts: dict[str, str] = {}
    pending: list[str] = []
    for url in ordered[:limit]:
        cached = _EXCERPT_CACHE.get(url)
        if cached is not None and cached[0] > now:
            if cached[1]:
                excerpts[url] = cached[1]
            continue
        pending.append(url)

    async def _one(url: str) -> tuple[str, str]:
        doc = await firecrawl_scrape(url, base_url=resolved, http_client=http_client, timeout_s=timeout_s)
        return url, _excerpt((doc or {}).get("markdown") or "", max_chars, (doc or {}).get("title") or "")

    results = await asyncio.gather(*(_one(url) for url in pending), return_exceptions=True)
    for url, result in zip(pending, results, strict=True):
        if isinstance(result, BaseException):
            logger.warning("Firecrawl body fetch failed for %s: %s", url, result)
            continue
        _, excerpt = result
        if excerpt:
            excerpts[url] = excerpt
        ttl = CACHE_TTL_SECONDS if excerpt else EMPTY_CACHE_TTL_SECONDS
        _EXCERPT_CACHE[url] = (now + ttl, excerpt)

    _prune_expired(now)
    return {url: text for url, text in excerpts.items() if text}
