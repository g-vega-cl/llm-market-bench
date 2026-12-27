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
            "metrics": {"score": -0.9, "return_pct": -0.6, "max_drawdown_pct": 1.6, "trade_count": 4},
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
            "metrics": {"score": 0.75, "return_pct": 0.9, "max_drawdown_pct": 0.4, "trade_count": 3},
            "change_description": "Wait for VWAP confirmation.",
            "research_output": {"research_insight": "VWAP confirmation cut whipsaws."},
            "prompt_content": build_live_trader_system_prompt(LIVE_SPY_HEADER, "Wait for VWAP confirmation."),
        },
    ]
    history = format_past_prompt_history(variants, spy_cfg)
    assert "live-spy-20261220-bad1" in history
    assert "discarded" in history
    assert "7d max drawdown 1.60% >= 1.50% cap" in history
    assert "Buy every opening 5m breakout." in history
    assert "live-spy-20261213-base" in history
    assert "score=0.75" in history
    assert "VWAP confirmation cut whipsaws." in history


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
    turns_text = format_recent_turns(turns)
    assert "BUY=1, SELL=0, HOLD=1" in turns_text
    assert "live-btc-jev-20261220-v1" in turns_text
    assert "Jev 78% BUY" in turns_text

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


def test_fetch_recent_live_turns_selects_scalar_fields_and_fails_soft():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    sb = MagicMock()
    q = sb.table.return_value.select.return_value
    q.eq.return_value = q
    q.gte.return_value = q
    q.lt.return_value = q
    q.order.return_value = q
    q.limit.return_value = q
    q.execute.return_value = SimpleNamespace(data=[{"created_at": "2026-12-26T15:00:00+00:00", "action": "HOLD"}])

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

    res = await run_live_trader_autoresearch_for_track(
        cfg,
        mode="auto",
        today=date(2026, 12, 27),
        sb_client=_in_memory_sb(tables),
        meta_llm_client=llm,
        record_memory_fn=MagicMock(),
    )
    assert res["action"] == "mutated"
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
