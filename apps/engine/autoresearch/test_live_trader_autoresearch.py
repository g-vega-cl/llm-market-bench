"""Hermetic tests for live trader (SPY + BTC + Jev) metrics, weekly rollback, and weekly autoresearch."""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from autoresearch.live_trader_autoresearch import (
    LiveJevCriteriaMutationResponse,
    LiveStrategyMutationResponse,
    run_all_live_trader_autoresearch,
    run_live_trader_autoresearch_for_track,
)
from autoresearch.live_trader_metrics import (
    LIVE_TRADER_TRACKS,
    compute_live_trader_metrics,
    evaluate_weekly_rollback,
)
from trading.live_prompt_store import (
    LIVE_BTC_HEADER,
    LIVE_TRADER_JSON_FOOTER,
    clear_live_prompt_cache,
    format_jev_btc_criteria,
)


class _InMemoryQuery:
    """Minimal Supabase query double supporting eq/gte/lte/order/limit/insert/update."""

    def __init__(self, rows: list[dict], table_name: str):
        self._rows = rows
        self._table_name = table_name
        self._filters: list = []
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._insert: dict | list | None = None
        self._update: dict | None = None
        self._count_mode: str | None = None
        self._head_only: bool = False

    def select(self, *_args, count: str | None = None, head: bool = False):
        self._count_mode = count
        self._head_only = head
        return self

    def eq(self, col, val):
        self._filters.append(lambda r, c=col, v=val: r.get(c) == v)
        return self

    def neq(self, col, val):
        self._filters.append(lambda r, c=col, v=val: r.get(c) != v)
        return self

    def gte(self, col, val):
        self._filters.append(lambda r, c=col, v=val: str(r.get(c) or "") >= str(v))
        return self

    def lte(self, col, val):
        self._filters.append(lambda r, c=col, v=val: str(r.get(c) or "") <= str(v))
        return self

    def lt(self, col, val):
        self._filters.append(lambda r, c=col, v=val: str(r.get(c) or "") < str(v))
        return self

    def order(self, col, desc: bool = False):
        self._order = (col, desc)
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def insert(self, payload):
        self._insert = payload
        return self

    def update(self, payload):
        self._update = payload
        return self

    def execute(self):
        if self._insert is not None:
            items = self._insert if isinstance(self._insert, list) else [self._insert]
            inserted = []
            for item in items:
                copy_row = dict(item)
                copy_row.setdefault("id", f"{self._table_name}-{len(self._rows) + 1}")
                copy_row.setdefault("created_at", "2026-12-25T12:00:00+00:00")
                self._rows.append(copy_row)
                inserted.append(copy_row)
            return SimpleNamespace(data=inserted)

        matched = [r for r in self._rows if all(fn(r) for fn in self._filters)]
        if self._update is not None:
            for r in matched:
                r.update(self._update)
            return SimpleNamespace(data=[dict(r) for r in matched])

        if self._order is not None:
            col, desc = self._order
            matched.sort(key=lambda r: str(r.get(col) or ""), reverse=desc)
        if self._limit is not None:
            matched = matched[: self._limit]
        count_val = len(matched) if self._count_mode == "exact" else None
        data_val = [] if self._head_only else [dict(r) for r in matched]
        return SimpleNamespace(data=data_val, count=count_val)


def _in_memory_sb(tables: dict[str, list[dict]]) -> MagicMock:
    """Minimal in-memory Supabase client double."""
    sb = MagicMock()
    sb.table.side_effect = lambda name: _InMemoryQuery(tables.setdefault(name, []), name)
    return sb


@pytest.fixture(autouse=True)
def _reset_cache():
    clear_live_prompt_cache()
    yield
    clear_live_prompt_cache()


