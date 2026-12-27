"""Weekly prompt/criteria autoresearch and rollback circuit breaker for live SPY/BTC traders."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

from autoresearch.live_trader_context import (
    activity_window_bounds_utc,
    build_live_mutation_prompt,
    fetch_benchmark_return_pct,
    fetch_recent_live_turns,
    parse_json_dict,
)
from autoresearch.live_trader_context import (
    fetch_portfolio_id as _fetch_portfolio_id,
)
from autoresearch.live_trader_context import (
    fetch_track_window_data as _fetch_track_window_data,
)
from autoresearch.live_trader_context import (
    fetch_variants as _fetch_variants,
)
from autoresearch.live_trader_metrics import (
    LIVE_TRADER_TRACKS,
    LiveTraderTrackConfig,
    compute_live_trader_metrics,
    evaluate_weekly_rollback,
    normalize_baseline_weekly_score,
    should_run_weekly_live_mutation,
)
from core.config import AUTORESEARCH_MODEL, logger
from core.db import get_db_client
from core.time_utils import EASTERN_TZ
from trading.live_prompt_store import (
    build_live_trader_system_prompt,
    clear_live_prompt_cache,
    format_jev_btc_criteria,
    split_live_trader_prompt,
)

_fetch_benchmark_return_pct = fetch_benchmark_return_pct
VALID_LIVE_AUTORESEARCH_MODES = frozenset({"auto", "weekly", "health_check"})


class LiveStrategyMutationResponse(BaseModel):
    """Structured LLM mutation for an intraday trader's mutable analytical strategy text."""

    new_strategy: str = Field(..., description="Updated analytical strategy instructions (no header or JSON schema).")
    change_description: str = Field(..., description="One sentence explaining what changed and why.")
    experiment_type: str = Field(default="incremental", description="'incremental' or 'radical'.")
    research_insight: str = Field(..., description="Concise durable takeaway to store in long-term memory.")
    confidence: int = Field(ge=0, le=100, description="Confidence in this mutation (0-100).")


class LiveJevCriteriaMutationResponse(BaseModel):
    """Structured LLM mutation for Jev's BTC/USD BUY/SELL/SHORT/COVER/HOLD classification criteria."""

    criteria_buy: str = Field(..., description="Updated criteria describing when Jev should output BUY.")
    criteria_sell: str = Field(..., description="Updated criteria describing when Jev should output SELL.")
    criteria_short: str = Field(default="", description="Updated criteria describing when Jev should output SHORT.")
    criteria_cover: str = Field(default="", description="Updated criteria describing when Jev should output COVER.")
    criteria_hold: str = Field(..., description="Updated criteria describing when Jev should output HOLD.")
    change_description: str = Field(..., description="One sentence explaining what changed and why.")
    experiment_type: str = Field(default="incremental", description="'incremental' or 'radical'.")
    research_insight: str = Field(..., description="Concise durable takeaway to store in long-term memory.")
    confidence: int = Field(ge=0, le=100, description="Confidence in this mutation (0-100).")


def _is_mutated_variant(variant: dict[str, Any] | None) -> bool:
    if not variant or str(variant.get("status") or "").lower() != "active":
        return False
    if parse_json_dict(variant.get("research_output")).get("is_restored_baseline"):
        return False
    return bool(variant.get("parent_tag")) and str(variant.get("experiment_type") or "").lower() != "baseline"


def _parse_iso_date(raw: Any) -> date | None:
    text = str(raw or "")[:10]
    if len(text) != 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _variant_activation_date(variant: dict[str, Any]) -> date | None:
    """Resolve when a variant was last activated (reactivation stamp takes precedence over week_start)."""
    ro = parse_json_dict(variant.get("research_output"))
    for raw in (ro.get("activated_at"), variant.get("week_start"), variant.get("created_at")):
        parsed = _parse_iso_date(raw)
        if parsed is not None:
            return parsed
    return None


def _select_best_baseline(
    variants: list[dict[str, Any]],
    config: LiveTraderTrackConfig,
    exclude_tag: str | None = None,
) -> dict[str, Any] | None:
    """Return the highest-scoring non-discarded/non-crashed variant (active champion baseline first)."""
    candidates = [
        v
        for v in variants
        if v.get("variant_tag") != exclude_tag and str(v.get("status") or "").lower() not in {"discarded", "crashed"}
    ]
    if not candidates:
        return None

    def _sort_key(row: dict[str, Any]) -> tuple[int, float, str]:
        status = str(row.get("status") or "").lower()
        is_champion = 1 if status == "baseline" else 0
        norm_score = normalize_baseline_weekly_score(parse_json_dict(row.get("metrics")), config)
        score_val = norm_score if norm_score is not None else -1e9
        return (is_champion, score_val, str(row.get("created_at") or ""))

    return max(candidates, key=_sort_key)


