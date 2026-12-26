"""Auto-research runner — top-level orchestrator.

Runs the weekly auto-research cycle:
1. Safety check (did the prompt crash trading?)
2. Evaluate past week's performance (single score + baseline Δ)
3. Call auto-research LLM to propose prompt changes
4. Always deploy the new variant — no gate, every week iterates
5. Save and activate

Analogous to Karpathy's experiment loop in autoresearch.
"""

import copy
import logging
import random
from datetime import date

from core.config import AUTORESEARCH_EXPERIMENT_OWNER_IDS
from core.db import get_async_db_client

from .evaluator import evaluate_week
from .metrics import portfolio_slot_filter
from .prompt_store import (
    get_active_variant,
    get_all_time_baseline,
    get_baseline_metrics,
    revert_to_baseline,
    revert_to_previous,
    save_variant,
    update_variant_metrics,
)
from .researcher import run_research
from .window import get_week_window

logger = logging.getLogger("engine")

SAFETY_MIN_TRADES = 2
SAFETY_MIN_DECISIONS = 2


def roll_cold_start_dice(sides: int = 6) -> bool:
    """Roll a random 1-in-N dice to determine whether to trigger a cold-start reset."""
    return random.randint(1, sides) == 1


def get_next_cold_start_interval(min_weeks: int = 2, max_weeks: int = 5) -> int:
    """Return a stochastic (randomized) interval in weeks for the next cold start reset."""
    return random.randint(min_weeks, max_weeks)


def should_trigger_cold_start(current_cycle: int, target_cycle: int) -> bool:
    """Check whether the current evaluation cycle matches or exceeds the target cold start cycle."""
    return current_cycle >= target_cycle


async def _count_track_decisions(sb_client, owner_list: list[str], week_start: date, week_end: date) -> int:
    """Count decisions the track's agents produced during the evaluated week."""
    res = await (
        sb_client.table("decisions")
        .select("id")
        .in_("model_name", owner_list)
        .gte("created_at", week_start.isoformat())
        .lte("created_at", f"{week_end.isoformat()}T23:59:59")
        .execute()
    )
    return len(res.data or [])


def _resolve_cold_start(is_cold_start: bool, baseline_variant: dict | None) -> bool:
    """A track is never rewritten from zero before it has a scored variant."""
    if not is_cold_start:
        return False
    if baseline_variant is None:
        logger.warning("COLD START suppressed: no scored baseline exists for this track yet.")
        return False
    return True


async def _check_safety(
    week_start: date, week_end: date, owner_list: list[str] | None = None, track_id: str | None = None
) -> tuple[bool, str]:
    """Check if the current active prompt caused a crash.

    A "crash" is a dead agent, not a flat book: fewer than SAFETY_MIN_TRADES
    executed trades AND fewer than SAFETY_MIN_DECISIONS decisions during the
    evaluated week. An agent that answered with valid HOLD decisions is alive
    (its week is still scored by the evaluator), so it must not be reverted.

    Returns (is_crash, reason).
    """
    sb_client = await get_async_db_client()
    if owner_list is None:
        if track_id:
            from core.config import AUTORESEARCH_TRACKS

            owner_list = list(AUTORESEARCH_TRACKS.get(track_id, AUTORESEARCH_EXPERIMENT_OWNER_IDS))
        else:
            owner_list = list(AUTORESEARCH_EXPERIMENT_OWNER_IDS)

    trade_res = await (
        sb_client.table("trades")
        .select("id, portfolios!inner(owner_id)")
        .in_("portfolios.owner_id", portfolio_slot_filter(owner_list))
        .gte("executed_at", week_start.isoformat())
        .lte("executed_at", f"{week_end.isoformat()}T23:59:59")
        .execute()
    )
    trades = trade_res.data or []
    executed_count = len(trades)

    if executed_count >= SAFETY_MIN_TRADES:
        return False, ""

    decision_count = await _count_track_decisions(sb_client, owner_list, week_start, week_end)
    if decision_count >= SAFETY_MIN_DECISIONS:
        return (
            False,
            f"Flat week: {executed_count} executed trades but {decision_count} decisions (agent alive)",
        )

    return (
        True,
        f"Dead agent: {executed_count} executed trades and {decision_count} decisions "
        f"(minimum {SAFETY_MIN_TRADES} trades or {SAFETY_MIN_DECISIONS} decisions)",
    )


