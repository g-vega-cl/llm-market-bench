"""Hermetic tests for live trader exposure-matched metrics, rollback rules, and weekly gates."""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest

from autoresearch.live_trader_autoresearch import (
    LiveStrategyMutationResponse,
    run_live_trader_autoresearch_for_track,
)
from autoresearch.live_trader_context import (
    _benchmark_span_ok,
    activity_window_bounds_utc,
    fetch_benchmark_return_pct,
    fetch_track_window_data,
)
from autoresearch.live_trader_metrics import (
    LIVE_TRADER_TRACKS,
    compute_live_trader_metrics,
    compute_max_drawdown_pct,
    evaluate_weekly_rollback,
    normalize_baseline_weekly_score,
    should_run_weekly_live_mutation,
)
from autoresearch.test_live_trader_autoresearch import _in_memory_sb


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

    # Weekly baseline with window_days=7 and 8 inclusive snapshot endpoints must NOT dilute baseline_pace by 7/8
    should_rb, status, _ = evaluate_weekly_rollback(
        {
            "turn_count": 50,
            "max_drawdown_pct": 1.0,
            "return_pct": -0.5,
            "snapshot_days": 5,
            "benchmark_available": True,
            "exposure_matched_benchmark_pct": 1.2,
            "trade_count": 3,
        },
        {"return_pct": 1.0, "window_days": 7, "snapshot_days": 8},
        btc_cfg,
        is_active_mutated=True,
    )
    assert should_rb is True and status == "discarded"

    # snapshot_days < 2 (writer outage placeholder return_pct=0.0) must NOT trigger perf-lag rollback
    should_rb, status, _ = evaluate_weekly_rollback(
        {
            "turn_count": 10,
            "max_drawdown_pct": 0.0,
            "return_pct": 0.0,
            "snapshot_days": 1,
            "benchmark_available": True,
            "exposure_matched_benchmark_pct": 2.0,
            "trade_count": 3,
        },
        {"return_pct": 1.6, "window_days": 7},
        btc_cfg,
        is_active_mutated=True,
    )
    assert (should_rb, status) == (False, None)


def test_should_run_weekly_live_mutation_gates():
    # Insufficient weekly snapshots blocks mutation
    ok, reason = should_run_weekly_live_mutation(date(2026, 12, 27), [], snapshot_days=2, min_snapshots=3)
    assert ok is False and reason == "insufficient_history:2<3"

    # Seed baseline row does not block first weekly mutation on any day of the month (not restricted to days 1-7)
    seed_only = [{"week_start": "2026-12-27", "parent_tag": None, "experiment_type": "baseline"}]
    ok, reason = should_run_weekly_live_mutation(date(2026, 12, 27), seed_only, snapshot_days=5, min_snapshots=5)
    assert ok is True and reason == "weekly_window_open"

    # Mutated variant within 7-day cooldown (day 6) blocks re-mutation so rollback eligibility is never bypassed
    mutated = [{"week_start": "2026-12-21", "parent_tag": "seed-1", "experiment_type": "incremental"}]
    ok, reason = should_run_weekly_live_mutation(date(2026, 12, 27), mutated, snapshot_days=5, min_snapshots=5)
    assert ok is False and reason == "already_mutated_this_week"

    # Mutated variant 7+ days ago opens the weekly window
    ok, reason = should_run_weekly_live_mutation(date(2026, 12, 28), mutated, snapshot_days=5, min_snapshots=5)
    assert ok is True and reason == "weekly_window_open"

    # Track configs must keep weekly_mutation_cooldown_days >= min_weekly_elapsed_days
    for cfg in LIVE_TRADER_TRACKS.values():
        assert cfg.weekly_mutation_cooldown_days >= cfg.min_weekly_elapsed_days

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