def _default_prompt_content(config: LiveTraderTrackConfig) -> str:
    if config.is_jev:
        return format_jev_btc_criteria({})
    return build_live_trader_system_prompt(config.header, config.default_mutable)


def _default_record_memory(content: str, metadata: dict[str, Any], importance_score: int = 7) -> None:
    try:
        from memory.store import add_memory

        add_memory(
            content=content,
            memory_type="AUTORESEARCH_INSIGHT",
            importance_score=importance_score,
            metadata=metadata,
            check_similarity=True,
        )
    except Exception:
        logger.exception("Failed to store live trader autoresearch memory")


def _ensure_baseline_variant(
    sb: Any,
    config: LiveTraderTrackConfig,
    variants: list[dict[str, Any]],
    today: date,
    dry_run: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    active = next((v for v in variants if v.get("status") == "active"), None)
    if active:
        return active, variants
    if variants:
        repaired = _select_best_baseline(variants, config)
        if repaired is not None:
            if repaired.get("variant_tag"):
                restored_ro = {
                    **parse_json_dict(repaired.get("research_output")),
                    "activated_at": today.isoformat(),
                    "is_restored_baseline": True,
                }
                if not dry_run:
                    (
                        sb.table("prompt_experiments")
                        .update({"status": "active", "research_output": restored_ro})
                        .eq("variant_tag", repaired["variant_tag"])
                        .eq("track_id", config.owner_id)
                        .execute()
                    )
                    clear_live_prompt_cache()
                    logger.warning(
                        "Repaired zero-active prompt_experiments state for %s by reactivating %s",
                        config.owner_id,
                        repaired["variant_tag"],
                    )
                repaired = {**repaired, "status": "active", "research_output": restored_ro}
            updated_variants = [
                repaired if v.get("variant_tag") == repaired.get("variant_tag") else v for v in variants
            ]
            return repaired, updated_variants
        logger.warning(
            "All existing prompt_experiments rows for %s are discarded/crashed; seeding fresh default baseline",
            config.owner_id,
        )

    seed_tag = f"seed-{config.owner_id}-{today.strftime('%Y%m%d')}"
    if any(v.get("variant_tag") == seed_tag for v in variants):
        seed_tag = f"{seed_tag}-{uuid.uuid4().hex[:6]}"
    seed_row = {
        "variant_tag": seed_tag,
        "prompt_name": config.prompt_name,
        "prompt_content": _default_prompt_content(config),
        "track_id": config.owner_id,
        "week_start": today.isoformat(),
        "week_end": (today + timedelta(days=7)).isoformat(),
        "metrics": {},
        "status": "active",
        "experiment_type": "baseline",
        "parent_tag": None,
        "change_description": f"Initial baseline seed for {config.owner_id}",
        "research_output": {"seeded_default": True, "activated_at": today.isoformat()},
        "is_backtest": False,
    }
    if not dry_run:
        sb.table("prompt_experiments").insert(seed_row).execute()
        clear_live_prompt_cache()
    return seed_row, [*variants, seed_row]


def _apply_weekly_rollback(
    sb: Any,
    config: LiveTraderTrackConfig,
    active: dict[str, Any],
    best_baseline: dict[str, Any],
    rb_status: str,
    rb_reason: str,
    w_metrics: dict[str, Any],
    today: date,
    dry_run: bool,
    save_memory: Callable[..., None],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    restored_ro = {
        **parse_json_dict(best_baseline.get("research_output")),
        "activated_at": today.isoformat(),
        "is_restored_baseline": True,
    }
    demoted_ro = {
        **parse_json_dict(active.get("research_output")),
        "rollback_reason": rb_reason,
    }
    if not dry_run:
        # Activate restored baseline FIRST so a partial write never leaves zero active rows.
        (
            sb.table("prompt_experiments")
            .update({"status": "active", "research_output": restored_ro})
            .eq("variant_tag", best_baseline["variant_tag"])
            .eq("track_id", config.owner_id)
            .execute()
        )
        for attempt in range(2):
            try:
                (
                    sb.table("prompt_experiments")
                    .update({"status": rb_status, "metrics": w_metrics, "research_output": demoted_ro})
                    .eq("variant_tag", active["variant_tag"])
                    .eq("track_id", config.owner_id)
                    .execute()
                )
                break
            except Exception:
                if attempt == 1:
                    clear_live_prompt_cache()
                    logger.exception(
                        "Failed to demote rolled-back variant %s for %s after retry",
                        active["variant_tag"],
                        config.owner_id,
                    )
                    raise
                logger.warning(
                    "Retrying demote of rolled-back variant %s for %s after transient error",
                    active["variant_tag"],
                    config.owner_id,
                )
        clear_live_prompt_cache()
        save_memory(
            content=(
                f"[{config.owner_id.upper()} WEEKLY ROLLBACK] Reverted "
                f"{active['variant_tag']} -> {best_baseline['variant_tag']}: {rb_reason}"
            ),
            metadata={
                "track_id": config.owner_id,
                "event": "weekly_rollback",
                "reverted_from": active["variant_tag"],
                "reverted_to": best_baseline["variant_tag"],
            },
            importance_score=8,
        )
    logger.warning(
        "LIVE AUTORESEARCH ROLLBACK (%s): %s -> %s (%s)",
        config.owner_id,
        active["variant_tag"],
        best_baseline["variant_tag"],
        rb_reason,
    )
    updated_baseline = {**best_baseline, "status": "active", "research_output": restored_ro}
    updated_demoted = {**active, "status": rb_status, "metrics": w_metrics, "research_output": demoted_ro}
    result = {
        "track_id": config.owner_id,
        "action": "rolled_back" if not dry_run else "dry_run_rollback",
        "reverted_from": active["variant_tag"],
        "reverted_to": best_baseline["variant_tag"],
        "reason": rb_reason,
        "metrics": w_metrics,
    }
    return result, updated_baseline, updated_demoted


def _promote_new_active_variant(
    sb: Any,
    config: LiveTraderTrackConfig,
    variants: list[dict[str, Any]],
    demote_target: dict[str, Any],
    parent: dict[str, Any],
    demote_status: str,
    new_tag: str,
    new_content: str,
    change_desc: str,
    insight: str,
    exp_type: str,
    confidence: int,
    w_metrics: dict[str, Any],
    m_metrics: dict[str, Any] | None,
    today: date,
    use_cold: bool,
    save_memory: Callable[..., None],
    *,
    preserve_target_metrics: bool = False,
    rolled_back_from: str | None = None,
    rollback_reason: str | None = None,
) -> None:
    research_output: dict[str, Any] = {
        "research_insight": insight,
        "confidence": confidence,
        "prior_metrics": {"weekly": w_metrics, "monthly": m_metrics or {}},
        "is_cold_start": use_cold,
        "activated_at": today.isoformat(),
    }
    if rolled_back_from:
        research_output["rolled_back_from"] = rolled_back_from
    if rollback_reason:
        research_output["prior_rollback_reason"] = rollback_reason

    # Insert new active variant FIRST so an insert failure never leaves zero active rows.
    sb.table("prompt_experiments").insert(
        {
            "variant_tag": new_tag,
            "prompt_name": config.prompt_name,
            "prompt_content": new_content,
            "track_id": config.owner_id,
            "week_start": today.isoformat(),
            "week_end": (today + timedelta(days=7)).isoformat(),
            "metrics": {},
            "status": "active",
            "experiment_type": exp_type,
            "parent_tag": parent["variant_tag"],
            "change_description": change_desc,
            "research_output": research_output,
            "is_backtest": False,
        }
    ).execute()

    if preserve_target_metrics:
        cleaned_ro = {
            k: v
            for k, v in parse_json_dict(demote_target.get("research_output")).items()
            if k != "is_restored_baseline"
        }
        update_payload: dict[str, Any] = {"status": demote_status, "research_output": cleaned_ro}
    else:
        update_payload = {"status": demote_status, "metrics": w_metrics}
        if rollback_reason and not rolled_back_from:
            update_payload["research_output"] = {
                **parse_json_dict(demote_target.get("research_output")),
                "rollback_reason": rollback_reason,
            }

    (
        sb.table("prompt_experiments")
        .update(update_payload)
        .eq("variant_tag", demote_target["variant_tag"])
        .eq("track_id", config.owner_id)
        .execute()
    )
    if demote_status == "baseline" and not preserve_target_metrics:
        for row in variants:
            tag = row.get("variant_tag")
            if tag and tag != demote_target["variant_tag"] and row.get("status") == "baseline":
                (
                    sb.table("prompt_experiments")
                    .update({"status": "saved"})
                    .eq("variant_tag", tag)
                    .eq("track_id", config.owner_id)
                    .execute()
                )
    clear_live_prompt_cache()
    if insight:
        save_memory(
            content=f"[{config.owner_id.upper()} WEEKLY AUTORESEARCH] {insight}",
            metadata={"track_id": config.owner_id, "variant_tag": new_tag, "score": w_metrics["score"]},
            importance_score=7,
        )


async def _generate_live_mutation(
    config: LiveTraderTrackConfig,
    current_content: str,
    weekly_metrics: dict[str, Any],
    monthly_metrics: dict[str, Any] | None,
    trades: list[dict[str, Any]],
    *,
    variants: list[dict[str, Any]] = (),
    recent_turns: list[dict[str, Any]] = (),
    rollback_reason: str | None = None,
    cold_start: bool = False,
    meta_llm_client: Any = None,
) -> tuple[str, str, str, str, int]:
    owns_client = meta_llm_client is None
    if owns_client:
        from core.llm.clients import get_deepseek_client

        meta_llm_client = get_deepseek_client()

    prompt = build_live_mutation_prompt(
        config,
        current_content,
        weekly_metrics,
        monthly_metrics,
        trades,
        variants=variants,
        recent_turns=recent_turns,
        rollback_reason=rollback_reason,
        cold_start=cold_start,
    )

    try:
        response_model = LiveJevCriteriaMutationResponse if config.is_jev else LiveStrategyMutationResponse
        call = meta_llm_client.chat.completions.create(
            model=AUTORESEARCH_MODEL,
            response_model=response_model,
            messages=[{"role": "user", "content": prompt}],
        )
        resp = await call if asyncio.iscoroutine(call) or hasattr(call, "__await__") else call

        if config.is_jev:
            new_content = format_jev_btc_criteria(
                {
                    "BUY": resp.criteria_buy,
                    "SELL": resp.criteria_sell,
                    "SHORT": resp.criteria_short,
                    "COVER": resp.criteria_cover,
                    "HOLD": resp.criteria_hold,
                }
            )
        else:
            _, clean_mutable, _ = split_live_trader_prompt(
                resp.new_strategy, header=config.header, default_mutable=config.default_mutable
            )
            new_content = build_live_trader_system_prompt(config.header, clean_mutable)

        exp_type = (
            "radical"
            if cold_start
            else (resp.experiment_type if resp.experiment_type in {"incremental", "radical"} else "incremental")
        )
        return (
            new_content,
            resp.change_description.strip(),
            resp.research_insight.strip(),
            exp_type,
            int(resp.confidence),
        )
    finally:
        if owns_client:
            from core.llm.clients import close_client

            await close_client(meta_llm_client, "deepseek")


def _replace_variants(variants: list[dict[str, Any]], replacements: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return [replacements.get(str(v.get("variant_tag") or ""), v) for v in variants]


def _resolve_ratchet_plan(
    active: dict[str, Any],
    best_baseline: dict[str, Any] | None,
    base_metrics: dict[str, Any] | None,
    w_metrics: dict[str, Any],
    config: LiveTraderTrackConfig,
    *,
    rolled_back_from: str | None,
    no_baseline_rb_status: str | None = None,
) -> tuple[dict[str, Any], str, dict[str, Any], bool]:
    """Return (demote_target, demote_status, mutation_parent, preserve_target_metrics)."""
    is_restored = bool(parse_json_dict(active.get("research_output")).get("is_restored_baseline"))
    if (rolled_back_from and best_baseline) or is_restored:
        return active, "baseline", active, True

    if no_baseline_rb_status:
        return active, no_baseline_rb_status, active, False

    base_weekly_score = normalize_baseline_weekly_score(base_metrics, config)
    demote_status = (
        "discarded"
        if best_baseline and base_weekly_score is not None and w_metrics["score"] < base_weekly_score
        else "baseline"
    )
    parent = best_baseline if demote_status == "discarded" and best_baseline else active
    return active, demote_status, parent, False


def _evaluate_rollback_gate(
    sb: Any,
    config: LiveTraderTrackConfig,
    active: dict[str, Any],
    best_baseline: dict[str, Any] | None,
    base_metrics: dict[str, Any] | None,
    variants: list[dict[str, Any]],
    w_metrics: dict[str, Any],
    elapsed_days: int,
    today: date,
    dry_run: bool,
    save_memory: Callable[..., None],
) -> tuple[
    dict[str, Any] | None,
    str | None,
    str | None,
    str | None,
    str,
    dict[str, Any],
    list[dict[str, Any]],
    dict[str, Any],
]:
    """Evaluate 7d rollback circuit breaker and apply rollback if triggered."""
    if elapsed_days < config.min_weekly_elapsed_days:
        reason = f"insufficient_variant_age:{elapsed_days}d<{config.min_weekly_elapsed_days}d"
        return None, None, None, None, reason, active, variants, w_metrics

    should_rb, rb_status, rb_reason = evaluate_weekly_rollback(
        w_metrics,
        base_metrics,
        config,
        is_active_mutated=_is_mutated_variant(active),
        elapsed_days=elapsed_days,
    )
    if should_rb and rb_status and not best_baseline:
        return (
            None,
            None,
            rb_reason,
            rb_status,
            f"rollback_unavailable_no_baseline:{rb_reason}",
            active,
            variants,
            w_metrics,
        )
    if not (should_rb and best_baseline and rb_status):
        return None, None, None, None, rb_reason, active, variants, w_metrics

    rollback_result, restored_base, demoted_active = _apply_weekly_rollback(
        sb, config, active, best_baseline, rb_status, rb_reason, w_metrics, today, dry_run, save_memory
    )
    updated_variants = _replace_variants(
        variants,
        {
            str(best_baseline["variant_tag"]): restored_base,
            str(active["variant_tag"]): demoted_active,
        },
    )
    return (
        rollback_result,
        str(active["variant_tag"]),
        rb_reason,
        None,
        rb_reason,
        restored_base,
        updated_variants,
        w_metrics,
    )


async def run_live_trader_autoresearch_for_track(
    config: LiveTraderTrackConfig,
    *,
    mode: str = "auto",
    dry_run: bool = False,
    force: bool = False,
    cold_start: bool | None = None,
    today: date | None = None,
    sb_client: Any = None,
    meta_llm_client: Any = None,
    record_memory_fn: Callable[..., None] | None = None,
) -> dict[str, Any]:
    """Run weekly rollback check and/or weekly prompt ratchet with 7d+30d history for one track."""
    today = today or datetime.now(EASTERN_TZ).date()
    sb = sb_client or get_db_client()
    save_memory = record_memory_fn or _default_record_memory

    variants = _fetch_variants(sb, config)
    active, variants = _ensure_baseline_variant(sb, config, variants, today, dry_run)
    best_baseline = _select_best_baseline(variants, config, exclude_tag=active.get("variant_tag"))

    w_start = today - timedelta(days=7)
    activated_on = _variant_activation_date(active)
    rb_start = activated_on if (activated_on is not None and activated_on > w_start) else w_start
    elapsed_days = max(0, (today - rb_start).days)

    if mode == "health_check" and elapsed_days < config.min_weekly_elapsed_days:
        return {
            "track_id": config.owner_id,
            "action": "kept",
            "reason": f"insufficient_variant_age:{elapsed_days}d<{config.min_weekly_elapsed_days}d",
        }

    portfolio_id = _fetch_portfolio_id(sb, config)
    if portfolio_id is None:
        return {"track_id": config.owner_id, "action": "skipped", "reason": "portfolio_not_found"}

    w_window = _fetch_track_window_data(sb, config, w_start, today, portfolio_id=portfolio_id)
    if w_window is None:
        return {"track_id": config.owner_id, "action": "skipped", "reason": "portfolio_not_found"}
    w_snaps, w_trades, w_turns, w_bench = w_window
    w_metrics = compute_live_trader_metrics(w_snaps, w_trades, w_turns, w_bench, config.exposure_cap, window_days=7)
    base_metrics = parse_json_dict(best_baseline.get("metrics")) if best_baseline else None

    (
        rollback_result,
        rolled_back_from,
        rollback_reason,
        no_baseline_rb_status,
        rb_check_reason,
        active,
        variants,
        rb_metrics,
    ) = _evaluate_rollback_gate(
        sb,
        config,
        active,
        best_baseline,
        base_metrics,
        variants,
        w_metrics,
        elapsed_days,
        today,
        dry_run,
        save_memory,
    )
    if mode == "health_check":
        if rollback_result is not None:
            return rollback_result
        return {"track_id": config.owner_id, "action": "kept", "reason": rb_check_reason, "metrics": rb_metrics}

    run_weekly, gate_reason = should_run_weekly_live_mutation(
        today,
        variants,
        w_metrics["snapshot_days"],
        config.min_weekly_snapshots,
        cooldown_days=config.weekly_mutation_cooldown_days,
        force=force,
    )
    if not run_weekly:
        return (
            rollback_result
            if rollback_result is not None
            else {"track_id": config.owner_id, "action": "skipped", "reason": gate_reason, "metrics": w_metrics}
        )

    m_window = _fetch_track_window_data(sb, config, today - timedelta(days=30), today, portfolio_id=portfolio_id)
    m_metrics = (
        compute_live_trader_metrics(
            m_window[0], m_window[1], m_window[2], m_window[3], config.exposure_cap, window_days=30
        )
        if m_window is not None
        else None
    )
    prompt_trades = m_window[1] if (m_window is not None and m_window[1]) else w_trades
    turns_start_iso, turns_end_iso = activity_window_bounds_utc(w_start, today)
    recent_turns = fetch_recent_live_turns(sb, config, turns_start_iso, turns_end_iso)

    demote_target, demote_status, parent, preserve_target_metrics = _resolve_ratchet_plan(
        active,
        best_baseline,
        base_metrics,
        w_metrics,
        config,
        rolled_back_from=rolled_back_from,
        no_baseline_rb_status=no_baseline_rb_status,
    )

    use_cold = bool(cold_start) if cold_start is not None else bool(no_baseline_rb_status)
    new_content, change_desc, insight, exp_type, confidence = await _generate_live_mutation(
        config,
        str(parent.get("prompt_content") or _default_prompt_content(config)),
        w_metrics,
        m_metrics,
        prompt_trades,
        variants=variants,
        recent_turns=recent_turns,
        rollback_reason=rollback_reason,
        cold_start=use_cold,
        meta_llm_client=meta_llm_client,
    )
    new_tag = f"live-{config.owner_id}-{today.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6]}"
    if not dry_run:
        _promote_new_active_variant(
            sb,
            config,
            variants,
            demote_target,
            parent,
            demote_status,
            new_tag,
            new_content,
            change_desc,
            insight,
            exp_type,
            confidence,
            w_metrics,
            m_metrics,
            today,
            use_cold,
            save_memory,
            preserve_target_metrics=preserve_target_metrics,
            rolled_back_from=rolled_back_from,
            rollback_reason=rollback_reason,
        )

    outcome: dict[str, Any] = {
        "track_id": config.owner_id,
        "action": "dry_run_mutated" if dry_run else "mutated",
        "variant_tag": new_tag,
        "parent_tag": parent["variant_tag"],
        "change_description": change_desc,
        "metrics": w_metrics,
        "monthly_metrics": m_metrics,
    }
    if rolled_back_from:
        outcome["rolled_back_from"] = rolled_back_from
        outcome["rollback_reason"] = rollback_reason
    return outcome


async def run_all_live_trader_autoresearch(
    *,
    mode: str = "auto",
    track_id: str = "all",
    dry_run: bool = False,
    force: bool = False,
    cold_start: bool | None = None,
    today: date | None = None,
    sb_client: Any = None,
) -> dict[str, dict[str, Any]]:
    """Run weekly autoresearch and rollback checks across selected live intraday trader tracks."""
    if mode not in VALID_LIVE_AUTORESEARCH_MODES:
        valid_modes = ", ".join(sorted(VALID_LIVE_AUTORESEARCH_MODES))
        raise ValueError(f"Invalid mode '{mode}' for live-trader-autoresearch. Valid options: {valid_modes}")
    if track_id == "all":
        selected = list(LIVE_TRADER_TRACKS.values())
    elif track_id in LIVE_TRADER_TRACKS:
        selected = [LIVE_TRADER_TRACKS[track_id]]
    else:
        valid = ", ".join(sorted(LIVE_TRADER_TRACKS))
        raise ValueError(f"Unknown live trader track_id '{track_id}'. Valid options: all, {valid}")
    results: dict[str, dict[str, Any]] = {}
    for cfg in selected:
        try:
            results[cfg.owner_id] = await run_live_trader_autoresearch_for_track(
                cfg,
                mode=mode,
                dry_run=dry_run,
                force=force,
                cold_start=cold_start,
                today=today,
                sb_client=sb_client,
            )
        except Exception as exc:
            logger.exception("Live trader autoresearch failed for track %s", cfg.owner_id)
            results[cfg.owner_id] = {"track_id": cfg.owner_id, "action": "error", "error": type(exc).__name__}
    return results
