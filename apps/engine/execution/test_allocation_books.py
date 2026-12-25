"""Hermetic tests for the allocation-book signals and target-weight order diff."""

from datetime import date
from uuid import UUID

import pytest

from execution.allocation_books import (
    CASH_TICKER,
    FACTOR_CORE_TARGETS,
    SYS_FACTOR_CORE_OWNER_ID,
    SYS_TREND_TSM_OWNER_ID,
    annualized_vol,
    compute_rebalance_orders,
    current_weights,
    factor_core_needs_rebalance,
    is_first_session_of_month,
    monthly_decision_id,
    sector_momentum_weights,
    trailing_return,
    tsm_weights,
)


def _series(n: int = 300, drift: float = 0.0, swing: float = 0.0, start: float = 100.0) -> list[float]:
    """Ascending closes: constant drift plus an alternating +/- swing (controls volatility)."""
    closes = [start]
    for i in range(1, n):
        shock = swing if i % 2 else -swing
        closes.append(closes[-1] * (1.0 + drift + shock))
    return closes


def test_trailing_return_uses_skip_window_and_rejects_short_history():
    closes = [100.0, 110.0, 121.0, 133.1]
    assert trailing_return(closes, 3) == pytest.approx(0.331)
    assert trailing_return(closes, 2, skip=1) == pytest.approx(0.21)
    assert trailing_return(closes, 4) is None


def test_annualized_vol_is_zero_for_smooth_drift_and_positive_for_swings():
    assert annualized_vol(_series(100, drift=0.001), 63) == pytest.approx(0.0, abs=1e-12)
    assert annualized_vol(_series(100, swing=0.01), 63) > 0.1
    assert annualized_vol([100.0, 101.0], 63) is None


def test_tsm_holds_only_assets_beating_cash_with_inverse_vol_weights():
    cash = _series(drift=0.00015)
    closes = {
        "SPY": _series(drift=0.0008, swing=0.010),
        "EFA": _series(drift=0.0008, swing=0.005),
        "EEM": _series(drift=-0.0005, swing=0.010),
        "IEF": _series(drift=0.0, swing=0.003),
        "TLT": _series(drift=-0.0002, swing=0.006),
        "GLD": _series(drift=0.0006, swing=0.008),
        "PDBC": _series(drift=-0.0003, swing=0.009),
    }
    weights = tsm_weights(closes, cash)
    assert weights is not None
    held = {t for t, w in weights.items() if w > 0 and t != CASH_TICKER}
    assert held == {"SPY", "EFA", "GLD"}
    assert weights["EFA"] == pytest.approx(2 * weights["SPY"], rel=1e-2)
    assert sum(weights.values()) == pytest.approx(1.0)
    assert weights[CASH_TICKER] > 0


def test_tsm_caps_gross_exposure_at_one_when_vols_are_tiny():
    cash = _series(drift=0.0001)
    closes = {t: _series(drift=0.001, swing=0.0002) for t in ("SPY", "EFA", "EEM", "IEF", "TLT", "GLD", "PDBC")}
    weights = tsm_weights(closes, cash)
    risky = sum(w for t, w in weights.items() if t != CASH_TICKER)
    assert risky == pytest.approx(1.0)
    assert weights[CASH_TICKER] == pytest.approx(0.0, abs=1e-12)


def test_tsm_returns_none_when_any_history_is_short():
    cash = _series(drift=0.0001)
    closes = {t: _series(drift=0.001) for t in ("SPY", "EFA", "EEM", "IEF", "TLT", "GLD", "PDBC")}
    closes["GLD"] = closes["GLD"][-100:]
    assert tsm_weights(closes, cash) is None


def test_sector_momentum_skips_the_latest_month_and_scales_to_target_vol():
    base = {f"S{i}": _series(drift=0.0002 * i, swing=0.02) for i in range(1, 8)}
    spike = _series(drift=0.0, swing=0.02)
    spike[-21:] = [c * 3 for c in spike[-21:]]  # huge 1-month pop, flat 12-1 return
    base["SPIKE"] = spike
    weights = sector_momentum_weights(base)
    held = {t for t, w in weights.items() if w > 0 and t != CASH_TICKER}
    assert held == {"S5", "S6", "S7"}
    equal = {weights[t] for t in held}
    assert len(equal) == 1
    assert sum(w for t, w in weights.items() if t != CASH_TICKER) < 1.0  # ~32% vol basket -> scaled down
    assert sum(weights.values()) == pytest.approx(1.0)


