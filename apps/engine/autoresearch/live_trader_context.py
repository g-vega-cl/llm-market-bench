"""Prompt lineage, trade receipt, and recent-turn context builders for live trader autoresearch."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from typing import Any

from autoresearch.live_trader_metrics import LiveTraderTrackConfig, normalize_baseline_weekly_score
from core.config import logger
from core.time_utils import EASTERN_TZ
from trading.live_prompt_store import parse_jev_btc_criteria, split_live_trader_prompt


def fetch_variants(sb: Any, config: LiveTraderTrackConfig) -> list[dict[str, Any]]:
    """Fetch non-backtest prompt_experiments rows for a live trader track ordered newest-first."""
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
        ts = parse_json_dict(row.get("trades_summary"))
        tech = ts.get("technicals") if isinstance(ts.get("technicals"), dict) else {}
        raw = tech.get("last_close")
    try:
        val = float(raw) if raw is not None else 0.0
    except (TypeError, ValueError):
        return None
    return val if val > 0 else None


def fetch_turn_count(sb: Any, config: LiveTraderTrackConfig, start_iso: str, end_exclusive_iso: str) -> int:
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


def _parse_iso_timestamp(raw: Any) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _benchmark_span_ok(start_ts: Any, end_ts: Any, *, min_hours: float = 12.0) -> bool:
    if not start_ts or not end_ts or str(start_ts) == str(end_ts):
        return False
    start_dt = _parse_iso_timestamp(start_ts)
    end_dt = _parse_iso_timestamp(end_ts)
    if start_dt is None or end_dt is None:
        return False
    return (end_dt - start_dt).total_seconds() >= (min_hours * 3600.0)


def _extract_price_pair(rows: list[dict[str, Any]]) -> tuple[Any, float] | None:
    for row in rows:
        raw_price = row.get("price")
        if raw_price is None:
            continue
        try:
            price = float(raw_price)
        except (TypeError, ValueError):
            continue
        if price > 0:
            return row.get("fetched_at"), price
    return None


def fetch_benchmark_return_pct(
    sb: Any,
    config: LiveTraderTrackConfig,
    start_date: date,
    end_exclusive_iso: str,
    *,
    activity_start_iso: str | None = None,
) -> float | None:
    """Compute benchmark return % over [start_date, end_exclusive_iso) using bounded boundary queries."""
    tickers = [config.benchmark_ticker]
    if config.benchmark_ticker == "BTC/USD":
        tickers.append("BTCUSD")

    bench_start_iso = activity_start_iso or start_date.isoformat()
    for sym in tickers:
        try:
            first_res = (
                sb.table("price_history")
                .select("fetched_at, price")
                .eq("ticker", sym)
                .gte("fetched_at", bench_start_iso)
                .lt("fetched_at", end_exclusive_iso)
                .order("fetched_at", desc=False)
                .limit(5)
                .execute()
            )
            last_res = (
                sb.table("price_history")
                .select("fetched_at, price")
                .eq("ticker", sym)
                .gte("fetched_at", bench_start_iso)
                .lt("fetched_at", end_exclusive_iso)
                .order("fetched_at", desc=True)
                .limit(5)
                .execute()
            )
            first_rows = first_res.data if isinstance(getattr(first_res, "data", None), list) else []
            last_rows = last_res.data if isinstance(getattr(last_res, "data", None), list) else []
            start_pair = _extract_price_pair(first_rows)
            end_pair = _extract_price_pair(last_rows)
            if start_pair and end_pair and _benchmark_span_ok(start_pair[0], end_pair[0]):
                return ((end_pair[1] - start_pair[1]) / start_pair[1]) * 100.0
        except Exception:
            logger.exception("Failed to query price_history benchmark for %s", sym)

    try:
        cols = "created_at, last_close:trades_summary->technicals->>last_close"
        first_res = (
            sb.table("market_feeling")
            .select(cols)
            .eq("owner_id", config.owner_id)
            .eq("ticker", config.ticker)
            .gte("created_at", bench_start_iso)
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
            .gte("created_at", bench_start_iso)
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
        if start_pair and end_pair and _benchmark_span_ok(start_pair[0], end_pair[0]):
            return ((end_pair[1] - start_pair[1]) / start_pair[1]) * 100.0
    except Exception:
        logger.exception("Failed to query market_feeling scalar benchmark fallback for %s", config.owner_id)
    return None


def fetch_portfolio_id(sb: Any, config: LiveTraderTrackConfig) -> str | None:
    """Resolve the portfolio UUID for a live trader owner_id (returns None if missing)."""
    p_res = sb.table("portfolios").select("id, owner_id").eq("owner_id", config.owner_id).limit(1).execute()
    p_rows = getattr(p_res, "data", None)
    if not isinstance(p_rows, list) or not p_rows or not p_rows[0].get("id"):
        logger.warning("Portfolio lookup returned no row for live trader %s", config.owner_id)
        return None
    return str(p_rows[0]["id"])


def activity_window_bounds_utc(start_date: date, end_date: date) -> tuple[str, str]:
    """Return contiguous UTC ISO bounds anchored to the 20:00 America/New_York weekly slot."""
    start_utc = datetime.combine(start_date, time(20, 0), tzinfo=EASTERN_TZ).astimezone(UTC).isoformat()
    end_utc = datetime.combine(end_date, time(20, 0), tzinfo=EASTERN_TZ).astimezone(UTC).isoformat()
    return start_utc, end_utc


def fetch_track_window_data(
    sb: Any,
    config: LiveTraderTrackConfig,
    start_date: date,
    end_date: date,
    *,
    portfolio_id: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, float | None] | None:
    """Fetch snapshots, trades (with reasoning & realized_pnl), turn count, and benchmark return for one window."""
    resolved_pid = portfolio_id or fetch_portfolio_id(sb, config)
    if not resolved_pid:
        return None
    start_iso = start_date.isoformat()
    activity_start_iso, end_exclusive_iso = activity_window_bounds_utc(start_date, end_date)

    snap_res = (
        sb.table("portfolio_performance")
        .select("date, total_equity")
        .eq("portfolio_id", resolved_pid)
        .gte("date", start_iso)
        .lte("date", end_date.isoformat())
        .order("date", desc=False)
        .execute()
    )
    snapshots = snap_res.data if isinstance(getattr(snap_res, "data", None), list) else []

    trade_res = (
        sb.table("trades")
        .select("id, signal, price, quantity, realized_pnl, reasoning, executed_at")
        .eq("portfolio_id", resolved_pid)
        .gte("executed_at", activity_start_iso)
        .lt("executed_at", end_exclusive_iso)
        .order("executed_at", desc=False)
        .execute()
    )
    trades = trade_res.data if isinstance(getattr(trade_res, "data", None), list) else []
    turn_count = fetch_turn_count(sb, config, activity_start_iso, end_exclusive_iso)
    bench_pct = fetch_benchmark_return_pct(
        sb, config, start_date, end_exclusive_iso, activity_start_iso=activity_start_iso
    )
    return snapshots, trades, turn_count, bench_pct


def parse_json_dict(val: Any) -> dict[str, Any]:
    """Safely coerce a dict or JSON-encoded object string to a dict."""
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


def _clean_text(raw: Any, max_len: int) -> str:
    text = " ".join(str(raw or "").split())
    if len(text) <= max_len:
        return text
    return f"{text[: max_len - 3].rstrip()}..."


def _turn_dedupe_key(row: dict[str, Any]) -> str:
    row_id = row.get("id")
    if row_id is not None and str(row_id).strip():
        return f"id:{row_id}"
    return f"ts:{row.get('created_at')}|dir:{row.get('market_direction')}|why:{row.get('why_explanation')}"


def fetch_recent_live_turns(
    sb: Any,
    config: LiveTraderTrackConfig,
    start_iso: str,
    end_exclusive_iso: str,
    *,
    limit: int = 20,
    non_hold_limit: int = 10,
) -> list[dict[str, Any]]:
    """Fetch recent scalar turns plus earlier-window non-HOLD turns without pulling bars JSONB."""
    cols = (
        "id, created_at, market_direction, confidence_score, why_explanation, "
        "action:trades_summary->>action, "
        "prompt_variant_tag:trades_summary->>prompt_variant_tag"
    )
    try:
        res = (
            sb.table("market_feeling")
            .select(cols)
            .eq("owner_id", config.owner_id)
            .eq("ticker", config.ticker)
            .gte("created_at", start_iso)
            .lt("created_at", end_exclusive_iso)
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        raw_recent = getattr(res, "data", None)
        recent_rows = raw_recent if isinstance(raw_recent, list) else []
    except Exception:
        logger.exception("Failed to fetch recent market_feeling turns for %s", config.owner_id)
        return []

    non_hold_rows: list[dict[str, Any]] = []
    if non_hold_limit > 0:
        try:
            nh_res = (
                sb.table("market_feeling")
                .select(cols)
                .eq("owner_id", config.owner_id)
                .eq("ticker", config.ticker)
                .neq("market_direction", "NEUTRAL")
                .gte("created_at", start_iso)
                .lt("created_at", end_exclusive_iso)
                .order("created_at", desc=True)
                .limit(non_hold_limit)
                .execute()
            )
            raw_nh = getattr(nh_res, "data", None)
            non_hold_rows = raw_nh if isinstance(raw_nh, list) else []
        except Exception:
            logger.exception("Failed to fetch non-HOLD market_feeling turns for %s", config.owner_id)

    seen: set[str] = set()
    merged: list[dict[str, Any]] = []
    for row in [*recent_rows, *non_hold_rows]:
        if not isinstance(row, dict):
            continue
        key = _turn_dedupe_key(row)
        if key not in seen:
            seen.add(key)
            merged.append(row)
    merged.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
    return merged


def format_trade_receipts(trades: Sequence[dict[str, Any]], *, limit: int = 15) -> str:
    """Format executed trades with prices, realized P&L outcomes, and trader reasoning."""
    recent = list(trades)[-limit:]
    if not recent:
        return "- No executed trades"

    lines: list[str] = []
    for trade in recent:
        ts = str(trade.get("executed_at") or "")[:16]
        signal = str(trade.get("signal") or "").upper()
        qty = trade.get("quantity")
        price = float(trade.get("price") or 0.0)
        parts = [f"- {ts} {signal} qty={qty} @ ${price:,.2f}"]
        raw_pnl = trade.get("realized_pnl")
        if raw_pnl is not None and signal in {"SELL", "COVER"}:
            parts.append(f"realized_pnl={float(raw_pnl):+,.2f}".replace("+", "+$").replace("-", "-$"))
        reason = _clean_text(trade.get("reasoning"), 180)
        if reason:
            parts.append(f"reason: {reason}")
        lines.append(" | ".join(parts))
    return "\n".join(lines)


def _extract_turn_action(row: dict[str, Any]) -> str:
    raw = row.get("action")
    if not raw:
        raw = parse_json_dict(row.get("trades_summary")).get("action")
    if not raw:
        direction = str(row.get("market_direction") or "").upper()
        raw = "BUY" if direction == "BULLISH" else "SELL" if direction == "BEARISH" else "HOLD"
    return str(raw).upper()


def _extract_turn_tag(row: dict[str, Any]) -> str | None:
    raw = row.get("prompt_variant_tag") or parse_json_dict(row.get("trades_summary")).get("prompt_variant_tag")
    text = str(raw).strip() if raw else ""
    return text or None


def format_recent_turns(
    turns: Sequence[dict[str, Any]],
    *,
    sample_limit: int = 8,
    total_window_turns: int | None = None,
) -> str:
    """Summarize sampled turn action counts, conviction, prompt tags, and rationales."""
    if not turns:
        return "- No recent turn decisions recorded"

    counts = {"BUY": 0, "SELL": 0, "SHORT": 0, "COVER": 0, "HOLD": 0}
    convictions: list[int] = []
    tags: list[str] = []
    for row in turns:
        action = _extract_turn_action(row)
        counts[action] = counts.get(action, 0) + 1
        conf = row.get("confidence_score")
        if isinstance(conf, (int, float)):
            convictions.append(int(conf))
        tag = _extract_turn_tag(row)
        if tag and tag not in tags:
            tags.append(tag)

    avg_conv = round(sum(convictions) / len(convictions)) if convictions else 0
    tag_note = f" | tags={', '.join(tags[:3])}" if tags else ""
    scope_note = (
        f"sampled {len(turns)} of {int(total_window_turns)} 7d turns; newest + non-HOLDs"
        if total_window_turns is not None
        else f"sampled {len(turns)} turns; newest + earlier non-HOLDs"
    )
    summary = (
        f"Summary ({scope_note}): "
        f"BUY={counts['BUY']}, SELL={counts['SELL']}, SHORT={counts['SHORT']}, "
        f"COVER={counts['COVER']}, HOLD={counts['HOLD']}, avg_conviction={avg_conv}{tag_note}"
    )

    non_holds = [r for r in turns if _extract_turn_action(r) != "HOLD"]
    holds = [r for r in turns if _extract_turn_action(r) == "HOLD"]
    take_nh = non_holds[: max(sample_limit // 2, sample_limit - len(holds))]
    take_h = holds[: max(0, sample_limit - len(take_nh))]
    sampled = sorted([*take_nh, *take_h], key=lambda r: str(r.get("created_at") or ""), reverse=True)

    lines = [summary]
    for row in sampled:
        ts = str(row.get("created_at") or "")[:16]
        action = _extract_turn_action(row)
        conf = row.get("confidence_score")
        conf_str = f" ({int(conf)}%)" if isinstance(conf, (int, float)) else ""
        tag = _extract_turn_tag(row)
        tag_str = f" [{tag}]" if tag else ""
        why = _clean_text(row.get("why_explanation"), 160)
        lines.append(f"- {ts} {action}{conf_str}{tag_str}: {why or 'No rationale recorded'}")
    return "\n".join(lines)


def _format_variant_strategy_excerpt(row: dict[str, Any], config: LiveTraderTrackConfig) -> str:
    content = str(row.get("prompt_content") or "")
    if config.is_jev:
        criteria = parse_jev_btc_criteria(content)
        return (
            f"BUY={_clean_text(criteria['BUY'], 120)} | "
            f"SELL={_clean_text(criteria['SELL'], 120)} | "
            f"SHORT={_clean_text(criteria['SHORT'], 120)} | "
            f"COVER={_clean_text(criteria['COVER'], 120)} | "
            f"HOLD={_clean_text(criteria['HOLD'], 120)}"
        )
    _, mutable, _ = split_live_trader_prompt(content, header=config.header, default_mutable=config.default_mutable)
    return _clean_text(mutable, 320)


def _format_variant_metrics(metrics: dict[str, Any], config: LiveTraderTrackConfig) -> str:
    """Format a variant's metrics with explicit evaluation horizon and weekly-equivalent score."""
    parts: list[str] = []
    window_days = metrics.get("window_days")
    snap_days = metrics.get("snapshot_days")
    if isinstance(window_days, (int, float)):
        parts.append(f"window={int(window_days)}d")
    elif isinstance(snap_days, (int, float)):
        parts.append(f"window={int(snap_days)}snaps")

    raw_score = metrics.get("score")
    if isinstance(raw_score, (int, float)):
        score_val = float(raw_score)
        weekly_eq = normalize_baseline_weekly_score(metrics, config)
        if weekly_eq is not None and abs(weekly_eq - score_val) > 1e-6:
            parts.append(f"score={score_val:.2f}(weekly_eq={weekly_eq:.2f})")
        else:
            parts.append(f"score={score_val:.2f}")

    if isinstance(metrics.get("return_pct"), (int, float)):
        parts.append(f"ret={float(metrics['return_pct']):+.2f}%")
    if isinstance(metrics.get("max_drawdown_pct"), (int, float)):
        parts.append(f"dd={float(metrics['max_drawdown_pct']):.2f}%")
    if isinstance(metrics.get("trade_count"), (int, float)):
        parts.append(f"trades={int(metrics['trade_count'])}")
    return f" | {' '.join(parts)}" if parts else " | unscored"


