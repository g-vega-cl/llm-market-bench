"""Monthly prompt/criteria autoresearch and weekly underperformance rollback for live SPY/BTC traders."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

from autoresearch.live_trader_metrics import (
    LIVE_TRADER_TRACKS,
    LiveTraderTrackConfig,
    compute_live_trader_metrics,
    evaluate_weekly_rollback,
    should_run_monthly_live_mutation,
)
from core.config import AUTORESEARCH_MODEL, logger
from core.db import get_db_client
from trading.live_prompt_store import (
    build_live_trader_system_prompt,
    clear_live_prompt_cache,
    format_jev_btc_criteria,
    parse_jev_btc_criteria,
    split_live_trader_prompt,
)


class LiveStrategyMutationResponse(BaseModel):
    """Structured LLM mutation for an intraday trader's mutable analytical strategy text."""

    new_strategy: str = Field(..., description="Updated analytical strategy instructions (no header or JSON schema).")
    change_description: str = Field(..., description="One sentence explaining what changed and why.")
    experiment_type: str = Field(default="incremental", description="'incremental' or 'radical'.")
    research_insight: str = Field(..., description="Concise durable takeaway to store in long-term memory.")
    confidence: int = Field(ge=0, le=100, description="Confidence in this mutation (0-100).")


class LiveJevCriteriaMutationResponse(BaseModel):
    """Structured LLM mutation for Jev's BTC/USD BUY/SELL/HOLD classification criteria."""

    criteria_buy: str = Field(..., description="Updated criteria describing when Jev should output BUY.")
    criteria_sell: str = Field(..., description="Updated criteria describing when Jev should output SELL.")
    criteria_hold: str = Field(..., description="Updated criteria describing when Jev should output HOLD.")
    change_description: str = Field(..., description="One sentence explaining what changed and why.")
    experiment_type: str = Field(default="incremental", description="'incremental' or 'radical'.")
    research_insight: str = Field(..., description="Concise durable takeaway to store in long-term memory.")
    confidence: int = Field(ge=0, le=100, description="Confidence in this mutation (0-100).")


def _parse_json_dict(val: Any) -> dict[str, Any]:
    if isinstance(val, dict):
        return val
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            return parsed if isinstance(parsed, dict) else {}
        except (json.JSONDecodeError, TypeError):
            logger.warning("Failed to parse JSON dict in live_trader_autoresearch")
            return {}
    return {}


def _is_mutated_variant(variant: dict[str, Any] | None) -> bool:
    if not variant or str(variant.get("status") or "").lower() != "active":
        return False
    if _parse_json_dict(variant.get("research_output")).get("is_restored_baseline"):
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
    ro = _parse_json_dict(variant.get("research_output"))
    for raw in (ro.get("activated_at"), variant.get("week_start"), variant.get("created_at")):
        parsed = _parse_iso_date(raw)
        if parsed is not None:
            return parsed
    return None


def _select_best_baseline(variants: list[dict[str, Any]], exclude_tag: str | None = None) -> dict[str, Any] | None:
    """Return the highest-scoring non-discarded/non-crashed variant (preferring baseline rows)."""
    candidates = [
        v
        for v in variants
        if v.get("variant_tag") != exclude_tag and str(v.get("status") or "").lower() not in {"discarded", "crashed"}
    ]
    if not candidates:
        return None

    def _sort_key(row: dict[str, Any]) -> tuple[int, float, str]:
        is_base = 1 if (row.get("status") == "baseline" or row.get("experiment_type") == "baseline") else 0
        score = _parse_json_dict(row.get("metrics")).get("score")
        score_val = float(score) if isinstance(score, (int, float)) else -1e9
        return (is_base, score_val, str(row.get("created_at") or ""))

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


def _fetch_variants(sb: Any, config: LiveTraderTrackConfig) -> list[dict[str, Any]]:
    res = (
        sb.table("prompt_experiments")
        .select("*")
        .eq("prompt_name", config.prompt_name)
        .eq("track_id", config.owner_id)
        .eq("is_backtest", False)
        .order("created_at", desc=True)
        .execute()
    )
    rows = getattr(res, "data", None)
    return rows if isinstance(rows, list) else []


