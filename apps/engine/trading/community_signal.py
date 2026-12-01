"""Community-signal lane: cached research claims for the trader prompt."""

from __future__ import annotations

import time
from typing import Any

from analysis.intraday_news import get_recent_community_claims
from core.prompt_safety import sanitize_prompt_field, sanitize_prompt_source

COMMUNITY_CLAIM_LIMIT = 3
COMMUNITY_CACHE_TTL_SECONDS = 300.0
COMMUNITY_SECTION_HEADER = "### COMMUNITY SIGNAL (unverified retail opinion, not fact — never a catalyst):"

_cache: tuple[float, list[dict[str, Any]]] = (0.0, [])


def reset_community_claim_cache() -> None:
    """Drop the in-process claim cache (tests, and after a research run writes)."""
    global _cache
    _cache = (0.0, [])


async def recent_community_claims(sb: Any) -> list[dict[str, Any]]:
    """Newest research claims, cached: they change 4x/day, not once per turn."""
    global _cache
    cached_at, cached = _cache
    if time.monotonic() - cached_at < COMMUNITY_CACHE_TTL_SECONDS:
        return cached
    claims = await get_recent_community_claims(limit=COMMUNITY_CLAIM_LIMIT, sb_client=sb)
    _cache = (time.monotonic(), claims)
    return claims


def render_community_block(claims: list[dict[str, Any]]) -> str:
    """Prompt section, or empty string when there is nothing to say."""
    bullets = "\n".join(
        f"- [{sanitize_prompt_source(c.get('source'))}] {sanitize_prompt_field(c.get('headline'))}"
        for c in claims[:COMMUNITY_CLAIM_LIMIT]
    )
    return f"{COMMUNITY_SECTION_HEADER}\n{bullets}\n\n" if bullets else ""
