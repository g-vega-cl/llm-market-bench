"""Weekly macro-geopolitical tail-risk anticipation pass.

Reads the last week of newsletter snapshots and market-moving wire headlines,
asks the OpenAI model for five probability-weighted tail risks, and stores each
as a TAIL_RISK memory so later trading prompts can retrieve it via the existing
memory RAG tools.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import instructor
from openai import AsyncOpenAI
from pydantic import BaseModel, Field, field_validator

from core import config
from core.db import get_db_client
from memory.store import add_memory

logger = logging.getLogger(__name__)

LOOKBACK_DAYS = 7
MAX_NEWSLETTERS = 60
MAX_WIRE_ITEMS = 80
NEWSLETTER_CHAR_CAP = 12000
MAX_NEWSLETTER_CONTEXT_CHARS = 560000
WIRE_SUMMARY_CHARS = 300
WIRE_HEADLINE_CHARS = 200
WIRE_SOURCE_CHARS = 50
WIRE_TICKERS_CHARS = 100
MAX_WIRE_CONTEXT_CHARS = 40000
NEWSLETTER_SENDER_CHARS = 120
NEWSLETTER_SUBJECT_CHARS = 250
NEWSLETTER_DATE_CHARS = 40
TAIL_RISK_IMPORTANCE = 8
REQUIRED_RISKS = 5
MIN_TRIGGERS = 2
MAX_TRIGGERS = 5
MAX_TICKERS = 6


class TailRisk(BaseModel):
    title: str = Field(
        min_length=3, max_length=120, description="Short scenario name, e.g. 'US opens second Caribbean front'"
    )
    probability_pct: int = Field(ge=1, le=100, description="Calibrated chance of a market-moving event in horizon_days")
    horizon_days: int = Field(ge=7, le=30, description="Days until the risk would be priced or resolved (7-30)")
    market_impact: str = Field(
        min_length=5,
        max_length=300,
        description="One line: likely SPY/sector/commodity direction and magnitude",
    )
    thesis: str = Field(
        min_length=10,
        max_length=1200,
        description="Causal chain from facts in the supplied context to market impact, <=90 words",
    )
    triggers: list[str] = Field(
        min_length=MIN_TRIGGERS,
        max_length=MAX_TRIGGERS,
        description="2-5 observable leading indicators to monitor",
    )
    tickers: list[str] = Field(
        default_factory=list, max_length=MAX_TICKERS, description="Up to 6 US-listed expressions/hedges"
    )

    @field_validator("thesis")
    @classmethod
    def _thesis_word_limit(cls, value: str) -> str:
        if len(value.split()) > 90:
            raise ValueError("thesis must be <= 90 words")
        return value

    @field_validator("triggers")
    @classmethod
    def _trigger_lengths(cls, value: list[str]) -> list[str]:
        if any(len(trigger) > 160 or len(trigger.strip()) < 3 for trigger in value):
            raise ValueError("each trigger must be 3-160 characters")
        return value

    @field_validator("tickers")
    @classmethod
    def _ticker_lengths(cls, value: list[str]) -> list[str]:
        if any(len(ticker) > 12 or len(ticker.strip()) < 1 for ticker in value):
            raise ValueError("each ticker must be 1-12 characters")
        return value


class WeeklyTailRiskReport(BaseModel):
    summary: str = Field(description="Two-sentence overview of the week's dominant unpriced risks")
    risks: list[TailRisk] = Field(
        min_length=REQUIRED_RISKS,
        max_length=REQUIRED_RISKS,
        description="Exactly five distinct tail risks, ordered by importance",
    )


def _parse_ts(value: Any) -> datetime:
    """Parse an ISO timestamp into an aware UTC datetime (min on failure)."""
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return datetime.min.replace(tzinfo=UTC)


def _meta_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except ValueError:
            return {}
    return {}


def build_newsletter_context(
    snapshots: list[dict[str, Any]],
    *,
    max_newsletters: int = MAX_NEWSLETTERS,
    char_cap: int = NEWSLETTER_CHAR_CAP,
    max_context_chars: int = MAX_NEWSLETTER_CONTEXT_CHARS,
) -> tuple[str, dict[str, Any]]:
    """Render the week's issues chronologically (max 60), so mid-week risk items survive."""
    selected = sorted(snapshots, key=lambda r: _parse_ts(r.get("date")), reverse=True)[:max_newsletters]
    selected = sorted(selected, key=lambda r: _parse_ts(r.get("date")))
    blocks: list[str] = []
    truncated = 0
    for row in selected:
        content = str(row.get("content") or "").strip()
        if len(content) > char_cap:
            truncated += 1
        blocks.append(
            f"=== NEWSLETTER: {str(row.get('sender') or 'Unknown')[:NEWSLETTER_SENDER_CHARS]} ===\n"
            f"Date: {str(row.get('date') or 'Unknown')[:NEWSLETTER_DATE_CHARS]}\n"
            f"Subject: {str(row.get('subject') or 'No subject')[:NEWSLETTER_SUBJECT_CHARS]}\n"
            f"{content[:char_cap]}"
        )

    def _joined_len(items: list[str]) -> int:
        return sum(len(item) for item in items) + 2 * max(0, len(items) - 1)

    dropped = 0
    while blocks and _joined_len(blocks) > max_context_chars and len(blocks) > 1:
        blocks.pop(0)
        dropped += 1
    text = "\n\n".join(blocks)
    if len(text) > max_context_chars:
        text = text[:max_context_chars]
    stats = {
        "newsletters_considered": len(snapshots),
        "newsletters_selected": len(blocks),
        "newsletters_truncated": truncated,
        "newsletters_dropped_for_budget": dropped,
    }
    return text, stats


