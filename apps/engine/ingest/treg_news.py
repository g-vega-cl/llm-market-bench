"""Treg free-tier X catalyst lane.

Searches X posts through treg's routed ``treg.x.search.posts:free`` job on the 1800s
news-synthesis loop and persists the survivors through the live Jev path
(``trading.intraday_news_store.persist_intraday_news``), ``MARKET_MOVING`` only.

Spend is structurally impossible: the job id is a literal ``:free`` id from
:data:`TREG_FREE_JOBS`, every request carries ``X-Treg-Route-Max-Cost: 0``, and every
2xx response must report zero via the ``X-Treg-Cost-Micro`` header and
``_treg.charged_micro``. A violation halts lane ``treg`` in the lane-keyed
``monid_lane_state`` row and refuses to call again until a human clears it.

Three queries per cycle = 144 of the 200 daily free calls, leaving headroom for
interactive use of the same team token.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from analysis.research_ingest import canonical_url
from core.config import TREG_TOKEN
from ingest.monid_news import halt, lane_state
from trading.intraday_news_store import persist_intraday_news

logger = logging.getLogger(__name__)

TREG_CALL_BASE = "https://treg.to/call/"
# Literal free job ids. A job outside this set is refused before any request is made;
# dropping the `:free` suffix is a paid call and must never happen implicitly.
TREG_FREE_JOBS: frozenset[str] = frozenset({"treg.x.search.posts:free"})
LANE = "treg"
HEALTH_KEY = "news_treg"

REQUEST_TIMEOUT_S = 60.0
PERSIST_TIMEOUT_S = 120.0
TREG_STAGE_TIMEOUT_S = 300.0
HEADLINE_CHARS = 240
SUMMARY_CHARS = 2000
MAX_RECENCY_HOURS = 12
FUTURE_SKEW_MINUTES = 5
MAX_POSTS_PER_QUERY = 4
X_HOSTS: frozenset[str] = frozenset({"x.com", "twitter.com", "mobile.twitter.com"})

# Fixed catalyst themes; each query is one free call.
QUERIES: tuple[str, ...] = (
    "Federal Reserve rate decision",
    "Treasury yields",
    "stock market today",
)

COUNTER_KEYS: tuple[str, ...] = (
    "searched",
    "posts",
    "candidates",
    "stored",
    "failed_queries",
    "dropped_candidate",
    "provider_down",
    "halted",
    "ran",
)


class TregLaneError(RuntimeError):
    """Base error for the treg lane."""


class TregEndpointNotAllowed(TregLaneError):
    """Raised when a job id is outside the literal free allowlist."""


class TregCostViolation(TregLaneError):
    """Raised when a response's cost header or `_treg` metadata is missing or non-zero."""


def lane_configured() -> bool:
    """The lane runs iff a token is configured: adding the key IS the enable switch."""
    return bool(TREG_TOKEN)


def _headers() -> dict[str, str]:
    if not TREG_TOKEN:
        raise TregLaneError("TREG_TOKEN is not configured")
    return {"X-Treg-Token": TREG_TOKEN, "X-Treg-Route-Max-Cost": "0"}


def _cost_micro(response: httpx.Response) -> int | None:
    raw = response.headers.get("x-treg-cost-micro")
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        raise TregCostViolation(f"invalid X-Treg-Cost-Micro header: {raw!r}") from None


def assert_free(response: httpx.Response, payload: dict[str, Any]) -> None:
    """Fail closed on spend: the cost header and `_treg.charged_micro` must both be zero."""
    charged = _cost_micro(response)
    if charged is None:
        raise TregCostViolation("response is missing X-Treg-Cost-Micro")
    if charged != 0:
        raise TregCostViolation(f"X-Treg-Cost-Micro={charged}, expected 0")
    meta = payload.get("_treg")
    body_charged = meta.get("charged_micro") if isinstance(meta, dict) else None
    if body_charged != 0:
        raise TregCostViolation(f"_treg.charged_micro={body_charged!r}, expected 0")