def _extract_last_close_scalar(row: dict[str, Any] | None) -> float | None:
    if not isinstance(row, dict):
        return None
    raw = row.get("last_close")
    if raw is None:
        ts = _parse_json_dict(row.get("trades_summary"))
        tech = ts.get("technicals") if isinstance(ts.get("technicals"), dict) else {}
        raw = tech.get("last_close")
    try:
        val = float(raw) if raw is not None else 0.0
    except (TypeError, ValueError):
        return None
    return val if val > 0 else None


def _fetch_turn_count(
    sb: Any,
    config: LiveTraderTrackConfig,
    start_iso: str,
    end_exclusive_iso: str,
) -> int:
    """Count market_feeling turns using HEAD count=exact (never downloads bars JSONB)."""
    res = (
        sb.table("market_feeling")
        .select("id", count="exact", head=True)
        .eq("owner_id", config.owner_id)
        .eq("ticker", config.ticker)
        .gte("created_at", start_iso)
        .lt("created_at", end_exclusive_iso)
        .execute()
    )
    count = getattr(res, "count", None)
    if isinstance(count, int):
        return count
    rows = getattr(res, "data", None)
    return len(rows) if isinstance(rows, list) else 0


def _fetch_benchmark_return_pct(
    sb: Any,
    config: LiveTraderTrackConfig,
    start_date: date,
    end_exclusive_iso: str,
) -> float | None:
    tickers = [config.benchmark_ticker]
    if config.benchmark_ticker == "BTC/USD":
        tickers.append("BTCUSD")

    for sym in tickers:
        try:
            res = (
                sb.table("price_history")
                .select("fetched_at, price")
                .eq("ticker", sym)
                .gte("fetched_at", start_date.isoformat())
                .lt("fetched_at", end_exclusive_iso)
                .order("fetched_at", desc=False)
                .execute()
            )
            rows = getattr(res, "data", None)
            prices = [
                float(r["price"])
                for r in (rows if isinstance(rows, list) else [])
                if r.get("price") is not None and float(r["price"]) > 0
            ]
            if len(prices) >= 2:
                return ((prices[-1] - prices[0]) / prices[0]) * 100.0
        except Exception:
            logger.exception("Failed to query price_history benchmark for %s", sym)

    # Fallback: fetch ONLY the oldest and newest scalar last_close (avoids pulling bars JSONB arrays).
    try:
        cols = "created_at, last_close:trades_summary->technicals->>last_close"
        first_res = (
            sb.table("market_feeling")
            .select(cols)
            .eq("owner_id", config.owner_id)
            .eq("ticker", config.ticker)
            .gte("created_at", start_date.isoformat())
            .lt("created_at", end_exclusive_iso)
            .order("created_at", desc=False)
            .limit(5)
            .execute()
        )
        last_res = (
            sb.table("market_feeling")
            .select(cols)
            .eq("owner_id", config.owner_id)
            .eq("ticker", config.ticker)
            .gte("created_at", start_date.isoformat())
            .lt("created_at", end_exclusive_iso)
            .order("created_at", desc=True)
            .limit(5)
            .execute()
        )
        first_rows = first_res.data if isinstance(getattr(first_res, "data", None), list) else []
        last_rows = last_res.data if isinstance(getattr(last_res, "data", None), list) else []
        start_pair = next(
            ((r.get("created_at"), p) for r in first_rows if (p := _extract_last_close_scalar(r)) is not None),
            None,
        )
        end_pair = next(
            ((r.get("created_at"), p) for r in last_rows if (p := _extract_last_close_scalar(r)) is not None),
            None,
        )
        if start_pair and end_pair and start_pair[0] != end_pair[0]:
            return ((end_pair[1] - start_pair[1]) / start_pair[1]) * 100.0
    except Exception:
        logger.exception("Failed to query market_feeling scalar benchmark fallback for %s", config.owner_id)
    return None