async def _handle_crash_check(week_start: date, week_end: date, track_id: str, dry_run: bool) -> bool:
    try:
        is_crash, crash_reason = await _check_safety(week_start, week_end, track_id=track_id)
    except TypeError:
        is_crash, crash_reason = await _check_safety(week_start, week_end)

    if is_crash:
        logger.warning("SAFETY: %s.", crash_reason)
        if dry_run:
            logger.info("DRY RUN: Would revert to previous prompt.")
        else:
            logger.warning("AUTORESEARCH_RESULT: REVERTED_CRASH | reason=%s", crash_reason)
            try:
                reverted = await revert_to_previous(track_id=track_id)
            except TypeError:
                reverted = await revert_to_previous()
            if reverted:
                logger.info("Reverted to %s. Continuing auto-research generation off baseline.", reverted)
            else:
                logger.warning("No previous variant to revert to. Keeping current prompt.")
    return is_crash


async def _evaluate_week_compat(
    week_start: date, week_end: date, track_id: str, is_cold_start: bool
) -> tuple[str, dict, str | None] | None:
    try:
        try:
            eval_res = await evaluate_week(week_start, week_end, track_id=track_id, cold_start=is_cold_start)
        except TypeError:
            try:
                eval_res = await evaluate_week(week_start, week_end, track_id=track_id)
            except TypeError:
                eval_res = await evaluate_week(week_start, week_end)

        if isinstance(eval_res, tuple) and len(eval_res) == 3:
            return eval_res
        return eval_res[0], eval_res[1], None
    except Exception as e:
        logger.error("Failed to evaluate week: %s", e)
        logger.error("AUTORESEARCH_RESULT: FAILED_EVALUATION | error=%s", e)
        return None


async def _apply_ratchet_and_resolve_parent(
    track_id: str,
    dry_run: bool,
    is_crash: bool,
    active_variant: dict | None,
    baseline_metrics: dict | None,
    score: float,
    baseline_tag: str | None,
    metrics: dict,
) -> str | None:
    if not dry_run and active_variant and not is_crash:
        await update_variant_metrics(active_variant["variant_tag"], metrics)
        logger.info("Updated active variant %s with evaluated week's metrics", active_variant["variant_tag"])

    parent_tag = baseline_tag
    if is_crash:
        parent_tag = active_variant["variant_tag"] if active_variant else baseline_tag
    elif baseline_metrics:
        baseline_score = baseline_metrics.get("score", 0)
        if score > baseline_score:
            logger.info("RATCHET: New score %.4f BEATS baseline %.4f. New baseline established.", score, baseline_score)
            parent_tag = active_variant["variant_tag"] if active_variant else baseline_tag
        else:
            logger.info(
                "RATCHET: New score %.4f failed to beat baseline %.4f. Reverting to baseline.", score, baseline_score
            )
            if not dry_run:
                try:
                    reverted = await revert_to_baseline(track_id=track_id)
                except TypeError:
                    reverted = await revert_to_baseline()
                if reverted:
                    logger.info("Active prompt reverted to baseline: %s", reverted)
                    parent_tag = reverted
            else:
                logger.info("DRY RUN: Would revert active prompt to baseline.")
    else:
        logger.info("RATCHET: No baseline found. Establishing first baseline with score %.4f", score)
        parent_tag = active_variant["variant_tag"] if active_variant else baseline_tag
    return parent_tag


async def _resolve_mutable_prompts(track_id: str, active_variant: dict | None) -> tuple[str | None, str | None]:
    from core.llm.prompts import split_prompt

    baseline_prompt_mutable = None
    try:
        from .prompt_store import get_all_time_baseline

        try:
            b_var = await get_all_time_baseline(track_id=track_id)
        except TypeError:
            b_var = await get_all_time_baseline()
        if b_var and b_var.get("prompt_content"):
            _, baseline_prompt_mutable, _ = split_prompt(b_var["prompt_content"])
    except Exception as e:
        logger.warning("Could not resolve baseline mutable prompt: %s", e)

    current_prompt_mutable = None
    if active_variant and active_variant.get("prompt_content"):
        _, current_prompt_mutable, _ = split_prompt(active_variant["prompt_content"])
    return baseline_prompt_mutable, current_prompt_mutable


