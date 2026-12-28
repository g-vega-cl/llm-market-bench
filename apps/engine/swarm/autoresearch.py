"""Weekly safety checks and staggered 30-day survivor/mutate/cull autoresearch for the swarm."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator

from audit.strategy_trust import _fetch_spy_closes, compute_max_drawdown_pct
from autoresearch.prompt_blocks import AVAILABLE_PROMPT_BLOCKS
from autoresearch.prompt_store import get_active_variant
from core.config import AUTO_GO_MODEL
from core.db import get_db_client
from core.llm.clients import close_client, get_auto_go_client
from core.time_utils import EASTERN_TZ
from swarm.prompt_store import (
    get_active_swarm_variant,
    prompt_name_for_lane,
    revert_swarm_to_baseline,
    save_swarm_variant,
)
from swarm.roster import (
    ALL_SWARM_ROSTER,
    SwarmLane,
    SwarmLifecycleState,
    SwarmRole,
    SwarmSlotSpec,
    active_stagger_batch,
    compose_lane_prompt,
    get_slot_spec,
    sync_roster_to_db,
)

SWARM_AUTORESEARCH_PURPOSE = "swarm-autoresearch"
SAFETY_MIN_WEEKLY_TURNS = 2
SAFETY_MIN_SLOT_AGE_DAYS = 7
SAFETY_MAX_TOOL_FAILURE_RATE = 0.40
SAFETY_MAX_WEEKLY_DD_PCT = 8.0
MONTHLY_MIN_ELAPSED_DAYS = 28
CONSECUTIVE_NEG_CYCLES_CULL = 2


class SafetyStatus(StrEnum):
    HEALTHY = "healthy"
    DEAD = "dead"
    TOOL_ERROR_SPIKE = "tool_error_spike"
    SEVERE_DRAWDOWN = "severe_drawdown"


class MonthlyAction(StrEnum):
    SYNC_MIRROR = "sync_mirror"
    SKIP_MATURING = "skip_maturing"
    FREEZE_SURVIVOR = "freeze_survivor"
    MUTATE = "mutate"
    CULL_AND_RESPAWN = "cull_and_respawn"


@dataclass(frozen=True)
class SafetyEvaluation:
    status: SafetyStatus
    reason: str
    turns_count: int
    tool_failure_rate: float
    drawdown_pct: float


@dataclass(frozen=True)
class MonthlyCandidate:
    owner_id: str
    role: SwarmRole
    excess_return_pct: float
    score_z: float
    consecutive_neg_cycles: int
    elapsed_days: int
    lifecycle_state: str = SwarmLifecycleState.ACTIVE.value


class SwarmPromptMutation(BaseModel):
    """Structured prompt mutation returned by the auto-go swarm meta-researcher."""

    new_strategy: str = Field(..., min_length=40, description="Updated strategy rules inside the frozen charter.")
    selected_prompt_blocks: list[str] = Field(default_factory=list, description="Up to 3 valid modular block keys.")
    change_description: str = Field(..., min_length=10, description="One-sentence summary of the prompt change.")
    experiment_type: str = Field(default="incremental", description="'incremental' or 'radical'.")
    research_insight: str = Field(..., min_length=10, description="Concise empirical takeaway from this 30-day cycle.")

    @field_validator("experiment_type", mode="before")
    @classmethod
    def _normalize_experiment_type(cls, value: Any) -> str:
        clean = str(value or "incremental").strip().lower()
        return clean if clean in ("incremental", "radical") else "incremental"


def evaluate_weekly_safety(
    turns_7d: list[dict[str, Any]],
    equities_7d: list[float],
    *,
    min_turns: int = SAFETY_MIN_WEEKLY_TURNS,
    max_tool_failure_rate: float = SAFETY_MAX_TOOL_FAILURE_RATE,
    max_dd_pct: float = SAFETY_MAX_WEEKLY_DD_PCT,
) -> SafetyEvaluation:
    """Evaluate a slot's trailing 7-day health without touching healthy prompts."""
    ok_turns = [t for t in turns_7d if str(t.get("status") or "") in ("ok", "flat")]
    turns_count = len(ok_turns)
    total_tool_calls = sum(int(t.get("tool_calls_count") or 0) for t in turns_7d)
    total_tool_failures = sum(int(t.get("tool_failures_count") or 0) for t in turns_7d)
    tool_failure_rate = (total_tool_failures / total_tool_calls) if total_tool_calls > 0 else 0.0
    dd_pct = compute_max_drawdown_pct(equities_7d)

    if turns_count < min_turns:
        return SafetyEvaluation(
            status=SafetyStatus.DEAD,
            reason=f"Only {turns_count} healthy turns in 7d (floor {min_turns})",
            turns_count=turns_count,
            tool_failure_rate=round(tool_failure_rate, 4),
            drawdown_pct=dd_pct,
        )
    if total_tool_calls >= 3 and tool_failure_rate > max_tool_failure_rate:
        return SafetyEvaluation(
            status=SafetyStatus.TOOL_ERROR_SPIKE,
            reason=f"Tool failure rate {tool_failure_rate:.0%} exceeds {max_tool_failure_rate:.0%}",
            turns_count=turns_count,
            tool_failure_rate=round(tool_failure_rate, 4),
            drawdown_pct=dd_pct,
        )
    if dd_pct > max_dd_pct:
        return SafetyEvaluation(
            status=SafetyStatus.SEVERE_DRAWDOWN,
            reason=f"Weekly drawdown {dd_pct:.2f}% exceeds {max_dd_pct:.1f}%",
            turns_count=turns_count,
            tool_failure_rate=round(tool_failure_rate, 4),
            drawdown_pct=dd_pct,
        )
    return SafetyEvaluation(
        status=SafetyStatus.HEALTHY,
        reason="Healthy trailing 7d window",
        turns_count=turns_count,
        tool_failure_rate=round(tool_failure_rate, 4),
        drawdown_pct=dd_pct,
    )


