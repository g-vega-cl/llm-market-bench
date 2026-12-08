"""Monid free-tier ingestion lane.

Search Monid's ``$0`` endpoints, atomically reserve the URLs not already in
``monid_fetch_ledger``, fetch their bodies, and persist the survivors through the live
Jev path (``trading.intraday_news_store.persist_intraday_news``).

Three lanes share one workspace budget (1,000 URL fetches/day): ``news`` and ``reddit``
ride the 1800s synthesis loop, ``papers`` runs once per UTC day. The lane can never spend
money: every request targets a literal ``$0`` endpoint from :data:`MONID_FREE_ENDPOINTS`,
and every response's price/billing is re-checked and must be exactly zero.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from analysis.research_ingest import canonical_url
from core.config import MONID_API_KEY
from trading.intraday_news_store import persist_intraday_news

logger = logging.getLogger(__name__)

# Not an environment variable: one key is the whole configuration surface for this lane.
MONID_API_BASE = "https://api.monid.ai"

# Literal $0 endpoints. A pair outside this set is refused before any request is made;
# a tag filter or a "free first" ordering is not a guard.
MONID_FREE_ENDPOINTS: frozenset[tuple[str, str]] = frozenset(
    {
        ("tinyfish", "/free/search"),
        ("tinyfish", "/free/fetch"),
        ("sft", "/free/reddit/search"),
    }
)

LANE_NEWS = "news"
LANE_REDDIT = "reddit"
LANE_PAPERS = "papers"
LANE_QUOTAS: dict[str, int] = {LANE_NEWS: 600, LANE_REDDIT: 200, LANE_PAPERS: 200}
QUOTA_SAFETY_FRACTION = 0.9

MAX_URLS_PER_CALL = 10
REQUEST_TIMEOUT_S = 120.0
POLL_INTERVAL_S = 5.0
POLL_DEADLINE_S = 180.0
PERSIST_TIMEOUT_S = 120.0
SUMMARY_CHARS = 2000
MAX_RECENCY_MINUTES = 1200
DEFAULT_RECENCY_MINUTES = 720
MAX_AGE = timedelta(hours=24)
MAX_FUTURE_SKEW = timedelta(minutes=5)
LEDGER_RETENTION_DAYS = 90
PAPERS_AFTER_HOUR_UTC = 12
PROVIDER_ERROR_STATUS = 400

TERMINAL_STATUSES = frozenset({"COMPLETED", "FAILED", "BLOCKED", "STOPPED", "TIMED_OUT"})
RELATIVE_DATE = re.compile(r"^(?P<value>\d+)\s+(?P<unit>minute|hour|day|week)s?\s+ago$", re.IGNORECASE)
_RELATIVE_UNITS = {
    "minute": timedelta(minutes=1),
    "hour": timedelta(hours=1),
    "day": timedelta(days=1),
    "week": timedelta(weeks=1),
}

# Noun phrases, one per theme: the catalog ranks them best and each becomes its own run.
NEWS_QUERIES: tuple[str, ...] = (
    "stock market today",
    "Federal Reserve interest rate decision",
    "inflation CPI report",
    "Treasury yields bond market",
)
REDDIT_QUERIES: tuple[str, ...] = ("stock market", "SPY")
PAPERS_QUERY = "momentum factor stock returns"


class MonidLaneError(RuntimeError):
    """Base error for the Monid lane."""


class MonidEndpointNotAllowed(MonidLaneError):
    """Raised when a call targets a provider/endpoint pair outside the $0 allowlist."""


class MonidCostViolation(MonidLaneError):
    """Raised when a run reports a non-zero price, cost or billed amount."""


def lane_configured() -> bool:
    """The lane runs iff a key is configured: adding the key IS the enable switch.

    There is no separate flag on purpose. An env flag would only take effect on a container
    recreate (the same cost as reverting the code), and its default would be the dangerous
    direction: a typo would silence the lane with no health entry at all. The runtime stop
    is `monid_lane_state.halted_at`, which needs no deploy.
    """
    return bool(MONID_API_KEY)


def recency_minutes() -> int:
    """Search window in minutes, capped so the fallback stamp can never hit the 24h floor."""
    return min(DEFAULT_RECENCY_MINUTES, MAX_RECENCY_MINUTES)


def _headers() -> dict[str, str]:
    if not MONID_API_KEY:
        raise MonidLaneError("MONID_API_KEY is not configured")
    return {"Authorization": f"Bearer {MONID_API_KEY}", "Content-Type": "application/json"}


def assert_free(provider: str, endpoint: str, result: dict[str, Any]) -> None:
    """Fail closed on spend: the declared price and every billed amount must be exactly zero.

    A missing price is a violation, not an assumption of free: the catalog changed under us
    or the response shape did, and both mean the loop must stop rather than guess.
    """

    price = ((result.get("price") or {}).get("amount") or {}).get("value")
    if price != 0:
        raise MonidCostViolation(f"{provider}{endpoint} reported price={price!r}")
    cost = (result.get("cost") or {}).get("value")
    if cost not in (0, None):
        raise MonidCostViolation(f"{provider}{endpoint} reported cost={cost!r}")
    billing = result.get("billing") or {}
    for key in ("actualCost", "calculatedCost", "reportedCost"):
        value = (billing.get(key) or {}).get("value")
        if value not in (0, None):
            raise MonidCostViolation(f"{provider}{endpoint} reported billing.{key}={value!r}")


async def _post(client: httpx.AsyncClient, provider: str, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
    response = await client.post(
        f"{MONID_API_BASE}/v1/run",
        json={"provider": provider, "endpoint": endpoint, "input": payload},
        headers=_headers(),
        timeout=REQUEST_TIMEOUT_S,
    )
    body = response.json() if response.content else {}
    if not isinstance(body, dict):
        raise MonidLaneError(f"{provider}{endpoint} returned a non-object body")
    # A sync provider mirrors its own status (404/429/500) but still returns a run body.
    # Only a body without a runId is a transport/auth failure of the gateway itself.
    if body.get("runId"):
        return body
    if response.status_code >= 400:
        detail = str(body.get("message") or body.get("error") or "")[:200]
        raise MonidLaneError(f"{provider}{endpoint} HTTP {response.status_code}: {detail}")
    return body


async def _poll(client: httpx.AsyncClient, run_id: str) -> dict[str, Any]:
    deadline = datetime.now(UTC) + timedelta(seconds=POLL_DEADLINE_S)
    while True:
        response = await client.get(f"{MONID_API_BASE}/v1/runs/{run_id}", headers=_headers(), timeout=REQUEST_TIMEOUT_S)
        result = response.json() if response.content else {}
        if isinstance(result, dict) and result.get("status") in TERMINAL_STATUSES:
            return result
        if datetime.now(UTC) >= deadline:
            raise MonidLaneError(f"run {run_id} did not reach a terminal state within {POLL_DEADLINE_S:.0f}s")
        await asyncio.sleep(POLL_INTERVAL_S)


async def run_endpoint(
    client: httpx.AsyncClient, provider: str, endpoint: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Run one $0 endpoint: allowlist, one POST, poll only when the provider is async, price check."""
    if (provider, endpoint) not in MONID_FREE_ENDPOINTS:
        raise MonidEndpointNotAllowed(f"({provider}, {endpoint}) is not an allowed $0 endpoint")

    result = await _post(client, provider, endpoint, payload)
    if result.get("status") in {"READY", "RUNNING"}:
        run_id = result.get("runId")
        if not run_id:
            raise MonidLaneError(f"{provider}{endpoint} returned an in-flight run without a runId")
        result = await _poll(client, str(run_id))

    # Status first: a 429/401/FAILED body carries no price, and treating that absence as a
    # cost violation would halt a lane that never spent anything.
    status = result.get("status")
    if status != "COMPLETED":
        reason = str(result.get("reason") or result.get("message") or "").strip()
        raise MonidLaneError(f"{provider}{endpoint} returned {status}: {reason[:200]}")

    assert_free(provider, endpoint, result)

    http_status = (result.get("providerResponse") or {}).get("httpStatus") or 200
    if http_status >= PROVIDER_ERROR_STATUS:
        logger.info("Monid provider error %s on %s%s", http_status, provider, endpoint)
    return result


