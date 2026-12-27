"""Hermetic tests for live trader exposure-matched metrics, rollback rules, and weekly gates."""

from __future__ import annotations

from datetime import date

import pytest

from autoresearch.live_trader_metrics import (
    LIVE_TRADER_TRACKS,
    compute_live_trader_metrics,
    compute_max_drawdown_pct,
    evaluate_weekly_rollback,
    normalize_baseline_weekly_score,
    should_run_weekly_live_mutation,
)


def test_compute_max_drawdown_and_exposure_matched_score():
    assert compute_max_drawdown_pct([10000.0, 10200.0, 9996.0, 10100.0]) == pytest.approx(2.0)
    assert compute_max_drawdown_pct([10000.0]) == 0.0

    snapshots = [
        {"date": "2026-12-01", "total_equity": 10000.0},
        {"date": "2026-12-02", "total_equity": 10200.0},
        {"date": "2026-12-03", "total_equity": 9996.0},
        {"date": "2026-12-04", "total_equity": 10150.0},
    ]
    trades = [
        {"signal": "BUY", "realized_pnl": 0.0},
        {"signal": "SELL", "realized_pnl": 50.0},
        {"signal": "SELL", "realized_pnl": -10.0},
    ]
    metrics = compute_live_trader_metrics(
        snapshots=snapshots,
        trades=trades,
        turn_count=20,
        benchmark_return_pct=5.0,
        exposure_cap=0.20,
    )
    assert metrics["return_pct"] == pytest.approx(1.5)
    assert metrics["max_drawdown_pct"] == pytest.approx(2.0)
    assert metrics["benchmark_available"] is True
    assert metrics["exposure_matched_benchmark_pct"] == pytest.approx(1.0)
    assert metrics["alpha_pct"] == pytest.approx(0.5)
    assert metrics["score"] == pytest.approx(0.625)
    assert metrics["win_rate_pct"] == pytest.approx(50.0)


def test_weekly_rollback_triggers_for_spy_and_btc_thresholds():
    spy_cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    btc_cfg = LIVE_TRADER_TRACKS["live-btc-trader"]

    # Baseline is never rolled back
    should_rb, status, _ = evaluate_weekly_rollback(
        {"turn_count": 0, "max_drawdown_pct": 10.0, "return_pct": -5.0, "trade_count": 5},
        None,
        spy_cfg,
        is_active_mutated=False,
    )
    assert (should_rb, status) == (False, None)

    # Partial < 7d window skips rollback checks (holiday weekend guard)
    should_rb, status, reason = evaluate_weekly_rollback(
        {"turn_count": 0, "max_drawdown_pct": 0.0, "return_pct": 0.0, "trade_count": 0},
        None,
        spy_cfg,
        is_active_mutated=True,
        elapsed_days=2,
    )
    assert (should_rb, status) == (False, None)
    assert reason == "insufficient_variant_age:2d<7d"

    # Dead agent crash (< 3 turns in 7d)
    should_rb, status, reason = evaluate_weekly_rollback(
        {"turn_count": 2, "max_drawdown_pct": 0.0, "return_pct": 0.0, "trade_count": 0},
        None,
        spy_cfg,
        is_active_mutated=True,
    )
    assert should_rb is True and status == "crashed"
    assert "Dead agent" in reason

    # Drawdown breach (SPY cap 1.5%, BTC cap 3.0%)
    should_rb, status, _ = evaluate_weekly_rollback(
        {"turn_count": 50, "max_drawdown_pct": 1.6, "return_pct": -0.5, "trade_count": 4},
        None,
        spy_cfg,
        is_active_mutated=True,
    )
    assert should_rb is True and status == "discarded"

    should_rb, _, _ = evaluate_weekly_rollback(
        {"turn_count": 50, "max_drawdown_pct": 2.5, "return_pct": -0.5, "trade_count": 4},
        None,
        btc_cfg,
        is_active_mutated=True,
    )
    assert should_rb is False

    # Underperformance vs BOTH exposure-matched benchmark AND baseline pace with >= 3 trades
    should_rb, status, _ = evaluate_weekly_rollback(
        {
            "turn_count": 50,
            "max_drawdown_pct": 1.0,
            "return_pct": -1.8,
            "benchmark_available": True,
            "exposure_matched_benchmark_pct": 0.2,
            "trade_count": 3,
        },
        {"return_pct": 0.8, "snapshot_days": 28},
        btc_cfg,
        is_active_mutated=True,
    )
    assert should_rb is True and status == "discarded"

    # Missing benchmark skips perf-lag rollback
    should_rb, _, _ = evaluate_weekly_rollback(
        {
            "turn_count": 50,
            "max_drawdown_pct": 1.0,
            "return_pct": -1.8,
            "benchmark_available": False,
            "exposure_matched_benchmark_pct": None,
            "trade_count": 3,
        },
        {"return_pct": 4.0, "snapshot_days": 20},
        spy_cfg,
        is_active_mutated=True,
    )
    assert should_rb is False


