"""Hermetic TDD suite for live SPY significance, promotion verdict, and CUSUM decay."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from audit.strategy_trust import (
    adjust_p_values,
    always_valid_seq_p,
    classify_verdict,
    compute_active_returns,
    compute_capm_hac,
    compute_max_drawdown_pct,
    detect_cusum_decay,
    evaluate_portfolio_cohort,
    moving_block_bootstrap_p,
)


def _trading_dates(n: int, start: date = date(2025, 1, 2)) -> list[date]:
    days: list[date] = []
    cur = start
    while len(days) < n:
        if cur.weekday() < 5:
            days.append(cur)
        cur += timedelta(days=1)
    return days


def test_compute_active_returns_aligns_overlapping_dates_only():
    dates = _trading_dates(5)
    eq = [(dates[0], 10000.0), (dates[1], 10100.0), (dates[3], 10201.0), (dates[4], 10303.01)]
    spy = {dates[0]: 500.0, dates[1]: 502.5, dates[2]: 504.0, dates[3]: 505.0, dates[4]: 505.0}

    aligned = compute_active_returns(eq, spy)
    # Overlapping dates are d0, d1, d3, d4 -> 3 return steps
    assert len(aligned) == 3
    assert aligned[0][0] == dates[1]
    assert pytest.approx(aligned[0][1], abs=1e-6) == 0.01
    assert pytest.approx(aligned[0][2], abs=1e-6) == 0.005
    assert pytest.approx(aligned[0][3], abs=1e-6) == 0.005


def test_max_drawdown_pct_is_unmasked():
    assert compute_max_drawdown_pct([100.0, 120.0, 90.0, 110.0]) == pytest.approx(25.0, abs=1e-6)
    assert compute_max_drawdown_pct([100.0, 105.0, 110.0]) == 0.0


def test_always_valid_seq_p_controls_false_positives_under_daily_peeking():
    rng = np.random.default_rng(12345)
    false_positives = 0
    trials = 200
    for _ in range(trials):
        noise = rng.normal(0.0, 0.01, size=250)
        if always_valid_seq_p(noise) < 0.05:
            false_positives += 1
    assert false_positives / trials <= 0.05


def test_planted_positive_edge_is_detected_across_all_tests():
    rng = np.random.default_rng(42)
    n = 350
    r_spy = rng.normal(0.0003, 0.01, size=n)
    # Planted +3.0 IR daily alpha (~15 bps/day over 0.8% daily tracking error)
    alpha_daily = 0.0018
    d = rng.normal(alpha_daily, 0.008, size=n)
    r_p = r_spy + d

    ann_alpha, beta, p_alpha = compute_capm_hac(r_p, r_spy)
    p_boot = moving_block_bootstrap_p(d, n_boot=500, seed=42)
    p_seq = always_valid_seq_p(d)

    assert ann_alpha > 10.0
    assert 0.7 < beta < 1.3
    assert p_alpha < 0.05
    assert p_boot < 0.05
    assert p_seq < 0.05


def test_detect_cusum_decay_flips_after_regime_break():
    # 120 days of steady edge followed by 65 days of steady bleed
    good = np.full(120, 0.0015) + np.tile([0.002, -0.002], 60) * 0.25
    bleed = np.full(65, -0.0030) + np.tile([0.001, -0.001], 33)[:65] * 0.25
    d = np.concatenate([good, bleed])

    is_decaying, cusum_z, rolling_60d = detect_cusum_decay(d)
    assert is_decaying is True
    assert cusum_z >= 2.0
    assert rolling_60d < 0.0


def test_adjust_p_values_applies_bh_and_holm_across_cohort():
    raw = [0.001, 0.03, 0.20, 0.80]
    q_bh, p_holm = adjust_p_values(raw)
    assert q_bh[0] < 0.01
    assert p_holm[0] == pytest.approx(0.004, abs=1e-9)
    assert q_bh[1] > raw[1]
    assert all(0.0 <= v <= 1.0 for v in q_bh + p_holm)


def test_classify_verdict_is_mutually_exclusive_and_enforces_audit_rails():
    assert (
        classify_verdict(
            live_days=200,
            total_trades=40,
            is_stale=False,
            is_decaying=True,
            excess_return_pct=12.0,
            capm_alpha_annualized=8.0,
            p_seq=0.01,
            q_bh=0.01,
            alpaca_match_pct=100.0,
            auditor_passed=True,
        )[0]
        == "DECAYING"
    )

    assert (
        classify_verdict(
            live_days=30,
            total_trades=20,
            is_stale=False,
            is_decaying=False,
            excess_return_pct=10.0,
            capm_alpha_annualized=10.0,
            p_seq=0.01,
            q_bh=0.01,
            alpaca_match_pct=100.0,
            auditor_passed=True,
        )[0]
        == "COLLECTING DATA"
    )

    assert (
        classify_verdict(
            live_days=200,
            total_trades=40,
            is_stale=False,
            is_decaying=False,
            excess_return_pct=18.0,
            capm_alpha_annualized=14.0,
            p_seq=0.01,
            q_bh=0.02,
            alpaca_match_pct=98.0,
            auditor_passed=True,
        )[0]
        == "PROMOTED"
    )

    # Missing Alpaca receipts blocks promotion even with strong statistical edge
    assert (
        classify_verdict(
            live_days=200,
            total_trades=40,
            is_stale=False,
            is_decaying=False,
            excess_return_pct=18.0,
            capm_alpha_annualized=14.0,
            p_seq=0.01,
            q_bh=0.02,
            alpaca_match_pct=80.0,
            auditor_passed=True,
        )[0]
        == "NO EDGE"
    )


def test_evaluate_portfolio_cohort_produces_promoted_and_no_edge_rows():
    rng = np.random.default_rng(99)
    dates = _trading_dates(301)
    spy_closes: dict[date, float] = {}
    spy_px = 500.0
    r_spy = rng.normal(0.0003, 0.009, size=300)
    spy_closes[dates[0]] = spy_px
    for idx, r in enumerate(r_spy):
        spy_px *= 1.0 + r
        spy_closes[dates[idx + 1]] = spy_px

    winner_eq = [(dates[0], 10000.0)]
    loser_eq = [(dates[0], 10000.0)]
    w_val = 10000.0
    l_val = 10000.0
    w_noise = rng.normal(0.0018, 0.005, size=300)
    l_noise = rng.normal(-0.0005, 0.005, size=300)
    for idx, r in enumerate(r_spy):
        w_val *= 1.0 + r + w_noise[idx]
        l_val *= 1.0 + r + l_noise[idx]
        winner_eq.append((dates[idx + 1], w_val))
        loser_eq.append((dates[idx + 1], l_val))

    rows = evaluate_portfolio_cohort(
        portfolios=[
            {
                "portfolio_id": "p-win",
                "equity_series": winner_eq,
                "total_trades": 50,
                "last_trade_at": f"{dates[-1].isoformat()}T15:50:00+00:00",
                "alpaca_match_pct": 100.0,
                "auditor_passed": True,
                "auditor_checked_at": f"{dates[-1].isoformat()}T21:00:00+00:00",
            },
            {
                "portfolio_id": "p-lose",
                "equity_series": loser_eq,
                "total_trades": 50,
                "last_trade_at": f"{dates[-1].isoformat()}T15:50:00+00:00",
                "alpaca_match_pct": 100.0,
                "auditor_passed": True,
                "auditor_checked_at": f"{dates[-1].isoformat()}T21:00:00+00:00",
            },
        ],
        spy_closes=spy_closes,
        as_of_date=dates[-1],
    )
    by_id = {r["portfolio_id"]: r for r in rows}
    assert by_id["p-win"]["verdict"] == "PROMOTED"
    assert by_id["p-lose"]["verdict"] == "NO EDGE"
    assert by_id["p-win"]["cohort_size"] == 2
    assert by_id["p-win"]["q_bh"] < 0.05
    assert by_id["p-win"]["p_seq"] < 0.05