def parse_published(raw: Any, now: datetime, window_start: datetime, index: int) -> str | None:
    """Normalise a publisher date to ISO-8601 UTC, or decide the item is unusable.

    Returns ``None`` when a date is present but unparseable (never re-stamp an article as
    fresh), when the item is older than :data:`MAX_AGE`, or when it claims a future date.
    The fallback is the search-window start, advanced by ``index`` seconds so a batch cannot
    collide on one timestamp inside a ``limit 15`` brief.
    """
    if isinstance(raw, str) and raw.strip():
        parsed = _parse_date_text(raw, now)
        if parsed is None:
            return None
        if parsed > now + MAX_FUTURE_SKEW or now - parsed > MAX_AGE:
            return None
        return parsed.isoformat()

    stamp = window_start + timedelta(seconds=max(index, 0))
    if now - stamp > MAX_AGE:
        return None
    return stamp.isoformat()


def _parse_date_text(raw: str, now: datetime) -> datetime | None:
    text = raw.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        match = RELATIVE_DATE.match(text)
        if match:
            unit = _RELATIVE_UNITS[match.group("unit").lower()]
            return now - unit * int(match.group("value"))
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


async def search(client: httpx.AsyncClient, query: str, kind: str, window: int) -> list[dict[str, Any]]:
    """One themed search. Returns provider-shaped rows; `_candidate` knows each shape."""
    if kind == LANE_REDDIT:
        result = await run_endpoint(
            client, "sft", "/free/reddit/search", {"body": {"query": query, "limit": MAX_URLS_PER_CALL}}
        )
        return [row for row in ((result.get("output") or {}).get("posts") or []) if isinstance(row, dict)]

    domain_type = "research_paper" if kind == LANE_PAPERS else "news"
    payload = {
        "queryParams": {"query": query, "domain_type": domain_type, "recency_minutes": window},
    }
    result = await run_endpoint(client, "tinyfish", "/free/search", payload)
    rows = (result.get("output") or {}).get("results") or []
    return [row for row in rows if isinstance(row, dict) and row.get("url")]


