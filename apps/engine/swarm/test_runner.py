"""Hermetic tests for the Phase 1 swarm daily runner (isolation, auto model, no Alpaca mirror)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from core.config import AUTO_MODEL
from swarm.roster import PHASE_1_ROSTER, SWARM_COHORT
from swarm.runner import SWARM_DAILY_PURPOSE, run_swarm_daily


class _RecordingTable:
    def __init__(self, name: str, store: dict[str, list[dict]]):
        self.name = name
        self.store = store
        self._op = "select"
        self._payload = None
        self._filters: list[tuple[str, object]] = []

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = dict(payload)
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = dict(payload)
        return self

    def execute(self):
        rows = self.store.setdefault(self.name, [])
        if self._op == "select":
            matched = [r for r in rows if all(r.get(c) == v for c, v in self._filters)]
            return SimpleNamespace(data=matched)
        if self._op == "insert":
            row = dict(self._payload)
            row.setdefault("id", f"{self.name}-{len(rows) + 1}")
            rows.append(row)
            return SimpleNamespace(data=[row])
        if self._op == "update":
            updated = []
            for r in rows:
                if all(r.get(c) == v for c, v in self._filters):
                    r.update(self._payload)
                    updated.append(r)
            return SimpleNamespace(data=updated)
        return SimpleNamespace(data=[])


class _RecordingDB:
    def __init__(self):
        self.store: dict[str, list[dict]] = {
            "newsletter_snapshots": [
                {
                    "source_id": "nl-1",
                    "sender": "Briefing",
                    "subject": "NVDA breakout",
                    "content": "$NVDA leads AI infrastructure rally.",
                    "created_at": "2026-12-27T12:00:00+00:00",
                }
            ],
            "portfolios": [],
            "swarm_slots": [],
            "swarm_turns": [],
            "decisions": [],
            "memories": [],
            "market_feeling": [],
        }

    def table(self, name: str):
        return _RecordingTable(name, self.store)


@pytest.mark.asyncio
async def test_run_swarm_daily_uses_auto_skips_alpaca_and_writes_only_swarm_turns():
    db = _RecordingDB()
    fake_decision = SimpleNamespace(
        signal="BUY",
        ticker="NVDA",
        allocation_percentage=20.0,
        reasoning="Strong momentum breakout.",
        injected_market_price=150.0,
        model_dump=lambda mode="json": {"signal": "BUY", "ticker": "NVDA", "allocation_percentage": 20.0},
    )
    fake_resp = SimpleNamespace(decisions=[fake_decision])

    executed_calls: list[dict] = []

    class _FakePortfolio:
        def __init__(self, owner_id: str, cohort: str = "benchmark"):
            self.owner_id = owner_id
            self.cohort = cohort
            self.id = f"pid-{owner_id}"
            self.cash_balance = 10000.0
            self.total_equity = 10000.0
            self.positions = {}

        async def initialize(self):
            return None

        async def execute_trade(self, **kwargs):
            executed_calls.append({"owner_id": self.owner_id, "cohort": self.cohort, **kwargs})
            return "trade-1"

    analyze_mock = AsyncMock(return_value=fake_resp)
    fake_mdm = MagicMock()
    fake_mdm.get_quotes = AsyncMock(return_value={"NVDA": SimpleNamespace(exists=True, price=150.0, market_cap=3e12)})

    with (
        patch("swarm.runner.get_db_client", return_value=db),
        patch("swarm.runner.Portfolio", _FakePortfolio),
        patch("swarm.runner.analyze_with_provider", analyze_mock),
        patch("swarm.runner.get_active_swarm_variant", new=AsyncMock(return_value=None)),
        patch("swarm.runner.save_swarm_variant", new=AsyncMock(return_value="swarm-exp-momentum-seed-1")),
        patch("swarm.runner.retrieve_top_memories", return_value=""),
        patch("swarm.runner.get_top_trending_concepts", return_value=""),
        patch("swarm.runner.MarketDataManager", return_value=fake_mdm),
        patch("swarm.runner.get_global_macro_context", new=AsyncMock(return_value="Macro OK")),
    ):
        results = await run_swarm_daily(owner_filter="swarm-exp-momentum")

    assert len(results) == 1
    assert results[0]["owner_id"] == "swarm-exp-momentum"
    assert results[0]["status"] == "ok"
    assert results[0]["trades_executed"] == 1

    # Verify auto model, auto-go provider, X-Purpose header, and skip_reasoning_log=True.
    call_kwargs = analyze_mock.await_args.kwargs
    assert call_kwargs["provider"] == "auto_go"
    assert call_kwargs["model_name"] == AUTO_MODEL
    assert call_kwargs["purpose"] == SWARM_DAILY_PURPOSE
    assert call_kwargs["owner_id"] == "swarm-exp-momentum"
    assert call_kwargs["skip_reasoning_log"] is True

    # Verify trade execution used cohort='swarm', current_prices, and skip_alpaca_mirror=True.
    assert len(executed_calls) == 1
    assert executed_calls[0]["cohort"] == SWARM_COHORT
    assert executed_calls[0]["skip_alpaca_mirror"] is True
    assert executed_calls[0]["reasoning_source"] == "swarm"
    assert executed_calls[0]["current_prices"]["NVDA"] == 150.0

    # Verify isolated writes: swarm_turns populated, main decisions/memories/market_feeling untouched!
    assert len(db.store["swarm_turns"]) == 1
    assert db.store["swarm_turns"][0]["owner_id"] == "swarm-exp-momentum"
    assert db.store["decisions"] == []
    assert db.store["memories"] == []
    assert db.store["market_feeling"] == []


@pytest.mark.asyncio
async def test_run_swarm_daily_runs_all_18_slots_in_dry_run_without_db_writes():
    db = _RecordingDB()
    fake_resp = SimpleNamespace(decisions=[])

    class _FakePortfolio:
        def __init__(self, owner_id: str, cohort: str = "benchmark"):
            self.owner_id = owner_id
            self.cohort = cohort
            self.id = f"pid-{owner_id}"
            self.cash_balance = 10000.0
            self.total_equity = 10000.0
            self.positions = {}

        async def initialize(self):
            return None

    fake_mdm = MagicMock()
    fake_mdm.get_quotes = AsyncMock(return_value={})

    with (
        patch("swarm.runner.get_db_client", return_value=db),
        patch("swarm.runner.Portfolio", _FakePortfolio),
        patch("swarm.runner.analyze_with_provider", new=AsyncMock(return_value=fake_resp)),
        patch("swarm.runner.get_active_variant", new=AsyncMock(return_value=None)),
        patch("swarm.runner.get_active_swarm_variant", new=AsyncMock(return_value=None)),
        patch("swarm.runner.retrieve_top_memories", return_value=""),
        patch("swarm.runner.get_top_trending_concepts", return_value=""),
        patch("swarm.runner.MarketDataManager", return_value=fake_mdm),
        patch("swarm.runner.get_global_macro_context", new=AsyncMock(return_value="Macro OK")),
    ):
        results = await run_swarm_daily(dry_run=True)

    assert len(results) == len(PHASE_1_ROSTER) == 18
    assert db.store["swarm_turns"] == []
    assert db.store["portfolios"] == []


@pytest.mark.asyncio
async def test_resolve_slot_prompt_renders_selected_prompt_blocks_for_mirrors():
    from core.llm.prompts import SYSTEM_PROMPT_CONSTRAINTS_FOOTER, SYSTEM_PROMPT_CONSTRAINTS_HEADER
    from swarm.roster import get_slot_spec
    from swarm.runner import resolve_slot_prompt

    mirror_slot = get_slot_spec("swarm-mirror-gpt-luna")
    assert mirror_slot is not None
    mock_variant = {
        "variant_tag": "v-openai-9",
        "prompt_content": SYSTEM_PROMPT_CONSTRAINTS_HEADER
        + "Custom OpenAI strategy."
        + SYSTEM_PROMPT_CONSTRAINTS_FOOTER,
        "research_output": {"selected_prompt_blocks": ["let_winners_run"]},
    }
    with patch("swarm.runner.get_active_variant", new=AsyncMock(return_value=mock_variant)):
        prompt, tag = await resolve_slot_prompt(mirror_slot)

    assert tag == "v-openai-9"
    assert "LET WINNERS RUN" in prompt
    assert "Custom OpenAI strategy." in prompt
