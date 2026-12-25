"""Hermetic TDD suite for live SPY significance, promotion verdict, and CUSUM decay."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock

import numpy as np
import pytest

from audit.strategy_trust import (
    TRUST_HISTORY_TABLE,
    TRUST_TABLE,
    _alpaca_all_time_match_pct,
    _alpaca_match_pct,
    adjust_p_values,
    always_valid_seq_p,
    backfill_trust_history,
    build_daily_trust_history,
    classify_verdict,
    compute_active_returns,
    compute_capm_hac,
    compute_max_drawdown_pct,
    detect_cusum_decay,
    evaluate_portfolio_cohort,
    moving_block_bootstrap_p,
    rank_trust_cohort,
    run_strategy_trust_audit,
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


def test_rank_trust_cohort_matches_canonical_sql_order():
    rows = [
        {
            "portfolio_id": "p-decay",
            "verdict": "DECAYING",
            "p_seq": 0.01,
            "excess_return_pct": 20.0,
            "alpaca_match_pct": 100.0,
            "live_days": 80,
        },
        {
            "portfolio_id": "p-no-edge",
            "verdict": "NO EDGE",
            "p_seq": 0.20,
            "excess_return_pct": 5.0,
            "alpaca_match_pct": 100.0,
            "live_days": 70,
        },
        {
            "portfolio_id": "p-collect-slow",
            "verdict": "COLLECTING DATA",
            "p_seq": 0.80,
            "excess_return_pct": 3.0,
            "alpaca_match_pct": 95.0,
            "live_days": 40,
        },
        {
            "portfolio_id": "p-collect-fast",
            "verdict": "COLLECTING DATA",
            "p_seq": 0.50,
            "excess_return_pct": 12.0,
            "alpaca_match_pct": 95.0,
            "live_days": 30,
        },
        {
            "portfolio_id": "p-promoted",
            "verdict": "PROMOTED",
            "p_seq": 0.02,
            "excess_return_pct": 9.0,
            "alpaca_match_pct": 98.0,
            "live_days": 90,
        },
    ]

    ranked = rank_trust_cohort(rows)
    assert [r["portfolio_id"] for r in ranked] == [
        "p-promoted",
        "p-collect-fast",
        "p-collect-slow",
        "p-no-edge",
        "p-decay",
    ]
    assert [r["trust_rank"] for r in ranked] == [1, 2, 3, 4, 5]


def test_build_daily_trust_history_is_strictly_point_in_time_and_tracks_top5_turnover():
    dates = _trading_dates(30)
    spy_closes = {d: 500.0 * (1.0005**i) for i, d in enumerate(dates)}

    # 6 portfolios; p-late starts at day 10 and rallies strongly to overtake early leaders
    portfolios_raw: list[dict] = []
    for idx in range(5):
        drift = 0.001 + idx * 0.0004
        eq = [(d, 10000.0 * ((1.0 + drift) ** i)) for i, d in enumerate(dates)]
        trades = [
            {"id": f"t-{idx}-{j}", "executed_at": f"{dates[j * 2].isoformat()}T15:00:00+00:00"} for j in range(10)
        ]
        portfolios_raw.append(
            {
                "portfolio_id": f"p-{idx}",
                "equity_series": eq,
                "trades": trades,
                "auditor_passed": True,
                "auditor_checked_at": None,
            }
        )

    late_eq = [(d, 10000.0 * (1.012 ** (i - 10))) for i, d in enumerate(dates) if i >= 10]
    late_trades = [
        {"id": f"t-late-{j}", "executed_at": f"{dates[10 + j].isoformat()}T15:00:00+00:00"} for j in range(10)
    ]
    portfolios_raw.append(
        {
            "portfolio_id": "p-late",
            "equity_series": late_eq,
            "trades": late_trades,
            "auditor_passed": True,
            "auditor_checked_at": None,
        }
    )

    history = build_daily_trust_history(
        portfolios_raw=portfolios_raw,
        spy_closes=spy_closes,
        filled_trade_ids=set(),
        session_dates=[dates[5], dates[25]],
    )

    day5 = [r for r in history if r["session_date"] == dates[5].isoformat()]
    day25 = [r for r in history if r["session_date"] == dates[25].isoformat()]

    # Day 5 is strictly point-in-time: p-late has zero trades/equity yet, so absent on day 5
    day5_ids = {r["portfolio_id"] for r in day5}
    assert "p-late" not in day5_ids
    assert all(r["live_days"] <= 5 for r in day5)
    assert all(r["total_trades"] <= 3 for r in day5)

    # By day 25, p-late has overtaken into Top 5
    day25_top5 = {r["portfolio_id"] for r in day25 if r["trust_rank"] <= 5}
    assert "p-late" in day25_top5


def test_run_strategy_trust_audit_upserts_latest_and_daily_history():
    dates = _trading_dates(12)

    class _TableStub:
        def __init__(self, name: str, data: list[dict], calls: list[tuple[str, list[dict], str]]):
            self._name = name
            self._data = data
            self._calls = calls

        def select(self, *_args, **_kwargs):
            return self

        def eq(self, *_args, **_kwargs):
            return self

        def order(self, *_args, **_kwargs):
            return self

        def limit(self, *_args, **_kwargs):
            return self

        def range(self, start: int, end: int):
            self._slice = (start, end)
            return self

        def upsert(self, payload: list[dict], on_conflict: str = ""):
            self._calls.append((self._name, payload, on_conflict))
            return self

        def execute(self):
            res = MagicMock()
            if hasattr(self, "_slice"):
                s, e = self._slice
                res.data = self._data[s : e + 1]
            else:
                res.data = self._data
            return res

    upserts: list[tuple[str, list[dict], str]] = []
    tables = {
        "price_history": [
            {"fetched_at": f"{d.isoformat()}T20:00:00+00:00", "close": 500.0 + i} for i, d in enumerate(dates)
        ],
        "portfolios": [{"id": "p-1", "owner_id": "owner-1"}],
        "portfolio_performance": [
            {"portfolio_id": "p-1", "date": d.isoformat(), "total_equity": 10000.0 + i * 50}
            for i, d in enumerate(dates)
        ],
        "trades": [{"id": "tr-1", "portfolio_id": "p-1", "executed_at": f"{dates[-1].isoformat()}T15:55:00+00:00"}],
        "order_attestations": [{"trade_id": "tr-1", "status": "FILLED", "kind": "trade"}],
        "system_audits": [],
        TRUST_TABLE: [],
        TRUST_HISTORY_TABLE: [],
    }
    sb = MagicMock()
    sb.table.side_effect = lambda name: _TableStub(name, tables.get(name, []), upserts)

    evaluated = run_strategy_trust_audit(client=sb, as_of_date=dates[-1])
    assert len(evaluated) == 1
    assert [u[0] for u in upserts] == [TRUST_TABLE, TRUST_HISTORY_TABLE]
    assert upserts[1][2] == "session_date,portfolio_id"
    assert upserts[1][1][0]["trust_rank"] == 1
    assert upserts[1][1][0]["session_date"] == dates[-1].isoformat()


def test_run_strategy_trust_audit_enforces_as_of_date_and_clamps_weekend_session_date():
    # 2025-01-02 (Thu) .. 2025-01-17 (Fri) = 12 trading days; 2025-01-18 is Saturday
    dates = _trading_dates(12)
    saturday = dates[-1] + timedelta(days=1)

    class _TableStub:
        def __init__(self, name: str, data: list[dict], calls: list[tuple[str, list[dict], str]]):
            self._name = name
            self._data = data
            self._calls = calls

        def select(self, *_args, **_kwargs):
            return self

        def eq(self, *_args, **_kwargs):
            return self

        def order(self, *_args, **_kwargs):
            return self

        def limit(self, *_args, **_kwargs):
            return self

        def range(self, start: int, end: int):
            self._slice = (start, end)
            return self

        def upsert(self, payload: list[dict], on_conflict: str = ""):
            self._calls.append((self._name, payload, on_conflict))
            return self

        def execute(self):
            res = MagicMock()
            if hasattr(self, "_slice"):
                s, e = self._slice
                res.data = self._data[s : e + 1]
            else:
                res.data = self._data
            return res

    tables = {
        "price_history": [
            {"fetched_at": f"{d.isoformat()}T20:00:00+00:00", "close": 500.0 + i} for i, d in enumerate(dates)
        ],
        "portfolios": [{"id": "p-1", "owner_id": "owner-1"}],
        "portfolio_performance": [
            {"portfolio_id": "p-1", "date": d.isoformat(), "total_equity": 10000.0 + i * 50}
            for i, d in enumerate(dates)
        ],
        "trades": [
            {"id": "tr-early", "portfolio_id": "p-1", "executed_at": f"{dates[2].isoformat()}T15:55:00+00:00"},
            {"id": "tr-future", "portfolio_id": "p-1", "executed_at": f"{dates[10].isoformat()}T15:55:00+00:00"},
        ],
        "order_attestations": [{"trade_id": "tr-early", "status": "FILLED", "kind": "trade"}],
        "system_audits": [],
        TRUST_TABLE: [],
        TRUST_HISTORY_TABLE: [],
    }

    # Case 1: historical as_of_date=dates[5] must ignore dates[6..11] equity/trades/SPY
    upserts_hist: list[tuple[str, list[dict], str]] = []
    sb_hist = MagicMock()
    sb_hist.table.side_effect = lambda name: _TableStub(name, tables.get(name, []), upserts_hist)
    run_strategy_trust_audit(client=sb_hist, as_of_date=dates[5])
    hist_row = upserts_hist[1][1][0]
    assert hist_row["session_date"] == dates[5].isoformat()
    assert hist_row["live_days"] == 5
    assert hist_row["total_trades"] == 1

    # Case 2: weekend as_of_date clamps history session_date to Friday's SPY close (dates[-1])
    upserts_wknd: list[tuple[str, list[dict], str]] = []
    sb_wknd = MagicMock()
    sb_wknd.table.side_effect = lambda name: _TableStub(name, tables.get(name, []), upserts_wknd)
    run_strategy_trust_audit(client=sb_wknd, as_of_date=saturday)
    wknd_row = upserts_wknd[1][1][0]
    assert wknd_row["session_date"] == dates[-1].isoformat()
    assert wknd_row["live_days"] == 11
    assert wknd_row["total_trades"] == 2


def test_backfill_trust_history_defaults_to_180_sessions():
    """Backfill window should cover the expanded 180D arena horizon by default."""
    import inspect

    assert inspect.signature(backfill_trust_history).parameters["days"].default == 180


class _TrustTableStub:
    """Minimal PostgREST-chain double recording upserts/deletes and honouring range()."""

    def __init__(self, name: str, data: list[dict], log: list[tuple]):
        self._name = name
        self._data = data
        self._log = log
        self._slice: tuple[int, int] | None = None

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def range(self, start: int, end: int):
        self._slice = (start, end)
        return self

    def upsert(self, payload: list[dict], on_conflict: str = ""):
        self._log.append(("upsert", self._name, payload, on_conflict))
        return self

    def delete(self):
        self._log.append(("delete", self._name, None, ""))
        return self

    def in_(self, column: str, values: list[str]):
        self._log.append(("in", self._name, (column, list(values)), ""))
        return self

    def execute(self):
        res = MagicMock()
        if self._slice is not None:
            start, end = self._slice
            res.data = self._data[start : end + 1]
        else:
            res.data = self._data
        return res


def _trust_tables(dates: list[date]) -> dict[str, list[dict]]:
    return {
        "price_history": [
            {"fetched_at": f"{d.isoformat()}T20:00:00+00:00", "close": 500.0 + i} for i, d in enumerate(dates)
        ],
        "portfolios": [
            {"id": "p-active", "owner_id": "sys-max-pain"},
            {"id": "p-arch", "owner_id": "deepseek-v4-flash"},
        ],
        "portfolio_performance": [
            {"portfolio_id": "p-active", "date": d.isoformat(), "total_equity": 10000.0 + i * 50}
            for i, d in enumerate(dates)
        ]
        + [
            {"portfolio_id": "p-arch", "date": d.isoformat(), "total_equity": 10000.0 + i * 10}
            for i, d in enumerate(dates)
        ],
        "trades": [
            {"id": "tr-active", "portfolio_id": "p-active", "executed_at": f"{dates[-1].isoformat()}T15:55:00+00:00"},
            {"id": "tr-arch", "portfolio_id": "p-arch", "executed_at": f"{dates[-1].isoformat()}T15:55:00+00:00"},
        ],
        "order_attestations": [
            {"trade_id": "tr-active", "status": "FILLED", "kind": "trade"},
            {"trade_id": "tr-arch", "status": "FILLED", "kind": "trade"},
        ],
        "system_audits": [],
        TRUST_TABLE: [],
        TRUST_HISTORY_TABLE: [],
    }


def _trust_client(tables: dict[str, list[dict]], log: list[tuple]) -> MagicMock:
    sb = MagicMock()
    sb.table.side_effect = lambda name: _TrustTableStub(name, tables.get(name, []), log)
    return sb


def test_load_trust_inputs_excludes_archived_owner():
    from audit.strategy_trust import _load_trust_inputs

    dates = _trading_dates(12)
    log: list[tuple] = []
    _, portfolios_raw, _ = _load_trust_inputs(_trust_client(_trust_tables(dates), log))

    assert [p["portfolio_id"] for p in portfolios_raw] == ["p-active"]


def test_backfill_trust_history_skips_archived_owner():
    dates = _trading_dates(12)
    log: list[tuple] = []
    sb = _trust_client(_trust_tables(dates), log)

    rows = backfill_trust_history(client=sb, days=5)

    assert rows, "expected active history rows"
    assert {r["portfolio_id"] for r in rows} == {"p-active"}
    by_session: dict[str, list[int]] = {}
    for r in rows:
        by_session.setdefault(r["session_date"], []).append(r["trust_rank"])
    assert all(sorted(ranks) == list(range(1, len(ranks) + 1)) for ranks in by_session.values())

    deletes = [entry for entry in log if entry[0] == "delete" and entry[1] == TRUST_HISTORY_TABLE]
    in_calls = [entry[2] for entry in log if entry[0] == "in" and entry[1] == TRUST_HISTORY_TABLE]
    assert deletes, "backfill must clear archived history snapshots before upserting"
    assert any(col == "portfolio_id" and vals == ["p-arch"] for col, vals in in_calls)

    upserts = [entry[2] for entry in log if entry[0] == "upsert" and entry[1] == TRUST_HISTORY_TABLE]
    assert upserts
    assert all(r["portfolio_id"] == "p-active" for payload in upserts for r in payload)


def test_run_audit_upsert_excludes_archived():
    dates = _trading_dates(12)
    log: list[tuple] = []
    sb = _trust_client(_trust_tables(dates), log)

    evaluated = run_strategy_trust_audit(client=sb, as_of_date=dates[-1])

    assert [r["portfolio_id"] for r in evaluated] == ["p-active"]
    for table in (TRUST_TABLE, TRUST_HISTORY_TABLE):
        upserts = [entry[2] for entry in log if entry[0] == "upsert" and entry[1] == table]
        assert upserts, table
        assert all(r["portfolio_id"] == "p-active" for payload in upserts for r in payload), table


def test_all_time_match_separates_pre_window_unmirrored_trades():
    trades = [
        {"id": "old-hit", "executed_at": "2026-12-01T15:00:00+00:00"},
        {"id": "old-miss", "executed_at": "2026-12-02T15:00:00+00:00"},
        {"id": "old-miss-2", "executed_at": "2026-12-03T15:00:00+00:00"},
        {"id": "new-hit", "executed_at": "2026-12-14T15:00:00+00:00"},
        {"id": "new-miss", "executed_at": "2026-12-15T15:00:00+00:00"},
    ]
    filled = {"old-hit", "new-hit"}

    assert _alpaca_match_pct(trades, filled) == 50.0
    assert _alpaca_all_time_match_pct(trades, filled) == 40.0


def test_fill_and_audit_helpers_pick_latest_records():
    from audit.strategy_trust import _attestation_fill_metadata, _audit_history_by_portfolio, _build_cohort_as_of

    filled, filled_at = _attestation_fill_metadata(
        [
            {"trade_id": "t1", "status": "FILLED", "submitted_at": "2026-12-10T15:00:00Z"},
            {"trade_id": "t1", "status": "FILLED", "filled_at": "2026-12-12T15:00:00Z"},
        ]
    )
    assert filled == {"t1"}
    assert filled_at["t1"] == "2026-12-12T15:00:00Z"

    history = _audit_history_by_portfolio(
        [
            {"source_id": "p1", "status": "OPEN", "created_at": "2026-12-01T00:00:00Z"},
            {
                "source_id": "p1",
                "status": "RESOLVED",
                "created_at": "2026-12-05T00:00:00Z",
                "resolved_at": "2026-12-06T00:00:00Z",
            },
            {
                "source_id": "p2",
                "status": "RESOLVED",
                "created_at": "2026-12-01T00:00:00Z",
                "resolved_at": "2026-12-20T00:00:00Z",
            },
        ]
    )
    assert history["p1"] == [
        {"created_at": "2026-12-01T00:00:00Z", "resolved_at": None, "status": "OPEN", "passed": False},
        {
            "created_at": "2026-12-05T00:00:00Z",
            "resolved_at": "2026-12-06T00:00:00Z",
            "status": "RESOLVED",
            "passed": True,
        },
    ]

    # Clean portfolios pass; older OPEN anomalies stay failing even after newer RESOLVED rows;
    # anomalies resolved in-place after as_of_date remain failing as of as_of_date.
    cohort = _build_cohort_as_of(
        [
            {
                "portfolio_id": "p-clean",
                "equity_series": [(date(2026, 12, 10), 10000.0)],
                "trades": [{"id": "t1", "executed_at": "2026-12-10T15:00:00Z"}],
                "audit_history": [],
                "auditor_passed": True,
                "auditor_checked_at": None,
            },
            {
                "portfolio_id": "p-open",
                "equity_series": [(date(2026, 12, 10), 10000.0)],
                "trades": [{"id": "t2", "executed_at": "2026-12-10T15:00:00Z"}],
                "audit_history": history["p1"],
                "auditor_passed": True,
                "auditor_checked_at": None,
            },
            {
                "portfolio_id": "p-future-resolved",
                "equity_series": [(date(2026, 12, 10), 10000.0)],
                "trades": [{"id": "t3", "executed_at": "2026-12-10T15:00:00Z"}],
                "audit_history": history["p2"],
                "auditor_passed": True,
                "auditor_checked_at": None,
            },
        ],
        filled,
        date(2026, 12, 15),
    )
    by_id = {c["portfolio_id"]: c for c in cohort}
    assert by_id["p-clean"]["auditor_passed"] is True
    assert by_id["p-open"]["auditor_passed"] is False
    assert by_id["p-future-resolved"]["auditor_passed"] is False