async def fetch_bodies(client: httpx.AsyncClient, urls: list[str]) -> dict[str, str]:
    """Fetch up to ten URLs and return ``{canonical_url: text}``; per-URL errors are dropped."""
    payload = {"body": {"urls": urls[:MAX_URLS_PER_CALL]}}
    result = await run_endpoint(client, "tinyfish", "/free/fetch", payload)
    output = result.get("output") or {}

    bodies: dict[str, str] = {}
    for row in output.get("results") or []:
        if isinstance(row, dict) and row.get("text"):
            # Key by the URL we asked for, not the redirect target: the ledger and the
            # candidate map are keyed that way, and a publisher-level redirect otherwise
            # stores the body under a key nothing looks up, losing the article silently.
            requested = row.get("url") or row.get("final_url")
            if requested:
                bodies[canonical_url(str(requested))] = str(row["text"])
    for error in output.get("errors") or []:
        logger.info("Monid fetch error: %s", str(error)[:200])
    return bodies


def _ledger(sb: Any) -> Any:
    return sb.table("monid_fetch_ledger")


def lane_state(sb: Any, lane: str) -> dict[str, Any]:
    """Current control row for a lane; an absent row means "not halted, never run"."""
    rows = sb.table("monid_lane_state").select("*").eq("lane", lane).limit(1).execute().data or []
    return rows[0] if rows else {}


def reserve(sb: Any, lane: str, urls: list[str]) -> list[str]:
    """Atomically reserve the URLs that are unseen and inside the lane's remaining quota."""
    quota = int(LANE_QUOTAS[lane] * QUOTA_SAFETY_FRACTION)
    response = sb.rpc("monid_reserve", {"p_lane": lane, "p_urls": urls, "p_quota": quota}).execute()
    reserved = response.data or []
    return [url for url in reserved if isinstance(url, str)]