@pytest.mark.asyncio
async def test_weekly_rollback_reverts_active_mutation_to_baseline():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    tables = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2026-12-19", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2026-12-22", "total_equity": 9800.0},  # 2.0% DD >= 1.5% cap
            {"portfolio_id": "p-spy", "date": "2026-12-25", "total_equity": 9820.0},
        ],
        "trades": [
            {
                "portfolio_id": "p-spy",
                "signal": "BUY",
                "price": 580.0,
                "quantity": 3,
                "executed_at": "2026-12-20T15:00:00+00:00",
            },
            {
                "portfolio_id": "p-spy",
                "signal": "SELL",
                "price": 570.0,
                "quantity": 3,
                "executed_at": "2026-12-21T15:00:00+00:00",
            },
            {
                "portfolio_id": "p-spy",
                "signal": "BUY",
                "price": 575.0,
                "quantity": 3,
                "executed_at": "2026-12-22T15:00:00+00:00",
            },
        ],
        "market_feeling": [
            {
                "owner_id": "live-spy-trader",
                "ticker": "SPY",
                "created_at": f"2026-12-2{i}T15:00:00+00:00",
                "trades_summary": {},
            }
            for i in range(5)
        ],
        "price_history": [
            {"ticker": "SPY", "price": 580.0, "fetched_at": "2026-12-19T15:00:00+00:00"},
            {"ticker": "SPY", "price": 582.0, "fetched_at": "2026-12-25T15:00:00+00:00"},
        ],
        "prompt_experiments": [
            {
                "variant_tag": "spy-base-1",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "baseline prompt",
                "status": "baseline",
                "experiment_type": "baseline",
                "parent_tag": None,
                "is_backtest": False,
                "metrics": {"score": 1.2, "return_pct": 1.0, "snapshot_days": 28},
                "created_at": "2026-11-01T00:00:00+00:00",
            },
            {
                "variant_tag": "spy-mut-2",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "mutated prompt",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "spy-base-1",
                "is_backtest": False,
                "metrics": {},
                "created_at": "2026-12-01T00:00:00+00:00",
            },
        ],
    }
    sb = _in_memory_sb(tables)
    memory_fn = MagicMock()

    result = await run_live_trader_autoresearch_for_track(
        cfg,
        mode="health_check",
        today=date(2026, 12, 25),
        sb_client=sb,
        record_memory_fn=memory_fn,
    )

    assert result["action"] == "rolled_back"
    assert result["reverted_to"] == "spy-base-1"
    by_tag = {r["variant_tag"]: r for r in tables["prompt_experiments"]}
    assert by_tag["spy-mut-2"]["status"] == "discarded"
    assert "max drawdown" in by_tag["spy-mut-2"]["research_output"]["rollback_reason"]
    assert by_tag["spy-base-1"]["status"] == "active"
    memory_fn.assert_called_once()