def test_factor_core_band_check():
    assert factor_core_needs_rebalance({}, FACTOR_CORE_TARGETS) is True  # all cash at inception
    assert factor_core_needs_rebalance({"VT": 0.63, "AVGE": 0.19, "IEF": 0.18}, FACTOR_CORE_TARGETS) is False
    assert factor_core_needs_rebalance({"VT": 0.66, "AVGE": 0.18, "IEF": 0.16}, FACTOR_CORE_TARGETS) is True


def test_current_weights_include_cash_in_the_denominator():
    weights = current_weights({"VT": 10}, {"VT": 100.0}, cash=1000.0)
    assert weights == {"VT": pytest.approx(0.5)}


def test_orders_from_cash_never_overdraw_and_fund_cash_sleeve_last():
    plan = compute_rebalance_orders(
        positions={},
        prices={"VT": 130.0, "AVGE": 80.0, "IEF": 95.0},
        cash=10_000.0,
        targets=FACTOR_CORE_TARGETS,
    )
    assert plan["sales"] == []
    assert {b["ticker"] for b in plan["buys"]} == {"VT", "AVGE", "IEF"}
    assert plan["remaining_cash"] >= 0
    spent = sum(b["shares"] * b["execution_price"] for b in plan["buys"])
    assert spent + plan["remaining_cash"] == pytest.approx(10_000.0)


def test_orders_sell_first_exit_fully_and_skip_tiny_trims():
    plan = compute_rebalance_orders(
        positions={"SPY": 2, "GLD": 10},
        prices={"SPY": 700.0, "GLD": 200.0, CASH_TICKER: 100.0},
        cash=2_000.0,
        targets={"GLD": 0.5, CASH_TICKER: 0.5},
    )
    # SPY is a full exit (target 0) even though it is small; GLD 2000/5400=37% -> buy up to 50%.
    assert len(plan["sales"]) == 1
    assert plan["sales"][0]["ticker"] == "SPY" and plan["sales"][0]["shares"] == 2
    assert [b["ticker"] for b in plan["buys"]] == ["GLD", CASH_TICKER]
    assert plan["remaining_cash"] >= 0

    tiny = compute_rebalance_orders(
        positions={"GLD": 25, CASH_TICKER: 49},
        prices={"GLD": 200.0, CASH_TICKER: 100.0},
        cash=10.0,
        targets={"GLD": 0.505, CASH_TICKER: 0.495},
    )
    assert tiny["sales"] == [] and tiny["buys"] == []


def test_orders_refuse_tickers_without_a_positive_price():
    with pytest.raises(ValueError, match="price"):
        compute_rebalance_orders(positions={"VT": 1}, prices={}, cash=0.0, targets=FACTOR_CORE_TARGETS)


def test_sector_momentum_returns_none_when_any_ticker_is_short():
    base = {f"S{i}": _series(drift=0.0002 * i, swing=0.02) for i in range(1, 5)}
    base["S4"] = base["S4"][-100:]
    assert sector_momentum_weights(base) is None


def test_orders_return_empty_when_equity_is_non_positive():
    plan = compute_rebalance_orders(
        positions={"VT": 1},
        prices={"VT": 100.0, "AVGE": 80.0, "IEF": 95.0},
        cash=-500.0,
        targets=FACTOR_CORE_TARGETS,
    )
    assert plan["sales"] == []
    assert plan["buys"] == []
    assert plan["remaining_cash"] == -500.0


def test_monthly_decision_id_is_deterministic_per_owner_and_month():
    a = monthly_decision_id(SYS_TREND_TSM_OWNER_ID, date(2027, 1, 4))
    assert a == monthly_decision_id(SYS_TREND_TSM_OWNER_ID, date(2027, 1, 29))
    assert a != monthly_decision_id(SYS_TREND_TSM_OWNER_ID, date(2027, 2, 1))
    assert a != monthly_decision_id(SYS_FACTOR_CORE_OWNER_ID, date(2027, 1, 4))
    UUID(a)


def test_first_session_of_month_skips_holidays_and_weekends():
    closed = {date(2027, 1, 1)}

    def is_trading(day: date) -> bool:
        return day.weekday() < 5 and day not in closed

    assert is_first_session_of_month(date(2027, 1, 4), is_trading) is True  # Fri 1st holiday, then weekend
    assert is_first_session_of_month(date(2027, 1, 5), is_trading) is False
    assert is_first_session_of_month(date(2027, 1, 2), is_trading) is False  # Saturday
    assert is_first_session_of_month(date(2027, 2, 1), is_trading) is True