def mark(sb: Any, urls: list[str], state: str) -> None:
    """Record the outcome of a fetch. ``state`` is one of spent/failed/spent_unknown."""
    if not urls:
        return
    stamp = datetime.now(UTC).isoformat()
    payload: dict[str, Any] = {"state": state, "last_seen": stamp}
    if state == "spent":
        payload["spent_at"] = stamp
    _ledger(sb).update(payload).in_("canonical_url", urls).execute()


def halt(sb: Any, lane: str, reason: str) -> None:
    """Persist the spend halt. It survives restarts and cannot age out of a prune."""
    stamp = datetime.now(UTC).isoformat()
    sb.table("monid_lane_state").upsert(
        {"lane": lane, "halted_at": stamp, "halt_reason": reason[:500], "updated_at": stamp},
        on_conflict="lane",
    ).execute()


def clear_latches(sb: Any, lane: str, **values: Any) -> None:
    """Upsert the persisted latches (prune day, papers day, zero-insert streak)."""
    payload = {"lane": lane, "updated_at": datetime.now(UTC).isoformat(), **values}
    sb.table("monid_lane_state").upsert(payload, on_conflict="lane").execute()


def prune(sb: Any, lane: str, now: datetime) -> int:
    """Delete ledger rows untouched for 90 days, at most once per UTC day."""
    state = lane_state(sb, lane)
    last = state.get("last_prune_at")
    if last:
        try:
            parsed = datetime.fromisoformat(str(last).replace("Z", "+00:00"))
        except ValueError:
            parsed = None
        if parsed is not None and parsed.date() == now.date():
            return 0
    cutoff = (now - timedelta(days=LEDGER_RETENTION_DAYS)).isoformat()
    _ledger(sb).delete().lt("last_seen", cutoff).execute()
    clear_latches(sb, lane, last_prune_at=now.isoformat())
    return 1


def _candidate(row: dict[str, Any], now: datetime, window_start: datetime, index: int) -> dict[str, Any] | None:
    """Adapt a tinyfish result row or an sft reddit post to the store's item shape."""
    url = row.get("url")
    title = str(row.get("title") or "").strip()
    if not url or not title:
        return None
    published = parse_published(row.get("date") or row.get("postedAt"), now, window_start, index)
    if published is None:
        return None
    subreddit = str(row.get("subreddit") or "").strip()
    publisher = f"r/{subreddit}" if subreddit else str(row.get("publisher") or row.get("site_name") or "monid")
    snippet = str(row.get("snippet") or row.get("text") or "").strip()
    return {
        "headline": title[:500],
        "summary": snippet[:SUMMARY_CHARS],
        "source": f"Monid ({publisher})"[:120],
        "url": canonical_url(str(url)),
        "tickers": [],
        "published_at": published,
    }


async def ingest_lane(
    client: httpx.AsyncClient,
    sb: Any,
    lane: str,
    queries: tuple[str, ...],
    kind: str,
    now: datetime,
    counters: dict[str, int],
) -> None:
    """Search, reserve, fetch and persist one lane. Mutates ``counters``."""
    window = recency_minutes()
    window_start = now - timedelta(minutes=window)

    rows: list[dict[str, Any]] = []
    for query in queries:
        found = await search(client, query, kind, window)
        counters["searched"] += 1
        rows.extend(found)

    candidates: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows):
        item = _candidate(row, now, window_start, index)
        if item is not None:
            candidates.setdefault(item["url"], item)

    counters["unseen"] += len(candidates)
    if not candidates:
        return

    reserved = reserve(sb, lane, list(candidates))
    counters["reserved"] += len(reserved)
    if not reserved:
        counters["skipped_budget"] += 1
        return

    fetched: dict[str, str] = {}
    failures: list[str] = []
    for start in range(0, len(reserved), MAX_URLS_PER_CALL):
        batch = reserved[start : start + MAX_URLS_PER_CALL]
        try:
            fetched.update(await fetch_bodies(client, batch))
        except MonidCostViolation:
            raise
        except MonidLaneError:
            logger.warning("Monid fetch batch failed (%d URLs)", len(batch), exc_info=True)
            failures.extend(batch)
            continue
        failures.extend(url for url in batch if url not in fetched)

    counters["fetched"] += len(fetched)
    if fetched:
        mark(sb, list(fetched), "spent")
    if failures:
        mark(sb, failures, "failed")

    items = []
    for url, body in fetched.items():
        base = candidates.get(url)
        if base is None:
            continue
        items.append({**base, "summary": body[:SUMMARY_CHARS]})
    if not items:
        return

    stored = await asyncio.wait_for(
        persist_intraday_news(items, sb_client=sb, only_choices=("MARKET_MOVING",)),
        timeout=PERSIST_TIMEOUT_S,
    )
    counters["moving"] += stored
    counters["dropped"] += len(items) - stored


