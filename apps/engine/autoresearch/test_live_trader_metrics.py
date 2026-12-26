"""Hermetic tests for live trader exposure-matched metrics, rollback rules, and monthly gates."""

from __future__ import annotations

from datetime import date

import pytest

from autoresearch.live_trader_metrics import (
    LIVE_TRADER_TRACKS,
    compute_live_trader_metrics,
    compute_max_drawdown_pct,
    evaluate_weekly_rollback,
    should_run_monthly_live_mutation,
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


def test_should_run_monthly_live_mutation_gates():
    ok, reason = should_run_monthly_live_mutation(date(2026, 12, 15), [], snapshot_days=30, min_snapshots=25)
    assert ok is False and reason == "outside_monthly_window"

    ok, reason = should_run_monthly_live_mutation(date(2027, 1, 3), [], snapshot_days=10, min_snapshots=25)
    assert ok is False and "insufficient_history" in reason

    seed_only = [{"week_start": "2027-01-01", "parent_tag": None, "experiment_type": "baseline"}]
    ok, reason = should_run_monthly_live_mutation(date(2027, 1, 3), seed_only, snapshot_days=26, min_snapshots=25)
    assert ok is True and reason == "monthly_window_open"

    mutated = [{"week_start": "2027-01-02", "parent_tag": "seed-1", "experiment_type": "incremental"}]
    ok, reason = should_run_monthly_live_mutation(date(2027, 1, 5), mutated, snapshot_days=28, min_snapshots=25)
    assert ok is False and reason == "already_mutated_this_month"

    ok, reason = should_run_monthly_live_mutation(
        date(2027, 1, 15), mutated, snapshot_days=2, min_snapshots=25, force=True
    )
    assert ok is True and reason == "forced"