def compute_cycle_z_score(equities: list[float], spy_return_pct: float) -> tuple[float, float]:
    """Compute `(excess_return_pct, risk_adjusted_z)` over a 30-day equity curve."""
    clean = [float(v) for v in equities if v is not None and math.isfinite(float(v)) and float(v) > 0]
    if len(clean) < 2:
        return 0.0, 0.0
    port_ret_pct = ((clean[-1] / clean[0]) - 1.0) * 100.0
    excess_pct = port_ret_pct - spy_return_pct
    dd_pct = compute_max_drawdown_pct(clean)
    daily_rets = [(clean[i] / clean[i - 1]) - 1.0 for i in range(1, len(clean))]
    mean_r = sum(daily_rets) / len(daily_rets)
    var = sum((r - mean_r) ** 2 for r in daily_rets) / max(1, len(daily_rets) - 1)
    ann_vol_pct = math.sqrt(var) * math.sqrt(252.0) * 100.0
    monthly_eff_vol = max(ann_vol_pct, 10.0) / math.sqrt(12.0)
    net_excess = excess_pct - (dd_pct * 0.3)
    z_score = net_excess / monthly_eff_vol if monthly_eff_vol > 0 else 0.0
    return round(excess_pct, 4), round(z_score, 4)


def classify_monthly_batch(
    candidates: list[MonthlyCandidate],
    *,
    min_elapsed_days: int = MONTHLY_MIN_ELAPSED_DAYS,
    force_mature: bool = False,
) -> dict[str, MonthlyAction]:
    """Assign each slot in a monthly stagger batch its deterministic lifecycle action."""
    actions: dict[str, MonthlyAction] = {}
    mature_exp: list[MonthlyCandidate] = []

    for c in candidates:
        if c.role == SwarmRole.MIRROR:
            actions[c.owner_id] = MonthlyAction.SYNC_MIRROR
            continue
        if not force_mature and c.elapsed_days < min_elapsed_days:
            actions[c.owner_id] = MonthlyAction.SKIP_MATURING
            continue
        mature_exp.append(c)

    if not mature_exp:
        return actions

    ranked = sorted(mature_exp, key=lambda item: (-item.score_z, -item.excess_return_pct, item.owner_id))
    n = len(ranked)
    top_count = max(1, round(n * 0.25))
    bottom_count = max(1, round(n * 0.25))

    top_ids = {c.owner_id for c in ranked[:top_count] if c.excess_return_pct > 0}
    bottom_ids = {c.owner_id for c in ranked[-bottom_count:] if c.owner_id not in top_ids}

    for c in ranked:
        if c.owner_id in top_ids:
            actions[c.owner_id] = MonthlyAction.FREEZE_SURVIVOR
        elif c.owner_id in bottom_ids or c.consecutive_neg_cycles >= CONSECUTIVE_NEG_CYCLES_CULL:
            actions[c.owner_id] = MonthlyAction.CULL_AND_RESPAWN
        else:
            actions[c.owner_id] = MonthlyAction.MUTATE

    return actions


