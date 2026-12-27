"""Hermetic tests for live trader autoresearch context, prompt lineage, and trade receipt formatting."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from autoresearch.live_trader_autoresearch import (
    LiveStrategyMutationResponse,
    run_live_trader_autoresearch_for_track,
)
from autoresearch.live_trader_context import (
    build_live_mutation_prompt,
    fetch_recent_live_turns,
    format_past_prompt_history,
    format_recent_turns,
    format_trade_receipts,
)
from autoresearch.live_trader_metrics import LIVE_TRADER_TRACKS
from autoresearch.test_live_trader_autoresearch import _in_memory_sb
from trading.live_prompt_store import (
    LIVE_SPY_HEADER,
    build_live_trader_system_prompt,
    format_jev_btc_criteria,
)


def test_format_trade_receipts_includes_reasoning_and_realized_pnl():
    trades = [
        {
            "executed_at": "2026-12-23T14:35:00+00:00",
            "signal": "BUY",
            "quantity": 4,
            "price": 588.50,
            "realized_pnl": None,
            "reasoning": "SPY reclaimed VWAP with rising RSI and bullish breadth.",
        },
        {
            "executed_at": "2026-12-24T15:50:00+00:00",
            "signal": "SELL",
            "quantity": 4,
            "price": 592.25,
            "realized_pnl": 15.0,
            "reasoning": "Momentum faded below EMA-20 ahead of close.",
        },
    ]
    rendered = format_trade_receipts(trades)
    assert "BUY qty=4 @ $588.50" in rendered
    assert "reclaimed VWAP" in rendered
    assert "SELL qty=4 @ $592.25" in rendered
    assert "realized_pnl=+$15.00" in rendered
    assert "Momentum faded below EMA-20" in rendered
    assert format_trade_receipts([]) == "- No executed trades"


def test_format_past_prompt_history_shows_scores_statuses_insights_and_strategy():
    spy_cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    variants = [
        {
            "variant_tag": "live-spy-20261220-bad1",
            "status": "discarded",
            "experiment_type": "incremental",
            "parent_tag": "live-spy-20261213-base",
            "week_start": "2026-12-20",
            "metrics": {"score": -0.9, "return_pct": -0.6, "max_drawdown_pct": 1.6, "trade_count": 4, "window_days": 7},
            "change_description": "Chased opening 5m breakouts.",
            "research_output": {
                "research_insight": "Opening 5m breakouts whipsawed.",
                "rollback_reason": "7d max drawdown 1.60% >= 1.50% cap",
            },
            "prompt_content": build_live_trader_system_prompt(LIVE_SPY_HEADER, "Buy every opening 5m breakout."),
        },
        {
            "variant_tag": "live-spy-20261213-base",
            "status": "baseline",
            "experiment_type": "baseline",
            "parent_tag": None,
            "week_start": "2026-12-13",
            "metrics": {
                "score": 3.0,
                "return_pct": 3.2,
                "max_drawdown_pct": 0.4,
                "trade_count": 12,
                "snapshot_days": 20,
            },
            "change_description": "Wait for VWAP confirmation.",
            "research_output": {"research_insight": "VWAP confirmation cut whipsaws."},
            "prompt_content": build_live_trader_system_prompt(LIVE_SPY_HEADER, "Wait for VWAP confirmation."),
        },
    ]
    history = format_past_prompt_history(variants, spy_cfg)
    assert "live-spy-20261220-bad1" in history
    assert "discarded" in history
    assert "window=7d" in history
    assert "7d max drawdown 1.60% >= 1.50% cap" in history
    assert "Buy every opening 5m breakout." in history
    assert "live-spy-20261213-base" in history
    assert "score=3.00" in history
    assert "weekly_eq=0.75" in history
    assert "window=20snaps" in history
    assert "VWAP confirmation cut whipsaws." in history

    # Older champion baseline stays pinned even when >= 6 newer discarded attempts exist
    many_variants = [
        {
            "variant_tag": "live-spy-old-champ",
            "status": "baseline",
            "experiment_type": "incremental",
            "parent_tag": "seed-0",
            "week_start": "2026-10-01",
            "created_at": "2026-10-01T00:00:00+00:00",
            "metrics": {"score": 1.8, "window_days": 7},
            "prompt_content": build_live_trader_system_prompt(LIVE_SPY_HEADER, "Original champion rule."),
        },
        *[
            {
                "variant_tag": f"live-spy-fail-{i}",
                "status": "discarded",
                "experiment_type": "incremental",
                "parent_tag": "live-spy-old-champ",
                "week_start": f"2026-11-{10 + i:02d}",
                "created_at": f"2026-11-{10 + i:02d}T00:00:00+00:00",
                "metrics": {"score": -0.2, "window_days": 7},
                "prompt_content": build_live_trader_system_prompt(LIVE_SPY_HEADER, f"Attempt {i}."),
            }
            for i in range(7)
        ],
    ]
    pinned_history = format_past_prompt_history(many_variants, spy_cfg, limit=6)
    assert "live-spy-old-champ" in pinned_history
    assert "Original champion rule." in pinned_history

    # Default Jev criteria in past history must retain all three BUY/SELL/HOLD labels without cutting HOLD
    jev_cfg = LIVE_TRADER_TRACKS["live-btc-jev"]
    jev_hist = format_past_prompt_history(
        [
            {
                "variant_tag": "seed-live-btc-jev",
                "status": "baseline",
                "experiment_type": "baseline",
                "week_start": "2026-12-20",
                "metrics": {"score": 0.5, "window_days": 7},
                "prompt_content": format_jev_btc_criteria({}),
            }
        ],
        jev_cfg,
    )
    assert (
        "BUY=" in jev_hist
        and "SELL=" in jev_hist
        and "SHORT=" in jev_hist
        and "COVER=" in jev_hist
        and "HOLD=" in jev_hist
    )


def test_format_recent_turns_and_build_live_mutation_prompt_include_all_context():
    jev_cfg = LIVE_TRADER_TRACKS["live-btc-jev"]
    turns = [
        {
            "created_at": "2026-12-26T10:00:00+00:00",
            "action": "BUY",
            "confidence_score": 78,
            "why_explanation": "Jev 78% BUY on VWAP reclaim.",
            "prompt_variant_tag": "live-btc-jev-20261220-v1",
        },
        {
            "created_at": "2026-12-26T10:05:00+00:00",
            "action": "HOLD",
            "confidence_score": 60,
            "why_explanation": "Already at target exposure.",
            "prompt_variant_tag": "live-btc-jev-20261220-v1",
        },
    ]
    turns_text = format_recent_turns(turns, total_window_turns=500)
    assert "500 7d turns" in turns_text
    assert "BUY=1, SELL=0, SHORT=0, COVER=0, HOLD=1" in turns_text
    assert "live-btc-jev-20261220-v1" in turns_text
    assert "Jev 78% BUY" in turns_text

    # 8 non-HOLD turns with 0 HOLDs must render all 8 lines (not capped at sample_limit // 2)
    eight_non_holds = [
        {
            "created_at": f"2026-12-26T1{i}:00:00+00:00",
            "action": "BUY",
            "confidence_score": 75,
            "why_explanation": f"Entry {i}.",
        }
        for i in range(8)
    ]
    non_hold_text = format_recent_turns(eight_non_holds, sample_limit=8)
    assert sum(1 for line in non_hold_text.splitlines() if line.startswith("- ")) == 8

    prompt = build_live_mutation_prompt(
        jev_cfg,
        format_jev_btc_criteria({"BUY": "Custom buy", "SELL": "Custom sell", "HOLD": "Custom hold"}),
        weekly_metrics={"score": 0.4, "return_pct": 0.5, "window_days": 7},
        monthly_metrics={"score": 1.2, "return_pct": 1.8, "window_days": 30},
        trades=[
            {
                "executed_at": "2026-12-26T10:00:00+00:00",
                "signal": "BUY",
                "quantity": 0.04,
                "price": 50000.0,
                "realized_pnl": None,
                "reasoning": "Jev 78% BUY on VWAP reclaim.",
            }
        ],
        variants=[],
        recent_turns=turns,
        rollback_reason="Dead agent: 1 turns in 7d (< 3)",
    )
    assert "### 7-DAY METRICS" in prompt
    assert "### 30-DAY METRICS" in prompt
    assert "### ROLLBACK ALERT" in prompt
    assert "Dead agent: 1 turns in 7d" in prompt
    assert "### PAST PROMPT EXPERIMENTS" in prompt
    assert "### RECENT EXECUTED TRADES" in prompt
    assert "### RECENT TURN DECISIONS" in prompt
    assert "Custom buy" in prompt

    # LLM strategy prompt must separate benchmark sentence from Do NOT include instruction cleanly
    spy_cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    spy_prompt = build_live_mutation_prompt(
        spy_cfg,
        build_live_trader_system_prompt(LIVE_SPY_HEADER, "Wait for VWAP."),
        weekly_metrics={"score": 0.5, "window_days": 7},
        monthly_metrics={"score": 1.5, "window_days": 30},
        trades=[],
        cold_start=False,
    )
    assert "benchmark.\nDo NOT include" in spy_prompt


def test_fetch_recent_live_turns_merges_earlier_non_holds_and_fails_soft():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    # 25 newest rows are HOLD, plus 2 earlier BUY/SELL turns in the same week
    rows_table = [
        {
            "id": f"hold-{i}",
            "owner_id": "live-spy-trader",
            "ticker": "SPY",
            "created_at": f"2026-12-26T15:{i:02d}:00+00:00",
            "market_direction": "NEUTRAL",
            "confidence_score": 55,
            "why_explanation": "Quiet chop.",
            "trades_summary": {"action": "HOLD"},
        }
        for i in range(25)
    ] + [
        {
            "id": "buy-1",
            "owner_id": "live-spy-trader",
            "ticker": "SPY",
            "created_at": "2026-12-23T14:35:00+00:00",
            "market_direction": "BULLISH",
            "confidence_score": 82,
            "why_explanation": "Earlier-week VWAP breakout BUY.",
            "trades_summary": {"action": "BUY"},
        },
        {
            "id": "sell-1",
            "owner_id": "live-spy-trader",
            "ticker": "SPY",
            "created_at": "2026-12-24T15:50:00+00:00",
            "market_direction": "BEARISH",
            "confidence_score": 76,
            "why_explanation": "Earlier-week momentum exit SELL.",
            "trades_summary": {"action": "SELL"},
        },
    ]
    sb_mem = _in_memory_sb({"market_feeling": rows_table})
    merged = fetch_recent_live_turns(sb_mem, cfg, "2026-12-20", "2026-12-28", limit=20)
    ids = [r["id"] for r in merged]
    assert "buy-1" in ids and "sell-1" in ids
    assert len(ids) == len(set(ids))

    # Scalar select guard + fail-soft on DB error
    sb = MagicMock()
    q = sb.table.return_value.select.return_value
    q.eq.return_value = q
    q.neq.return_value = q
    q.gte.return_value = q
    q.lt.return_value = q
    q.order.return_value = q
    q.limit.return_value = q
    q.execute.return_value = SimpleNamespace(
        data=[{"id": "t1", "created_at": "2026-12-26T15:00:00+00:00", "action": "HOLD"}]
    )

    rows = fetch_recent_live_turns(sb, cfg, "2026-12-20", "2026-12-28", limit=15)
    assert len(rows) == 1
    select_arg = sb.table.return_value.select.call_args[0][0]
    assert "bars" not in select_arg
    assert "trades_summary->>prompt_variant_tag" in select_arg

    q.execute.side_effect = RuntimeError("db error")
    assert fetch_recent_live_turns(sb, cfg, "2026-12-20", "2026-12-28") == []


@pytest.mark.asyncio
async def test_auto_mode_rollback_demotes_bad_variant_and_mutates_from_baseline():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    tables = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2026-12-21", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2026-12-22", "total_equity": 9900.0},
            {"portfolio_id": "p-spy", "date": "2026-12-23", "total_equity": 9800.0},
            {"portfolio_id": "p-spy", "date": "2026-12-24", "total_equity": 9840.0},
        ],
        "trades": [
            {
                "portfolio_id": "p-spy",
                "signal": "BUY",
                "price": 590.0,
                "quantity": 4,
                "realized_pnl": None,
                "reasoning": "Chased opening spike.",
                "executed_at": "2026-12-22T14:35:00+00:00",
            },
            {
                "portfolio_id": "p-spy",
                "signal": "SELL",
                "price": 584.0,
                "quantity": 4,
                "realized_pnl": -24.0,
                "reasoning": "Stopped out on reversal.",
                "executed_at": "2026-12-23T15:10:00+00:00",
            },
        ],
        "market_feeling": [
            {
                "owner_id": "live-spy-trader",
                "ticker": "SPY",
                "created_at": f"2026-12-2{d}T15:00:00+00:00",
                "confidence_score": 60,
                "why_explanation": "Evaluated tape.",
                "trades_summary": {"action": "HOLD", "prompt_variant_tag": "spy-mut-bad"},
            }
            for d in (1, 2, 3, 4)
        ],
        "price_history": [
            {"ticker": "SPY", "price": 590.0, "fetched_at": "2026-12-21T15:00:00+00:00"},
            {"ticker": "SPY", "price": 591.0, "fetched_at": "2026-12-24T15:00:00+00:00"},
        ],
        "prompt_experiments": [
            {
                "variant_tag": "spy-champ",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Steady baseline strategy.",
                "status": "baseline",
                "experiment_type": "baseline",
                "parent_tag": None,
                "week_start": "2026-12-06",
                "is_backtest": False,
                "metrics": {"score": 1.4, "window_days": 7},
                "created_at": "2026-12-06T00:00:00+00:00",
            },
            {
                "variant_tag": "spy-mut-bad",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Chase every opening spike.",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "spy-champ",
                "week_start": "2026-12-18",
                "is_backtest": False,
                "metrics": {},
                "created_at": "2026-12-18T00:00:00+00:00",
            },
        ],
    }

    captured_prompts: list[str] = []

    async def _capture_llm(**kwargs):
        captured_prompts.append(kwargs["messages"][0]["content"])
        return LiveStrategyMutationResponse(
            new_strategy="Avoid opening spikes; wait for 30m VWAP stability.",
            change_description="Replaced opening spike chasing with VWAP stability.",
            experiment_type="incremental",
            research_insight="Opening spikes reversed within 30 minutes.",
            confidence=74,
        )

    llm = MagicMock()
    llm.chat.completions.create = AsyncMock(side_effect=_capture_llm)
    sb = _in_memory_sb(tables)

    res = await run_live_trader_autoresearch_for_track(
        cfg,
        mode="auto",
        today=date(2026, 12, 27),
        sb_client=sb,
        meta_llm_client=llm,
        record_memory_fn=MagicMock(),
    )
    assert res["action"] == "mutated"
    # portfolios table looked up once per track, not duplicated across 7d and 30d windows
    portfolio_lookups = [c.args[0] for c in sb.table.call_args_list if c.args and c.args[0] == "portfolios"]
    assert len(portfolio_lookups) == 1
    assert res["rolled_back_from"] == "spy-mut-bad"
    assert res["parent_tag"] == "spy-champ"
    assert "### ROLLBACK ALERT" in captured_prompts[0]
    assert "Chase every opening spike." in captured_prompts[0]
    assert "realized_pnl=-$24.00" in captured_prompts[0]

    by_tag = {r["variant_tag"]: r for r in tables["prompt_experiments"]}
    assert by_tag["spy-mut-bad"]["status"] == "discarded"
    assert by_tag["spy-champ"]["status"] == "baseline"
    assert by_tag["spy-champ"]["metrics"] == {"score": 1.4, "window_days": 7}
    assert by_tag[res["variant_tag"]]["status"] == "active"
    assert by_tag[res["variant_tag"]]["parent_tag"] == "spy-champ"


@pytest.mark.asyncio
async def test_auto_mode_rollback_keeps_baseline_active_if_mutation_llm_fails():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    tables = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2026-12-21", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2026-12-22", "total_equity": 9800.0},
            {"portfolio_id": "p-spy", "date": "2026-12-23", "total_equity": 9820.0},
        ],
        "trades": [],
        "market_feeling": [
            {"owner_id": "live-spy-trader", "ticker": "SPY", "created_at": f"2026-12-2{d}T15:00:00+00:00"}
            for d in (1, 2, 3, 4)
        ],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "spy-champ",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Steady baseline.",
                "status": "baseline",
                "experiment_type": "baseline",
                "parent_tag": None,
                "week_start": "2026-12-06",
                "is_backtest": False,
                "metrics": {"score": 1.0},
                "created_at": "2026-12-06T00:00:00+00:00",
            },
            {
                "variant_tag": "spy-mut-bad",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Bad strategy.",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "spy-champ",
                "week_start": "2026-12-18",
                "is_backtest": False,
                "metrics": {},
                "created_at": "2026-12-18T00:00:00+00:00",
            },
        ],
    }
    failing_llm = MagicMock()
    failing_llm.chat.completions.create = AsyncMock(side_effect=RuntimeError("llm outage"))

    with pytest.raises(RuntimeError, match="llm outage"):
        await run_live_trader_autoresearch_for_track(
            cfg,
            mode="auto",
            today=date(2026, 12, 27),
            sb_client=_in_memory_sb(tables),
            meta_llm_client=failing_llm,
            record_memory_fn=MagicMock(),
        )

    by_tag = {r["variant_tag"]: r for r in tables["prompt_experiments"]}
    assert by_tag["spy-champ"]["status"] == "active"
    assert by_tag["spy-mut-bad"]["status"] == "discarded"


@pytest.mark.asyncio
async def test_weekly_llm_failure_keeps_existing_active_variant():
    cfg = LIVE_TRADER_TRACKS["live-btc-trader"]
    tables = {
        "portfolios": [{"id": "p-btc", "owner_id": "live-btc-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-btc", "date": f"2026-12-{d:02d}", "total_equity": 10000.0 + d * 10.0}
            for d in range(20, 28)
        ],
        "trades": [],
        "market_feeling": [
            {"owner_id": "live-btc-trader", "ticker": "BTC/USD", "created_at": f"2026-12-{d:02d}T12:00:00+00:00"}
            for d in (24, 25, 26, 27)
        ],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "btc-active-1",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "current active",
                "status": "active",
                "experiment_type": "baseline",
                "parent_tag": None,
                "is_backtest": False,
                "metrics": {},
                "week_start": "2026-12-01",
                "created_at": "2026-12-01T00:00:00+00:00",
            }
        ],
    }
    sb = _in_memory_sb(tables)
    failing_llm = MagicMock()
    failing_llm.chat.completions.create = AsyncMock(side_effect=RuntimeError("llm timeout"))

    with pytest.raises(RuntimeError, match="llm timeout"):
        await run_live_trader_autoresearch_for_track(
            cfg, mode="auto", today=date(2026, 12, 27), sb_client=sb, meta_llm_client=failing_llm
        )

    assert tables["prompt_experiments"][0]["status"] == "active"


@pytest.mark.asyncio
async def test_select_best_baseline_prefers_active_champion_over_demoted_legacy_seed():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    tables = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2026-12-20", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2026-12-22", "total_equity": 10040.0},
            {"portfolio_id": "p-spy", "date": "2026-12-24", "total_equity": 10080.0},  # +0.80% < champion 1.20
        ],
        "trades": [
            {
                "portfolio_id": "p-spy",
                "signal": "BUY",
                "price": 590.0,
                "quantity": 4,
                "realized_pnl": None,
                "reasoning": "Prior Sunday trade should be excluded from 7d activity window.",
                "executed_at": "2026-12-20T15:00:00+00:00",
            },
            {
                "portfolio_id": "p-spy",
                "signal": "BUY",
                "price": 592.0,
                "quantity": 4,
                "realized_pnl": None,
                "reasoning": "Current week entry.",
                "executed_at": "2026-12-22T15:00:00+00:00",
            },
        ],
        "market_feeling": [
            {"owner_id": "live-spy-trader", "ticker": "SPY", "created_at": f"2026-12-2{d}T15:00:00+00:00"}
            for d in (1, 2, 3, 4)
        ],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "spy-legacy-seed",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Legacy seed.",
                "status": "saved",
                "experiment_type": "baseline",
                "parent_tag": None,
                "week_start": "2026-11-01",
                "is_backtest": False,
                "metrics": {"score": 2.0, "snapshot_days": 20},  # weekly_eq=0.50
                "created_at": "2026-11-01T00:00:00+00:00",
            },
            {
                "variant_tag": "spy-weekly-champ",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Weekly champion.",
                "status": "baseline",
                "experiment_type": "incremental",
                "parent_tag": "spy-legacy-seed",
                "week_start": "2026-12-10",
                "is_backtest": False,
                "metrics": {"score": 1.2, "window_days": 7},
                "created_at": "2026-12-10T00:00:00+00:00",
            },
            {
                "variant_tag": "spy-active-mut",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Active mutation.",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "spy-weekly-champ",
                "week_start": "2026-12-18",
                "is_backtest": False,
                "metrics": {},
                "created_at": "2026-12-18T00:00:00+00:00",
            },
        ],
    }
    llm = MagicMock()
    llm.chat.completions.create = AsyncMock(
        return_value=LiveStrategyMutationResponse(
            new_strategy="Refined champion rule.",
            change_description="Refined champion.",
            experiment_type="incremental",
            research_insight="Champion outperformed.",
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
    assert res["action"] == "mutated"
    # Active mutation (0.80) lost to weekly champion (1.20), NOT promoted over legacy seed (0.50)
    assert res["parent_tag"] == "spy-weekly-champ"
    assert res["metrics"]["trade_count"] == 1  # prior-Sunday 2026-12-20 trade excluded from 7d count
    by_tag = {r["variant_tag"]: r for r in tables["prompt_experiments"]}
    assert by_tag["spy-active-mut"]["status"] == "discarded"
    assert by_tag["spy-weekly-champ"]["status"] == "baseline"


@pytest.mark.asyncio
async def test_rollback_to_saved_fallback_stamps_is_restored_baseline():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    tables = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2026-12-20", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2026-12-23", "total_equity": 9750.0},
        ],
        "trades": [],
        "market_feeling": [
            {"owner_id": "live-spy-trader", "ticker": "SPY", "created_at": f"2026-12-2{d}T15:00:00+00:00"}
            for d in (1, 2, 3, 4)
        ],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "spy-saved-fallback",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Saved fallback.",
                "status": "saved",
                "experiment_type": "incremental",
                "parent_tag": "seed-0",
                "week_start": "2026-12-01",
                "is_backtest": False,
                "metrics": {"score": 1.0, "window_days": 7},
                "created_at": "2026-12-01T00:00:00+00:00",
            },
            {
                "variant_tag": "spy-bad-mut",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "Bad mut.",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "spy-saved-fallback",
                "week_start": "2026-12-18",
                "is_backtest": False,
                "metrics": {},
                "created_at": "2026-12-18T00:00:00+00:00",
            },
        ],
    }
    res = await run_live_trader_autoresearch_for_track(
        cfg,
        mode="health_check",
        today=date(2026, 12, 27),
        sb_client=_in_memory_sb(tables),
        record_memory_fn=MagicMock(),
    )
    assert res["action"] == "rolled_back"
    restored = next(r for r in tables["prompt_experiments"] if r["variant_tag"] == "spy-saved-fallback")
    assert restored["status"] == "active"
    assert restored["research_output"]["is_restored_baseline"] is True
