"""Hermetic tests for weekly safety checks and staggered 30-day swarm autoresearch."""

import pytest

from swarm.autoresearch import (
    MonthlyAction,
    MonthlyCandidate,
    SafetyStatus,
    classify_monthly_batch,
    compute_cycle_z_score,
    evaluate_weekly_safety,
)
from swarm.roster import SwarmRole


def test_weekly_safety_keeps_healthy_slots_untouched():
    turns = [
        {"status": "ok", "tool_calls_count": 4, "tool_failures_count": 0},
        {"status": "flat", "tool_calls_count": 2, "tool_failures_count": 1},
    ]
    res = evaluate_weekly_safety(turns, [10000.0, 9950.0, 10120.0])
    assert res.status == SafetyStatus.HEALTHY
    assert res.turns_count == 2


def test_weekly_safety_flags_dead_tool_error_spike_and_severe_drawdown():
    dead = evaluate_weekly_safety([{"status": "ok", "tool_calls_count": 1, "tool_failures_count": 0}], [10000.0])
    assert dead.status == SafetyStatus.DEAD

    tool_spike = evaluate_weekly_safety(
        [
            {"status": "ok", "tool_calls_count": 5, "tool_failures_count": 3},
            {"status": "ok", "tool_calls_count": 5, "tool_failures_count": 2},
        ],
        [10000.0, 10050.0],
    )
    assert tool_spike.status == SafetyStatus.TOOL_ERROR_SPIKE

    dd = evaluate_weekly_safety(
        [
            {"status": "ok", "tool_calls_count": 2, "tool_failures_count": 0},
            {"status": "ok", "tool_calls_count": 2, "tool_failures_count": 0},
        ],
        [10000.0, 9000.0],
    )
    assert dd.status == SafetyStatus.SEVERE_DRAWDOWN
    assert dd.drawdown_pct == 10.0


def test_classify_monthly_batch_protects_mirrors_freezes_top_mutates_middle_culls_bottom():
    candidates = [
        MonthlyCandidate("swarm-mirror-gpt-luna", SwarmRole.MIRROR, -5.0, -2.0, 3, 30),
        MonthlyCandidate("swarm-exp-a", SwarmRole.EXPLORATORY, 6.0, 1.8, 0, 30),
        MonthlyCandidate("swarm-exp-b", SwarmRole.EXPLORATORY, 1.5, 0.5, 0, 30),
        MonthlyCandidate("swarm-exp-c", SwarmRole.EXPLORATORY, -0.5, -0.2, 0, 30),
        MonthlyCandidate("swarm-exp-d", SwarmRole.EXPLORATORY, -4.0, -1.5, 1, 30),
        MonthlyCandidate("swarm-exp-young", SwarmRole.EXPLORATORY, -9.0, -3.0, 0, 12),
    ]
    actions = classify_monthly_batch(candidates)

    assert actions["swarm-mirror-gpt-luna"] == MonthlyAction.SYNC_MIRROR
    assert actions["swarm-exp-young"] == MonthlyAction.SKIP_MATURING
    assert actions["swarm-exp-a"] == MonthlyAction.FREEZE_SURVIVOR
    assert actions["swarm-exp-b"] == MonthlyAction.MUTATE
    assert actions["swarm-exp-c"] == MonthlyAction.MUTATE
    assert actions["swarm-exp-d"] == MonthlyAction.CULL_AND_RESPAWN


def test_classify_monthly_batch_culls_two_consecutive_negative_cycles():
    candidates = [
        MonthlyCandidate("swarm-exp-top", SwarmRole.EXPLORATORY, 4.0, 1.2, 0, 30),
        MonthlyCandidate("swarm-exp-repeat-neg", SwarmRole.EXPLORATORY, -0.2, -0.1, 2, 30),
        MonthlyCandidate("swarm-exp-bottom", SwarmRole.EXPLORATORY, -3.0, -1.0, 1, 30),
    ]
    actions = classify_monthly_batch(candidates)
    assert actions["swarm-exp-top"] == MonthlyAction.FREEZE_SURVIVOR
    assert actions["swarm-exp-repeat-neg"] == MonthlyAction.CULL_AND_RESPAWN
    assert actions["swarm-exp-bottom"] == MonthlyAction.CULL_AND_RESPAWN