@pytest.mark.asyncio
async def test_round2_invariants_restored_baseline_preserved_benchmark_span_and_edge_cases():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]

    # 1. Benchmark return rejects two ticks only 5 minutes apart
    short_span_tables = {
        "price_history": [
            {"ticker": "SPY", "price": 590.0, "fetched_at": "2026-12-27T15:00:00+00:00"},
            {"ticker": "SPY", "price": 595.0, "fetched_at": "2026-12-27T15:05:00+00:00"},
        ],
        "market_feeling": [],
    }
    assert fetch_benchmark_return_pct(_in_memory_sb(short_span_tables), cfg, date(2026, 12, 20), "2026-12-28") is None

    # 2. Restored champion baseline (is_restored_baseline=True) is NOT discarded or metrics-overwritten next week
    tables = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2026-12-20", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2026-12-22", "total_equity": 9990.0},
            {"portfolio_id": "p-spy", "date": "2026-12-24", "total_equity": 9980.0},
        ],
        "trades": [],
        "market_feeling": [
            {"owner_id": "live-spy-trader", "ticker": "SPY", "created_at": f"2026-12-2{d}T15:00:00+00:00"}
            for d in (1, 2, 3, 4)
        ],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "v0-old",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Old v0.",
                "status": "saved",
                "experiment_type": "baseline",
                "parent_tag": None,
                "week_start": "2026-11-01",
                "is_backtest": False,
                "metrics": {"score": 1.0, "window_days": 7},
                "created_at": "2026-11-01T00:00:00+00:00",
            },
            {
                "variant_tag": "v1-champ",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Champion v1.",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "v0-old",
                "week_start": "2026-12-06",
                "is_backtest": False,
                "metrics": {"score": 5.0, "window_days": 7},
                "research_output": {"is_restored_baseline": True, "activated_at": "2026-12-20"},
                "created_at": "2026-12-06T00:00:00+00:00",
            },
        ],
    }
    llm = MagicMock()
    llm.chat.completions.create = AsyncMock(
        return_value=LiveStrategyMutationResponse(
            new_strategy="Evolved from v1 champion.",
            change_description="Evolved v1.",
            experiment_type="incremental",
            research_insight="Preserved champion lineage.",
            confidence=75,
        )
    )
    res = await run_live_trader_autoresearch_for_track(
        cfg,
        mode="auto",
        today=date(2026, 12, 27),
        sb_client=_in_memory_sb(tables),
        meta_llm_client=llm,
        record_memory_fn=MagicMock(),
    )
    assert res["action"] == "mutated" and res["parent_tag"] == "v1-champ"
    by_tag = {r["variant_tag"]: r for r in tables["prompt_experiments"]}
    assert by_tag["v1-champ"]["status"] == "baseline"
    assert by_tag["v1-champ"]["metrics"] == {"score": 5.0, "window_days": 7}
    assert "is_restored_baseline" not in by_tag["v1-champ"]["research_output"]

    # 3. health_check dry_run with zero active rows matches real-run insufficient_variant_age
    zero_active = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [],
        "trades": [],
        "market_feeling": [],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "v1-base",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Base.",
                "status": "baseline",
                "experiment_type": "baseline",
                "parent_tag": None,
                "week_start": "2026-12-01",
                "is_backtest": False,
                "metrics": {"score": 1.0, "window_days": 7},
                "created_at": "2026-12-01T00:00:00+00:00",
            }
        ],
    }
    dry_hc = await run_live_trader_autoresearch_for_track(
        cfg, mode="health_check", dry_run=True, today=date(2026, 12, 27), sb_client=_in_memory_sb(zero_active)
    )
    assert dry_hc["reason"] == "insufficient_variant_age:0d<7d"
    assert zero_active["prompt_experiments"][0]["status"] == "baseline"

    # 4. Dead active mutation with no fallback baseline reports rollback_unavailable_no_baseline
    orphan_dead = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2026-12-20", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2026-12-24", "total_equity": 10000.0},
        ],
        "trades": [],
        "market_feeling": [],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "orphan-mut",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Orphan.",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "deleted-parent",
                "week_start": "2026-12-18",
                "is_backtest": False,
                "metrics": {},
                "created_at": "2026-12-18T00:00:00+00:00",
            }
        ],
    }
    hc_orphan = await run_live_trader_autoresearch_for_track(
        cfg, mode="health_check", today=date(2026, 12, 27), sb_client=_in_memory_sb(orphan_dead)
    )
    assert hc_orphan["reason"].startswith("rollback_unavailable_no_baseline:")

    # 5. In auto mode with no fallback baseline, dead/rollback-tripping active is demoted crashed (never baseline)
    auto_prompts: list[str] = []

    async def _cap_auto(**kwargs):
        auto_prompts.append(kwargs["messages"][0]["content"])
        return LiveStrategyMutationResponse(
            new_strategy="Fresh recovery strategy.",
            change_description="Recovered from dead orphan.",
            experiment_type="radical",
            research_insight="Reset after orphan crash.",
            confidence=70,
        )

    orphan_llm = MagicMock()
    orphan_llm.chat.completions.create = AsyncMock(side_effect=_cap_auto)
    res_orphan = await run_live_trader_autoresearch_for_track(
        cfg,
        mode="auto",
        force=True,
        today=date(2026, 12, 27),
        sb_client=_in_memory_sb(orphan_dead),
        meta_llm_client=orphan_llm,
        record_memory_fn=MagicMock(),
    )
    assert res_orphan["action"] == "mutated"
    assert "### ROLLBACK ALERT" in auto_prompts[0]
    by_orphan = {r["variant_tag"]: r for r in orphan_dead["prompt_experiments"]}
    assert by_orphan["orphan-mut"]["status"] == "crashed"
    assert "Dead agent" in by_orphan["orphan-mut"]["research_output"]["rollback_reason"]

    # 9. market_feeling benchmark fallback anchors to 20:00 ET activity window (ignores pre-window rows)
    btc_cfg = LIVE_TRADER_TRACKS["live-btc-trader"]
    btc_flat_tables = {
        "portfolios": [{"id": "p-btc", "owner_id": "live-btc-trader"}],
        "portfolio_performance": [],
        "trades": [],
        "price_history": [],
        "market_feeling": [
            {
                "owner_id": "live-btc-trader",
                "ticker": "BTC/USD",
                "created_at": "2026-12-20T00:00:00+00:00",
                "trades_summary": {"technicals": {"last_close": 100000.0}},
            },
            {
                "owner_id": "live-btc-trader",
                "ticker": "BTC/USD",
                "created_at": "2026-12-21T01:00:00+00:00",
                "trades_summary": {"technicals": {"last_close": 90000.0}},
            },
            {
                "owner_id": "live-btc-trader",
                "ticker": "BTC/USD",
                "created_at": "2026-12-28T00:55:00+00:00",
                "trades_summary": {"technicals": {"last_close": 90000.0}},
            },
        ],
    }
    win = fetch_track_window_data(_in_memory_sb(btc_flat_tables), btc_cfg, date(2026, 12, 20), date(2026, 12, 27))
    assert win is not None and win[3] == pytest.approx(0.0)

    # 10. price_history benchmark also anchors to 20:00 ET activity window (ignores pre-window rows)
    btc_ph_tables = {
        "portfolios": [{"id": "p-btc", "owner_id": "live-btc-trader"}],
        "portfolio_performance": [],
        "trades": [],
        "market_feeling": [],
        "price_history": [
            {"ticker": "BTC/USD", "price": 100000.0, "fetched_at": "2026-12-20T00:00:00+00:00"},
            {"ticker": "BTC/USD", "price": 90000.0, "fetched_at": "2026-12-21T01:00:00+00:00"},
            {"ticker": "BTC/USD", "price": 90000.0, "fetched_at": "2026-12-28T00:55:00+00:00"},
        ],
    }
    win_ph = fetch_track_window_data(_in_memory_sb(btc_ph_tables), btc_cfg, date(2026, 12, 20), date(2026, 12, 27))
    assert win_ph is not None and win_ph[3] == pytest.approx(0.0)

    # 11. --force on a 1-day-old variant with 0 weekend turns does NOT falsely stamp crashed/Dead agent
    young_tables = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2026-12-26", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2026-12-27", "total_equity": 10000.0},
        ],
        "trades": [],
        "market_feeling": [],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "base-1",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Base.",
                "status": "baseline",
                "experiment_type": "baseline",
                "parent_tag": None,
                "week_start": "2026-12-10",
                "is_backtest": False,
                "metrics": {"score": 1.0, "window_days": 7},
                "created_at": "2026-12-10T00:00:00+00:00",
            },
            {
                "variant_tag": "young-mut",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Young mut.",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "base-1",
                "week_start": "2026-12-26",
                "is_backtest": False,
                "metrics": {},
                "created_at": "2026-12-26T00:00:00+00:00",
            },
        ],
    }
    res_young = await run_live_trader_autoresearch_for_track(
        cfg,
        mode="auto",
        force=True,
        today=date(2026, 12, 27),
        sb_client=_in_memory_sb(young_tables),
        meta_llm_client=orphan_llm,
        record_memory_fn=MagicMock(),
    )
    assert res_young["action"] == "mutated"
    by_young = {r["variant_tag"]: r for r in young_tables["prompt_experiments"]}
    assert by_young["young-mut"]["status"] == "discarded"
    assert "rollback_reason" not in (by_young["young-mut"].get("research_output") or {})

    # 6. _select_best_baseline ranks high-scoring saved former champion above low-scoring saved seed
    from autoresearch.live_trader_autoresearch import _select_best_baseline

    picked = _select_best_baseline(
        [
            {"variant_tag": "v-seed", "status": "saved", "experiment_type": "baseline", "metrics": {"score": 0.1}},
            {"variant_tag": "v-champ", "status": "saved", "experiment_type": "incremental", "metrics": {"score": 5.0}},
        ],
        cfg,
    )
    assert picked is not None and picked["variant_tag"] == "v-champ"

    # 7. _benchmark_span_ok fails closed on invalid timestamps and handles mixed naive/aware ISO strings
    assert _benchmark_span_ok("bad-a", "bad-b") is False
    assert _benchmark_span_ok("2026-12-20T00:00:00Z", "2026-12-27T00:00:00") is True

    # 8. Activity UTC bounds anchor to 20:00 ET and stay contiguous week-to-week (includes Sun 19:30 EST BTC)
    w1_start, w1_end = activity_window_bounds_utc(date(2026, 12, 13), date(2026, 12, 20))
    w2_start, w2_end = activity_window_bounds_utc(date(2026, 12, 20), date(2026, 12, 27))
    assert w1_end == w2_start == "2026-12-21T01:00:00+00:00"
    assert w2_start <= "2026-12-28T00:30:00+00:00" < w2_end
