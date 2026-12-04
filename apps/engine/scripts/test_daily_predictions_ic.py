"""Hermetic unit tests for daily_predictions Pearson IC, Spearman Rank-IC, and sized PnL."""

from __future__ import annotations

import pytest

from scripts.daily_predictions_ic import audit_daily_predictions_ic


def test_audit_daily_predictions_ic_sign_normalizes_down_magnitude_and_empty_slice():
    rows = [
        {
            "target_date": "2026-11-02",
            "ticker": "SPY",
            "model_name": "deepseek-flash",
            "predicted_direction": "UP",
            "confidence": 120.0,
            "expected_return_pct": 1.0,
            "open_price": 500.0,
            "close_price": 505.0,
        },
        {
            "target_date": "2026-11-03",
            "ticker": "SPY",
            "model_name": "deepseek-flash",
            "predicted_direction": "UP",
            "confidence": 65.0,
            "expected_return_pct": 0.4,
            "open_price": 505.0,
            "close_price": 507.02,
        },
        {
            "target_date": "2026-11-04",
            "ticker": "SPY",
            "model_name": "deepseek-flash",
            "predicted_direction": "DOWN",
            "confidence": 75.0,
            "expected_return_pct": 0.6,
            "open_price": 507.0,
            "close_price": 501.93,
        },
        {
            "target_date": "2026-11-05",
            "ticker": "SPY",
            "model_name": "deepseek-flash",
            "predicted_direction": "HOLD",
            "confidence": None,
            "expected_return_pct": "",
            "open_price": 502.0,
            "close_price": 503.0,
        },
    ]
    rep = audit_daily_predictions_ic(rows=rows, model_name="deepseek-flash", ticker="SPY")
    assert rep["signal_ic_pearson"] == pytest.approx(1.0, abs=0.05)
    assert rep["signal_rank_ic_spearman"] == pytest.approx(1.0, abs=0.01)
    assert rep["expected_return_rank_ic_spearman"] == pytest.approx(1.0, abs=0.01)
    assert rep["sized_cumulative_return_pct"] > 0.0

    small = audit_daily_predictions_ic(rows=rows[:2], model_name="deepseek-flash", ticker="SPY")
    assert small["signal_ic_pearson"] is None and small["signal_rank_ic_spearman"] is None
    const_rows = [{**r, "predicted_direction": "UP", "confidence": 75.0} for r in rows[:3]]
    const_rep = audit_daily_predictions_ic(rows=const_rows, model_name="deepseek-flash", ticker="SPY")
    assert const_rep["signal_ic_pearson"] is None and const_rep["signal_rank_ic_spearman"] is None

    pooled = audit_daily_predictions_ic(rows=rows)
    assert pooled["sized_cumulative_return_pct"] is None and pooled["sized_annualized_sharpe"] is None

    empty_slice = audit_daily_predictions_ic(
        rows=[{"target_date": "2026-11-02", "ticker": "SPY", "model_name": "deepseek-flash", "open_price": None}],
        model_name="deepseek-flash",
        ticker="SPY",
    )
    assert empty_slice["sample_size"] == 0 and empty_slice["sized_cumulative_return_pct"] is None


def test_audit_daily_predictions_ic_handles_extreme_overflow_and_opposite_signs():
    extreme_ic = audit_daily_predictions_ic(
        rows=[
            {
                "target_date": "2026-11-02",
                "ticker": "SPY",
                "model_name": "m1",
                "predicted_direction": "UP",
                "confidence": 80.0,
                "open_price": 1e-200,
                "close_price": 1.0,
            }
        ],
        model_name="m1",
        ticker="SPY",
    )
    assert extreme_ic["sample_size"] == 0 and extreme_ic["sized_cumulative_return_pct"] is None

    overflow_ic = audit_daily_predictions_ic(
        rows=[
            {
                "target_date": "2026-11-01",
                "ticker": "SPY",
                "model_name": "m1",
                "predicted_direction": "DOWN",
                "confidence": 60.0,
                "expected_return_pct": 1e308,
                "open_price": 100.0,
                "close_price": 99.0,
            },
            {
                "target_date": "2026-11-02",
                "ticker": "SPY",
                "model_name": "m1",
                "predicted_direction": "UP",
                "confidence": 70.0,
                "expected_return_pct": 1e308,
                "open_price": 101.0,
                "close_price": 102.0,
            },
            {
                "target_date": "2026-11-03",
                "ticker": "SPY",
                "model_name": "m1",
                "predicted_direction": "UP",
                "confidence": 80.0,
                "expected_return_pct": 1e308 + 1e292,
                "open_price": 102.0,
                "close_price": 104.0,
            },
        ],
        model_name="m1",
        ticker="SPY",
    )
    assert overflow_ic["expected_return_rank_ic_spearman"] is not None