@pytest.mark.asyncio
async def test_weekly_mutation_runs_mid_month_saves_btc_and_jev_and_passes_history():
    btc_cfg = LIVE_TRADER_TRACKS["live-btc-trader"]
    jev_cfg = LIVE_TRADER_TRACKS["live-btc-jev"]

    def _build_tables(owner_id: str) -> dict[str, list[dict]]:
        return {
            "portfolios": [{"id": f"p-{owner_id}", "owner_id": owner_id}],
            "portfolio_performance": [
                {"portfolio_id": f"p-{owner_id}", "date": f"2026-12-{d:02d}", "total_equity": 10000.0 + d * 10.0}
                for d in range(10, 28)
            ],
            "trades": [
                {
                    "portfolio_id": f"p-{owner_id}",
                    "signal": "BUY",
                    "price": 50000.0,
                    "quantity": 0.04,
                    "realized_pnl": None,
                    "reasoning": "Reclaimed VWAP on spot inflows.",
                    "executed_at": "2026-12-23T12:00:00+00:00",
                },
                {
                    "portfolio_id": f"p-{owner_id}",
                    "signal": "SELL",
                    "price": 51200.0,
                    "quantity": 0.04,
                    "realized_pnl": 48.0,
                    "reasoning": "Took profit after RSI divergence.",
                    "executed_at": "2026-12-25T16:00:00+00:00",
                },
            ],
            "market_feeling": [
                {
                    "owner_id": owner_id,
                    "ticker": "BTC/USD",
                    "created_at": f"2026-12-{d:02d}T12:00:00+00:00",
                    "confidence_score": 68,
                    "why_explanation": "Holding constructive VWAP bias.",
                    "trades_summary": {
                        "action": "HOLD",
                        "prompt_variant_tag": f"seed-{owner_id}-prev",
                        "technicals": {"last_close": 49000.0 + d * 50.0},
                    },
                }
                for d in range(18, 28)
            ],
            "price_history": [],
            "prompt_experiments": [],
        }

    captured_prompts: list[str] = []

    async def _capture_btc_llm(**kwargs):
        captured_prompts.append(kwargs["messages"][0]["content"])
        return LiveStrategyMutationResponse(
            new_strategy="Require VWAP hold plus expanding 5m volume before BTC entries.",
            change_description="Added volume confirmation filter.",
            experiment_type="incremental",
            research_insight="Low-volume breakouts faded on weekends.",
            confidence=72,
        )

    llm_strategy = MagicMock()
    llm_strategy.chat.completions.create = AsyncMock(side_effect=_capture_btc_llm)
    btc_tables = _build_tables("live-btc-trader")
    btc_sb = _in_memory_sb(btc_tables)

    # Mid-month Sunday (Dec 27) succeeds under weekly cadence; dry_run makes zero DB writes
    dry_res = await run_live_trader_autoresearch_for_track(
        btc_cfg,
        mode="auto",
        dry_run=True,
        today=date(2026, 12, 27),
        sb_client=btc_sb,
        meta_llm_client=llm_strategy,
        record_memory_fn=MagicMock(),
    )
    assert dry_res["action"] == "dry_run_mutated"
    assert btc_tables["prompt_experiments"] == []
    assert "### 7-DAY METRICS" in captured_prompts[-1]
    assert "### 30-DAY METRICS" in captured_prompts[-1]
    assert "### PAST PROMPT EXPERIMENTS" in captured_prompts[-1]
    assert "Reclaimed VWAP on spot inflows." in captured_prompts[-1]
    assert "realized_pnl=+$48.00" in captured_prompts[-1]
    assert "Holding constructive VWAP bias." in captured_prompts[-1]

    # Real run seeds baseline and activates new weekly mutated variant (week_end = +7d)
    res = await run_live_trader_autoresearch_for_track(
        btc_cfg,
        mode="weekly",
        dry_run=False,
        today=date(2026, 12, 27),
        sb_client=btc_sb,
        meta_llm_client=llm_strategy,
        record_memory_fn=MagicMock(),
    )
    assert res["action"] == "mutated"
    active_rows = [r for r in btc_tables["prompt_experiments"] if r["status"] == "active"]
    assert len(active_rows) == 1
    assert active_rows[0]["week_end"] == "2027-01-03"
    assert active_rows[0]["variant_tag"].startswith("live-live-btc-trader-20261227-")
    assert active_rows[0]["prompt_content"].startswith(LIVE_BTC_HEADER)
    assert "Require VWAP hold plus expanding 5m volume" in active_rows[0]["prompt_content"]
    assert active_rows[0]["prompt_content"].endswith(LIVE_TRADER_JSON_FOOTER)

    # Re-running 3 days later is deduped by the weekly cooldown
    deduped = await run_live_trader_autoresearch_for_track(
        btc_cfg,
        mode="auto",
        today=date(2026, 12, 30),
        sb_client=btc_sb,
        meta_llm_client=llm_strategy,
        record_memory_fn=MagicMock(),
    )
    assert deduped["action"] == "skipped"
    assert deduped["reason"] == "already_mutated_this_week"

    # Jev criteria track stores valid BUY/SELL/SHORT/COVER/HOLD JSON
    llm_jev = MagicMock()
    llm_jev.chat.completions.create = AsyncMock(
        return_value=LiveJevCriteriaMutationResponse(
            criteria_buy="BTC holds above VWAP and EMA-20 with positive ETF news.",
            criteria_sell="BTC breaks EMA-20 with negative macro shock while holding.",
            criteria_short="BTC breaks down below VWAP and EMA-20 on bearish momentum.",
            criteria_cover="BTC reclaims EMA-20 while short.",
            criteria_hold="Range-bound chop near VWAP.",
            change_description="Tightened ETF flow bias for Jev BTC.",
            experiment_type="incremental",
            research_insight="Positive ETF headlines sustained intraday trend.",
            confidence=75,
        )
    )
    jev_tables = _build_tables("live-btc-jev")
    jev_sb = _in_memory_sb(jev_tables)
    jev_res = await run_live_trader_autoresearch_for_track(
        jev_cfg,
        mode="auto",
        today=date(2026, 12, 27),
        sb_client=jev_sb,
        meta_llm_client=llm_jev,
        record_memory_fn=MagicMock(),
    )
    assert jev_res["action"] == "mutated"
    jev_active = [r for r in jev_tables["prompt_experiments"] if r["status"] == "active"][0]
    parsed = json.loads(jev_active["prompt_content"])
    assert parsed == {
        "BUY": "BTC holds above VWAP and EMA-20 with positive ETF news.",
        "SELL": "BTC breaks EMA-20 with negative macro shock while holding.",
        "SHORT": "BTC breaks down below VWAP and EMA-20 on bearish momentum.",
        "COVER": "BTC reclaims EMA-20 while short.",
        "HOLD": "Range-bound chop near VWAP.",
    }
    assert jev_active["prompt_content"] != format_jev_btc_criteria({})


