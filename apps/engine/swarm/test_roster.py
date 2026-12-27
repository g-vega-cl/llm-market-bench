"""Hermetic tests for Phase 1 swarm roster, prompt composition, and DB sync."""

from datetime import date
from types import SimpleNamespace

import pytest

from core.llm.prompts import SYSTEM_PROMPT_CONSTRAINTS_FOOTER, SYSTEM_PROMPT_CONSTRAINTS_HEADER
from swarm.roster import (
    PHASE_1_ROSTER,
    SWARM_COHORT,
    SwarmRole,
    active_stagger_batch,
    compose_swarm_prompt,
    is_swarm_owner,
    sync_roster_to_db,
    validate_roster_invariants,
)


def test_phase_1_roster_has_exact_6_mirrors_and_12_exploratory_across_4_batches():
    validate_roster_invariants()
    assert len(PHASE_1_ROSTER) == 18

    mirrors = [s for s in PHASE_1_ROSTER if s.role == SwarmRole.MIRROR]
    exploratory = [s for s in PHASE_1_ROSTER if s.role == SwarmRole.EXPLORATORY]
    assert len(mirrors) == 6
    assert len(exploratory) == 12

    # Each stagger batch 0..3 gets exactly 3 exploratory slots.
    for batch in range(4):
        batch_exp = [s for s in exploratory if s.stagger_batch == batch]
        assert len(batch_exp) == 3, f"Expected 3 exploratory slots in batch {batch}"

    # All 5 public model mirrors + 1 frozen baseline are represented.
    targets = {s.mirrored_target for s in mirrors}
    assert targets == {
        "gpt-luna",
        "claude-haiku",
        "deepseek-flash",
        "gemini-flash-lite",
        "minimax-flash",
        "baseline",
    }


def test_is_swarm_owner_and_stagger_batch_rotation():
    assert is_swarm_owner("swarm-exp-momentum") is True
    assert is_swarm_owner("SWARM-mirror-baseline") is True
    assert is_swarm_owner("gpt-luna") is False
    assert is_swarm_owner("sys-max-pain") is False
    assert is_swarm_owner(None) is False

    # Four consecutive weeks hit all 4 stagger batches 0, 1, 2, 3.
    batches = {active_stagger_batch(date(2026, 12, 6 + i * 7)) for i in range(4)}
    assert batches == {0, 1, 2, 3}


def test_compose_swarm_prompt_preserves_frozen_constraints_and_charter():
    prompt = compose_swarm_prompt(
        charter="Trade momentum leaders only.",
        mutable_strategy="Look for 20-day highs with volume expansion.",
        selected_blocks=("let_winners_run",),
    )
    assert SYSTEM_PROMPT_CONSTRAINTS_HEADER in prompt
    assert SYSTEM_PROMPT_CONSTRAINTS_FOOTER in prompt
    assert "Trade momentum leaders only." in prompt
    assert "LET WINNERS RUN" in prompt
    assert "Look for 20-day highs" in prompt


class _FakeTable:
    def __init__(self, rows: list[dict]):
        self.rows = rows
        self._op = "select"
        self._filters: list[tuple[str, object]] = []
        self._payload = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = dict(payload)
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = dict(payload)
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def execute(self):
        if self._op == "select":
            matched = [r for r in self.rows if all(r.get(c) == v for c, v in self._filters)]
            return SimpleNamespace(data=matched)
        if self._op == "insert":
            row = dict(self._payload)
            row.setdefault("id", f"uuid-{len(self.rows) + 1}")
            self.rows.append(row)
            return SimpleNamespace(data=[row])
        if self._op == "update":
            updated = []
            for r in self.rows:
                if all(r.get(c) == v for c, v in self._filters):
                    r.update(self._payload)
                    updated.append(r)
            return SimpleNamespace(data=updated)
        return SimpleNamespace(data=[])


class _FakeDB:
    def __init__(self):
        self.tables = {"portfolios": [], "swarm_slots": []}

    def table(self, name: str):
        return _FakeTable(self.tables[name])


@pytest.mark.asyncio
async def test_sync_roster_to_db_creates_swarm_cohort_portfolios_idempotently():
    db = _FakeDB()
    pids_first = await sync_roster_to_db(db, as_of=date(2026, 12, 27))
    assert len(pids_first) == 18
    assert len(db.tables["portfolios"]) == 18
    assert all(p["cohort"] == SWARM_COHORT for p in db.tables["portfolios"])
    assert len(db.tables["swarm_slots"]) == 18

    # Second run is idempotent (no duplicate portfolios or slots).
    pids_second = await sync_roster_to_db(db, as_of=date(2026, 12, 28))
    assert pids_second == pids_first
    assert len(db.tables["portfolios"]) == 18
    assert len(db.tables["swarm_slots"]) == 18