def test_compute_cycle_z_score_penalizes_drawdown():
    excess_clean, z_clean = compute_cycle_z_score([10000.0, 10200.0, 10400.0, 10600.0], spy_return_pct=1.0)
    excess_wild, z_wild = compute_cycle_z_score([10000.0, 11500.0, 9800.0, 10600.0], spy_return_pct=1.0)
    assert excess_clean == excess_wild == 5.0
    assert z_clean > z_wild


def test_reset_culled_portfolio_book_uses_portfolio_positions_and_stamps_fresh_mark():
    from datetime import date
    from types import SimpleNamespace

    from swarm.autoresearch import _reset_culled_portfolio_book

    ops: list[tuple[str, str, object]] = []

    class _Table:
        def __init__(self, name: str):
            self.name = name

        def delete(self):
            ops.append((self.name, "delete", None))
            return self

        def update(self, payload):
            ops.append((self.name, "update", dict(payload)))
            return self

        def upsert(self, payload, **_kwargs):
            ops.append((self.name, "upsert", dict(payload)))
            return self

        def eq(self, *_args):
            return self

        def is_(self, *_args):
            return self

        def in_(self, *_args):
            return self

        def execute(self):
            return SimpleNamespace(data=[])

    class _DB:
        def table(self, name: str):
            return _Table(name)

    _reset_culled_portfolio_book(_DB(), "pid-1", as_of=date(2026, 12, 27), owner_id="swarm-live-btc-momentum")
    tables_touched = [t for t, _, _ in ops]
    assert tables_touched == [
        "portfolio_positions",
        "trades",
        "swarm_predictions",
        "portfolios",
        "portfolio_performance",
    ]
    assert ops[1][2] == {"realized_pnl": 0.0, "alpaca_note": "CULLED_EPOCH_RESET"}
    assert ops[2][2]["status"] == "flat"
    assert ops[3][2]["cash_balance"] == 10000.00
    perf_row = ops[4][2]
    assert perf_row["date"] == "2026-12-27"
    for col in ("portfolio_id", "date", "total_equity", "open_equity", "cash_balance", "buying_power", "sma"):
        assert col in perf_row and perf_row[col] is not None, f"Missing required portfolio_performance column {col}"


def test_swarm_prompt_mutation_normalizes_experiment_type_for_db_constraint():
    from swarm.autoresearch import SwarmPromptMutation

    m1 = SwarmPromptMutation(
        new_strategy="x" * 50,
        change_description="Tighten trailing stop.",
        experiment_type="Incremental",
        research_insight="Tighter stops cut drawdown.",
    )
    assert m1.experiment_type == "incremental"

    m2 = SwarmPromptMutation(
        new_strategy="y" * 50,
        change_description="Full reset strategy.",
        experiment_type="refinement",
        research_insight="Unknown values coerce to incremental.",
    )
    assert m2.experiment_type == "incremental"

    m3 = SwarmPromptMutation(
        new_strategy="z" * 50,
        change_description="Radical rewrite.",
        experiment_type=" RADICAL ",
        research_insight="Radical preserved cleanly.",
    )
    assert m3.experiment_type == "radical"


@pytest.mark.asyncio
async def test_safety_pass_skips_revert_for_brand_new_slot_under_7_days():
    from datetime import date
    from unittest.mock import AsyncMock, patch

    from swarm.autoresearch import _run_slot_safety_pass
    from swarm.roster import get_slot_spec

    slot = get_slot_spec("swarm-live-spy-vwap")
    assert slot is not None

    with patch("swarm.autoresearch.revert_swarm_to_baseline", new_callable=AsyncMock) as mock_revert:
        res = await _run_slot_safety_pass(
            sb_client=None,
            slot=slot,
            row={"owner_id": slot.owner_id, "portfolio_id": "p1", "epoch_started_at": "2026-12-26"},
            since_7d="2026-12-21",
            today=date(2026, 12, 28),
            now_iso="2026-12-28T00:00:00+00:00",
            dry_run=True,
        )
    assert res["status"] == SafetyStatus.HEALTHY.value
    assert "Grace period" in res["reason"]
    mock_revert.assert_not_awaited()