async def _generate_swarm_mutation(
    slot: SwarmSlotSpec,
    *,
    current_strategy: str,
    excess_pct: float,
    z_score: float,
    turns_summary: str,
    respawn: bool,
) -> SwarmPromptMutation:
    """Invoke `auto-go` (`X-Purpose: swarm-autoresearch`) to mutate or respawn a slot's strategy."""
    valid_blocks = ", ".join(sorted(AVAILABLE_PROMPT_BLOCKS.keys()))
    mode_note = (
        "RESPAWN MODE: This slot was culled after weak performance. Write a fresh strategy from scratch "
        "that stays strictly faithful to the frozen mandate charter below."
        if respawn
        else "INCREMENTAL MUTATION: Refine the strategy to improve risk-adjusted excess vs SPY while "
        "strictly obeying the frozen mandate charter below."
    )
    prompt = (
        f"{mode_note}\n\n"
        f"Slot: {slot.owner_id} ({slot.display_name})\n"
        f"Frozen Mandate Charter: {slot.charter}\n"
        f"30-Day Excess vs SPY: {excess_pct:+.2f}% | Risk-Adjusted Z-Score: {z_score:+.2f}\n"
        f"Recent Turns Summary:\n{turns_summary}\n\n"
        f"Current Strategy:\n{current_strategy}\n\n"
        f"Allowed Modular Prompt Block Keys (pick 0 to 3): {valid_blocks}\n"
        "Return structured JSON with new_strategy, selected_prompt_blocks, change_description, "
        "experiment_type, and research_insight."
    )

    client = None
    try:
        client = get_auto_go_client(purpose=SWARM_AUTORESEARCH_PURPOSE)
        resp = await client.chat.completions.create(
            model=AUTO_GO_MODEL,
            response_model=SwarmPromptMutation,
            messages=[
                {
                    "role": "system",
                    "content": "You are a quantitative trading prompt researcher optimizing an isolated strategy charter.",
                },
                {"role": "user", "content": prompt},
            ],
            max_retries=2,
        )
        cleaned_blocks = [b for b in resp.selected_prompt_blocks if b in AVAILABLE_PROMPT_BLOCKS][:3]
        resp.selected_prompt_blocks = cleaned_blocks
        return resp
    finally:
        await close_client(client, "auto_go")