async def ingest_monid_news(
    sb_client: Any = None,
    http_client: httpx.AsyncClient | None = None,
    now: datetime | None = None,
) -> dict[str, int]:
    """One cycle of the Monid lane. Never raises for a lane-level failure; returns counters.

    A halt or a missing client returns zeroed counters so the caller can log a line without
    branching. Cost violations are the one exception: they halt the lane and re-raise, because
    a silent debit is the failure this lane exists to prevent.
    """
    counters = {
        "searched": 0,
        "unseen": 0,
        "reserved": 0,
        "fetched": 0,
        "skipped_budget": 0,
        "moving": 0,
        "dropped": 0,
        "halted": 0,
    }
    if not lane_configured():
        logger.info("Monid lane skipped: MONID_API_KEY is not configured")
        return counters

    from core.db import get_supabase_client  # local import: keeps the module testable without a DB

    sb = sb_client or get_supabase_client()
    if sb is None:
        logger.info("Monid lane skipped: no database client")
        return counters

    moment = now or datetime.now(UTC)
    state = lane_state(sb, LANE_NEWS)
    if state.get("halted_at"):
        counters["halted"] = 1
        return counters

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT_S)
    try:
        await ingest_lane(client, sb, LANE_NEWS, NEWS_QUERIES, LANE_NEWS, moment, counters)
        await ingest_lane(client, sb, LANE_REDDIT, REDDIT_QUERIES, LANE_REDDIT, moment, counters)
        if moment.hour >= PAPERS_AFTER_HOUR_UTC:
            papers_state = lane_state(sb, LANE_PAPERS)
            last = str(papers_state.get("last_papers_at") or "")
            if not last.startswith(moment.date().isoformat()):
                await ingest_lane(client, sb, LANE_PAPERS, (PAPERS_QUERY,), LANE_PAPERS, moment, counters)
                clear_latches(sb, LANE_PAPERS, last_papers_at=moment.isoformat())
        prune(sb, LANE_NEWS, moment)
    except MonidCostViolation as exc:
        halt(sb, LANE_NEWS, str(exc))
        counters["halted"] = 1
        raise
    finally:
        if owns_client:
            await client.aclose()

    return counters


async def run_monid_stage(broadcaster: Any, interval_seconds: int) -> None:
    """Run the lane before the news synthesis and report it under `news_monid`.

    Called outside the synthesis `try`: a lane failure must neither mark the `news` lane
    healthy nor stop synthesis from running, and an unconfigured lane records nothing.
    """
    if not lane_configured():
        return
    try:
        counters = await ingest_monid_news()
        logger.info("Monid lane: %s", counters)
        if broadcaster:
            broadcaster.record_loop_ok("news_monid", interval_seconds)
    except Exception as exc:
        logger.exception("Monid lane failed")
        if broadcaster:
            broadcaster.record_loop_error("news_monid", type(exc).__name__, interval_seconds)


def main(argv: list[str] | None = None) -> int:
    """``python -m ingest.monid_news --once``: one cycle, for the manual verification step."""
    parser = argparse.ArgumentParser(description="Monid free-tier ingestion lane")
    parser.add_argument("--once", action="store_true", help="run one cycle and exit")
    args = parser.parse_args(argv)
    if not args.once:
        parser.print_help()
        return 2
    if not lane_configured():
        logger.error("MONID_API_KEY is not configured; nothing to run")
        return 2

    counters = asyncio.run(ingest_monid_news())
    logger.info("Monid lane cycle: %s", counters)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
