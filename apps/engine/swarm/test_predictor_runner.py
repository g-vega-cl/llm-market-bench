"""Hermetic tests for Phase 2 swarm predictor runner (10 predictor slots)."""

from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from swarm.predictor_runner import (
    DEFAULT_PICKER_CANDIDATES,
    DirectionalPredictionSchema,
    SectorPredictionSchema,
    StockPickerPredictionSchema,
    _validate_picks_payload,
    _validate_sector_pair,
    run_swarm_predictions,
)
from swarm.roster_phase2 import SWARM_SECTOR_ETFS


class _FakePredTable:
    def __init__(self, name: str, upserted_preds: list[dict], inserted_turns: list[dict]):
        self.name = name
        self._upserted_preds = upserted_preds
        self._inserted_turns = inserted_turns
        self._payload = None

    def select(self, *_a, **_kw):
        return self

    def eq(self, *_a):
        return self

    def order(self, *_a, **_kw):
        return self

    def limit(self, *_a):
        return self

    def upsert(self, payload, **_kw):
        self._payload = dict(payload)
        if self.name == "swarm_predictions":
            self._upserted_preds.append(self._payload)
        return self

    def insert(self, payload):
        self._payload = dict(payload)
        if self.name == "swarm_turns":
            self._inserted_turns.append(self._payload)
        return self

    def update(self, *_a):
        return self

    def execute(self):
        if self.name == "swarm_slots":
            return SimpleNamespace(data=[])
        return SimpleNamespace(data=[self._payload] if self._payload else [])


class _FakePredDB:
    def __init__(self):
        self.upserted_preds: list[dict] = []
        self.inserted_turns: list[dict] = []

    def table(self, name: str):
        assert name not in ("daily_predictions", "daily_stock_baskets", "sector_predictions")
        return _FakePredTable(name, self.upserted_preds, self.inserted_turns)


async def _fake_predictor_llm(_sys, _usr, schema_cls):
    if schema_cls is DirectionalPredictionSchema:
        return DirectionalPredictionSchema(
            direction="UP", confidence=70, expected_return_pct=0.5, reasoning="Constructive macro."
        )
    if schema_cls is StockPickerPredictionSchema:
        return StockPickerPredictionSchema(
            up_tickers=["NVDA", "MSFT", "AAPL"],
            down_tickers=["TSLA", "XOM", "WMT"],
            confidence=66,
            reasoning="Clear relative strength spread.",
        )
    return SectorPredictionSchema(
        best_sector="XLK", worst_sector="XLE", confidence=62, reasoning="Breadth favors tech."
    )


def test_validate_picks_payload_deduplicates_and_prevents_overlap():
    parsed = StockPickerPredictionSchema(
        up_tickers=["nvda", "AAPL", "NVDA"],
        down_tickers=["AAPL", "tsla", "INVALID_TICKER"],
        confidence=72,
        reasoning="Momentum leaders vs laggards.",
    )
    up, down = _validate_picks_payload(parsed, DEFAULT_PICKER_CANDIDATES)
    assert up == ["NVDA", "AAPL"]
    assert down == ["TSLA"]
    assert not (set(up) & set(down))


def test_validate_sector_pair_enforces_allowed_distinct_etfs():
    parsed = SectorPredictionSchema(
        best_sector="xlk",
        worst_sector="xlk",
        confidence=65,
        reasoning="Tech strength.",
    )
    best, worst = _validate_sector_pair(parsed)
    assert best == "XLK"
    assert worst in SWARM_SECTOR_ETFS
    assert worst != best


@pytest.mark.asyncio
async def test_run_swarm_predictions_monday_runs_all_10_slots_and_writes_isolated_tables():
    db = _FakePredDB()
    fake_quotes = {
        sym: SimpleNamespace(exists=True, price=100.0)
        for sym in ("SPY", "TLT", *SWARM_SECTOR_ETFS, *DEFAULT_PICKER_CANDIDATES)
    }
    mock_md = SimpleNamespace(get_quotes=AsyncMock(return_value=fake_quotes))

    with (
        patch("swarm.predictor_runner.get_db_client", return_value=db),
        patch("swarm.predictor_runner.sync_roster_to_db", new_callable=AsyncMock, return_value={}),
        patch("swarm.predictor_runner.MarketDataManager", return_value=mock_md),
        patch("swarm.predictor_runner.get_global_macro_context", new_callable=AsyncMock, return_value="Yields flat."),
        patch("swarm.predictor_runner._load_recent_news_chunks", return_value=[{"subject": "Open", "content": "Calm"}]),
        patch(
            "swarm.predictor_runner.resolve_predictor_prompt",
            new_callable=AsyncMock,
            return_value=("sys", "swarm-pred-v1"),
        ),
        patch("swarm.predictor_runner._call_predictor_llm", side_effect=_fake_predictor_llm),
    ):
        # 2026-12-28 is a Monday -> all 10 predictor slots run.
        results = await run_swarm_predictions(target_date=date(2026, 12, 28))

    assert len(results) == 10
    assert len(db.upserted_preds) == 10
    assert len(db.inserted_turns) == 10
    assert sum(1 for r in results if r["lane"] == "daily_spy") == 4
    assert sum(1 for r in results if r["lane"] == "daily_tlt") == 2
    assert sum(1 for r in results if r["lane"] == "daily_picks") == 2
    assert sum(1 for r in results if r["lane"] == "weekly_sector") == 2


@pytest.mark.asyncio
async def test_run_swarm_predictions_skips_us_market_holidays():
    with (
        patch("swarm.predictor_runner.get_db_client"),
        patch("swarm.predictor_runner._call_predictor_llm", new_callable=AsyncMock) as mock_llm,
    ):
        # 2026-01-19 is MLK Jr. Day (US exchange holiday)
        results = await run_swarm_predictions(target_date=date(2026, 1, 19))

    assert results == []
    mock_llm.assert_not_awaited()