def test_should_run_weekly_live_mutation_gates():
    # Insufficient weekly snapshots blocks mutation
    ok, reason = should_run_weekly_live_mutation(date(2026, 12, 27), [], snapshot_days=2, min_snapshots=3)
    assert ok is False and reason == "insufficient_history:2<3"

    # Seed baseline row does not block first weekly mutation on any day of the month (not restricted to days 1-7)
    seed_only = [{"week_start": "2026-12-27", "parent_tag": None, "experiment_type": "baseline"}]
    ok, reason = should_run_weekly_live_mutation(date(2026, 12, 27), seed_only, snapshot_days=5, min_snapshots=5)
    assert ok is True and reason == "weekly_window_open"

    # Mutated variant within cooldown (< 6 days) blocks re-mutation
    mutated = [{"week_start": "2026-12-24", "parent_tag": "seed-1", "experiment_type": "incremental"}]
    ok, reason = should_run_weekly_live_mutation(date(2026, 12, 27), mutated, snapshot_days=5, min_snapshots=5)
    assert ok is False and reason == "already_mutated_this_week"

    # Mutated variant 6+ days ago opens the weekly window
    ok, reason = should_run_weekly_live_mutation(date(2026, 12, 30), mutated, snapshot_days=5, min_snapshots=5)
    assert ok is True and reason == "weekly_window_open"

    # Force bypasses both history and cooldown gates
    ok, reason = should_run_weekly_live_mutation(
        date(2026, 12, 25), mutated, snapshot_days=1, min_snapshots=5, force=True
    )
    assert ok is True and reason == "forced"


def test_normalize_baseline_weekly_score_scales_legacy_monthly_and_keeps_weekly():
    spy_cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    btc_cfg = LIVE_TRADER_TRACKS["live-btc-trader"]

    assert normalize_baseline_weekly_score(None, spy_cfg) is None
    assert normalize_baseline_weekly_score({}, spy_cfg) is None
    # Explicit 7d weekly metrics stay unscaled
    assert normalize_baseline_weekly_score(
        {"score": 0.8, "window_days": 7, "snapshot_days": 5}, spy_cfg
    ) == pytest.approx(0.8)
    # Explicit 30d metrics scale to weekly pace
    assert normalize_baseline_weekly_score(
        {"score": 2.8, "window_days": 28, "snapshot_days": 20}, spy_cfg
    ) == pytest.approx(0.7)
    # Legacy monthly metrics without window_days scale by snapshot_days / snapshots_per_week
    assert normalize_baseline_weekly_score({"score": 2.0, "snapshot_days": 28}, btc_cfg) == pytest.approx(0.5)
    assert normalize_baseline_weekly_score({"score": 1.2, "snapshot_days": 6}, btc_cfg) == pytest.approx(1.2)