def _reset_culled_portfolio_book(
    sb_client: Any,
    portfolio_id: str,
    as_of: date | None = None,
    *,
    owner_id: str | None = None,
) -> None:
    """Reset a culled swarm book to $10,000 cash, close open virtual shorts, and clear open predictions."""
    today_iso = (as_of or datetime.now(EASTERN_TZ).date()).isoformat()
    now_iso = datetime.now(UTC).isoformat()
    sb_client.table("portfolio_positions").delete().eq("portfolio_id", portfolio_id).execute()
    sb_client.table("trades").update(
        {
            "realized_pnl": 0.0,
            "alpaca_note": "CULLED_EPOCH_RESET",
        }
    ).eq("portfolio_id", portfolio_id).eq("signal", "SHORT").is_("realized_pnl", "null").execute()
    if owner_id:
        sb_client.table("swarm_predictions").update(
            {
                "status": "flat",
                "settled_at": now_iso,
            }
        ).eq("owner_id", owner_id).in_("status", ["pending", "entered"]).execute()
    sb_client.table("portfolios").update(
        {
            "cash_balance": 10000.00,
            "sma": 10000.00,
            "total_equity": 10000.00,
            "buying_power": 10000.00,
            "excess_liquidity": 10000.00,
            "maintenance_margin": 0.0,
            "realized": 10000.00,
        }
    ).eq("id", portfolio_id).execute()
    sb_client.table("portfolio_performance").upsert(
        {
            "portfolio_id": portfolio_id,
            "date": today_iso,
            "total_equity": 10000.00,
            "open_equity": 10000.00,
            "cash_balance": 10000.00,
            "buying_power": 10000.00,
            "sma": 10000.00,
        },
        on_conflict="portfolio_id,date",
    ).execute()


def _fetch_spy_return_pct(sb_client: Any, start_iso: str, end_iso: str) -> float:
    """Return SPY close-to-close return percentage between start_iso and end_iso using paginated closes."""
    start_d = date.fromisoformat(start_iso[:10])
    end_d = date.fromisoformat(end_iso[:10])
    spy_closes = _fetch_spy_closes(sb_client)
    window = [px for d, px in sorted(spy_closes.items()) if start_d <= d <= end_d and px > 0]
    if len(window) < 2:
        return 0.0
    return round(((window[-1] / window[0]) - 1.0) * 100.0, 4)


def _load_equity_series(sb_client: Any, portfolio_id: str, since_iso: str) -> list[float]:
    res = (
        sb_client.table("portfolio_performance")
        .select("total_equity, date")
        .eq("portfolio_id", portfolio_id)
        .gte("date", since_iso)
        .order("date", desc=False)
        .execute()
    )
    return [float(r["total_equity"]) for r in (getattr(res, "data", None) or []) if r.get("total_equity")]


def _load_turns(sb_client: Any, owner_id: str, since_iso: str) -> list[dict[str, Any]]:
    res = (
        sb_client.table("swarm_turns")
        .select("status, tool_calls_count, tool_failures_count, trades_executed, summary, created_at")
        .eq("owner_id", owner_id)
        .gte("created_at", since_iso)
        .order("created_at", desc=True)
        .limit(50)
        .execute()
    )
    return list(getattr(res, "data", None) or [])


