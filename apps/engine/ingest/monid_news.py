"""Monid free-tier ingestion lane.

Search Monid's ``$0`` endpoints, atomically reserve the URLs not already in
``monid_fetch_ledger``, fetch their bodies, and persist the survivors through the live
Jev path (``trading.intraday_news_store.persist_intraday_news``).

Three lanes share one workspace budget (1,000 URL fetches/day): ``news`` and ``reddit``
ride the 1800s synthesis loop, ``papers`` runs once per UTC day. The lane can never spend
money: every request targets a literal ``$0`` endpoint from :data:`MONID_FREE_ENDPOINTS`,
and every response's price/billing is re-checked and must be exactly zero.

A dead lane is paused by :func:`_update_breaker` after :data:`ZERO_YIELD_HOURS` without a
stored row. The clock is read from ``intraday_market_news`` (what was stored), never from
``persist_intraday_news``'s return value (which is also 0 for a hash/Jaccard duplicate).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from analysis.research_ingest import CLAIM_CHOICE, canonical_url
from core.config import MONID_API_KEY
from ingest.monid_dates import parse_published
from ingest.monid_url_shape import url_junk_reason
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
# 750 + 50 + 200 = the 1,000/day workspace cap; the client stops at 90% of each.
LANE_QUOTAS: dict[str, int] = {LANE_NEWS: 750, LANE_REDDIT: 50, LANE_PAPERS: 200}
QUOTA_SAFETY_FRACTION = 0.9

MAX_URLS_PER_CALL = 10
REQUEST_TIMEOUT_S = 120.0
POLL_INTERVAL_S = 5.0
POLL_DEADLINE_S = 180.0
PERSIST_TIMEOUT_S = 120.0
MONID_STAGE_TIMEOUT_S = 900.0
SUMMARY_CHARS = 2000
MAX_RECENCY_MINUTES = 1200
DEFAULT_RECENCY_MINUTES = 720
# The papers corpus is knowledge, not news: the endpoint returns a publication *year* and no
# date, and the rows are old by nature. The corpus assumption is that every paper predates
# 2015, so they are stamped below that floor instead of inheriting a "fresh" news window.
KNOWLEDGE_PUBLISHED_AT = datetime(2015, 1, 1, tzinfo=UTC)
LEDGER_RETENTION_DAYS = 90
PAPERS_AFTER_HOUR_UTC = 12
PROVIDER_ERROR_STATUS = 400

# Dead-lane breaker. Hours, not cycles: the measured cadence drifts with search latency.
# A lane absent from this map has no breaker (papers runs once a day by design).
ZERO_YIELD_HOURS: dict[str, int] = {LANE_NEWS: 6, LANE_REDDIT: 168}
PAUSE_BASE_HOURS = 1
PAUSE_MAX_HOURS = 16
STORE_SOURCE_PREFIX = "Monid ("
REDDIT_SOURCE_PREFIX = "Monid (r/"
STORE_CLOCK_ROWS = 20

TERMINAL_STATUSES = frozenset({"COMPLETED", "FAILED", "BLOCKED", "STOPPED", "TIMED_OUT"})

# Noun phrases, one per theme: the catalog ranks them best and each becomes its own run.
# Four US macro themes (unchanged) plus five non-US ones; UK and India are separate prints.
NEWS_QUERIES: tuple[str, ...] = (
    "stock market today",
    "Federal Reserve interest rate decision",
    "inflation CPI report",
    "Treasury yields bond market",
    "ECB interest rate decision",
    "Bank of Japan interest rate decision",
    "China stimulus PBoC policy",
    "UK inflation Bank of England",
    "India RBI inflation rate",
    "Bitcoin crypto market price catalyst",
)
REDDIT_QUERIES: tuple[str, ...] = ("stock market", "SPY", "Bitcoin")
PAPERS_QUERY = "momentum factor stock returns"

# The endpoint's documented ranking signal. Sending it costs nothing and names the job.
SEARCH_PURPOSE: dict[str, str] = {
    LANE_NEWS: (
        "Intraday US equities catalysts: fresh macro and market news explaining why prices moved. "
        "Exclude economic-calendar pages, quote tables and evergreen explainers."
    ),
    LANE_PAPERS: "Academic asset-pricing research with tradable factor evidence.",
}

LANE_COUNTER_KEYS: tuple[str, ...] = (
    "searched",
    "unseen",
    "reserved",
    "fetched",
    "skipped_budget",
    "moving",
    "dropped",
    "filtered_shape",
    "dropped_candidate",
    "searches_failed",
    "paused",
    "ran",
)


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


def _json_body(response: httpx.Response, context: str) -> dict[str, Any]:
    """Decode a gateway body, or raise a lane error naming the status and the first 200 chars.

    A gateway error arrives as an HTML page; ``response.json()`` on it raises
    ``json.JSONDecodeError``, which is not a ``MonidLaneError`` and therefore kills the whole
    cycle instead of failing one call. Verified live on 2026-12-08 03:44Z.
    """
    if not response.content:
        return {}
    try:
        body = response.json()
    except ValueError as exc:
        text = response.text[:200].replace("\n", " ")
        raise MonidLaneError(f"{context} HTTP {response.status_code}: {text}") from exc
    if not isinstance(body, dict):
        raise MonidLaneError(f"{context} HTTP {response.status_code}: non-object body")
    return body


async def _post(client: httpx.AsyncClient, provider: str, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
    response = await client.post(
        f"{MONID_API_BASE}/v1/run",
        json={"provider": provider, "endpoint": endpoint, "input": payload},
        headers=_headers(),
        timeout=REQUEST_TIMEOUT_S,
    )
    body = _json_body(response, f"{provider}{endpoint}")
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
        result = _json_body(response, f"runs/{run_id}")
        if result.get("status") in TERMINAL_STATUSES:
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


async def search(
    client: httpx.AsyncClient,
    query: str,
    kind: str,
    window: int,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """One themed search. Returns provider-shaped rows; `_candidate` knows each shape.

    ``now`` is the cycle clock, threaded from ``ingest_lane`` so a replayed run scopes its
    publication years to the moment it is replaying. It falls back to the wall clock only when
    no cycle clock is supplied (direct calls and tests).
    """
    if kind == LANE_REDDIT:
        result = await run_endpoint(
            client, "sft", "/free/reddit/search", {"body": {"query": query, "limit": MAX_URLS_PER_CALL}}
        )
        return [row for row in ((result.get("output") or {}).get("posts") or []) if isinstance(row, dict)]

    domain_type = "research_paper" if kind == LANE_PAPERS else "news"
    query_params: dict[str, Any] = {
        "query": query,
        "domain_type": domain_type,
        "purpose": SEARCH_PURPOSE.get(kind, ""),
    }
    if kind == LANE_PAPERS:
        # The endpoint scopes papers by publication year and rejects the freshness window for
        # this corpus ("recency_minutes is not supported for domain_type=research_paper —
        # scope by publication year with pub_year_min / pub_year_max"), so the two parameter
        # forms are mutually exclusive per corpus rather than additive.
        year = (now or datetime.now(UTC)).year
        query_params["pub_year_min"] = year - 1
        query_params["pub_year_max"] = year
    else:
        query_params["recency_minutes"] = window
    payload = {"queryParams": query_params}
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
    """Upsert the persisted latches (prune day, papers day, breaker clock, pause)."""
    payload = {"lane": lane, "updated_at": datetime.now(UTC).isoformat(), **values}
    sb.table("monid_lane_state").upsert(payload, on_conflict="lane").execute()


def _as_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def lane_store_clock(sb: Any, lane: str) -> datetime | None:
    """Newest ``intraday_market_news`` row this lane stored, or ``None``.

    Read from the table, not from the persist return value: that count is also 0 for a hash
    duplicate, a Jaccard drop and a swallowed upsert error, and it cannot see a manual
    ``--once`` run. Reddit is queried on its own ``Monid (r/`` prefix so a busy news day
    cannot push its rows out of the window; news skips reddit rows in the shared window.
    Papers are attributed ``Monid paper (`` and match neither pattern, so the papers lane
    cannot reset this clock.
    """
    want_reddit = lane == LANE_REDDIT
    pattern = (REDDIT_SOURCE_PREFIX if want_reddit else STORE_SOURCE_PREFIX) + "*"
    rows = (
        sb.table("intraday_market_news")
        .select("source, created_at")
        .like("source", pattern)
        .order("created_at", desc=True)
        .limit(STORE_CLOCK_ROWS)
        .execute()
        .data
        or []
    )
    for row in rows:
        source = str(row.get("source") or "")
        if source.startswith(REDDIT_SOURCE_PREFIX) != want_reddit:
            continue
        stamp = _as_datetime(row.get("created_at"))
        if stamp is not None:
            return stamp
    return None


def _is_paused(state: dict[str, Any], now: datetime) -> bool:
    until = _as_datetime(state.get("paused_until"))
    return until is not None and now < until


def _update_breaker(sb: Any, lane: str, state: dict[str, Any], now: datetime) -> bool:
    """Advance the dead-lane clock for one lane; return True when it just paused.

    The clock only moves forward on a real store, so the ladder resets on recovery and the
    pause escalates (1, 2, 4, 8, 16 hours) while the lane stays dead. A ``None`` clock means
    no row of this lane is visible in the window — that is "nothing newer than the last
    known store", not "the lane is healthy", so the age check still runs.
    """
    threshold_hours = ZERO_YIELD_HOURS.get(lane)
    if threshold_hours is None:
        return False
    clock = lane_store_clock(sb, lane)
    previous = _as_datetime(state.get("last_store_at"))
    if clock is None:
        if previous is None:
            clear_latches(sb, lane, last_store_at=now.isoformat(), pause_streak=0)
            return False
        clock = previous
    if previous is None or clock > previous:
        clear_latches(sb, lane, last_store_at=clock.isoformat(), pause_streak=0, paused_until=None)
        return False
    if now - previous < timedelta(hours=threshold_hours):
        return False
    streak = int(state.get("pause_streak") or 0) + 1
    pause_hours = min(PAUSE_MAX_HOURS, PAUSE_BASE_HOURS * 2 ** (streak - 1))
    clear_latches(
        sb,
        lane,
        pause_streak=streak,
        paused_until=(now + timedelta(hours=pause_hours)).isoformat(),
    )
    logger.warning("Monid lane %s paused for %sh: nothing stored since %s", lane, pause_hours, previous.isoformat())
    return True


def prune(sb: Any, lane: str, now: datetime) -> int:
    """Delete ledger rows untouched for 90 days, at most once per UTC day."""
    state = lane_state(sb, lane)
    last = state.get("last_prune_at")
    if last:
        parsed = _as_datetime(last)
        if parsed is not None and parsed.date() == now.date():
            return 0
    cutoff = (now - timedelta(days=LEDGER_RETENTION_DAYS)).isoformat()
    _ledger(sb).delete().lt("last_seen", cutoff).execute()
    clear_latches(sb, lane, last_prune_at=now.isoformat())
    return 1


def _candidate(
    row: dict[str, Any], now: datetime, window_start: datetime, index: int, knowledge: bool = False
) -> tuple[dict[str, Any] | None, str]:
    """Adapt a tinyfish result row or an sft reddit post, or say why it was dropped.

    The reason is one of ``shape`` (prefilter), ``title``/``date`` (unusable row), or ``""``.
    Counting them separately is what keeps "the filter ate everything" distinguishable from
    "the provider sent nothing" in the cycle line.

    ``knowledge`` marks the papers corpus: its rows carry a publication *year* and no date,
    and they are old by nature, so the corpus assumption dates them (see
    :data:`KNOWLEDGE_PUBLISHED_AT`) instead of the news window and the 24-hour gate.
    """
    url = row.get("url")
    title = str(row.get("title") or "").strip()
    if not url or not title:
        return None, "title"
    if url_junk_reason(str(url)) is not None:
        return None, "shape"
    if knowledge:
        # One stamp for the whole corpus on purpose: the hash folds the timestamp, so an
        # index offset would make the same paper hash differently each cycle and duplicate it
        # when the provider reorders its page.
        published = KNOWLEDGE_PUBLISHED_AT.isoformat()
    else:
        published = parse_published(row.get("date") or row.get("postedAt"), now, window_start, index)
    if published is None:
        return None, "date"
    subreddit = str(row.get("subreddit") or "").strip()
    if knowledge:
        venue = str(row.get("venue") or row.get("site_name") or "monid").strip()
        source = f"Monid paper ({venue})"
    elif subreddit:
        source = f"Monid (r/{subreddit})"
    else:
        source = f"Monid ({row.get('publisher') or row.get('site_name') or 'monid'})"
    snippet = str(row.get("snippet") or row.get("text") or "").strip()
    return (
        {
            "headline": title[:500],
            "summary": snippet[:SUMMARY_CHARS],
            "source": source[:120],
            "url": canonical_url(str(url)),
            "tickers": [],
            "published_at": published,
        },
        "",
    )


def _merge_lane_counters(target: dict[str, Any], lane_counters: dict[str, Any]) -> None:
    for key, value in lane_counters.items():
        if isinstance(value, int):
            target[key] = int(target.get(key, 0)) + value


async def _search_all(
    client: httpx.AsyncClient, queries: tuple[str, ...], kind: str, window: int, now: datetime
) -> tuple[list[dict[str, Any]], int, int]:
    """Run every theme; one failing search costs that theme and nothing else."""
    rows: list[dict[str, Any]] = []
    searched = 0
    failed = 0
    for query in queries:
        try:
            found = await search(client, query, kind, window, now)
        except (MonidCostViolation, MonidEndpointNotAllowed):
            raise
        except (MonidLaneError, httpx.HTTPError):
            logger.warning("Monid search failed for %r", query, exc_info=True)
            failed += 1
            continue
        searched += 1
        rows.extend(found)
    return rows, searched, failed


def _collect_candidates(
    rows: list[dict[str, Any]], now: datetime, window_start: datetime, knowledge: bool = False
) -> tuple[dict[str, dict[str, Any]], int, int]:
    """Adapt rows and count the two rejection kinds separately (shape vs unusable)."""
    candidates: dict[str, dict[str, Any]] = {}
    shape_rejects = 0
    dropped = 0
    for index, row in enumerate(rows):
        item, reason = _candidate(row, now, window_start, index, knowledge)
        if reason == "shape":
            shape_rejects += 1
        elif reason:
            dropped += 1
        if item is not None:
            candidates.setdefault(item["url"], item)
    return candidates, shape_rejects, dropped


async def _fetch_batches(client: httpx.AsyncClient, reserved: list[str]) -> tuple[dict[str, str], list[str]]:
    """Fetch the reserved URLs in tens; a failed batch is recorded, not fatal."""
    fetched: dict[str, str] = {}
    failures: list[str] = []
    for start in range(0, len(reserved), MAX_URLS_PER_CALL):
        batch = reserved[start : start + MAX_URLS_PER_CALL]
        try:
            fetched.update(await fetch_bodies(client, batch))
        except (MonidCostViolation, MonidEndpointNotAllowed):
            raise
        except (MonidLaneError, httpx.HTTPError):
            logger.warning("Monid fetch batch failed (%d URLs)", len(batch), exc_info=True)
            failures.extend(batch)
            continue
        failures.extend(url for url in batch if url not in fetched)
    return fetched, failures


async def _persist_items(
    sb: Any, candidates: dict[str, dict[str, Any]], fetched: dict[str, str], knowledge: bool = False
) -> tuple[int, int]:
    """Persist the fetched bodies through the store; return ``(stored, dropped)``."""
    items = []
    for url, body in fetched.items():
        base = candidates.get(url)
        if base is None:
            continue
        items.append({**base, "summary": body[:SUMMARY_CHARS]})
    if not items:
        return 0, 0
    # Knowledge rows are stored under their own choice and never enter the market-moving
    # allowlist: a paper is neither a catalyst nor a "maybe", so Jev is not consulted.
    store_kwargs: dict[str, Any] = (
        {"forced_choice": CLAIM_CHOICE} if knowledge else {"only_choices": ("MARKET_MOVING",)}
    )
    stored = await asyncio.wait_for(
        persist_intraday_news(items, sb_client=sb, **store_kwargs),
        timeout=PERSIST_TIMEOUT_S,
    )
    # Count against the fetch, not against the items: a body keyed by a redirect target is
    # fetched and marked spent, so it must show up as dropped rather than vanish.
    return stored, len(fetched) - stored


async def ingest_lane(
    client: httpx.AsyncClient,
    sb: Any,
    lane: str,
    queries: tuple[str, ...],
    kind: str,
    now: datetime,
) -> dict[str, Any]:
    """Search, reserve, fetch and persist one lane; return this lane's own counters.

    Per-query isolation: one failing search (a 429, an HTML gateway page, a timeout) costs
    that query and nothing else. A cost violation is the exception — it re-raises so the
    caller halts, because a silent debit is the failure this lane exists to prevent.
    """
    counters: dict[str, Any] = {key: 0 for key in LANE_COUNTER_KEYS}
    counters["ran"] = 1
    knowledge = kind == LANE_PAPERS
    window = recency_minutes()
    window_start = now - timedelta(minutes=window)

    rows, counters["searched"], counters["searches_failed"] = await _search_all(client, queries, kind, window, now)
    candidates, counters["filtered_shape"], counters["dropped_candidate"] = _collect_candidates(
        rows, now, window_start, knowledge
    )

    counters["unseen"] = len(candidates)
    if not candidates:
        return counters

    reserved = reserve(sb, lane, list(candidates))
    counters["reserved"] = len(reserved)
    if not reserved:
        counters["skipped_budget"] = 1
        return counters

    fetched, failures = await _fetch_batches(client, reserved)
    counters["fetched"] = len(fetched)
    if fetched:
        mark(sb, list(fetched), "spent")
    if failures:
        mark(sb, failures, "failed")

    counters["moving"], counters["dropped"] = await _persist_items(sb, candidates, fetched, knowledge)
    return counters


async def ingest_monid_news(
    sb_client: Any = None,
    http_client: httpx.AsyncClient | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """One cycle of the Monid lane. Never raises for a lane-level failure; returns counters.

    A halt or a missing client returns zeroed counters so the caller can log a line without
    branching. Cost violations are the one exception: they halt the lane and re-raise, because
    a silent debit is the failure this lane exists to prevent.
    """
    started = datetime.now(UTC)
    counters: dict[str, Any] = {key: 0 for key in LANE_COUNTER_KEYS}
    counters["paused_lanes"] = []
    counters["provider_down"] = 0
    if not lane_configured():
        logger.info("Monid lane skipped: MONID_API_KEY is not configured")
        return counters

    from core.db import get_db_client  # local import: keeps the module testable without a DB

    sb = sb_client or get_db_client()
    if sb is None:
        logger.info("Monid lane skipped: no database client")
        return counters

    moment = now or datetime.now(UTC)
    if lane_state(sb, LANE_NEWS).get("halted_at"):
        counters["halted"] = 1
        counters["cycle_seconds"] = round((datetime.now(UTC) - started).total_seconds(), 3)
        return counters

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT_S)

    async def _one(lane: str, queries: tuple[str, ...], kind: str) -> dict[str, Any]:
        state = lane_state(sb, lane)
        if _is_paused(state, moment):
            counters["paused_lanes"].append(lane)
            counters["paused"] = 1
            logger.info("Monid lane %s paused until %s", lane, state.get("paused_until"))
            return {}
        clear_latches(sb, lane, last_attempt_at=moment.isoformat())
        lane_counters = await ingest_lane(client, sb, lane, queries, kind, moment)
        _merge_lane_counters(counters, lane_counters)
        if lane == LANE_NEWS and lane_counters["searched"] == 0 and lane_counters["searches_failed"] > 0:
            counters["provider_down"] = 1
        if _update_breaker(sb, lane, lane_state(sb, lane), moment):
            counters["paused_lanes"].append(lane)
            counters["paused"] = 1
        return lane_counters

    active_lane = LANE_NEWS
    try:
        await _one(LANE_NEWS, NEWS_QUERIES, LANE_NEWS)
        active_lane = LANE_REDDIT
        await _one(LANE_REDDIT, REDDIT_QUERIES, LANE_REDDIT)
        if moment.hour >= PAPERS_AFTER_HOUR_UTC:
            active_lane = LANE_PAPERS
            papers_state = lane_state(sb, LANE_PAPERS)
            if _is_paused(papers_state, moment):
                counters["paused_lanes"].append(LANE_PAPERS)
                counters["paused"] = 1
            else:
                last = str(papers_state.get("last_papers_at") or "")
                if not last.startswith(moment.date().isoformat()):
                    clear_latches(sb, LANE_PAPERS, last_attempt_at=moment.isoformat())
                    papers = await ingest_lane(client, sb, LANE_PAPERS, (PAPERS_QUERY,), LANE_PAPERS, moment)
                    _merge_lane_counters(counters, papers)
                    if papers["ran"]:
                        clear_latches(sb, LANE_PAPERS, last_papers_at=moment.isoformat())
        prune(sb, LANE_NEWS, moment)
    except MonidCostViolation as exc:
        # Cycle-global on purpose: a non-zero charge means the endpoint contract changed and
        # every lane shares it. `active_lane` is set before each call so the papers lane is
        # covered too — it used to bypass the wrapper and never latch a halt.
        halt(sb, LANE_NEWS, f"{active_lane}: {exc}")
        counters["halted"] = 1
        raise
    finally:
        if owns_client:
            await client.aclose()

    counters["cycle_seconds"] = round((datetime.now(UTC) - started).total_seconds(), 3)
    return counters


async def run_monid_stage(broadcaster: Any, interval_seconds: int) -> None:
    """Run the lane before the news synthesis and report it under `news_monid`.

    Called outside the synthesis `try`: a lane failure must neither mark the `news` lane
    healthy nor stop synthesis from running, and an unconfigured lane records nothing.
    """
    if not lane_configured():
        return
    try:
        counters = await asyncio.wait_for(ingest_monid_news(), timeout=MONID_STAGE_TIMEOUT_S)
        logger.info("Monid lane: %s", counters)
        if broadcaster:
            _report_health(broadcaster, counters, interval_seconds)
    except Exception as exc:
        logger.exception("Monid lane failed")
        if broadcaster:
            broadcaster.record_loop_error("news_monid", type(exc).__name__, interval_seconds)


def _report_health(broadcaster: Any, counters: dict[str, Any], interval_seconds: int) -> None:
    """One health entry per cycle, naming the state that stopped the lane.

    A halted lane used to report `record_loop_ok` on every cycle after the halt, which made
    the wallet guard firing the quietest state in the system.
    """
    paused = counters.get("paused_lanes") or []
    if paused:
        broadcaster.record_loop_error("news_monid", "LanePaused:" + ",".join(sorted(paused)), interval_seconds)
    elif counters.get("halted"):
        broadcaster.record_loop_error("news_monid", "LaneHalted", interval_seconds)
    elif counters.get("provider_down"):
        broadcaster.record_loop_error("news_monid", "LaneProviderDown", interval_seconds)
    else:
        broadcaster.record_loop_ok("news_monid", interval_seconds)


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
