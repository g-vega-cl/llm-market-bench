"""Hermetic tests for isolated swarm prompt_store (unique tags, isolation, safety revert)."""

from datetime import date
from types import SimpleNamespace

import pytest

from swarm.prompt_store import (
    SWARM_LIVE_PROMPT_NAME,
    SWARM_PREDICTOR_PROMPT_NAME,
    SWARM_PROMPT_NAME,
    build_swarm_variant_tag,
    get_active_swarm_variant,
    prompt_name_for_lane,
    revert_swarm_to_baseline,
    save_swarm_variant,
)


class _AsyncPromptTable:
    def __init__(self, rows: list[dict]):
        self.rows = rows
        self._op = "select"
        self._filters: list[tuple[str, object]] = []
        self._payload = None
        self._limit: int | None = None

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

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    async def execute(self):
        if self._op == "insert":
            tag = self._payload["variant_tag"]
            if any(r["variant_tag"] == tag for r in self.rows):
                raise RuntimeError(f"23505 duplicate variant_tag {tag}")
            row = dict(self._payload)
            row.setdefault("created_at", f"2026-12-27T12:00:{len(self.rows):02d}+00:00")
            self.rows.append(row)
            return SimpleNamespace(data=[row])
        if self._op == "update":
            updated = []
            for r in self.rows:
                if all(r.get(c) == v for c, v in self._filters):
                    r.update(self._payload)
                    updated.append(r)
            return SimpleNamespace(data=updated)
        matched = [r for r in self.rows if all(r.get(c) == v for c, v in self._filters)]
        if self._limit is not None:
            matched = matched[: self._limit]
        return SimpleNamespace(data=matched)


class _AsyncDB:
    def __init__(self):
        self.rows: list[dict] = []

    def table(self, name: str):
        assert name == "prompt_experiments"
        return _AsyncPromptTable(self.rows)


def test_build_swarm_variant_tag_is_unique_across_concurrent_slots():
    tags = {build_swarm_variant_tag("swarm-exp-momentum") for _ in range(25)}
    assert len(tags) == 25
    assert all(t.startswith("swarm-exp-momentum-") for t in tags)


@pytest.mark.asyncio
async def test_save_swarm_variant_isolates_prompt_name_and_demotes_prior_active():
    db = _AsyncDB()
    tag1 = await save_swarm_variant(
        track_id="swarm-exp-momentum",
        prompt_content="seed prompt",
        week_start=date(2026, 12, 1),
        week_end=date(2026, 12, 29),
        change_description="seed",
        experiment_type="baseline",
        metrics={"score": 0.5},
        sb_client=db,
    )
    tag2 = await save_swarm_variant(
        track_id="swarm-exp-momentum",
        prompt_content="mutated prompt",
        week_start=date(2026, 12, 29),
        week_end=date(2027, 1, 26),
        change_description="mutation",
        experiment_type="incremental",
        metrics={"score": -1.2},
        parent_tag=tag1,
        sb_client=db,
    )

    assert tag1 != tag2
    assert all(r["prompt_name"] == SWARM_PROMPT_NAME for r in db.rows)
    active = await get_active_swarm_variant("swarm-exp-momentum", sb_client=db)
    assert active is not None
    assert active["variant_tag"] == tag2

    restored = await revert_swarm_to_baseline(
        "swarm-exp-momentum",
        fallback_prompt="fallback",
        charter="Momentum charter",
        seed_blocks=("let_winners_run",),
        sb_client=db,
    )
    assert restored == tag1
    active_after = await get_active_swarm_variant("swarm-exp-momentum", sb_client=db)
    assert active_after is not None
    assert active_after["variant_tag"] == tag1
    crashed = [r for r in db.rows if r["variant_tag"] == tag2][0]
    assert crashed["status"] == "crashed"


@pytest.mark.asyncio
async def test_revert_swarm_to_baseline_reseeds_when_only_active_row_exists():
    db = _AsyncDB()
    broken_tag = await save_swarm_variant(
        track_id="swarm-exp-pead-drift",
        prompt_content="broken prompt",
        week_start=date(2026, 12, 1),
        week_end=date(2026, 12, 29),
        change_description="seed",
        experiment_type="baseline",
        sb_client=db,
    )

    reseeded = await revert_swarm_to_baseline(
        "swarm-exp-pead-drift",
        fallback_prompt="clean charter baseline",
        charter="PEAD charter",
        seed_blocks=("let_winners_run",),
        as_of=date(2026, 12, 27),
        sb_client=db,
    )
    assert reseeded != broken_tag
    active = await get_active_swarm_variant("swarm-exp-pead-drift", sb_client=db)
    assert active is not None
    assert active["prompt_content"] == "clean charter baseline"


def test_prompt_name_for_lane_isolates_live_and_predictor_namespaces():
    assert prompt_name_for_lane("daily_portfolio") == SWARM_PROMPT_NAME
    assert prompt_name_for_lane("live_spy") == SWARM_LIVE_PROMPT_NAME
    assert prompt_name_for_lane("live_btc") == SWARM_LIVE_PROMPT_NAME
    assert prompt_name_for_lane("daily_spy") == SWARM_PREDICTOR_PROMPT_NAME
    assert prompt_name_for_lane("daily_tlt") == SWARM_PREDICTOR_PROMPT_NAME
    assert prompt_name_for_lane("daily_picks") == SWARM_PREDICTOR_PROMPT_NAME
    assert prompt_name_for_lane("weekly_sector") == SWARM_PREDICTOR_PROMPT_NAME