async def _apply_monthly_exploratory_action(
    sb_client: Any,
    slot: SwarmSlotSpec,
    slot_row: dict[str, Any],
    action: MonthlyAction,
    candidate: MonthlyCandidate,
    turns_30d: list[dict[str, Any]],
    *,
    today: date,
    dry_run: bool,
) -> dict[str, Any]:
    """Execute FREEZE_SURVIVOR, MUTATE, or CULL_AND_RESPAWN for one exploratory slot."""
    now_iso = datetime.now(UTC).isoformat()
    next_neg = 0 if candidate.excess_return_pct > 0 else candidate.consecutive_neg_cycles + 1

    if action == MonthlyAction.FREEZE_SURVIVOR:
        if not dry_run:
            sb_client.table("swarm_slots").update(
                {
                    "lifecycle_state": SwarmLifecycleState.FROZEN_SURVIVOR.value,
                    "consecutive_neg_cycles": 0,
                    "cycle_started_at": today.isoformat(),
                    "last_monthly_review_at": now_iso,
                    "updated_at": now_iso,
                }
            ).eq("owner_id", slot.owner_id).execute()
        return {"owner_id": slot.owner_id, "action": action.value, "z": candidate.score_z}

    if action not in (MonthlyAction.MUTATE, MonthlyAction.CULL_AND_RESPAWN):
        return {"owner_id": slot.owner_id, "action": action.value, "z": candidate.score_z}

    respawn = action == MonthlyAction.CULL_AND_RESPAWN
    p_name = prompt_name_for_lane(slot.lane.value)
    active_var = await get_active_swarm_variant(track_id=slot.owner_id, prompt_name=p_name)
    current_strategy = str((active_var or {}).get("prompt_content") or slot.seed_strategy)
    turns_summary = "\n".join(f"- {t.get('status')}: {t.get('summary') or ''}" for t in turns_30d[:10]) or "No turns."

    if dry_run:
        return {"owner_id": slot.owner_id, "action": action.value, "z": candidate.score_z, "dry_run": True}

    mutation = await _generate_swarm_mutation(
        slot,
        current_strategy=current_strategy,
        excess_pct=candidate.excess_return_pct,
        z_score=candidate.score_z,
        turns_summary=turns_summary,
        respawn=respawn,
    )
    full_prompt = compose_lane_prompt(
        slot,
        mutable_strategy=mutation.new_strategy,
        selected_blocks=mutation.selected_prompt_blocks,
    )
    new_tag = await save_swarm_variant(
        track_id=slot.owner_id,
        prompt_content=full_prompt,
        week_start=today,
        week_end=today + timedelta(days=28),
        prompt_name=p_name,
        metrics={
            "score": candidate.score_z,
            "excess_return_pct": candidate.excess_return_pct,
            "score_z": candidate.score_z,
        },
        change_description=mutation.change_description,
        experiment_type="radical" if respawn else mutation.experiment_type,
        research_output={
            "selected_prompt_blocks": mutation.selected_prompt_blocks,
            "research_insight": mutation.research_insight,
            "charter": slot.charter,
            "lane": slot.lane.value,
            "respawn": respawn,
        },
        parent_tag=None if respawn else (active_var or {}).get("variant_tag"),
    )

    new_epoch = int(slot_row.get("epoch_number") or 1) + (1 if respawn else 0)
    if respawn and slot_row.get("portfolio_id"):
        _reset_culled_portfolio_book(
            sb_client,
            str(slot_row["portfolio_id"]),
            as_of=today,
            owner_id=slot.owner_id,
        )

    slot_update: dict[str, Any] = {
        "lifecycle_state": SwarmLifecycleState.ACTIVE.value,
        "epoch_number": new_epoch,
        "consecutive_neg_cycles": 0 if respawn else next_neg,
        "cycle_started_at": today.isoformat(),
        "last_monthly_review_at": now_iso,
        "active_variant_tag": new_tag,
        "updated_at": now_iso,
    }
    if respawn:
        slot_update["epoch_started_at"] = today.isoformat()

    sb_client.table("swarm_slots").update(slot_update).eq("owner_id", slot.owner_id).execute()
    return {"owner_id": slot.owner_id, "action": action.value, "z": candidate.score_z, "variant_tag": new_tag}


def _slot_age_days(row: dict[str, Any], today: date) -> int:
    raw = str(row.get("epoch_started_at") or row.get("cycle_started_at") or "")[:10]
    if len(raw) != 10:
        return 0
    try:
        return max(0, (today - date.fromisoformat(raw)).days)
    except ValueError:
        return 0


