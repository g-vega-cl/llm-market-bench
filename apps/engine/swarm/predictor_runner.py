"""Pre-market prediction runner for the 10 Phase 2 Auto-Go Research Swarm predictor slots.

Covers:
- 4 daily SPY predictors (`daily_spy`)
- 2 daily TLT bond predictors (`daily_tlt`)
- 2 daily 3-up / 3-down stock pickers (`daily_picks`)
- 2 weekly GICS sector predictors (`weekly_sector`, Mondays or `--force`)

Persists isolated predictions to `public.swarm_predictions` and telemetry to
`public.swarm_turns` without writing to `daily_predictions`, `daily_stock_baskets`,
or `sector_predictions`.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field, field_validator

from core.config import AUTO_GO_MODEL, logger
from core.db import get_db_client
from core.llm.clients import close_client, get_auto_go_client
from core.macro_tracker import get_global_macro_context
from core.time_utils import EASTERN_TZ
from execution.market_data import MarketDataManager
from swarm.prompt_store import (
    SWARM_PREDICTOR_PROMPT_NAME,
    get_active_swarm_variant,
    save_swarm_variant,
)
from swarm.roster import (
    PREDICTOR_SWARM_LANES,
    SwarmLane,
    SwarmSlotSpec,
    compose_lane_prompt,
    get_roster_for_lanes,
    sync_roster_to_db,
)
from swarm.roster_phase2 import SWARM_SECTOR_ETFS
from swarm.runner import _load_recent_news_chunks
from trading.market_calendar import get_market_calendar

SWARM_PREDICTOR_PURPOSE = "swarm-predictor"
DEFAULT_PICKER_CANDIDATES: tuple[str, ...] = (
    "NVDA",
    "TSM",
    "AAPL",
    "MSFT",
    "AMZN",
    "GOOGL",
    "META",
    "TSLA",
    "AVGO",
    "JPM",
    "XLF",
    "WMT",
    "LLY",
    "UNH",
    "XOM",
    "AMD",
    "NFLX",
    "COST",
)


class DirectionalPredictionSchema(BaseModel):
    direction: str = Field(..., description="'UP', 'DOWN', or 'HOLD'")
    confidence: float = Field(default=55.0, ge=0.0, le=100.0)
    expected_return_pct: float = Field(default=0.0, ge=-15.0, le=15.0)
    reasoning: str = Field(..., min_length=10)

    @field_validator("direction", mode="before")
    @classmethod
    def _clean_dir(cls, value: Any) -> str:
        clean = str(value or "HOLD").strip().upper()
        return clean if clean in ("UP", "DOWN", "HOLD") else "HOLD"


class StockPickerPredictionSchema(BaseModel):
    up_tickers: list[str] = Field(..., min_length=1, max_length=3)
    down_tickers: list[str] = Field(..., min_length=1, max_length=3)
    confidence: float = Field(default=60.0, ge=0.0, le=100.0)
    reasoning: str = Field(..., min_length=10)


class SectorPredictionSchema(BaseModel):
    best_sector: str = Field(..., description="Best GICS sector ETF from allowed list")
    worst_sector: str = Field(..., description="Worst GICS sector ETF from allowed list")
    confidence: float = Field(default=60.0, ge=0.0, le=100.0)
    reasoning: str = Field(..., min_length=10)


def _normalize_tickers(raw: list[str], allowed: set[str], *, limit: int = 3) -> list[str]:
    seen: list[str] = []
    for item in raw:
        sym = str(item or "").strip().upper()
        if sym in allowed and sym not in seen:
            seen.append(sym)
        if len(seen) >= limit:
            break
    return seen


def _validate_picks_payload(
    parsed: StockPickerPredictionSchema,
    allowed_candidates: tuple[str, ...],
) -> tuple[list[str], list[str]]:
    allowed = set(allowed_candidates)
    up = _normalize_tickers(parsed.up_tickers, allowed, limit=3)
    down = [t for t in _normalize_tickers(parsed.down_tickers, allowed, limit=6) if t not in up][:3]
    return up, down


def _validate_sector_pair(parsed: SectorPredictionSchema) -> tuple[str, str]:
    allowed = set(SWARM_SECTOR_ETFS)
    best = str(parsed.best_sector or "").strip().upper()
    worst = str(parsed.worst_sector or "").strip().upper()
    if best not in allowed:
        best = SWARM_SECTOR_ETFS[0]
    if worst not in allowed or worst == best:
        worst = next(etf for etf in reversed(SWARM_SECTOR_ETFS) if etf != best)
    return best, worst


async def resolve_predictor_prompt(slot: SwarmSlotSpec, *, dry_run: bool = False) -> tuple[str, str]:
    """Load or seed the isolated `SWARM_PREDICTOR_PROMPT` for a predictor slot."""
    variant = await get_active_swarm_variant(track_id=slot.owner_id, prompt_name=SWARM_PREDICTOR_PROMPT_NAME)
    if variant and variant.get("prompt_content"):
        return str(variant["prompt_content"]), str(variant.get("variant_tag") or "")

    seed_prompt = compose_lane_prompt(slot, slot.seed_strategy, slot.seed_blocks)
    if dry_run:
        return seed_prompt, f"{slot.owner_id}-seed-dryrun"

    today = datetime.now(EASTERN_TZ).date()
    tag = await save_swarm_variant(
        track_id=slot.owner_id,
        prompt_content=seed_prompt,
        week_start=today,
        week_end=today + timedelta(days=28),
        prompt_name=SWARM_PREDICTOR_PROMPT_NAME,
        metrics={"score": 0.0},
        change_description=f"Seed predictor baseline ({slot.archetype})",
        experiment_type="baseline",
        research_output={
            "selected_prompt_blocks": list(slot.seed_blocks),
            "charter": slot.charter,
            "lane": slot.lane.value,
        },
    )
    return seed_prompt, tag


async def _call_predictor_llm(
    system_prompt: str,
    user_prompt: str,
    response_model: type[BaseModel],
) -> Any:
    client = None
    try:
        client = get_auto_go_client(purpose=SWARM_PREDICTOR_PURPOSE)
        return await client.chat.completions.create(
            model=AUTO_GO_MODEL,
            response_model=response_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_retries=2,
        )
    finally:
        await close_client(client, "auto_go")


def _build_predictor_context_text(
    slot: SwarmSlotSpec,
    *,
    target_date: date,
    macro_context: str,
    news_digest: str,
    quote_lines: str,
    candidates: tuple[str, ...],
) -> str:
    base = (
        f"Target Date: {target_date.isoformat()} | Slot: {slot.display_name} ({slot.lane.value})\n"
        f"Macro Context:\n{macro_context}\n\n"
        f"Reference Quotes:\n{quote_lines}\n\n"
        f"Recent News Digest:\n{news_digest}\n"
    )
    if slot.lane == SwarmLane.DAILY_SPY:
        return base + "\nPredict SPY open-to-close direction (UP, DOWN, or HOLD) with confidence 0-100."
    if slot.lane == SwarmLane.DAILY_TLT:
        return base + "\nPredict TLT 20+ Year Treasury ETF open-to-close direction (UP, DOWN, or HOLD)."
    if slot.lane == SwarmLane.DAILY_PICKS:
        return (
            base
            + f"\nCandidate Universe: {', '.join(candidates)}\n"
            + "Return 3 distinct up_tickers (long) and 3 distinct down_tickers (short) from the candidate list."
        )
    return (
        base
        + f"\nAllowed Sector ETFs: {', '.join(SWARM_SECTOR_ETFS)}\n"
        + "Pick 1 best_sector (long) and 1 distinct worst_sector (short) for the trading week."
    )


async def _predict_single_slot(
    slot: SwarmSlotSpec,
    *,
    sb_client: Any,
    portfolio_id: str | None,
    epoch_number: int,
    target_date: date,
    macro_context: str,
    news_digest: str,
    quote_lines: str,
    candidates: tuple[str, ...],
    dry_run: bool,
) -> dict[str, Any]:
    system_prompt, variant_tag = await resolve_predictor_prompt(slot, dry_run=dry_run)
    user_prompt = _build_predictor_context_text(
        slot,
        target_date=target_date,
        macro_context=macro_context,
        news_digest=news_digest,
        quote_lines=quote_lines,
        candidates=candidates,
    )

    try:
        if slot.lane in (SwarmLane.DAILY_SPY, SwarmLane.DAILY_TLT):
            parsed = await _call_predictor_llm(system_prompt, user_prompt, DirectionalPredictionSchema)
            ticker = "SPY" if slot.lane == SwarmLane.DAILY_SPY else "TLT"
            direction = parsed.direction
            confidence = float(parsed.confidence)
            payload = {
                "expected_return_pct": float(parsed.expected_return_pct),
                "reasoning": parsed.reasoning[:800],
            }
            summary = f"{ticker} {direction} (conf {confidence:.0f}%): {parsed.reasoning[:160]}"
        elif slot.lane == SwarmLane.DAILY_PICKS:
            parsed = await _call_predictor_llm(system_prompt, user_prompt, StockPickerPredictionSchema)
            up, down = _validate_picks_payload(parsed, candidates)
            ticker = "BASKET"
            direction = "LONG_SHORT" if (up or down) else "HOLD"
            confidence = float(parsed.confidence)
            payload = {"up_tickers": up, "down_tickers": down, "reasoning": parsed.reasoning[:800]}
            summary = f"3U/3D UP={','.join(up)} DOWN={','.join(down)}"
        else:
            parsed = await _call_predictor_llm(system_prompt, user_prompt, SectorPredictionSchema)
            best, worst = _validate_sector_pair(parsed)
            ticker = best
            direction = "LONG_SHORT"
            confidence = float(parsed.confidence)
            payload = {"best_sector": best, "worst_sector": worst, "reasoning": parsed.reasoning[:800]}
            summary = f"Sector pair LONG {best} / SHORT {worst} (conf {confidence:.0f}%)"

        pred_status = "flat" if direction == "HOLD" else "pending"
        pred_row = {
            "owner_id": slot.owner_id,
            "portfolio_id": portfolio_id,
            "lane": slot.lane.value,
            "epoch_number": epoch_number,
            "target_date": target_date.isoformat(),
            "ticker": ticker,
            "direction": direction,
            "confidence": round(confidence, 2),
            "payload_json": payload,
            "prompt_variant_tag": variant_tag,
            "status": pred_status,
            "error_message": None,
        }
        if not dry_run:
            sb_client.table("swarm_predictions").upsert(pred_row, on_conflict="owner_id,target_date").execute()
            sb_client.table("swarm_turns").insert(
                {
                    "owner_id": slot.owner_id,
                    "portfolio_id": portfolio_id,
                    "epoch_number": epoch_number,
                    "lane": slot.lane.value,
                    "session_date": target_date.isoformat(),
                    "prompt_variant_tag": variant_tag,
                    "status": "flat" if direction == "HOLD" else "ok",
                    "decisions_count": 1,
                    "trades_executed": 0,
                    "tool_calls_count": 0,
                    "tool_failures_count": 0,
                    "decisions_json": [{"ticker": ticker, "direction": direction, "confidence": confidence, **payload}],
                    "summary": summary[:1000],
                }
            ).execute()
            sb_client.table("swarm_slots").update(
                {"active_variant_tag": variant_tag, "updated_at": datetime.now(UTC).isoformat()}
            ).eq("owner_id", slot.owner_id).execute()

        return {
            "owner_id": slot.owner_id,
            "lane": slot.lane.value,
            "ticker": ticker,
            "direction": direction,
            "confidence": confidence,
            "status": pred_status,
            "variant_tag": variant_tag,
        }
    except Exception as exc:
        logger.exception("Swarm predictor failed for %s", slot.owner_id)
        if not dry_run:
            sb_client.table("swarm_turns").insert(
                {
                    "owner_id": slot.owner_id,
                    "portfolio_id": portfolio_id,
                    "epoch_number": epoch_number,
                    "lane": slot.lane.value,
                    "session_date": target_date.isoformat(),
                    "prompt_variant_tag": variant_tag,
                    "status": "error",
                    "decisions_count": 0,
                    "trades_executed": 0,
                    "tool_calls_count": 0,
                    "tool_failures_count": 0,
                    "decisions_json": [],
                    "summary": "Predictor call failed",
                    "error_message": str(exc)[:1000],
                }
            ).execute()
        return {"owner_id": slot.owner_id, "lane": slot.lane.value, "status": "error", "error": str(exc)}


def _is_trading_day(day: date) -> bool:
    return get_market_calendar().session_for(day) is not None


def _is_first_trading_day_of_week(day: date) -> bool:
    if not _is_trading_day(day):
        return False
    return all(not _is_trading_day(day - timedelta(days=offset)) for offset in range(1, day.weekday() + 1))


async def run_swarm_predictions(
    *,
    target_date: date | None = None,
    include_weekly: bool | None = None,
    owner_filter: str | None = None,
    dry_run: bool = False,
    force: bool = False,
    max_concurrency: int = 4,
) -> list[dict[str, Any]]:
    """Run pre-market `auto-go` predictions for all active Phase 2 predictor slots."""
    sb = get_db_client()
    t_date = target_date or datetime.now(EASTERN_TZ).date()
    if not force and not _is_trading_day(t_date):
        logger.info("Skipping swarm-predict on non-trading day %s", t_date.isoformat())
        return []
    run_weekly = _is_first_trading_day_of_week(t_date) if include_weekly is None else include_weekly

    slots = [
        s
        for s in get_roster_for_lanes(PREDICTOR_SWARM_LANES)
        if (run_weekly or s.lane != SwarmLane.WEEKLY_SECTOR) and (not owner_filter or s.owner_id == owner_filter)
    ]
    if not slots:
        return []

    pids: dict[str, str] = {}
    if not dry_run:
        pids = await sync_roster_to_db(sb, tuple(slots), as_of=t_date)

    slot_rows = getattr(sb.table("swarm_slots").select("owner_id, portfolio_id, epoch_number").execute(), "data", None)
    meta_by_owner = {str(r["owner_id"]): r for r in (slot_rows or [])}

    market_data = MarketDataManager()
    macro_context = await get_global_macro_context(market_data)
    chunks = _load_recent_news_chunks(sb, limit=6)
    news_digest = "\n".join(f"- {c['subject']}: {c['content'][:280]}" for c in chunks) or "- No recent newsletter."

    ref_tickers = list(dict.fromkeys(("SPY", "TLT", *SWARM_SECTOR_ETFS, *DEFAULT_PICKER_CANDIDATES)))
    quotes = await market_data.get_quotes(ref_tickers)
    quote_lines = "\n".join(
        f"  {sym}: ${quotes[sym].price:.2f}"
        for sym in ref_tickers
        if sym in quotes and quotes[sym] and quotes[sym].exists and quotes[sym].price > 0
    )

    sem = asyncio.Semaphore(max(1, max_concurrency))

    async def _bounded(slot: SwarmSlotSpec) -> dict[str, Any]:
        async with sem:
            row = meta_by_owner.get(slot.owner_id) or {}
            pid = pids.get(slot.owner_id) or (str(row["portfolio_id"]) if row.get("portfolio_id") else None)
            epoch_num = int(row.get("epoch_number") or 1)
            return await _predict_single_slot(
                slot,
                sb_client=sb,
                portfolio_id=pid,
                epoch_number=epoch_num,
                target_date=t_date,
                macro_context=macro_context,
                news_digest=news_digest,
                quote_lines=quote_lines,
                candidates=DEFAULT_PICKER_CANDIDATES,
                dry_run=dry_run,
            )

    return list(await asyncio.gather(*(_bounded(s) for s in slots)))