def format_past_prompt_history(
    variants: Sequence[dict[str, Any]],
    config: LiveTraderTrackConfig,
    *,
    limit: int = 6,
) -> str:
    """Render recent prompt_experiments lineage with statuses, metrics, insights, and prompt text."""
    if not variants:
        return "- No prior prompt experiments recorded"

    ordered = sorted(variants, key=lambda r: str(r.get("created_at") or r.get("week_start") or ""), reverse=True)
    pinned = [r for r in ordered if str(r.get("status") or "").lower() in {"active", "baseline"}]
    others = [r for r in ordered if str(r.get("status") or "").lower() not in {"active", "baseline"}]
    selected = [*pinned, *others][:limit]
    lines: list[str] = []
    for row in selected:
        tag = str(row.get("variant_tag") or "unknown")
        status = str(row.get("status") or "unknown")
        week_start = str(row.get("week_start") or str(row.get("created_at") or "")[:10])
        parent = row.get("parent_tag") or "root"
        metrics_str = _format_variant_metrics(parse_json_dict(row.get("metrics")), config)
        ro = parse_json_dict(row.get("research_output"))

        entry_lines = [f"- {tag} ({status}, start={week_start}, parent={parent}{metrics_str})"]
        for label, value in (
            ("change", _clean_text(row.get("change_description"), 180)),
            ("rollback", _clean_text(ro.get("rollback_reason"), 180)),
            ("insight", _clean_text(ro.get("research_insight"), 180)),
            ("prompt", _format_variant_strategy_excerpt(row, config)),
        ):
            if value:
                entry_lines.append(f"  {label}: {value}")
        lines.append("\n".join(entry_lines))
    return "\n".join(lines)