async def _run_slot_safety_pass(
    sb_client: Any,
    slot: SwarmSlotSpec,
    row: dict[str, Any],
    *,
    since_7d: str,
    today: date,
    now_iso: str,
    dry_run: bool,
) -> dict[str, Any]:
    """Run the Sunday weekly safety pass on one slot without mutating healthy or brand-new prompts."""
    pid = str(row.get("portfolio_id") or "")
    p_name = prompt_name_for_lane(slot.lane.value)
    age_days = _slot_age_days(row, today)
    if age_days < SAFETY_MIN_SLOT_AGE_DAYS:
        # Ensure newly provisioned exploratory slots have a seeded baseline prompt without reverting.
        if slot.role == SwarmRole.EXPLORATORY and not dry_run:
            active_var = await get_active_swarm_variant(track_id=slot.owner_id, prompt_name=p_name)
            seeded_tag = str((active_var or {}).get("variant_tag") or "") or None
            if not active_var:
                seed_prompt = compose_lane_prompt(slot, slot.seed_strategy, slot.seed_blocks)
                seeded_tag = await save_swarm_variant(
                    track_id=slot.owner_id,
                    prompt_content=seed_prompt,
                    week_start=today,
                    week_end=today + timedelta(days=28),
                    prompt_name=p_name,
                    metrics={"score": 0.0},
                    change_description=f"Seed archetype baseline ({slot.archetype})",
                    experiment_type="baseline",
                    research_output={
                        "selected_prompt_blocks": list(slot.seed_blocks),
                        "charter": slot.charter,
                        "lane": slot.lane.value,
                    },
                )
            if row:
                sb_client.table("swarm_slots").update(
                    {
                        "active_variant_tag": seeded_tag or row.get("active_variant_tag"),
                        "last_safety_check_at": now_iso,
                        "updated_at": now_iso,
                    }
                ).eq("owner_id", slot.owner_id).execute()
        return {
            "owner_id": slot.owner_id,
            "status": SafetyStatus.HEALTHY.value,
            "reason": f"Grace period ({age_days}d < {SAFETY_MIN_SLOT_AGE_DAYS}d)",
            "reverted_to": None,
        }

    min_turns = 1 if slot.lane == SwarmLane.WEEKLY_SECTOR else SAFETY_MIN_WEEKLY_TURNS
    turns_7d = _load_turns(sb_client, slot.owner_id, since_7d)
    equities_7d = _load_equity_series(sb_client, pid, since_7d) if pid else []
    safety = evaluate_weekly_safety(turns_7d, equities_7d, min_turns=min_turns)

    reverted_tag = None
    if safety.status != SafetyStatus.HEALTHY and slot.role == SwarmRole.EXPLORATORY and not dry_run:
        fallback_prompt = compose_lane_prompt(
            slot,
            mutable_strategy=slot.seed_strategy,
            selected_blocks=slot.seed_blocks,
        )
        reverted_tag = await revert_swarm_to_baseline(
            slot.owner_id,
            fallback_prompt=fallback_prompt,
            charter=slot.charter,
            seed_blocks=slot.seed_blocks,
            prompt_name=p_name,
            as_of=today,
        )
        sb_client.table("swarm_slots").update(
            {
                "lifecycle_state": SwarmLifecycleState.ACTIVE.value,
                "active_variant_tag": reverted_tag or row.get("active_variant_tag"),
                "last_safety_check_at": now_iso,
                "updated_at": now_iso,
            }
        ).eq("owner_id", slot.owner_id).execute()
    elif not dry_run and row:
        sb_client.table("swarm_slots").update({"last_safety_check_at": now_iso}).eq("owner_id", slot.owner_id).execute()

    return {
        "owner_id": slot.owner_id,
        "status": safety.status.value,
        "reason": safety.reason,
        "reverted_to": reverted_tag,
    }


def _build_monthly_candidate(
    sb_client: Any,
    slot: SwarmSlotSpec,
    row: dict[str, Any],
    *,
    since_30d: str,
    spy_30d_pct: float,
    today: date,
) -> tuple[MonthlyCandidate, list[dict[str, Any]]]:
    """Construct a MonthlyCandidate bounded to the current epoch's start date."""
    pid = str(row.get("portfolio_id") or "")
    epoch_start = str(row.get("epoch_started_at") or since_30d)[:10]
    effective_since = max(since_30d, epoch_start)
    effective_spy_pct = (
        _fetch_spy_return_pct(sb_client, effective_since, today.isoformat())
        if effective_since > since_30d
        else spy_30d_pct
    )
    equities_30d = _load_equity_series(sb_client, pid, effective_since) if pid else []
    excess_pct, score_z = compute_cycle_z_score(equities_30d, effective_spy_pct)
    cycle_start_raw = str(row.get("cycle_started_at") or today.isoformat())[:10]
    try:
        elapsed_days = (today - date.fromisoformat(cycle_start_raw)).days
    except ValueError:
        elapsed_days = 0
    turns_30d = _load_turns(sb_client, slot.owner_id, effective_since)
    cand = MonthlyCandidate(
        owner_id=slot.owner_id,
        role=slot.role,
        excess_return_pct=excess_pct,
        score_z=score_z,
        consecutive_neg_cycles=int(row.get("consecutive_neg_cycles") or 0),
        elapsed_days=elapsed_days,
        lifecycle_state=str(row.get("lifecycle_state") or SwarmLifecycleState.ACTIVE.value),
    )
    return cand, turns_30d