async def call_x_search(client: httpx.AsyncClient, job_id: str, query: str) -> dict[str, Any]:
    """Call the allowlisted routed X search job and return its `output` object."""
    if job_id not in TREG_FREE_JOBS:
        raise TregEndpointNotAllowed(f"{job_id!r} is not in TREG_FREE_JOBS")
    headers = _headers()
    try:
        response = await client.post(
            TREG_CALL_BASE + job_id,
            json={"q": query},
            headers=headers,
            timeout=REQUEST_TIMEOUT_S,
        )
    except httpx.HTTPError as exc:
        raise TregLaneError(f"treg {job_id} request failed: {type(exc).__name__}") from exc

    header_cost = _cost_micro(response)
    if not response.is_success:
        if header_cost not in (None, 0):
            raise TregCostViolation(f"treg {job_id} HTTP {response.status_code} cost {header_cost}")
        raise TregLaneError(f"treg {job_id} HTTP {response.status_code}: {response.text[:200]}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise TregLaneError(f"treg {job_id} returned a non-JSON body") from exc
    if not isinstance(payload, dict):
        raise TregLaneError(f"treg {job_id} returned a non-object JSON body")
    assert_free(response, payload)
    output = payload.get("output")
    if not isinstance(output, dict) or not isinstance(output.get("posts"), list):
        raise TregLaneError(f"treg {job_id} returned no output.posts list")
    return output


def _clean_text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    return False


def _parse_created(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _normalize_post(post: dict[str, Any]) -> dict[str, Any]:
    """Flatten the provider-native X row shapes the routed job can return.

    crawl4ai returns ``created``/``is_reply``/``is_repost``/``author``/``url``; tikhub and
    justoneapi return ``created_at`` (X's RFC-2822 style)/``screen_name``/``tweet_id``/
    ``conversation_id``; anyapi-style rows use ``createdUtc``/``authorUsername``/``isReply``.
    """
    text = _clean_text(post.get("text"))
    author = _clean_text(post.get("authorUsername") or post.get("screen_name") or post.get("username"))
    if not author and isinstance(post.get("author"), str):
        author = _clean_text(post["author"])
    author = author.lstrip("@")
    post_id = str(post.get("id") or post.get("tweet_id") or post.get("tweetId") or "").strip()
    url = str(post.get("url") or "").strip()
    if not url and post_id.isdigit() and author:
        url = f"https://x.com/{author}/status/{post_id}"

    reply = _truthy(post.get("is_reply")) or _truthy(post.get("isReply"))
    if not reply:
        conversation = str(post.get("conversation_id") or post.get("conversationId") or "").strip()
        if post_id and conversation and conversation != post_id:
            reply = True
    repost = (
        _truthy(post.get("is_repost"))
        or _truthy(post.get("isRepost"))
        or _truthy(post.get("isRetweet"))
        or str(post.get("type") or "").strip().lower() in {"retweet", "repost"}
        or text.upper().startswith("RT @")
    )

    created = _parse_created(post.get("created") or post.get("created_at") or post.get("createdAt"))
    if created is None and post.get("createdUtc") not in (None, ""):
        try:
            epoch = float(post["createdUtc"])
        except (TypeError, ValueError):
            epoch = 0.0
        if epoch > 1e12:
            epoch /= 1000.0
        if epoch > 0:
            created = datetime.fromtimestamp(epoch, tz=UTC)

    return {
        "text": text,
        "author": author,
        "url": url,
        "created": created,
        "reply": reply,
        "repost": repost,
    }


def _candidate(
    post: dict[str, Any],
    now: datetime,
    window_start: datetime,
    _index: int = 0,
) -> tuple[dict[str, Any] | None, str]:
    """Turn an X post into a store item; return ``(None, reason)`` when it is dropped."""
    normalized = _normalize_post(post)
    if normalized["reply"] or normalized["repost"]:
        return None, "shape"
    text = normalized["text"]
    url = normalized["url"]
    if not text or not url:
        return None, "shape"
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    if host not in X_HOSTS:
        return None, "shape"
    created = normalized["created"]
    if created is None:
        return None, "date"
    if created < window_start or created > now + timedelta(minutes=FUTURE_SKEW_MINUTES):
        return None, "date"
    author = normalized["author"] or "unknown"
    return (
        {
            "headline": text[:HEADLINE_CHARS],
            "summary": text[:SUMMARY_CHARS],
            "source": f"Treg X (@{author})",
            "url": canonical_url(url),
            "tickers": [],
            "published_at": created.astimezone(UTC).isoformat(),
        },
        "",
    )


async def ingest_treg_news(
    sb_client: Any = None,
    http_client: httpx.AsyncClient | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """One cycle of the treg X lane. Never raises for a lane-level failure; returns counters.

    A cost violation is the one exception: it halts the lane, reports `halted=1`, and
    re-raises so the caller's health entry names the failure.
    """
    started = datetime.now(UTC)
    counters: dict[str, Any] = {key: 0 for key in COUNTER_KEYS}
    if not lane_configured():
        logger.info("Treg lane skipped: TREG_TOKEN is not configured")
        return counters

    from core.db import get_db_client  # local import: keeps the module testable without a DB

    sb = sb_client or get_db_client()
    if sb is None:
        logger.info("Treg lane skipped: no database client")
        return counters

    moment = now or datetime.now(UTC)
    if lane_state(sb, LANE).get("halted_at"):
        counters["halted"] = 1
        return counters
    counters["ran"] = 1

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT_S)
    window_start = moment - timedelta(hours=MAX_RECENCY_HOURS)
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    try:
        for query in QUERIES:
            counters["searched"] += 1
            try:
                output = await call_x_search(client, "treg.x.search.posts:free", query)
            except TregCostViolation as exc:
                halt(sb, LANE, f"x: {exc}")
                counters["halted"] = 1
                raise
            except TregLaneError as exc:
                counters["failed_queries"] += 1
                logger.warning("Treg lane query failed: %s: %s", query, exc)
                continue
            posts = output.get("posts") or []
            counters["posts"] += len(posts)
            taken = 0
            for index, post in enumerate(posts):
                if taken >= MAX_POSTS_PER_QUERY:
                    break
                if not isinstance(post, dict):
                    counters["dropped_candidate"] += 1
                    continue
                item, _reason = _candidate(post, moment, window_start, index)
                if item is None:
                    counters["dropped_candidate"] += 1
                    continue
                if item["url"] in seen_urls:
                    continue
                seen_urls.add(item["url"])
                candidates.append(item)
                taken += 1
        if counters["failed_queries"] == len(QUERIES):
            counters["provider_down"] = 1
        counters["candidates"] = len(candidates)
        if candidates:
            stored = await asyncio.wait_for(
                persist_intraday_news(candidates, sb_client=sb, only_choices=("MARKET_MOVING",)),
                timeout=PERSIST_TIMEOUT_S,
            )
            counters["stored"] = int(stored or 0)
    finally:
        if owns_client:
            await client.aclose()

    counters["cycle_seconds"] = round((datetime.now(UTC) - started).total_seconds(), 3)
    logger.info("Treg lane: %s", counters)
    return counters


async def run_treg_stage(broadcaster: Any, interval_seconds: int) -> None:
    """Run the lane before news synthesis and report it under `news_treg`.

    Called outside the synthesis `try`: a lane failure must neither mark the `news` lane
    healthy nor stop synthesis from running, and an unconfigured lane records nothing.
    """
    if not lane_configured():
        return
    try:
        counters = await asyncio.wait_for(ingest_treg_news(), timeout=TREG_STAGE_TIMEOUT_S)
        logger.info("Treg lane cycle: %s", counters)
        if broadcaster:
            _report_health(broadcaster, counters, interval_seconds)
    except Exception as exc:
        logger.exception("Treg lane failed")
        if broadcaster:
            broadcaster.record_loop_error(HEALTH_KEY, type(exc).__name__, interval_seconds)


def _report_health(broadcaster: Any, counters: dict[str, Any], interval_seconds: int) -> None:
    if counters.get("halted"):
        broadcaster.record_loop_error(HEALTH_KEY, "LaneHalted", interval_seconds)
    elif counters.get("provider_down"):
        broadcaster.record_loop_error(HEALTH_KEY, "LaneProviderDown", interval_seconds)
    else:
        broadcaster.record_loop_ok(HEALTH_KEY, interval_seconds)


def main(argv: list[str] | None = None) -> int:
    """``python -m ingest.treg_news --once``: one cycle, for the manual verification step."""
    parser = argparse.ArgumentParser(description="Treg free-tier X catalyst lane")
    parser.add_argument("--once", action="store_true", help="run one cycle and exit")
    args = parser.parse_args(argv)
    if not args.once:
        parser.print_help()
        return 2
    if not lane_configured():
        logger.error("TREG_TOKEN is not configured; nothing to run")
        return 2

    counters = asyncio.run(ingest_treg_news())
    logger.info("Treg lane cycle: %s", counters)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
