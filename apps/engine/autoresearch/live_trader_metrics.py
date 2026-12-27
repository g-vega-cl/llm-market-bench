"""Exposure-matched metrics, weekly rollback rules, and weekly mutation gates for live intraday traders."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from trading.live_prompt_store import (
    LIVE_BTC_DEFAULT_MUTABLE,
    LIVE_BTC_HEADER,
    LIVE_BTC_JEV_PROMPT_NAME,
    LIVE_BTC_JEV_TRACK_ID,
    LIVE_BTC_PROMPT_NAME,
    LIVE_BTC_TRACK_ID,
    LIVE_SPY_DEFAULT_MUTABLE,
    LIVE_SPY_HEADER,
    LIVE_SPY_PROMPT_NAME,
    LIVE_SPY_TRACK_ID,
)


@dataclass(frozen=True)
class LiveTraderTrackConfig:
    """Static scoring, cadence, and rollback configuration for one live intraday trader track."""

    owner_id: str
    prompt_name: str
    ticker: str
    benchmark_ticker: str
    is_jev: bool = False
    header: str = ""
    default_mutable: str = ""
    exposure_cap: float = 0.20
    snapshots_per_week: float = 7.0
    min_weekly_elapsed_days: int = 7
    min_weekly_snapshots: int = 5
    weekly_mutation_cooldown_days: int = 7
    weekly_dd_rollback_pct: float = 3.0
    weekly_underperf_rollback_pct: float = 1.5
    min_weekly_trades_for_perf_rollback: int = 3
    min_weekly_turns_alive: int = 3


LIVE_TRADER_TRACKS: dict[str, LiveTraderTrackConfig] = {
    LIVE_SPY_TRACK_ID: LiveTraderTrackConfig(
        owner_id=LIVE_SPY_TRACK_ID,
        prompt_name=LIVE_SPY_PROMPT_NAME,
        ticker="SPY",
        benchmark_ticker="SPY",
        is_jev=False,
        header=LIVE_SPY_HEADER,
        default_mutable=LIVE_SPY_DEFAULT_MUTABLE,
        exposure_cap=0.20,
        snapshots_per_week=5.0,
        min_weekly_elapsed_days=7,
        min_weekly_snapshots=3,
        weekly_mutation_cooldown_days=7,
        weekly_dd_rollback_pct=1.5,
        weekly_underperf_rollback_pct=0.75,
        min_weekly_trades_for_perf_rollback=3,
        min_weekly_turns_alive=3,
    ),
    LIVE_BTC_TRACK_ID: LiveTraderTrackConfig(
        owner_id=LIVE_BTC_TRACK_ID,
        prompt_name=LIVE_BTC_PROMPT_NAME,
        ticker="BTC/USD",
        benchmark_ticker="BTC/USD",
        is_jev=False,
        header=LIVE_BTC_HEADER,
        default_mutable=LIVE_BTC_DEFAULT_MUTABLE,
        exposure_cap=0.20,
        min_weekly_snapshots=5,
        weekly_mutation_cooldown_days=7,
        weekly_dd_rollback_pct=3.0,
        weekly_underperf_rollback_pct=1.5,
        min_weekly_trades_for_perf_rollback=3,
        min_weekly_turns_alive=3,
    ),
    LIVE_BTC_JEV_TRACK_ID: LiveTraderTrackConfig(
        owner_id=LIVE_BTC_JEV_TRACK_ID,
        prompt_name=LIVE_BTC_JEV_PROMPT_NAME,
        ticker="BTC/USD",
        benchmark_ticker="BTC/USD",
        is_jev=True,
        exposure_cap=0.20,
        min_weekly_snapshots=5,
        weekly_mutation_cooldown_days=7,
        weekly_dd_rollback_pct=3.0,
        weekly_underperf_rollback_pct=1.5,
        min_weekly_trades_for_perf_rollback=3,
        min_weekly_turns_alive=3,
    ),
}


def compute_max_drawdown_pct(equities: list[float]) -> float:
    """Compute peak-to-trough maximum drawdown as a non-negative percentage."""
    peak = 0.0
    max_dd = 0.0
    for eq in equities:
        if eq <= 0:
            continue
        if eq > peak:
            peak = eq
        elif peak > 0:
            dd = ((peak - eq) / peak) * 100.0
            if dd > max_dd:
                max_dd = dd
    return max_dd


def compute_live_trader_metrics(
    snapshots: list[dict[str, Any]],
    trades: list[dict[str, Any]],
    turn_count: int,
    benchmark_return_pct: float | None,
    exposure_cap: float = 0.20,
    *,
    window_days: int | None = None,
) -> dict[str, Any]:
    """Compute exposure-matched risk-adjusted score for a live intraday trader window."""
    ordered = sorted(
        (s for s in snapshots if s.get("total_equity") is not None),
        key=lambda s: str(s.get("date") or ""),
    )
    equities = [float(s["total_equity"]) for s in ordered if float(s["total_equity"]) > 0]
    snapshot_days = len(equities)
    start_eq = equities[0] if equities else 0.0
    end_eq = equities[-1] if equities else 0.0

    return_pct = ((end_eq - start_eq) / start_eq) * 100.0 if snapshot_days >= 2 and start_eq > 0 else 0.0
    max_dd_pct = compute_max_drawdown_pct(equities)
    bench_available = benchmark_return_pct is not None
    bench_pct = float(benchmark_return_pct) if bench_available else 0.0
    matched_bench_pct = bench_pct * float(exposure_cap)
    alpha_pct = return_pct - matched_bench_pct if bench_available else 0.0
    score = return_pct - 0.5 * max_dd_pct + 0.25 * alpha_pct

    closed_pnls = [
        float(t["realized_pnl"])
        for t in trades
        if str(t.get("signal") or "").upper() in {"SELL", "COVER"} and t.get("realized_pnl") is not None
    ]
    win_rate_pct = (
        round((sum(1 for pnl in closed_pnls if pnl > 0) / len(closed_pnls)) * 100.0, 2) if closed_pnls else None
    )

    result = {
        "score": round(score, 4),
        "return_pct": round(return_pct, 4),
        "max_drawdown_pct": round(max_dd_pct, 4),
        "benchmark_available": bench_available,
        "benchmark_return_pct": round(bench_pct, 4) if bench_available else None,
        "exposure_matched_benchmark_pct": round(matched_bench_pct, 4) if bench_available else None,
        "alpha_pct": round(alpha_pct, 4),
        "win_rate_pct": win_rate_pct,
        "snapshot_days": snapshot_days,
        "trade_count": len(trades),
        "turn_count": int(turn_count),
        "start_equity": round(start_eq, 2),
        "end_equity": round(end_eq, 2),
    }
    if window_days is not None:
        result["window_days"] = int(window_days)
    return result


def evaluate_weekly_rollback(
    metrics: dict[str, Any],
    baseline_metrics: dict[str, Any] | None,
    config: LiveTraderTrackConfig,
    *,
    is_active_mutated: bool,
    elapsed_days: int = 7,
) -> tuple[bool, str | None, str]:
    """Check whether an active mutated live-trader prompt should roll back to baseline."""
    if not is_active_mutated:
        return False, None, "baseline_active"

    if elapsed_days < config.min_weekly_elapsed_days:
        return (
            False,
            None,
            f"insufficient_variant_age:{elapsed_days}d<{config.min_weekly_elapsed_days}d",
        )

    turn_count = int(metrics.get("turn_count") or 0)
    if turn_count < config.min_weekly_turns_alive:
        return (
            True,
            "crashed",
            f"Dead agent: {turn_count} turns in 7d (< {config.min_weekly_turns_alive})",
        )

    max_dd = float(metrics.get("max_drawdown_pct") or 0.0)
    if max_dd >= config.weekly_dd_rollback_pct:
        return (
            True,
            "discarded",
            f"7d max drawdown {max_dd:.2f}% >= {config.weekly_dd_rollback_pct:.2f}% cap",
        )

    trade_count = int(metrics.get("trade_count") or 0)
    has_return_history = ("snapshot_days" not in metrics) or int(metrics.get("snapshot_days") or 0) >= 2
    bench_available = bool(
        metrics.get("benchmark_available", metrics.get("exposure_matched_benchmark_pct") is not None)
    )
    if trade_count >= config.min_weekly_trades_for_perf_rollback and bench_available and has_return_history:
        return_pct = float(metrics.get("return_pct") or 0.0)
        matched_bench = float(metrics.get("exposure_matched_benchmark_pct") or 0.0)
        baseline_pace = 0.0
        if baseline_metrics:
            b_ret = float(baseline_metrics.get("return_pct") or 0.0)
            b_window = baseline_metrics.get("window_days")
            if isinstance(b_window, (int, float)) and b_window > 0:
                baseline_weeks = max(1.0, float(b_window) / 7.0)
            else:
                b_days = float(baseline_metrics.get("snapshot_days") or (config.snapshots_per_week * 4.0))
                baseline_weeks = max(1.0, b_days / config.snapshots_per_week)
            baseline_pace = b_ret / baseline_weeks

        lag_vs_bench = matched_bench - return_pct
        lag_vs_baseline = baseline_pace - return_pct
        threshold = config.weekly_underperf_rollback_pct
        if lag_vs_bench >= threshold and lag_vs_baseline >= threshold:
            return (
                True,
                "discarded",
                (
                    f"7d return {return_pct:+.2f}% lags both {config.exposure_cap:.2f}x benchmark "
                    f"({matched_bench:+.2f}%) and baseline pace ({baseline_pace:+.2f}%) by >= {threshold:.2f}%"
                ),
            )

    return False, None, "within_bounds"


def normalize_baseline_weekly_score(
    baseline_metrics: dict[str, Any] | None,
    config: LiveTraderTrackConfig,
) -> float | None:
    """Return baseline score on a 7-day weekly scale (scales legacy 30-day baselines)."""
    if not baseline_metrics:
        return None
    raw_score = baseline_metrics.get("score")
    if not isinstance(raw_score, (int, float)):
        return None
    score = float(raw_score)
    window_days = baseline_metrics.get("window_days")
    if isinstance(window_days, (int, float)) and window_days > 10:
        return score / max(1.0, float(window_days) / 7.0)
    if window_days is None:
        snap_days = baseline_metrics.get("snapshot_days")
        if isinstance(snap_days, (int, float)) and float(snap_days) > (config.snapshots_per_week * 1.5):
            return score / max(1.0, float(snap_days) / config.snapshots_per_week)
    return score


def _parse_iso_day(raw: Any) -> date | None:
    text = str(raw or "")[:10]
    if len(text) != 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def should_run_weekly_live_mutation(
    today: date,
    existing_variants: list[dict[str, Any]],
    snapshot_days: int,
    min_snapshots: int,
    *,
    cooldown_days: int = 7,
    force: bool = False,
) -> tuple[bool, str]:
    """Gate weekly prompt mutations on minimum trailing snapshots and once-per-week cooldown."""
    if force:
        return True, "forced"
    if snapshot_days < min_snapshots:
        return False, f"insufficient_history:{snapshot_days}<{min_snapshots}"

    for row in existing_variants:
        if not row.get("parent_tag") or str(row.get("experiment_type") or "").lower() == "baseline":
            continue
        stamp = _parse_iso_day(row.get("week_start") or row.get("created_at"))
        if stamp is not None and 0 <= (today - stamp).days < cooldown_days:
            return False, "already_mutated_this_week"

    return True, "weekly_window_open"