@pytest.mark.asyncio
async def test_run_all_isolates_single_track_failure():
    sb = MagicMock()
    calls: list[str] = []

    async def _fake_single(cfg, **kwargs):
        calls.append(cfg.owner_id)
        if cfg.owner_id == "live-btc-trader":
            raise RuntimeError("boom")
        return {"track_id": cfg.owner_id, "action": "skipped"}

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("autoresearch.live_trader_autoresearch.run_live_trader_autoresearch_for_track", _fake_single)
        results = await run_all_live_trader_autoresearch(sb_client=sb, dry_run=True)

    assert calls == ["live-spy-trader", "live-btc-trader", "live-btc-jev"]
    assert results["live-btc-trader"]["action"] == "error"
    assert results["live-spy-trader"]["action"] == "skipped"
    assert results["live-btc-jev"]["action"] == "skipped"


@pytest.mark.asyncio
async def test_weekly_rollback_dry_run_makes_zero_memory_or_db_writes():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    tables = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2026-12-19", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2026-12-22", "total_equity": 9700.0},
        ],
        "trades": [],
        "market_feeling": [
            {
                "owner_id": "live-spy-trader",
                "ticker": "SPY",
                "created_at": f"2026-12-2{i}T15:00:00+00:00",
                "trades_summary": {},
            }
            for i in range(4)
        ],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "spy-base-1",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "base",
                "status": "baseline",
                "experiment_type": "baseline",
                "parent_tag": None,
                "is_backtest": False,
                "metrics": {"score": 1.0},
                "created_at": "2026-11-01T00:00:00+00:00",
            },
            {
                "variant_tag": "spy-mut-2",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "mut",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "spy-base-1",
                "is_backtest": False,
                "metrics": {},
                "week_start": "2026-12-10",
                "created_at": "2026-12-10T00:00:00+00:00",
            },
        ],
    }
    sb = _in_memory_sb(tables)
    memory_fn = MagicMock()

    res = await run_live_trader_autoresearch_for_track(
        cfg, mode="health_check", dry_run=True, today=date(2026, 12, 25), sb_client=sb, record_memory_fn=memory_fn
    )
    assert res["action"] == "dry_run_rollback"
    memory_fn.assert_not_called()
    by_tag = {r["variant_tag"]: r for r in tables["prompt_experiments"]}
    assert by_tag["spy-mut-2"]["status"] == "active"
    assert by_tag["spy-base-1"]["status"] == "baseline"