async def _call_run_research_compat(
    report: str,
    current_prompt_mutable: str | None,
    is_cold_start: bool,
    baseline_prompt_mutable: str | None,
    track_id: str,
):
    try:
        return await run_research(
            report,
            current_prompt=current_prompt_mutable,
            cold_start=is_cold_start,
            baseline_prompt=baseline_prompt_mutable,
            track_id=track_id,
        )
    except TypeError:
        try:
            return await run_research(
                report,
                current_prompt=current_prompt_mutable,
                cold_start=is_cold_start,
                baseline_prompt=baseline_prompt_mutable,
            )
        except TypeError:
            try:
                return await run_research(report, cold_start=is_cold_start)
            except TypeError:
                return await run_research(report)


async def _save_and_record_variant(
    result,
    week_start: date,
    week_end: date,
    is_cold_start: bool,
    parent_tag: str | None,
    track_id: str,
    baseline_metrics: dict | None,
    score: float,
) -> tuple[str, str] | None:
    from datetime import timedelta

    from core.llm.prompts import SYSTEM_PROMPT_CONSTRAINTS_FOOTER, SYSTEM_PROMPT_CONSTRAINTS_HEADER

    next_week_start = week_start + timedelta(days=7)
    next_week_end = week_end + timedelta(days=7)
    full_prompt_content = SYSTEM_PROMPT_CONSTRAINTS_HEADER + result.new_prompt_text + SYSTEM_PROMPT_CONSTRAINTS_FOOTER
    effective_exp_type = "radical" if is_cold_start else result.experiment_type
    research_output_data = copy.deepcopy(result.model_dump())
    if is_cold_start:
        research_output_data["is_cold_start"] = True

    try:
        try:
            tag = await save_variant(
                prompt_content=full_prompt_content,
                prompt_name="CORE_ANALYSIS_SYSTEM_PROMPT",
                week_start=next_week_start.isoformat(),
                week_end=next_week_end.isoformat(),
                metrics={},
                change_description=result.change_description,
                experiment_type=effective_exp_type,
                research_output=research_output_data,
                parent_tag=parent_tag,
                track_id=track_id,
            )
        except TypeError:
            tag = await save_variant(
                prompt_content=full_prompt_content,
                prompt_name="CORE_ANALYSIS_SYSTEM_PROMPT",
                week_start=next_week_start.isoformat(),
                week_end=next_week_end.isoformat(),
                metrics={},
                change_description=result.change_description,
                experiment_type=effective_exp_type,
                research_output=research_output_data,
                parent_tag=parent_tag,
            )
        logger.info("New active prompt variant: %s", tag)

        if result.research_insight:
            try:
                from memory.store import add_memory

                is_baseline_beat = (baseline_metrics is None) or (score >= baseline_metrics.get("score", 0))
                importance = 9 if is_baseline_beat else 6
                add_memory(
                    content=f"[{track_id.upper()} PORTFOLIO AUTORESEARCH INSIGHT] {result.research_insight}",
                    memory_type="AUTORESEARCH_INSIGHT",
                    importance_score=importance,
                    metadata={
                        "scope": "portfolio_trading",
                        "track_id": track_id,
                        "ratchet_score": score,
                        "baseline_score": baseline_metrics.get("score") if baseline_metrics else None,
                        "is_baseline_beat": is_baseline_beat,
                        "variant_tag": tag,
                    },
                    check_similarity=True,
                )
                logger.info("Recorded autoresearch memory for track %s: %s", track_id, result.research_insight[:80])
            except Exception as e:
                logger.warning("Failed to record autoresearch memory for track %s: %s", track_id, e)
        return tag, effective_exp_type
    except Exception as e:
        logger.error("Failed to save variant: %s", e)
        logger.error("AUTORESEARCH_RESULT: FAILED_SAVE | error=%s", e)
        return None