async def run_swarm_autoresearch(
    *,
    dry_run: bool = False,
    force_batch: int | None = None,
    as_of: date | None = None,
) -> dict[str, Any]:
    """Run Sunday weekly safety checks on all 30 slots plus staggered 30-day review on one batch."""
    sb_client = get_db_client()
    today = as_of or datetime.now(EASTERN_TZ).date()
    batch = force_batch if force_batch is not None else active_stagger_batch(today)
    now_iso = datetime.now(UTC).isoformat()

    if not dry_run:
        await sync_roster_to_db(sb_client, ALL_SWARM_ROSTER, as_of=today)

    slots_res = sb_client.table("swarm_slots").select("*").execute()
    slot_rows = {str(r["owner_id"]): r for r in (getattr(slots_res, "data", None) or [])}

    since_7d = (today - timedelta(days=7)).isoformat()
    since_30d = (today - timedelta(days=30)).isoformat()
    spy_30d_pct = _fetch_spy_return_pct(sb_client, since_30d, today.isoformat())

    safety_results: list[dict[str, Any]] = []
    batch_candidates: list[MonthlyCandidate] = []
    turns_30d_by_owner: dict[str, list[dict[str, Any]]] = {}

    for slot in ALL_SWARM_ROSTER:
        row = slot_rows.get(slot.owner_id) or {}
        safety_results.append(
            await _run_slot_safety_pass(
                sb_client, slot, row, since_7d=since_7d, today=today, now_iso=now_iso, dry_run=dry_run
            )
        )
        if slot.stagger_batch == batch or slot.role == SwarmRole.MIRROR:
            cand, turns_30d = _build_monthly_candidate(
                sb_client, slot, row, since_30d=since_30d, spy_30d_pct=spy_30d_pct, today=today
            )
            turns_30d_by_owner[slot.owner_id] = turns_30d
            batch_candidates.append(cand)

    actions = classify_monthly_batch(batch_candidates, force_mature=force_batch is not None)
    monthly_results: list[dict[str, Any]] = []

    for cand in batch_candidates:
        slot = get_slot_spec(cand.owner_id)
        if slot is None:
            continue
        action = actions[cand.owner_id]
        if action == MonthlyAction.SYNC_MIRROR:
            if not dry_run and slot.mirrored_track_id:
                mirrored = await get_active_variant(track_id=slot.mirrored_track_id)
                tag = str((mirrored or {}).get("variant_tag") or slot.mirrored_track_id)
                sb_client.table("swarm_slots").update(
                    {"active_variant_tag": tag, "last_monthly_review_at": now_iso, "updated_at": now_iso}
                ).eq("owner_id", slot.owner_id).execute()
            monthly_results.append({"owner_id": slot.owner_id, "action": action.value})
            continue

        monthly_results.append(
            await _apply_monthly_exploratory_action(
                sb_client,
                slot,
                slot_rows.get(slot.owner_id) or {},
                action,
                cand,
                turns_30d_by_owner.get(slot.owner_id) or [],
                today=today,
                dry_run=dry_run,
            )
        )

    return {
        "as_of": today.isoformat(),
        "stagger_batch": batch,
        "spy_30d_pct": spy_30d_pct,
        "safety": safety_results,
        "monthly": monthly_results,
    }