@pytest.mark.asyncio
async def test_weekly_rollback_skips_when_portfolio_missing():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    tables = {
        "portfolios": [],
        "prompt_experiments": [
            {
                "variant_tag": "spy-base-1",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "base",
                "status": "baseline",
                "experiment_type": "baseline",
                "parent_tag": None,
                "is_backtest": False,
                "metrics": {"score": 1.0},
                "created_at": "2026-11-01T00:00:00+00:00",
            },
            {
                "variant_tag": "spy-mut-2",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "mut",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "spy-base-1",
                "is_backtest": False,
                "metrics": {},
                "week_start": "2026-12-10",
                "created_at": "2026-12-10T00:00:00+00:00",
            },
        ],
    }
    sb = _in_memory_sb(tables)
    res = await run_live_trader_autoresearch_for_track(
        cfg, mode="health_check", today=date(2026, 12, 25), sb_client=sb, record_memory_fn=MagicMock()
    )
    assert res["action"] == "skipped"
    assert res["reason"] == "portfolio_not_found"
    by_tag = {r["variant_tag"]: r for r in tables["prompt_experiments"]}
    assert by_tag["spy-mut-2"]["status"] == "active"


@pytest.mark.asyncio
async def test_weekly_rollback_clamps_window_to_variant_activation_and_protects_baseline():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    # Drawdown happened Dec 20 (before M1 activated on Dec 23) -> partial 2d window must skip rollback.
    tables = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2026-12-19", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2026-12-20", "total_equity": 9700.0},  # prior prompt DD
            {"portfolio_id": "p-spy", "date": "2026-12-23", "total_equity": 9800.0},
            {"portfolio_id": "p-spy", "date": "2026-12-25", "total_equity": 9850.0},
        ],
        "trades": [],
        "market_feeling": [
            {
                "owner_id": "live-spy-trader",
                "ticker": "SPY",
                "created_at": f"2026-12-2{d}T15:00:00+00:00",
                "trades_summary": {},
            }
            for d in (3, 4, 5)
        ],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "spy-base-1",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "base",
                "status": "baseline",
                "experiment_type": "incremental",
                "parent_tag": "seed-0",
                "is_backtest": False,
                "metrics": {"score": 1.0},
                "created_at": "2026-11-01T00:00:00+00:00",
            },
            {
                "variant_tag": "spy-mut-2",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "mut",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "spy-base-1",
                "is_backtest": False,
                "metrics": {},
                "week_start": "2026-12-23",
                "created_at": "2026-12-23T00:00:00+00:00",
            },
        ],
    }
    sb = _in_memory_sb(tables)
    res = await run_live_trader_autoresearch_for_track(
        cfg, mode="health_check", today=date(2026, 12, 25), sb_client=sb, record_memory_fn=MagicMock()
    )
    assert res["action"] == "kept"
    assert res["reason"] == "insufficient_variant_age:2d<7d"

    # Holiday weekend (2027-01-01 Fri -> 2027-01-03 Sun) with 0 turns must NOT false-crash a new mutation
    tables["market_feeling"] = []
    tables["prompt_experiments"][1]["week_start"] = "2027-01-01"
    tables["prompt_experiments"][1]["created_at"] = "2027-01-01T00:00:00+00:00"
    res_holiday = await run_live_trader_autoresearch_for_track(
        cfg, mode="health_check", today=date(2027, 1, 3), sb_client=_in_memory_sb(tables), record_memory_fn=MagicMock()
    )
    assert res_holiday["action"] == "kept"
    assert res_holiday["reason"] == "insufficient_variant_age:2d<7d"
    assert tables["prompt_experiments"][1]["status"] == "active"

    # Promoted champion (status='baseline', non-null parent_tag) repaired to active keeps baseline protection
    tables["prompt_experiments"] = [tables["prompt_experiments"][0]]
    sb_base_only = _in_memory_sb(tables)
    res_base = await run_live_trader_autoresearch_for_track(
        cfg, mode="health_check", today=date(2026, 12, 25), sb_client=sb_base_only, record_memory_fn=MagicMock()
    )
    assert res_base["action"] == "kept"
    assert tables["prompt_experiments"][0]["status"] == "active"
    assert tables["prompt_experiments"][0]["research_output"]["is_restored_baseline"] is True
    assert tables["prompt_experiments"][0]["research_output"]["activated_at"] == "2026-12-25"
    res_base_later = await run_live_trader_autoresearch_for_track(
        cfg, mode="health_check", today=date(2027, 1, 5), sb_client=_in_memory_sb(tables), record_memory_fn=MagicMock()
    )
    assert res_base_later["action"] == "kept"
    assert res_base_later["reason"] == "baseline_active"

    # When ALL rows are discarded/crashed, never resurrect them — seed a fresh default baseline instead
    all_dead = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [],
        "trades": [],
        "market_feeling": [],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "spy-dead-1",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "bad",
                "status": "crashed",
                "experiment_type": "incremental",
                "parent_tag": "seed-0",
                "is_backtest": False,
                "metrics": {},
                "created_at": "2026-12-20T00:00:00+00:00",
            }
        ],
    }
    res_dead = await run_live_trader_autoresearch_for_track(
        cfg,
        mode="health_check",
        today=date(2027, 1, 5),
        sb_client=_in_memory_sb(all_dead),
        record_memory_fn=MagicMock(),
    )
    assert res_dead["action"] == "kept"
    by_tag = {r["variant_tag"]: r for r in all_dead["prompt_experiments"]}
    assert by_tag["spy-dead-1"]["status"] == "crashed"
    active_tags = [tag for tag, r in by_tag.items() if r["status"] == "active"]
    assert len(active_tags) == 1 and active_tags[0].startswith("seed-live-spy-trader-")