def _fetch_track_window_data(
    sb: Any,
    config: LiveTraderTrackConfig,
    start_date: date,
    end_date: date,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, float | None] | None:
    p_res = sb.table("portfolios").select("id, owner_id").eq("owner_id", config.owner_id).limit(1).execute()
    p_rows = getattr(p_res, "data", None)
    if not isinstance(p_rows, list) or not p_rows or not p_rows[0].get("id"):
        logger.warning("Portfolio lookup returned no row for live trader %s", config.owner_id)
        return None
    portfolio_id = str(p_rows[0]["id"])
    start_iso = start_date.isoformat()
    end_exclusive_iso = (end_date + timedelta(days=1)).isoformat()

    snap_res = (
        sb.table("portfolio_performance")
        .select("date, total_equity")
        .eq("portfolio_id", portfolio_id)
        .gte("date", start_iso)
        .lte("date", end_date.isoformat())
        .order("date", desc=False)
        .execute()
    )
    snapshots = snap_res.data if isinstance(getattr(snap_res, "data", None), list) else []

    trade_res = (
        sb.table("trades")
        .select("id, signal, price, quantity, realized_pnl, executed_at")
        .eq("portfolio_id", portfolio_id)
        .gte("executed_at", start_iso)
        .lt("executed_at", end_exclusive_iso)
        .order("executed_at", desc=False)
        .execute()
    )
    trades = trade_res.data if isinstance(getattr(trade_res, "data", None), list) else []
    turn_count = _fetch_turn_count(sb, config, start_iso, end_exclusive_iso)
    bench_pct = _fetch_benchmark_return_pct(sb, config, start_date, end_exclusive_iso)
    return snapshots, trades, turn_count, bench_pct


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
        repaired = _select_best_baseline(variants)
        if repaired is not None:
            if not dry_run and repaired.get("variant_tag"):
                is_baseline_row = str(repaired.get("status") or "").lower() == "baseline"
                restored_ro = {
                    **_parse_json_dict(repaired.get("research_output")),
                    "activated_at": today.isoformat(),
                    **({"is_restored_baseline": True} if is_baseline_row else {}),
                }
                (
                    sb.table("prompt_experiments")
                    .update({"status": "active", "research_output": restored_ro})
                    .eq("variant_tag", repaired["variant_tag"])
                    .eq("track_id", config.owner_id)
                    .execute()
                )
                repaired = {**repaired, "status": "active", "research_output": restored_ro}
                clear_live_prompt_cache()
                logger.warning(
                    "Repaired zero-active prompt_experiments state for %s by reactivating %s",
                    config.owner_id,
                    repaired["variant_tag"],
                )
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
        "week_end": (today + timedelta(days=30)).isoformat(),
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
) -> dict[str, Any]:
    if not dry_run:
        # Activate restored baseline FIRST so a partial write never leaves zero active rows.
        is_baseline_row = str(best_baseline.get("status") or "").lower() == "baseline"
        # Stamp activated_at in research_output without mutating week_start (preserves monthly dedupe semantics).
        restored_ro = {
            **_parse_json_dict(best_baseline.get("research_output")),
            "activated_at": today.isoformat(),
            **({"is_restored_baseline": True} if is_baseline_row else {}),
        }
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
                    .update({"status": rb_status, "metrics": w_metrics})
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
    return {
        "track_id": config.owner_id,
        "action": "rolled_back" if not dry_run else "dry_run_rollback",
        "reverted_from": active["variant_tag"],
        "reverted_to": best_baseline["variant_tag"],
        "reason": rb_reason,
        "metrics": w_metrics,
    }


def _promote_new_active_variant(
    sb: Any,
    config: LiveTraderTrackConfig,
    variants: list[dict[str, Any]],
    active: dict[str, Any],
    parent: dict[str, Any],
    demote_status: str,
    new_tag: str,
    new_content: str,
    change_desc: str,
    insight: str,
    exp_type: str,
    confidence: int,
    m_metrics: dict[str, Any],
    today: date,
    use_cold: bool,
    save_memory: Callable[..., None],
) -> None:
    # Insert new active variant FIRST so an insert failure never leaves zero active rows.
    sb.table("prompt_experiments").insert(
        {
            "variant_tag": new_tag,
            "prompt_name": config.prompt_name,
            "prompt_content": new_content,
            "track_id": config.owner_id,
            "week_start": today.isoformat(),
            "week_end": (today + timedelta(days=30)).isoformat(),
            "metrics": {},
            "status": "active",
            "experiment_type": exp_type,
            "parent_tag": parent["variant_tag"],
            "change_description": change_desc,
            "research_output": {
                "research_insight": insight,
                "confidence": confidence,
                "prior_metrics": m_metrics,
                "is_cold_start": use_cold,
                "activated_at": today.isoformat(),
            },
            "is_backtest": False,
        }
    ).execute()
    (
        sb.table("prompt_experiments")
        .update({"status": demote_status, "metrics": m_metrics})
        .eq("variant_tag", active["variant_tag"])
        .eq("track_id", config.owner_id)
        .execute()
    )
    if demote_status == "baseline":
        for row in variants:
            tag = row.get("variant_tag")
            if tag and tag != active["variant_tag"] and row.get("status") == "baseline":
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
            content=f"[{config.owner_id.upper()} MONTHLY AUTORESEARCH] {insight}",
            metadata={"track_id": config.owner_id, "variant_tag": new_tag, "score": m_metrics["score"]},
            importance_score=7,
        )


