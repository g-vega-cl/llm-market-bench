"""Prompt lineage, trade receipt, and recent-turn context builders for live trader autoresearch."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

from autoresearch.live_trader_metrics import LiveTraderTrackConfig
from core.config import logger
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


def fetch_benchmark_return_pct(
    sb: Any,
    config: LiveTraderTrackConfig,
    start_date: date,
    end_exclusive_iso: str,
) -> float | None:
    """Compute benchmark return % over [start_date, end_exclusive_iso) from price_history or scalar fallback."""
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


def fetch_track_window_data(
    sb: Any,
    config: LiveTraderTrackConfig,
    start_date: date,
    end_date: date,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, float | None] | None:
    """Fetch snapshots, trades (with reasoning & realized_pnl), turn count, and benchmark return for one window."""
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
        .select("id, signal, price, quantity, realized_pnl, reasoning, executed_at")
        .eq("portfolio_id", portfolio_id)
        .gte("executed_at", start_iso)
        .lt("executed_at", end_exclusive_iso)
        .order("executed_at", desc=False)
        .execute()
    )
    trades = trade_res.data if isinstance(getattr(trade_res, "data", None), list) else []
    turn_count = fetch_turn_count(sb, config, start_iso, end_exclusive_iso)
    bench_pct = fetch_benchmark_return_pct(sb, config, start_date, end_exclusive_iso)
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


def fetch_recent_live_turns(
    sb: Any,
    config: LiveTraderTrackConfig,
    start_iso: str,
    end_exclusive_iso: str,
    *,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Fetch recent scalar turn decisions from market_feeling without pulling bars JSONB."""
    cols = (
        "created_at, market_direction, confidence_score, why_explanation, "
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
        rows = getattr(res, "data", None)
        return rows if isinstance(rows, list) else []
    except Exception:
        logger.exception("Failed to fetch recent market_feeling turns for %s", config.owner_id)
        return []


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
        if raw_pnl is not None and (signal == "SELL" or float(raw_pnl) != 0.0):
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


def format_recent_turns(turns: Sequence[dict[str, Any]], *, sample_limit: int = 8) -> str:
    """Summarize recent turn action counts, conviction, prompt tags, and sample rationales."""
    if not turns:
        return "- No recent turn decisions recorded"

    counts = {"BUY": 0, "SELL": 0, "HOLD": 0}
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
    summary = (
        f"Summary ({len(turns)} recent turns): "
        f"BUY={counts['BUY']}, SELL={counts['SELL']}, HOLD={counts['HOLD']}, avg_conviction={avg_conv}{tag_note}"
    )

    non_holds = [r for r in turns if _extract_turn_action(r) != "HOLD"]
    holds = [r for r in turns if _extract_turn_action(r) == "HOLD"]
    sampled = (non_holds[: sample_limit // 2] + holds)[:sample_limit]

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
        compact = f"BUY={criteria['BUY']} | SELL={criteria['SELL']} | HOLD={criteria['HOLD']}"
        return _clean_text(compact, 320)
    _, mutable, _ = split_live_trader_prompt(content, header=config.header, default_mutable=config.default_mutable)
    return _clean_text(mutable, 320)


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
    lines: list[str] = []
    for row in ordered[:limit]:
        tag = str(row.get("variant_tag") or "unknown")
        status = str(row.get("status") or "unknown")
        week_start = str(row.get("week_start") or str(row.get("created_at") or "")[:10])
        parent = row.get("parent_tag") or "root"
        metrics = parse_json_dict(row.get("metrics"))
        ro = parse_json_dict(row.get("research_output"))

        metric_parts: list[str] = []
        if isinstance(metrics.get("score"), (int, float)):
            metric_parts.append(f"score={float(metrics['score']):.2f}")
        if isinstance(metrics.get("return_pct"), (int, float)):
            metric_parts.append(f"ret={float(metrics['return_pct']):+.2f}%")
        if isinstance(metrics.get("max_drawdown_pct"), (int, float)):
            metric_parts.append(f"dd={float(metrics['max_drawdown_pct']):.2f}%")
        if isinstance(metrics.get("trade_count"), (int, float)):
            metric_parts.append(f"trades={int(metrics['trade_count'])}")
        metrics_str = f" | {' '.join(metric_parts)}" if metric_parts else " | unscored"

        entry_lines = [f"- {tag} ({status}, start={week_start}, parent={parent}{metrics_str})"]
        change = _clean_text(row.get("change_description"), 180)
        if change:
            entry_lines.append(f"  change: {change}")
        rollback_reason = _clean_text(ro.get("rollback_reason"), 180)
        if rollback_reason:
            entry_lines.append(f"  rollback: {rollback_reason}")
        insight = _clean_text(ro.get("research_insight"), 180)
        if insight:
            entry_lines.append(f"  insight: {insight}")
        excerpt = _format_variant_strategy_excerpt(row, config)
        if excerpt:
            entry_lines.append(f"  prompt: {excerpt}")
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
        "\nCOLD START: Ignore the prior strategy and propose a fresh, principled intraday approach.\n"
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
    turns_block = format_recent_turns(recent_turns)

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
            f"You optimize the BUY/SELL/HOLD classification criteria for {config.owner_id} "
            f"trading 24/7 spot {config.ticker} (weekly cadence).\n"
            f"Score = return_pct - 0.5*max_drawdown_pct + 0.25*alpha_vs_exposure_matched_benchmark.{reset_note}"
            f"{shared_context}"
            f"### CURRENT CRITERIA (PARENT TO IMPROVE):\n```json\n{json.dumps(current_criteria, indent=2)}\n```\n\n"
            "Propose improved BUY, SELL, and HOLD criteria using lessons from past prompts, trade outcomes, and turns."
        )

    _, current_mutable, _ = split_live_trader_prompt(
        current_content, header=config.header, default_mutable=config.default_mutable
    )
    return (
        f"You optimize the mutable analytical strategy prompt for {config.owner_id} "
        f"trading {config.ticker} intraday (weekly cadence).\n"
        f"Score = return_pct - 0.5*max_drawdown_pct + 0.25*alpha_vs_exposure_matched_benchmark.{reset_note}"
        "Do NOT include identity lines, stale-tape rules, or the JSON output schema."
        f"{shared_context}"
        f"### CURRENT MUTABLE STRATEGY (PARENT TO IMPROVE):\n```text\n{current_mutable}\n```\n\n"
        "Propose a concise, concrete strategy improvement (2-5 sentences) grounded in past prompts and trade outcomes."
    )