@pytest.mark.asyncio
async def test_rollback_stamps_activated_at_without_mutating_week_start_and_missing_benchmark_skips_perf_lag():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    # Missing benchmark skips lag rollback even with >=3 trades and negative return
    metrics_no_bench = compute_live_trader_metrics(
        snapshots=[
            {"date": "2026-12-01", "total_equity": 10000.0},
            {"date": "2026-12-08", "total_equity": 9900.0},
        ],
        trades=[{"signal": "BUY"}, {"signal": "SELL"}, {"signal": "BUY"}],
        turn_count=20,
        benchmark_return_pct=None,
    )
    assert metrics_no_bench["benchmark_available"] is False
    should_rb, _, _ = evaluate_weekly_rollback(
        metrics_no_bench,
        {"return_pct": 4.0, "snapshot_days": 20},
        cfg,
        is_active_mutated=True,
        elapsed_days=7,
    )
    assert should_rb is False

    # Rollback stamps research_output.activated_at on restored champion without altering week_start
    tables = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2027-01-10", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2027-01-14", "total_equity": 9800.0},
        ],
        "trades": [],
        "market_feeling": [
            {"owner_id": "live-spy-trader", "ticker": "SPY", "created_at": f"2027-01-1{d}T15:00:00+00:00"}
            for d in (1, 2, 3, 4)
        ],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "spy-champ",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "champ",
                "status": "baseline",
                "experiment_type": "incremental",
                "parent_tag": "seed-0",
                "week_start": "2026-12-01",
                "is_backtest": False,
                "metrics": {"score": 1.5},
                "research_output": {"research_insight": "keep"},
                "created_at": "2026-12-01T00:00:00+00:00",
            },
            {
                "variant_tag": "spy-mut",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "bad",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "spy-champ",
                "week_start": "2027-01-01",
                "is_backtest": False,
                "metrics": {},
                "research_output": {"activated_at": "2027-01-01"},
                "created_at": "2027-01-01T00:00:00+00:00",
            },
        ],
    }
    res = await run_live_trader_autoresearch_for_track(
        cfg, mode="health_check", today=date(2027, 1, 17), sb_client=_in_memory_sb(tables), record_memory_fn=MagicMock()
    )
    assert res["action"] == "rolled_back"
    champ = next(r for r in tables["prompt_experiments"] if r["variant_tag"] == "spy-champ")
    assert champ["status"] == "active"
    assert champ["week_start"] == "2026-12-01"
    assert champ["research_output"]["activated_at"] == "2027-01-17"