async def run(
    dry_run: bool = False,
    track_id: str = "track_default",
    cold_start: bool | None = None,
):
    """Run the full auto-research cycle.

    Args:
        dry_run: If True, evaluate and research — but do not write to the
                 database or change the active prompt.
        track_id: ID of the track to optimize prompts for.
        cold_start: If True, generate fresh prompt ignoring past prompt context.
                    If False, explicitly run incrementally without cold start.
                    If None (default), automatically roll 1-in-6 stochastic dice.
    """
    is_cold_start = roll_cold_start_dice() if cold_start is None else cold_start
    if is_cold_start and cold_start is None:
        # Automatic dice rolls are gated on a scored baseline; an explicit
        # operator --cold-start remains a deliberate override.
        try:
            baseline_variant = await get_all_time_baseline(track_id=track_id)
        except TypeError:
            baseline_variant = await get_all_time_baseline()
        except Exception:
            logger.exception("Cold-start guard could not resolve a scored baseline; suppressing cold start.")
            baseline_variant = None
        is_cold_start = _resolve_cold_start(True, baseline_variant)
    if is_cold_start:
        logger.info("COLD START: Stochastic reset triggered for %s (generating prompt from 0)", track_id)

    week_start, week_end = get_week_window()

    label = " DRY RUN" if dry_run else ""
    logger.info("=== Auto-Research Cycle%s (Track: %s) ===", label, track_id)
    if dry_run:
        logger.info("DRY RUN: No database writes will be performed.")
    logger.info("Evaluating week %s to %s", week_start, week_end)

    is_crash = await _handle_crash_check(week_start, week_end, track_id, dry_run)

    logger.info("Gathering performance data...")
    eval_out = await _evaluate_week_compat(week_start, week_end, track_id, is_cold_start)
    if eval_out is None:
        return
    report, metrics, baseline_tag = eval_out

    try:
        active_variant = await get_active_variant(track_id=track_id)
    except TypeError:
        active_variant = await get_active_variant()

    score = metrics.get("score", metrics.get("composite", 0.0))
    try:
        baseline_metrics = await get_baseline_metrics(track_id=track_id)
    except TypeError:
        baseline_metrics = await get_baseline_metrics()

    parent_tag = await _apply_ratchet_and_resolve_parent(
        track_id=track_id,
        dry_run=dry_run,
        is_crash=is_crash,
        active_variant=active_variant,
        baseline_metrics=baseline_metrics,
        score=score,
        baseline_tag=baseline_tag,
        metrics=metrics,
    )

    baseline_prompt_mutable, current_prompt_mutable = await _resolve_mutable_prompts(track_id, active_variant)

    logger.info("Calling auto-research LLM...")
    try:
        result = await _call_run_research_compat(
            report, current_prompt_mutable, is_cold_start, baseline_prompt_mutable, track_id
        )
    except Exception as e:
        logger.error("Auto-research LLM call failed: %s", e)
        return

    if result is None:
        logger.error("Auto-research returned no result. Skipping prompt update.")
        logger.error("AUTORESEARCH_RESULT: FAILED_RESEARCH | reason=empty_response")
        return

    logger.info(
        "Auto-research result: type=%s, confidence=%d, description=%s",
        result.experiment_type,
        result.confidence,
        result.change_description,
    )

    if dry_run:
        logger.info("DRY RUN: Score: %.4f", score)
        logger.info("DRY RUN: Change description: %s", result.change_description)
        logger.info("DRY RUN: Full research output: %s", result.model_dump())
        logger.info("=== Auto-Research Dry Run Complete ===")
        return

    saved = await _save_and_record_variant(
        result=result,
        week_start=week_start,
        week_end=week_end,
        is_cold_start=is_cold_start,
        parent_tag=parent_tag,
        track_id=track_id,
        baseline_metrics=baseline_metrics,
        score=score,
    )
    if saved is None:
        return
    tag, effective_exp_type = saved

    logger.info("=== Auto-Research Cycle Complete ===")
    logger.info("Next week's prompt: %s (%s)", tag, effective_exp_type)
    logger.info("AUTORESEARCH_RESULT: SUCCESS | variant=%s | type=%s | score=%.4f", tag, effective_exp_type, score)


async def run_all(dry_run: bool = False, cold_start: bool | None = None):
    """Run the auto-research cycle across all configured tracks sequentially within the same event loop."""
    try:
        from autoresearch.meta_autoresearch import run_monthly_meta_autoresearch

        await run_monthly_meta_autoresearch(dry_run=dry_run)
    except Exception:
        logger.exception("Monthly meta-autoresearch check failed; continuing with weekly track autoresearch.")

    try:
        from autoresearch.live_trader_autoresearch import run_all_live_trader_autoresearch

        await run_all_live_trader_autoresearch(mode="auto", dry_run=dry_run, cold_start=cold_start)
    except Exception:
        logger.exception("Live trader autoresearch check failed; continuing with weekly track autoresearch.")

    from core.config import AUTORESEARCH_TRACKS

    track_ids = list(AUTORESEARCH_TRACKS.keys()) if AUTORESEARCH_TRACKS else ["track_default"]
    for t_id in track_ids:
        logger.info("Executing Auto-Research cycle for track: %s", t_id)
        if cold_start is True:
            t_cold = True
        elif cold_start is False:
            t_cold = False
        else:
            t_cold = roll_cold_start_dice()

        await run(dry_run=dry_run, track_id=t_id, cold_start=t_cold)
