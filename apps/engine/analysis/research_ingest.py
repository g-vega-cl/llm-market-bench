"""Persist last30days research runs into the shared news corpus.

One corpus, two shapes of row: `RESEARCH_BRIEF` holds the prose a run produced,
`RESEARCH_CLAIM` holds the standalone claims the trader and the synthesis read, and
`intraday_news_raw` keeps the source text those claims were built from ("receipts"),
append-only on (source_id_hash, content_hash) so an edited thread never overwrites the
version a claim cited.

Every field here originates in scraped social/web text, so text is flattened and
length-capped on the way in, and every payload is bounded before a request leaves the
process: one 5 MB upsert used to be rejected by the gateway with all receipts lost while
the run row still read "ok".
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from analysis.intraday_news_aggregator import deduplicate_news
from core.config import logger
from core.db import get_db_client

CLAIM_CHOICE = "RESEARCH_CLAIM"
BRIEF_CHOICE = "RESEARCH_BRIEF"
CLAIM_SIMILARITY_THRESHOLD = 0.6
CLAIM_LOOKBACK_DAYS = 7
RECENT_CLAIM_LIMIT = 500

MAX_CLAIMS_PER_RUN = 25
MAX_ITEMS_PER_RUN = 200
MAX_BODY_CHARS = 64000
MAX_BRIEF_CHARS = 20000
MAX_PAYLOAD_CHARS = 2_000_000
UPSERT_CHUNK = 100
RAW_UPSERT_CHUNK = 25
MIN_CLAIM_ALNUM = 8

_WS_RE = re.compile(r"\s+")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f\u200b-\u200f\u2028\u2029\ufeff]")
_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
_SLOT_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_TRACKING_PREFIXES = ("utm_", "fbclid", "gclid", "ref", "ref_src", "igshid")


def _normalized(text: str) -> str:
    return _WS_RE.sub(" ", (text or "").strip()).strip(" .,;:!-").casefold()


def _flatten(text: object, limit: int) -> str:
    """One line, no control/zero-width characters, hard length cap."""
    flat = " ".join(_CONTROL_RE.sub(" ", str(text or "")).split())
    return flat[:limit]


def claim_hash(text: str) -> str:
    """Content hash of a claim, independent of the run that produced it."""
    return hashlib.sha256(f"claim:{_normalized(text)}".encode()).hexdigest()


def raw_item_hash(url: str | None, source: str, title: str) -> str:
    """Stable identity for a source artifact.

    The source is part of the identity when a URL exists: two outlets republishing the
    same link are two receipts, and keying on the URL alone silently dropped the second
    attribution (ON CONFLICT DO NOTHING kept the first author forever).
    """
    basis = (
        f"{(url or '').strip()}|{source.strip().casefold()}"
        if url and url.strip()
        else f"{source.strip().casefold()}|{title.strip().casefold()}"
    )
    return hashlib.sha256(f"raw:{basis}".encode()).hexdigest()


def content_hash(body: str) -> str:
    return hashlib.sha256((body or "").encode()).hexdigest()


def canonical_url(url: str) -> str:
    """Scheme/host case, trailing slash, fragment and tracking params are noise."""
    parts = urlsplit((url or "").strip())
    if not parts.netloc:
        return (url or "").strip().casefold()
    query = "&".join(
        sorted(
            f"{k}={v}"
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not k.casefold().startswith(_TRACKING_PREFIXES)
        )
    )
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(("https", parts.netloc.casefold(), path, query, ""))


def _relevance(value: object) -> float:
    """Relevance clamped to 0-100; NaN, inf and garbage become the neutral default."""
    try:
        score = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 50.0
    if not math.isfinite(score):
        return 50.0
    return max(0.0, min(100.0, score))


def _support_urls(claim: dict[str, Any]) -> set[str]:
    """Supporting URLs, whether the row is a candidate (metadata) or a stored record."""
    raw = claim.get("support_urls")
    if not raw and isinstance(claim.get("metadata"), dict):
        raw = (claim["metadata"] or {}).get("support_urls")
    return {canonical_url(u) for u in (raw or []) if isinstance(u, str) and u.strip()}


def _recent_claims(sb: Any, now: datetime, exclude_run_id: str | None) -> list[dict[str, Any]]:
    since = (now - timedelta(days=CLAIM_LOOKBACK_DAYS)).isoformat()
    try:
        resp = (
            sb.table("intraday_market_news")
            .select("source_id_hash,headline,metadata")
            .eq("jev_choice", CLAIM_CHOICE)
            .gte("event_timestamp", since)
            .order("event_timestamp", desc=True)
            .limit(RECENT_CLAIM_LIMIT)
            .execute()
        )
        rows = resp.data or []
    except Exception:
        logger.exception("Could not load recent research claims for dedupe")
        return []
    if not exclude_run_id:
        return rows
    # A re-ingested run must not dedupe against its own rows: that turned a retry into
    # claim_count=0 / status=empty and erased the run's real counts.
    return [r for r in rows if ((r.get("metadata") or {}).get("run_id")) != exclude_run_id]


def _numbers(text: str) -> set[str]:
    """Distinctive numeric tokens: the operative facts in a market claim."""
    return {n.replace(",", "") for n in _NUMBER_RE.findall(text or "") if len(n.strip(".")) >= 2}


def _canonical_slot(slot: object) -> str:
    """'11:00 ET' and '11:00' are the same slot; anything unparseable becomes empty."""
    value = _flatten(slot, 10).upper().replace("ET", "").strip()
    return value if _SLOT_RE.match(value) else ""


def _is_duplicate(candidate: dict[str, Any], recent: list[dict[str, Any]]) -> bool:
    """Exact text hash, near-duplicate wording, or the same evidence in new words.

    The URL rule requires an exact set match, or a strict subset with at least two cited
    sources: a claim citing one article another claim also cites is new analysis of
    shared evidence, not a duplicate. Claims are long sentences, so wording similarity
    alone misses cross-run repeats (the same FOMC pricing stated twice scored 0.40): a
    lower bar plus shared numeric facts is what catches those.
    """
    urls = _support_urls(candidate)
    numbers = _numbers(candidate["headline"])
    recent_texts = [s.get("headline", "") for s in recent if s.get("headline")]
    for stored in recent:
        if stored.get("source_id_hash") == candidate["source_id_hash"]:
            return True
        stored_urls = _support_urls(stored)
        if urls and stored_urls:
            if urls == stored_urls:
                return True
            if len(urls) >= 2 and urls <= stored_urls:
                return True
        if numbers:
            shared = numbers & _numbers(stored.get("headline", ""))
            if len(shared) >= 2 and _similarity(candidate["headline"], stored.get("headline", "")) >= 0.3:
                return True

    # Placeholders for stored claims go first so the winner is always the stored one.
    marked = [{"headline": h, "_stored": True} for h in recent_texts]
    candidate_entry = {"headline": candidate["headline"], "_stored": False}
    marked.append(candidate_entry)
    kept = deduplicate_news(marked, similarity_threshold=CLAIM_SIMILARITY_THRESHOLD)
    return not any(item is candidate_entry for item in kept)


def _similarity(a: str, b: str) -> float:
    from analysis.intraday_news_aggregator import normalize_headline

    ta, tb = normalize_headline(a), normalize_headline(b)
    union = ta | tb
    return len(ta & tb) / len(union) if union else 0.0


def _claim_rows(
    payload: dict[str, Any], now: datetime, recent: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], int]:
    rows: list[dict[str, Any]] = []
    suppressed = 0
    items_by_url = {canonical_url(i.get("url") or ""): i for i in (payload.get("items") or []) if isinstance(i, dict)}
    for claim in (payload.get("claims") or [])[:MAX_CLAIMS_PER_RUN]:
        if not isinstance(claim, dict):
            continue
        text = _flatten(claim.get("text"), 300)
        if len(re.sub(r"[^0-9A-Za-z]", "", text)) < MIN_CLAIM_ALNUM:
            continue
        support_urls = [u for u in (claim.get("support_urls") or [])[:20] if isinstance(u, str) and u.strip()]
        support = [items_by_url[u] for u in (canonical_url(x) for x in support_urls) if u in items_by_url]
        candidate = {
            "headline": text,
            "summary": _flatten(claim.get("summary") or text, 600),
            "source": _flatten(claim.get("source") or payload.get("source_label") or "last30days", 80),
            "url": support_urls[0] if support_urls else None,
            "tickers": [t for t in (claim.get("tickers") or [])[:10] if isinstance(t, str)],
            "event_timestamp": now.isoformat(),
            "jev_choice": CLAIM_CHOICE,
            "jev_confidence": _relevance(claim.get("relevance")),
            "source_id_hash": claim_hash(text),
            "metadata": {
                "run_id": payload.get("run_id"),
                "slot": payload.get("slot"),
                "support_urls": support_urls,
                "support_hashes": [
                    raw_item_hash(i.get("url"), i.get("source", ""), i.get("title", "")) for i in support
                ],
            },
        }
        if _is_duplicate(candidate, recent):
            suppressed += 1
            continue
        rows.append(candidate)
        recent.append(candidate)  # later claims in the same run dedupe against this one too
    return rows, suppressed


def _brief_row(payload: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    brief = _flatten(payload.get("brief_markdown"), MAX_BRIEF_CHARS)
    if not brief:
        return None
    slot = _canonical_slot(payload.get("slot")) or now.strftime("%H:%M")
    headline = f"Community scan {slot} ET: {_flatten(payload.get('topic') or 'US equities', 120)}"
    return {
        "headline": headline,
        "summary": brief,
        "source": "last30days",
        "url": None,
        "tickers": [t for t in (payload.get("tickers") or [])[:10] if isinstance(t, str)],
        "event_timestamp": now.isoformat(),
        "jev_choice": BRIEF_CHOICE,
        "jev_confidence": 50.0,
        "source_id_hash": hashlib.sha256(f"brief:{payload.get('run_id')}".encode()).hexdigest(),
        "metadata": {
            "run_id": payload.get("run_id"),
            "slot": payload.get("slot"),
            "claim_count": len(payload.get("claims") or []),
        },
    }


def _raw_rows(payload: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    rows = []
    for item in (payload.get("items") or [])[:MAX_ITEMS_PER_RUN]:
        if not isinstance(item, dict):
            continue
        body = _flatten(item.get("body") or item.get("summary") or "", MAX_BODY_CHARS)
        if not body:
            continue
        rows.append(
            {
                "source_id_hash": raw_item_hash(item.get("url"), item.get("source", ""), item.get("title", "")),
                "content_hash": content_hash(body),
                "source": _flatten(item.get("source") or "last30days", 80),
                "url": item.get("url"),
                "author": _flatten(item.get("author"), 80) or None,
                "body": body,
                "metadata": {
                    "title": _flatten(item.get("title"), 300),
                    "published_at": _flatten(item.get("published_at"), 40),
                },
                "run_id": payload.get("run_id"),
                "fetched_at": now.isoformat(),
            }
        )
    return rows


def _write(
    sb: Any,
    table: str,
    rows: list[dict[str, Any]],
    on_conflict: str,
    chunk: int = UPSERT_CHUNK,
    count_representation: bool = False,
    **kwargs: Any,
) -> tuple[int, bool]:
    """Chunked upsert; returns (inserted, failed) so a partial write can be recorded."""
    if not rows:
        return 0, False
    inserted = 0
    failed = False
    for start in range(0, len(rows), chunk):
        batch = rows[start : start + chunk]
        try:
            resp = sb.table(table).upsert(batch, on_conflict=on_conflict, **kwargs).execute()
            data = getattr(resp, "data", None)
            if count_representation:
                # ignore-duplicates upserts only return the rows they actually inserted.
                inserted += len(data) if isinstance(data, list) else 0
            else:
                inserted += len(data) if isinstance(data, list) and data else len(batch)
        except Exception:
            logger.exception("Failed to write %d rows to %s", len(batch), table)
            failed = True
    return inserted, failed


def persist_raw_articles(
    run_id: str,
    topic: str,
    items: list[dict[str, Any]],
    sb_client: Any = None,
) -> int:
    """Archive full-text source items into intraday_news_raw under a research_runs receipt."""
    if not items:
        return 0
    sb = sb_client or get_db_client()
    if not sb:
        return 0
    now = datetime.now(UTC)
    clean_run_id = _flatten(run_id, 80) or f"raw-{now.strftime('%Y%m%dT%H%M%SZ')}"
    run_row = {
        "run_id": clean_run_id,
        "slot": now.strftime("%H:%M"),
        "topic": _flatten(topic, 1000),
        "status": "ok",
        "started_at": now.isoformat(),
        "finished_at": now.isoformat(),
        "claim_count": 0,
        "duplicate_suppressed": 0,
        "raw_count": 0,
        "source_status": {"firecrawl": "ok"},
        "plan": {},
    }
    _, run_failed = _write(sb, "research_runs", [run_row], "run_id")
    if run_failed:
        return 0
    raw_rows = _raw_rows({"run_id": clean_run_id, "items": items}, now)
    raw_stored, _ = _write(
        sb,
        "intraday_news_raw",
        raw_rows,
        "source_id_hash,content_hash",
        chunk=RAW_UPSERT_CHUNK,
        count_representation=True,
        ignore_duplicates=True,
        default_to_null=False,
    )
    if raw_stored:
        _write(
            sb, "research_runs", [{"run_id": clean_run_id, "raw_count": raw_stored}], "run_id", default_to_null=False
        )
    return raw_stored


def ingest_research_payload(payload: dict[str, Any], sb_client: Any = None) -> dict[str, Any]:
    """Store one research run: brief, claims, raw receipts and the run row itself."""
    now = datetime.now(UTC)
    sb = sb_client or get_db_client()
    if not sb:
        return {"status": "failed", "claims_stored": 0, "duplicates": 0, "raw_stored": 0}

    run_id = _flatten(payload.get("run_id"), 80) or f"adhoc-{now.strftime('%Y%m%dT%H%M%SZ')}"
    errors: list[str] = []

    # A payload is written by an agent, so "claims" can arrive as a dict or a string:
    # normalise before anything slices it.
    payload = {
        **payload,
        "claims": payload.get("claims") if isinstance(payload.get("claims"), list) else [],
        "items": payload.get("items") if isinstance(payload.get("items"), list) else [],
    }

    estimated = sum(len(str(i.get("body") or "")) for i in (payload.get("items") or []) if isinstance(i, dict))
    oversized = estimated > MAX_PAYLOAD_CHARS
    run_row = {
        "run_id": run_id,
        "slot": _canonical_slot(payload.get("slot")),
        "topic": _flatten(payload.get("topic") or "", 1000),
        "status": "failed" if oversized else (payload.get("status") or "ok"),
        "started_at": payload.get("started_at") or now.isoformat(),
        "finished_at": now.isoformat(),
        "claim_count": 0,
        "duplicate_suppressed": 0,
        "raw_count": 0,
        "source_status": payload.get("source_status") or {},
        "plan": payload.get("plan") or {},
        "error": (
            f"payload too large ({estimated} chars > {MAX_PAYLOAD_CHARS})" if oversized else payload.get("error")
        ),
    }
    # The run row lands first: intraday_news_raw.run_id references it, and a later
    # failure must still leave a receipt that the run happened.
    _, run_failed = _write(sb, "research_runs", [run_row], "run_id")
    if run_failed:
        return {"status": "failed", "claims_stored": 0, "duplicates": 0, "raw_stored": 0}

    if oversized:
        logger.error("Research ingest %s rejected: %s chars of source text", run_id, estimated)
        return {"status": "failed", "claims_stored": 0, "duplicates": 0, "raw_stored": 0}

    recent = _recent_claims(sb, now, exclude_run_id=run_id)
    claims, duplicates = _claim_rows(payload, now, recent)
    brief = _brief_row(payload, now)
    raw = _raw_rows(payload, now)

    stored_brief, brief_failed = _write(sb, "intraday_market_news", [brief], "source_id_hash") if brief else (0, False)
    stored_claims, claims_failed = _write(sb, "intraday_market_news", claims, "source_id_hash")
    stored_raw, raw_failed = _write(
        sb,
        "intraday_news_raw",
        raw,
        "source_id_hash,content_hash",
        chunk=RAW_UPSERT_CHUNK,
        count_representation=True,
        ignore_duplicates=True,
        returning="representation",
    )
    for name, failed in (("brief", brief_failed), ("claims", claims_failed), ("raw", raw_failed)):
        if failed:
            errors.append(f"{name} write failed")

    status = payload.get("status") or ("ok" if stored_claims else "empty")
    if errors:
        status = "partial"

    run_row.update(
        {
            "claim_count": stored_claims,
            "duplicate_suppressed": duplicates,
            "raw_count": stored_raw,
            "status": status,
            "error": "; ".join(errors) or run_row["error"],
        }
    )
    _write(sb, "research_runs", [run_row], "run_id")

    logger.info(
        "Research ingest %s: status %s, claims stored %d, duplicates suppressed %d, raw receipts %d, brief %d",
        run_id,
        status,
        stored_claims,
        duplicates,
        stored_raw,
        stored_brief,
    )
    return {
        "status": status,
        "claims_stored": stored_claims,
        "duplicates": duplicates,
        "raw_stored": stored_raw,
    }