def _parse_tickers(value: Any) -> list[str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    if isinstance(value, list):
        return [str(ticker).strip() for ticker in value if str(ticker).strip()]
    return []


def build_wire_context(
    items: list[dict[str, Any]],
    *,
    max_items: int = MAX_WIRE_ITEMS,
    max_chars: int = MAX_WIRE_CONTEXT_CHARS,
) -> tuple[str, dict[str, Any]]:
    """Render recent market-moving wire items as compact, budget-capped one-liners."""
    ordered = sorted(items, key=lambda r: _parse_ts(r.get("event_timestamp")), reverse=True)[:max_items]
    lines: list[str] = []
    total_chars = 0
    for item in ordered:
        parts = [
            str(item.get("event_timestamp") or "")[:40],
            str(item.get("source") or "wire")[:WIRE_SOURCE_CHARS],
            str(item.get("headline") or "").strip()[:WIRE_HEADLINE_CHARS],
        ]
        summary = str(item.get("summary") or "").strip()
        if summary:
            parts.append(summary[:WIRE_SUMMARY_CHARS])
        tickers = _parse_tickers(item.get("tickers"))
        if tickers:
            ticker_text = ",".join(tickers[:6])[:WIRE_TICKERS_CHARS]
            parts.append("tickers=" + ticker_text)
        line = "- " + " | ".join(parts)
        if total_chars + len(line) > max_chars:
            if not lines:
                line = line[:max_chars]
                lines.append(line)
                total_chars = len(line)
            break
        lines.append(line)
        total_chars += len(line) + 1
    return "\n".join(lines), {"wire_items": len(lines)}


def build_weekly_context(
    newsletters: list[dict[str, Any]],
    wire: list[dict[str, Any]],
) -> tuple[str, dict[str, Any]]:
    newsletter_text, newsletter_stats = build_newsletter_context(newsletters)
    wire_text, wire_stats = build_wire_context(wire)
    context = "\n\n".join(
        [
            "=== LAST WEEK: NEWSLETTER EXCERPTS ===",
            newsletter_text or "(no newsletters available)",
            "=== LAST WEEK: MARKET-MOVING WIRE HEADLINES ===",
            wire_text or "(no wire items available)",
        ]
    )
    return context, {**newsletter_stats, **wire_stats, "context_chars": len(context)}


def fetch_weekly_inputs(
    db: Any,
    *,
    end_time: datetime,
    lookback_days: int = LOOKBACK_DAYS,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch the week's newsletter snapshots and MARKET_MOVING wire rows."""
    cutoff = (end_time - timedelta(days=lookback_days)).isoformat()
    end_iso = end_time.isoformat()
    newsletters: list[dict[str, Any]] = []
    wire: list[dict[str, Any]] = []
    try:
        response = (
            db.table("newsletter_snapshots")
            .select("date,sender,subject,content")
            .gte("date", cutoff)
            .lte("date", end_iso)
            .order("date", desc=True)
            .limit(200)
            .execute()
        )
        newsletters = response.data or []
    except Exception:
        logger.exception("Failed to fetch newsletter_snapshots for weekly tail risks")
        raise
    try:
        response = (
            db.table("intraday_market_news")
            .select("event_timestamp,source,headline,summary,tickers")
            .eq("jev_choice", "MARKET_MOVING")
            .gte("event_timestamp", cutoff)
            .lte("event_timestamp", end_iso)
            .order("event_timestamp", desc=True)
            .limit(MAX_WIRE_ITEMS)
            .execute()
        )
        wire = response.data or []
    except Exception:
        logger.exception("Failed to fetch intraday_market_news for weekly tail risks")
        raise
    return newsletters, wire


def _latest_sunday(moment: datetime) -> str:
    """Return the Sunday (UTC) anchoring the run week; Monday catch-ups reuse it."""
    days_since_sunday = (moment.weekday() + 1) % 7
    return (moment - timedelta(days=days_since_sunday)).date().isoformat()


def _existing_week_rows(db: Any, week_of: str, now: datetime) -> list[dict[str, Any]]:
    cutoff = (now - timedelta(days=10)).isoformat()
    response = (
        db.table("memories")
        .select("id,metadata")
        .eq("memory_type", "TAIL_RISK")
        .gte("created_at", cutoff)
        .order("created_at", desc=True)
        .limit(100)
        .execute()
    )
    return [row for row in (response.data or []) if _meta_dict(row.get("metadata")).get("week_of") == week_of]


def _delete_memories(db: Any, memory_ids: list[str]) -> None:
    if memory_ids:
        db.table("memories").delete().in_("id", memory_ids).execute()


def format_tail_risk_content(risk: TailRisk, week_of: str) -> str:
    tickers = ", ".join(risk.tickers) or "N/A"
    triggers = "; ".join(risk.triggers) or "N/A"
    return (
        f"[TAIL RISK | week_of={week_of}] {risk.title} — {risk.probability_pct}% probability "
        f"within {risk.horizon_days} days.\n"
        f"Market impact: {risk.market_impact}\n"
        f"Thesis: {risk.thesis}\n"
        f"Leading triggers: {triggers}\n"
        f"Expression tickers: {tickers}"
    )


async def generate_tail_risks(
    context: str,
    *,
    client: Any | None = None,
    model: str | None = None,
) -> WeeklyTailRiskReport:
    """Ask the OpenAI model for five probability-weighted tail risks."""
    raw_client: AsyncOpenAI | None = None
    try:
        if client is None:
            raw_client = AsyncOpenAI(api_key=config.OPENAI_API_KEY, timeout=300.0)
            client = instructor.from_openai(raw_client, mode=instructor.Mode.JSON)
        target_model = model or config.OPENAI_MODEL
        messages = [
            {
                "role": "system",
                "content": (
                    "You are Benchify's macro-geopolitical tail-risk analyst. Your job is to name market-moving "
                    "scenarios that the consensus is not yet pricing. Use ONLY facts in the supplied weekly context; "
                    "name the source and date when citing evidence. Do not repeat scheduled earnings or CPI-style "
                    "events as tail risks. Cover a mix of geopolitics/military, sanctions/policy, supply-chain or "
                    "commodity shock, credit/liquidity, and technology/regulatory risk. Calibrate probabilities "
                    "honestly for the stated horizon (material market-moving occurrence including partial escalation)."
                ),
            },
            {
                "role": "user",
                "content": (
                    "Produce EXACTLY FIVE distinct tail risks for US equities over the next 30 days based on this "
                    "week's newsletters and market-moving wire headlines.\n"
                    "For each risk: title; probability_pct (1-100); horizon_days (7-30); one-line market_impact; "
                    "thesis (<=90 words, causal chain from cited facts to market impact); 2-5 observable triggers; "
                    "up to 6 US-listed tickers for expression/hedge. Order risks by probability x impact. "
                    "Prefer under-priced, slow-building scenarios over headlines already in the wire.\n\n"
                    f"{context}"
                ),
            },
        ]
        # JSON mode (no function tools) lets gpt-6-luna use active reasoning without the tools conflict.
        kwargs: dict[str, Any] = {"reasoning_effort": "medium"} if "luna" in target_model.lower() else {}
        return await client.chat.completions.create(
            model=target_model,
            response_model=WeeklyTailRiskReport,
            messages=messages,
            max_retries=2,
            **kwargs,
        )
    finally:
        if raw_client is not None:
            await raw_client.close()


async def run_weekly_tail_risks(
    *,
    dry_run: bool = False,
    now: datetime | None = None,
    days: int = LOOKBACK_DAYS,
    db: Any | None = None,
    client: Any | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Generate and store this week's tail risks. Idempotent per week."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    week_of = _latest_sunday(now)
    db = db or get_db_client()
    target_model = model or config.OPENAI_MODEL

    existing_rows: list[dict[str, Any]] = []
    if not dry_run:
        existing_rows = _existing_week_rows(db, week_of, now)
        if len(existing_rows) == REQUIRED_RISKS:
            return {"status": "skipped", "reason": "already_generated", "week_of": week_of}

    newsletters, wire = fetch_weekly_inputs(db, end_time=now, lookback_days=days)
    if not newsletters and not wire:
        return {"status": "skipped", "reason": "no_context", "week_of": week_of}

    context, stats = build_weekly_context(newsletters, wire)
    report = await generate_tail_risks(context, client=client, model=target_model)

    if not dry_run:
        # Re-check after the model call to narrow the manual-vs-workflow race window.
        existing_rows = _existing_week_rows(db, week_of, now)
        if len(existing_rows) == REQUIRED_RISKS:
            logger.info("Skipping tail-risk write for %s: another run completed it", week_of)
            return {"status": "skipped", "reason": "already_generated", "week_of": week_of}
        if existing_rows:
            existing_ids = [str(row["id"]) for row in existing_rows if row.get("id")]
            logger.warning("Replacing %d incomplete tail-risk memories for %s", len(existing_ids), week_of)
            _delete_memories(db, existing_ids)
            remaining = _existing_week_rows(db, week_of, now)
            if remaining:
                raise RuntimeError(f"Incomplete tail-risk cleanup for {week_of}: {len(remaining)} rows remain")

    memory_ids: list[str] = []
    if not dry_run:
        for risk in report.risks:
            memory_id = add_memory(
                content=format_tail_risk_content(risk, week_of),
                metadata={
                    "source": "weekly_tail_risk",
                    "week_of": week_of,
                    "probability_pct": risk.probability_pct,
                    "horizon_days": risk.horizon_days,
                    "tickers": risk.tickers,
                    "triggers": risk.triggers,
                    "model": target_model,
                    "generated_at": now.isoformat(),
                },
                memory_type="TAIL_RISK",
                importance_score=TAIL_RISK_IMPORTANCE,
            )
            if memory_id:
                memory_ids.append(memory_id)
            else:
                logger.warning("Failed to store tail-risk memory: %s", risk.title)

    status = "dry-run"
    if not dry_run:
        status = "ok" if len(memory_ids) == REQUIRED_RISKS else "partial"
    return {
        "status": status,
        "week_of": week_of,
        "risks": len(report.risks),
        "memory_ids": memory_ids,
        "context": stats,
        "report": report.model_dump(),
    }