def build_live_mutation_prompt(
    config: LiveTraderTrackConfig,
    current_content: str,
    weekly_metrics: dict[str, Any],
    monthly_metrics: dict[str, Any] | None,
    trades: Sequence[dict[str, Any]],
    *,
    variants: Sequence[dict[str, Any]] = (),
    recent_turns: Sequence[dict[str, Any]] = (),
    rollback_reason: str | None = None,
    cold_start: bool = False,
) -> str:
    """Build the weekly live-trader autoresearcher prompt with dual-horizon metrics and full history."""
    reset_note = (
        "COLD START: Ignore the prior strategy and propose a fresh, principled intraday approach.\n"
        if cold_start
        else ""
    )
    rollback_section = (
        f"\n### ROLLBACK ALERT:\nPrior active variant was rolled back: {rollback_reason}\n"
        "You are mutating from the restored baseline; avoid repeating the failure mode above.\n"
        if rollback_reason
        else ""
    )
    weekly_block = json.dumps(weekly_metrics, indent=2)
    monthly_block = json.dumps(monthly_metrics or {}, indent=2)
    history_block = format_past_prompt_history(variants, config)
    trades_block = format_trade_receipts(trades)
    raw_turn_count = weekly_metrics.get("turn_count")
    total_window_turns = int(raw_turn_count) if isinstance(raw_turn_count, (int, float)) else None
    turns_block = format_recent_turns(recent_turns, total_window_turns=total_window_turns)

    shared_context = (
        f"{rollback_section}\n"
        f"### 7-DAY METRICS (PRIMARY WEEKLY EVALUATION):\n```json\n{weekly_block}\n```\n\n"
        f"### 30-DAY METRICS (BROADER REGIME CONTEXT):\n```json\n{monthly_block}\n```\n\n"
        f"### PAST PROMPT EXPERIMENTS & PERFORMANCE:\n{history_block}\n\n"
        f"### RECENT EXECUTED TRADES (REASONS & OUTCOMES):\n{trades_block}\n\n"
        f"### RECENT TURN DECISIONS (INCLUDING HOLDS):\n{turns_block}\n\n"
    )

    if config.is_jev:
        current_criteria = parse_jev_btc_criteria(current_content)
        return (
            f"You optimize the BUY/SELL/SHORT/COVER/HOLD classification criteria for {config.owner_id} "
            f"trading 24/7 {config.ticker} (+/-25% long/short cap, weekly cadence).\n"
            f"Score = return_pct - 0.5*max_drawdown_pct + 0.25*alpha_vs_exposure_matched_benchmark.\n{reset_note}"
            f"{shared_context}"
            f"### CURRENT CRITERIA (PARENT TO IMPROVE):\n```json\n{json.dumps(current_criteria, indent=2)}\n```\n\n"
            "Propose improved BUY, SELL, SHORT, COVER, and HOLD criteria using lessons from past prompts, trade outcomes, and turns."
        )

    _, current_mutable, _ = split_live_trader_prompt(
        current_content, header=config.header, default_mutable=config.default_mutable
    )
    return (
        f"You optimize the mutable analytical strategy prompt for {config.owner_id} "
        f"trading {config.ticker} intraday (weekly cadence).\n"
        f"Score = return_pct - 0.5*max_drawdown_pct + 0.25*alpha_vs_exposure_matched_benchmark.\n{reset_note}"
        "Do NOT include identity lines, stale-tape rules, or the JSON output schema.\n"
        f"{shared_context}"
        f"### CURRENT MUTABLE STRATEGY (PARENT TO IMPROVE):\n```text\n{current_mutable}\n```\n\n"
        "Propose a concise, concrete strategy improvement (2-5 sentences) grounded in past prompts and trade outcomes."
    )
