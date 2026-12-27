"""Hermetic tests for isolated swarm shadow-trust audits and graduation verdicts."""

from datetime import date, timedelta

from swarm.trust import classify_swarm_verdict, evaluate_swarm_cohort


def _build_series(start: date, n_days: int, daily_spy: float, daily_alpha: float):
    spy = {}
    eq = []
    s_px = 500.0
    p_eq = 10000.0
    for i in range(n_days):
        d = start + timedelta(days=i)
        spy[d] = s_px
        eq.append((d, p_eq))
        # Deterministic slight oscillation around drift so std > 0.
        wiggle = 0.0005 if i % 2 == 0 else -0.0005
        s_px *= 1.0 + daily_spy + wiggle
        p_eq *= 1.0 + daily_spy + daily_alpha + (wiggle * 0.5)
    return spy, eq


def test_classify_swarm_verdict_requires_60_days_and_10_trades_without_alpaca_bar():
    verdict_young, _ = classify_swarm_verdict(
        live_days=25,
        total_trades=15,
        is_decaying=False,
        excess_return_pct=12.0,
        capm_alpha_annualized=25.0,
        p_seq=0.001,
        q_bh=0.001,
    )
    assert verdict_young == "COLLECTING DATA"

    verdict_grad, _ = classify_swarm_verdict(
        live_days=65,
        total_trades=18,
        is_decaying=False,
        excess_return_pct=15.0,
        capm_alpha_annualized=30.0,
        p_seq=0.01,
        q_bh=0.02,
    )
    assert verdict_grad == "GRADUATE CANDIDATE"

    verdict_decay, _ = classify_swarm_verdict(
        live_days=75,
        total_trades=20,
        is_decaying=True,
        excess_return_pct=5.0,
        capm_alpha_annualized=10.0,
        p_seq=0.01,
        q_bh=0.01,
    )
    assert verdict_decay == "DECAYING"


def test_evaluate_swarm_cohort_identifies_graduate_candidate_and_ranks_cleanly():
    start = date(2026, 9, 1)
    spy, winner_eq = _build_series(start, 75, daily_spy=0.0004, daily_alpha=0.0035)
    _, flat_eq = _build_series(start, 75, daily_spy=0.0004, daily_alpha=-0.0002)
    _, young_eq = _build_series(start + timedelta(days=55), 20, daily_spy=0.0004, daily_alpha=0.004)

    rows = evaluate_swarm_cohort(
        portfolios=[
            {
                "portfolio_id": "p-win",
                "owner_id": "swarm-exp-momentum",
                "equity_series": winner_eq,
                "total_trades": 22,
                "last_trade_at": "2026-11-14T15:00:00+00:00",
            },
            {
                "portfolio_id": "p-flat",
                "owner_id": "swarm-exp-defensive-cash",
                "equity_series": flat_eq,
                "total_trades": 16,
                "last_trade_at": "2026-11-14T15:00:00+00:00",
            },
            {
                "portfolio_id": "p-young",
                "owner_id": "swarm-exp-pead-drift",
                "equity_series": young_eq,
                "total_trades": 6,
                "last_trade_at": "2026-11-14T15:00:00+00:00",
            },
        ],
        spy_closes=spy,
        as_of_date=date(2026, 11, 14),
        include_bootstrap=False,
    )

    by_owner = {r["owner_id"]: r for r in rows}
    assert by_owner["swarm-exp-momentum"]["verdict"] == "GRADUATE CANDIDATE"
    assert by_owner["swarm-exp-momentum"]["trust_rank"] == 1
    assert by_owner["swarm-exp-pead-drift"]["verdict"] == "COLLECTING DATA"
    assert by_owner["swarm-exp-defensive-cash"]["verdict"] == "NO EDGE"
    assert by_owner["swarm-exp-momentum"]["cohort_size"] == 3


def test_run_swarm_trust_audit_slices_strictly_to_epoch_started_at():
    from types import SimpleNamespace
    from unittest.mock import patch

    from swarm.trust import run_swarm_trust_audit

    # Simulate a book that crashed $10,000 -> $6,000 in Epoch 1 (Dec 1..Dec 20),
    # then was culled and reset to $10,000 on Dec 21 (epoch_started_at = 2026-12-21).
    # Without epoch slicing, ($6,000 -> $10,000) would fabricate a +66.67% single-day jump!
    tables = {
        "portfolios": [{"id": "pid-cull", "owner_id": "swarm-exp-momentum", "cohort": "swarm"}],
        "swarm_slots": [{"owner_id": "swarm-exp-momentum", "epoch_started_at": "2026-12-21"}],
        "price_history": [
            {"ticker": "SPY", "fetched_at": "2026-12-19T21:00:00+00:00", "close": 590.0},
            {"ticker": "SPY", "fetched_at": "2026-12-20T21:00:00+00:00", "close": 590.0},
            {"ticker": "SPY", "fetched_at": "2026-12-21T21:00:00+00:00", "close": 590.0},
            {"ticker": "SPY", "fetched_at": "2026-12-22T21:00:00+00:00", "close": 590.0},
        ],
        "portfolio_performance": [
            {"portfolio_id": "pid-cull", "date": "2026-12-19", "total_equity": 10000.0},
            {"portfolio_id": "pid-cull", "date": "2026-12-20", "total_equity": 6000.0},
            {"portfolio_id": "pid-cull", "date": "2026-12-21", "total_equity": 10000.0},
            {"portfolio_id": "pid-cull", "date": "2026-12-22", "total_equity": 10100.0},
        ],
        "trades": [
            {"id": "t-old", "portfolio_id": "pid-cull", "executed_at": "2026-12-19T15:00:00+00:00"},
            {"id": "t-new", "portfolio_id": "pid-cull", "executed_at": "2026-12-22T15:00:00+00:00"},
        ],
    }

    class _Query:
        def __init__(self, rows):
            self._rows = list(rows)

        def select(self, *_args, **_kwargs):
            return self

        def eq(self, col, val):
            self._rows = [r for r in self._rows if r.get(col) == val]
            return self

        def order(self, *_args, **_kwargs):
            return self

        def range(self, start: int, end: int):
            self._rows = self._rows[start : end + 1]
            return self

        def execute(self):
            return SimpleNamespace(data=self._rows)

    class _DB:
        def table(self, name: str):
            return _Query(tables.get(name, []))

    with patch("swarm.trust.get_db_client", return_value=_DB()):
        audited = run_swarm_trust_audit(dry_run=True, as_of=date(2026, 12, 22))

    assert len(audited) == 1
    row = audited[0]
    # Only Dec 21 ($10,000) -> Dec 22 ($10,100) = +1.00%, 1 live day, 1 trade (NOT +66.67% or 2 trades).
    assert row["live_days"] == 1
    assert row["total_trades"] == 1
    assert row["portfolio_return_pct"] == 1.0
    assert row["verdict"] == "COLLECTING DATA"