async def _generate_live_mutation(
    config: LiveTraderTrackConfig,
    current_content: str,
    metrics: dict[str, Any],
    trades: list[dict[str, Any]],
    *,
    cold_start: bool,
    meta_llm_client: Any = None,
) -> tuple[str, str, str, str, int]:
    owns_client = meta_llm_client is None
    if owns_client:
        from core.llm.clients import get_deepseek_client

        meta_llm_client = get_deepseek_client()

    trade_lines = [
        f"- {t.get('executed_at', '')[:16]} {t.get('signal')} qty={t.get('quantity')} @ ${float(t.get('price') or 0):,.2f}"
        for t in trades[-12:]
    ]
    metrics_block = json.dumps(metrics, indent=2)
    reset_note = (
        "\nCOLD START: Ignore the prior strategy and propose a fresh, principled intraday approach.\n"
        if cold_start
        else ""
    )

    try:
        if config.is_jev:
            current_criteria = parse_jev_btc_criteria(current_content)
            prompt = (
                f"You optimize the BUY/SELL/HOLD classification criteria for {config.owner_id} "
                f"trading 24/7 spot {config.ticker} (20% equity cap on BUY, 100% exit on SELL).\n"
                f"Score = return_pct - 0.5*max_drawdown_pct + 0.25*alpha_vs_0.20x_benchmark.{reset_note}\n\n"
                f"### 30-DAY METRICS:\n```json\n{metrics_block}\n```\n\n"
                f"### RECENT TRADES:\n{chr(10).join(trade_lines) or '- No executed trades'}\n\n"
                f"### CURRENT CRITERIA:\n```json\n{json.dumps(current_criteria, indent=2)}\n```\n\n"
                "Propose improved BUY, SELL, and HOLD criteria maximizing risk-adjusted return without over-trading."
            )
            call = meta_llm_client.chat.completions.create(
                model=AUTORESEARCH_MODEL,
                response_model=LiveJevCriteriaMutationResponse,
                messages=[{"role": "user", "content": prompt}],
            )
            resp = await call if asyncio.iscoroutine(call) or hasattr(call, "__await__") else call
            new_content = format_jev_btc_criteria(
                {"BUY": resp.criteria_buy, "SELL": resp.criteria_sell, "HOLD": resp.criteria_hold}
            )
        else:
            _, current_mutable, _ = split_live_trader_prompt(
                current_content, header=config.header, default_mutable=config.default_mutable
            )
            prompt = (
                f"You optimize the mutable analytical strategy prompt for {config.owner_id} "
                f"trading {config.ticker} intraday (20% equity cap on BUY, 100% exit on SELL).\n"
                f"Score = return_pct - 0.5*max_drawdown_pct + 0.25*alpha_vs_0.20x_benchmark.{reset_note}\n"
                "Do NOT include identity lines, stale-tape rules, or the JSON output schema.\n\n"
                f"### 30-DAY METRICS:\n```json\n{metrics_block}\n```\n\n"
                f"### RECENT TRADES:\n{chr(10).join(trade_lines) or '- No executed trades'}\n\n"
                f"### CURRENT MUTABLE STRATEGY:\n```text\n{current_mutable}\n```\n\n"
                "Propose a concise, concrete strategy improvement (2-5 sentences)."
            )
            call = meta_llm_client.chat.completions.create(
                model=AUTORESEARCH_MODEL,
                response_model=LiveStrategyMutationResponse,
                messages=[{"role": "user", "content": prompt}],
            )
            resp = await call if asyncio.iscoroutine(call) or hasattr(call, "__await__") else call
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
    """Run weekly rollback check and/or monthly prompt ratchet for one live intraday trader track."""
    today = today or datetime.now(UTC).date()
    sb = sb_client or get_db_client()
    save_memory = record_memory_fn or _default_record_memory

    variants = _fetch_variants(sb, config)
    active, variants = _ensure_baseline_variant(sb, config, variants, today, dry_run)
    best_baseline = _select_best_baseline(variants, exclude_tag=active.get("variant_tag"))

    if mode in ("auto", "weekly"):
        w_start = today - timedelta(days=7)
        activated_on = _variant_activation_date(active)
        if activated_on is not None and activated_on > w_start:
            w_start = activated_on
        elapsed_days = max(0, (today - w_start).days)

        if elapsed_days < config.min_weekly_elapsed_days:
            if mode == "weekly":
                return {
                    "track_id": config.owner_id,
                    "action": "kept",
                    "reason": f"insufficient_variant_age:{elapsed_days}d<{config.min_weekly_elapsed_days}d",
                }
        else:
            window_data = _fetch_track_window_data(sb, config, w_start, today)
            if window_data is None:
                return {"track_id": config.owner_id, "action": "skipped", "reason": "portfolio_not_found"}
            w_snaps, w_trades, w_turns, w_bench = window_data
            w_metrics = compute_live_trader_metrics(w_snaps, w_trades, w_turns, w_bench, config.exposure_cap)
            base_metrics = _parse_json_dict(best_baseline.get("metrics")) if best_baseline else None
            should_rb, rb_status, rb_reason = evaluate_weekly_rollback(
                w_metrics,
                base_metrics,
                config,
                is_active_mutated=_is_mutated_variant(active),
                elapsed_days=elapsed_days,
            )
            if should_rb and best_baseline and rb_status:
                return _apply_weekly_rollback(
                    sb, config, active, best_baseline, rb_status, rb_reason, w_metrics, today, dry_run, save_memory
                )
            if mode == "weekly":
                return {"track_id": config.owner_id, "action": "kept", "reason": rb_reason, "metrics": w_metrics}

    m_window = _fetch_track_window_data(sb, config, today - timedelta(days=30), today)
    if m_window is None:
        return {"track_id": config.owner_id, "action": "skipped", "reason": "portfolio_not_found"}
    m_snaps, m_trades, m_turns, m_bench = m_window
    m_metrics = compute_live_trader_metrics(m_snaps, m_trades, m_turns, m_bench, config.exposure_cap)
    run_monthly, gate_reason = should_run_monthly_live_mutation(
        today,
        variants,
        m_metrics["snapshot_days"],
        config.min_monthly_snapshots,
        force=force,
        bypass_calendar_day=(mode == "monthly"),
    )
    if not run_monthly:
        return {"track_id": config.owner_id, "action": "skipped", "reason": gate_reason, "metrics": m_metrics}

    base_score = _parse_json_dict(best_baseline.get("metrics")).get("score") if best_baseline else None
    demote_status = (
        "discarded"
        if best_baseline and isinstance(base_score, (int, float)) and m_metrics["score"] < float(base_score)
        else "baseline"
    )
    parent = best_baseline if demote_status == "discarded" and best_baseline else active
    use_cold = bool(cold_start) if cold_start is not None else False
    new_content, change_desc, insight, exp_type, confidence = await _generate_live_mutation(
        config,
        str(parent.get("prompt_content") or _default_prompt_content(config)),
        m_metrics,
        m_trades,
        cold_start=use_cold,
        meta_llm_client=meta_llm_client,
    )
    new_tag = f"live-{config.owner_id}-{today.strftime('%Y%m')}-{uuid.uuid4().hex[:6]}"
    if not dry_run:
        _promote_new_active_variant(
            sb,
            config,
            variants,
            active,
            parent,
            demote_status,
            new_tag,
            new_content,
            change_desc,
            insight,
            exp_type,
            confidence,
            m_metrics,
            today,
            use_cold,
            save_memory,
        )

    return {
        "track_id": config.owner_id,
        "action": "dry_run_mutated" if dry_run else "mutated",
        "variant_tag": new_tag,
        "parent_tag": parent["variant_tag"],
        "change_description": change_desc,
        "metrics": m_metrics,
    }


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
    """Run monthly autoresearch / weekly rollback across selected live intraday trader tracks."""
    if mode not in {"auto", "weekly", "monthly"}:
        raise ValueError(f"Invalid mode '{mode}' for live-trader-autoresearch. Valid options: auto, weekly, monthly")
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
