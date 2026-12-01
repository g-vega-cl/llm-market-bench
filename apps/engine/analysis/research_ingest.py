"""Persist last30days research runs into the shared news corpus.

One corpus, two shapes of row: `RESEARCH_BRIEF` holds the prose a run produced,
`RESEARCH_CLAIM` holds the standalone claims the trader and the synthesis read, and
`intraday_news_raw` keeps the source text those claims were built from ("receipts"),
append-only on (source_id_hash, content_hash) so an edited thread never overwrites the
version a claim cited.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from analysis.intraday_news_aggregator import deduplicate_news
from core.config import logger
from core.db import get_supabase_client

CLAIM_CHOICE = "RESEARCH_CLAIM"
BRIEF_CHOICE = "RESEARCH_BRIEF"
CLAIM_SIMILARITY_THRESHOLD = 0.6
CLAIM_LOOKBACK_DAYS = 7
RECENT_CLAIM_LIMIT = 500

_WS_RE = re.compile(r"\s+")


def _normalized(text: str) -> str:
    return _WS_RE.sub(" ", (text or "").strip()).strip(" .,;:!-").casefold()


def claim_hash(text: str) -> str:
    """Content hash of a claim, independent of the run that produced it."""
    return hashlib.sha256(f"claim:{_normalized(text)}".encode()).hexdigest()


def raw_item_hash(url: str | None, source: str, title: str) -> str:
    """Stable identity for a source artifact: its URL, or source+title when there is none."""
    basis = (url or "").strip() or f"{source.strip().casefold()}|{title.strip().casefold()}"
    return hashlib.sha256(f"raw:{basis}".encode()).hexdigest()


def content_hash(body: str) -> str:
    return hashlib.sha256((body or "").encode()).hexdigest()


def _recent_claims(sb: Any, now: datetime) -> list[dict[str, Any]]:
    since = (now - timedelta(days=CLAIM_LOOKBACK_DAYS)).isoformat()
    try:
        resp = (
            sb.table("intraday_market_news")
            .select("source_id_hash,headline,metadata")
            .eq("jev_choice", CLAIM_CHOICE)
            .gte("event_timestamp", since)
            .limit(RECENT_CLAIM_LIMIT)
            .execute()
        )
        return resp.data or []
    except Exception:
        logger.exception("Could not load recent research claims for dedupe")
        return []


def _support_urls(claim: dict[str, Any]) -> set[str]:
    return {u.strip().casefold() for u in (claim.get("support_urls") or []) if u}


def _is_duplicate(candidate: dict[str, Any], recent: list[dict[str, Any]]) -> bool:
    """Exact text hash, near-duplicate wording, or the same evidence in new words."""
    urls = _support_urls(candidate)
    for stored in recent:
        if stored.get("source_id_hash") == candidate["source_id_hash"]:
            return True
        stored_urls = _support_urls(stored.get("metadata") or {})
        if urls and stored_urls and urls <= stored_urls:
            return True
    # Placeholders for stored claims go first so the winner is always the stored one.
    marked = [{"headline": s.get("headline", ""), "_stored": True} for s in recent if s.get("headline")]
    candidate_entry = {"headline": candidate["headline"], "_stored": False}
    marked.append(candidate_entry)
    kept = deduplicate_news(marked, similarity_threshold=CLAIM_SIMILARITY_THRESHOLD)
    return not any(item is candidate_entry for item in kept)


def _claim_rows(
    payload: dict[str, Any], now: datetime, recent: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], int]:
    rows: list[dict[str, Any]] = []
    suppressed = 0
    for claim in payload.get("claims") or []:
        text = (claim.get("text") or "").strip()
        if not text:
            continue
        support = [i for i in (payload.get("items") or []) if i.get("url") in set(claim.get("support_urls") or [])]
        candidate = {
            "headline": text[:300],
            "summary": (claim.get("summary") or text)[:600],
            "source": claim.get("source") or payload.get("source_label") or "last30days",
            "url": (claim.get("support_urls") or [None])[0],
            "tickers": claim.get("tickers") or [],
            "event_timestamp": now.isoformat(),
            "jev_choice": CLAIM_CHOICE,
            "jev_confidence": float(claim.get("relevance") or 50.0),
            "source_id_hash": claim_hash(text),
            "metadata": {
                "run_id": payload.get("run_id"),
                "slot": payload.get("slot"),
                "support_urls": claim.get("support_urls") or [],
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
    brief = (payload.get("brief_markdown") or "").strip()
    if not brief:
        return None
    slot = payload.get("slot") or now.strftime("%H:%M")
    headline = f"Community scan {slot} ET: {(payload.get('topic') or 'US equities')[:120]}"
    return {
        "headline": headline,
        "summary": brief[:20000],
        "source": "last30days",
        "url": None,
        "tickers": payload.get("tickers") or [],
        "event_timestamp": now.isoformat(),
        "jev_choice": BRIEF_CHOICE,
        "jev_confidence": float(payload.get("relevance") or 50.0),
        "source_id_hash": hashlib.sha256(f"brief:{payload.get('run_id')}".encode()).hexdigest(),
        "metadata": {
            "run_id": payload.get("run_id"),
            "slot": payload.get("slot"),
            "claim_count": len(payload.get("claims") or []),
        },
    }


def _raw_rows(payload: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    rows = []
    for item in payload.get("items") or []:
        body = (item.get("body") or item.get("summary") or "").strip()
        if not body:
            continue
        rows.append(
            {
                "source_id_hash": raw_item_hash(item.get("url"), item.get("source", ""), item.get("title", "")),
                "content_hash": content_hash(body),
                "source": item.get("source") or "last30days",
                "url": item.get("url"),
                "author": item.get("author"),
                "body": body[:200000],
                "metadata": {"title": item.get("title"), "published_at": item.get("published_at")},
                "run_id": payload.get("run_id"),
                "fetched_at": now.isoformat(),
            }
        )
    return rows


def _write(sb: Any, table: str, rows: list[dict[str, Any]], on_conflict: str, **kwargs: Any) -> int:
    if not rows:
        return 0
    try:
        sb.table(table).upsert(rows, on_conflict=on_conflict, **kwargs).execute()
        return len(rows)
    except Exception:
        logger.exception("Failed to write %d rows to %s", len(rows), table)
        return 0


def ingest_research_payload(payload: dict[str, Any], sb_client: Any = None) -> dict[str, int]:
    """Store one research run: brief, claims, raw receipts and the run row itself."""
    now = datetime.now(UTC)
    sb = sb_client or get_supabase_client()
    if not sb:
        return {"claims_stored": 0, "duplicates": 0, "raw_stored": 0}

    run_id = payload.get("run_id") or f"adhoc-{now.strftime('%Y%m%dT%H%M%SZ')}"
    started = payload.get("started_at") or now.isoformat()
    run_row = {
        "run_id": run_id,
        "slot": payload.get("slot") or "",
        "topic": (payload.get("topic") or "")[:1000],
        "status": payload.get("status") or "ok",
        "started_at": started,
        "finished_at": now.isoformat(),
        "claim_count": 0,
        "duplicate_suppressed": 0,
        "raw_count": 0,
        "source_status": payload.get("source_status") or {},
        "plan": payload.get("plan") or {},
        "error": payload.get("error"),
    }
    # The run row lands first: intraday_news_raw.run_id references it.
    _write(sb, "research_runs", [run_row], "run_id")

    recent = _recent_claims(sb, now)
    claims, duplicates = _claim_rows(payload, now, recent)
    brief = _brief_row(payload, now)
    raw = _raw_rows(payload, now)

    stored_brief = _write(sb, "intraday_market_news", [brief], "source_id_hash") if brief else 0
    stored_claims = _write(sb, "intraday_market_news", claims, "source_id_hash")
    stored_raw = _write(
        sb,
        "intraday_news_raw",
        raw,
        "source_id_hash,content_hash",
        ignore_duplicates=True,
    )

    run_row.update(
        {
            "claim_count": stored_claims,
            "duplicate_suppressed": duplicates,
            "raw_count": stored_raw,
            "status": payload.get("status") or ("ok" if stored_claims else "empty"),
        }
    )
    _write(sb, "research_runs", [run_row], "run_id")

    logger.info(
        "Research ingest %s: claims stored %d, duplicates suppressed %d, raw receipts %d, brief %d",
        run_id,
        stored_claims,
        duplicates,
        stored_raw,
        stored_brief,
    )
    return {"claims_stored": stored_claims, "duplicates": duplicates, "raw_stored": stored_raw}
