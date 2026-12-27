"""Continuous 24/7 book alignment tests for the strategy trust engine."""

from datetime import date

import pytest

from audit.strategy_trust import (
    _build_cohort_as_of,
    _load_trust_inputs,
    compute_continuous_active_returns,
    evaluate_portfolio_cohort,
)
from audit.test_strategy_trust import _trading_dates, _trust_client, _trust_tables


def test_compute_continuous_active_returns_counts_weekend_pnl_against_next_spy_session():

    spy = {date(2026, 12, 24): 500.0, date(2026, 12, 28): 505.0}
    eq = [
        (date(2026, 12, 25), 10000.0),
        (date(2026, 12, 26), 10050.0),
        (date(2026, 12, 27), 10100.0),
        (date(2026, 12, 28), 10200.0),
    ]

    aligned = compute_continuous_active_returns(eq, spy)

    assert len(aligned) == 1
    assert aligned[0][0] == date(2026, 12, 28)
    assert aligned[0][1] == pytest.approx(0.02)
    assert aligned[0][2] == pytest.approx(0.01)
    assert aligned[0][3] == pytest.approx(0.01)


def test_compute_continuous_active_returns_uses_prior_spy_close_from_weekday_inception():

    dates = _trading_dates(4)
    spy = {d: 500.0 * (1.01**i) for i, d in enumerate(dates)}
    eq = [(dates[1], 10000.0), (dates[2], 10100.0), (dates[3], 10201.0)]

    aligned = compute_continuous_active_returns(eq, spy)

    assert [row[0] for row in aligned] == [dates[2], dates[3]]
    assert aligned[0][1] == pytest.approx(0.01)
    assert aligned[0][2] == pytest.approx(0.01)
    assert aligned[0][3] == pytest.approx(0.0)


def test_evaluate_cohort_marks_continuous_portfolio_with_weekend_equity():
    spy = {date(2026, 12, 24): 500.0, date(2026, 12, 28): 505.0}
    entry = {
        "portfolio_id": "p-btc",
        "equity_series": [
            (date(2026, 12, 25), 10000.0),
            (date(2026, 12, 26), 10050.0),
            (date(2026, 12, 27), 10100.0),
            (date(2026, 12, 28), 10200.0),
        ],
        "trades": [{"id": "t1", "executed_at": "2026-12-26T12:00:00+00:00"}],
        "total_trades": 1,
        "last_trade_at": "2026-12-26T12:00:00+00:00",
        "alpaca_match_pct": 100.0,
        "alpaca_all_time_match_pct": 100.0,
        "auditor_passed": True,
        "auditor_checked_at": None,
        "continuous": True,
    }

    rows = evaluate_portfolio_cohort(
        portfolios=[entry],
        spy_closes=spy,
        as_of_date=date(2026, 12, 28),
        include_bootstrap=False,
    )

    assert rows[0]["live_days"] == 1
    assert rows[0]["portfolio_return_pct"] == pytest.approx(2.0, abs=1e-3)
    assert rows[0]["spy_return_pct"] == pytest.approx(1.0, abs=1e-3)
    assert rows[0]["excess_return_pct"] == pytest.approx(1.0, abs=1e-3)


def test_load_trust_inputs_flags_usd_pair_portfolio_as_continuous():

    dates = _trading_dates(3)
    tables = _trust_tables(dates)
    tables["portfolios"].append({"id": "p-btc", "owner_id": "live-btc-jev"})
    tables["portfolio_performance"].append(
        {"portfolio_id": "p-btc", "date": dates[-1].isoformat(), "total_equity": 10000.0}
    )
    tables["trades"].append(
        {
            "id": "tr-btc",
            "portfolio_id": "p-btc",
            "executed_at": f"{dates[-1].isoformat()}T05:00:00+00:00",
            "ticker": "BTC/USD",
        }
    )

    _spy, portfolios_raw, _filled = _load_trust_inputs(_trust_client(tables, []))

    by_id = {p["portfolio_id"]: p for p in portfolios_raw}
    assert by_id["p-btc"]["continuous"] is True
    assert by_id["p-active"]["continuous"] is False


def test_build_cohort_as_of_carries_continuous_flag():

    d = date(2026, 12, 28)
    raw = [
        {
            "portfolio_id": "p-btc",
            "equity_series": [(d, 10000.0)],
            "trades": [{"id": "t1", "executed_at": "2026-12-26T05:00:00+00:00"}],
            "continuous": True,
        }
    ]

    cohort = _build_cohort_as_of(raw, set(), d)

    assert cohort[0]["continuous"] is True