@pytest.mark.asyncio
async def test_monthly_insert_failure_preserves_active_and_promotion_demotes_old_baseline():
    cfg = LIVE_TRADER_TRACKS["live-btc-trader"]
    base_tables = {
        "portfolios": [{"id": "p-btc", "owner_id": "live-btc-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-btc", "date": f"2026-12-{d:02d}", "total_equity": 10000.0 + d * 10.0}
            for d in range(5, 32)
        ],
        "trades": [],
        "market_feeling": [
            {"owner_id": "live-btc-trader", "ticker": "BTC/USD", "created_at": f"2026-12-{d:02d}T12:00:00+00:00"}
            for d in (27, 28, 29, 30)
        ],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "btc-old-base",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "old base",
                "status": "baseline",
                "experiment_type": "baseline",
                "parent_tag": None,
                "is_backtest": False,
                "metrics": {"score": 0.1},
                "created_at": "2026-11-01T00:00:00+00:00",
            },
            {
                "variant_tag": "btc-active-1",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "current active",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "btc-old-base",
                "week_start": "2026-12-01",
                "is_backtest": False,
                "metrics": {},
                "created_at": "2026-12-01T00:00:00+00:00",
            },
        ],
    }
    llm = MagicMock()
    llm.chat.completions.create = AsyncMock(
        return_value=LiveStrategyMutationResponse(
            new_strategy="Hold above VWAP with volume confirmation.",
            change_description="Added confirmation.",
            experiment_type="incremental",
            research_insight="Confirmed moves persisted.",
            confidence=70,
        )
    )

    # DB insert failure must leave btc-active-1 as active
    sb_fail = _in_memory_sb(base_tables)
    orig_table = sb_fail.table.side_effect

    def _fail_insert(name: str):
        q = orig_table(name)
        if name == "prompt_experiments":
            orig_exec = q.execute

            def _exec():
                if q._insert is not None:
                    raise RuntimeError("insert failed")
                return orig_exec()

            q.execute = _exec
        return q

    sb_fail.table.side_effect = _fail_insert
    with pytest.raises(RuntimeError, match="insert failed"):
        await run_live_trader_autoresearch_for_track(
            cfg,
            mode="auto",
            today=date(2027, 1, 3),
            sb_client=sb_fail,
            meta_llm_client=llm,
            record_memory_fn=MagicMock(),
        )
    by_tag = {r["variant_tag"]: r for r in base_tables["prompt_experiments"]}
    assert by_tag["btc-active-1"]["status"] == "active"

    # Successful promotion turns btc-active-1 into baseline and demotes btc-old-base to saved
    res = await run_live_trader_autoresearch_for_track(
        cfg,
        mode="auto",
        today=date(2027, 1, 3),
        sb_client=_in_memory_sb(base_tables),
        meta_llm_client=llm,
        record_memory_fn=MagicMock(),
    )
    assert res["action"] == "mutated"
    by_tag = {r["variant_tag"]: r for r in base_tables["prompt_experiments"]}
    assert by_tag["btc-active-1"]["status"] == "baseline"
    assert by_tag["btc-old-base"]["status"] == "saved"
    assert by_tag[res["variant_tag"]]["status"] == "active"
