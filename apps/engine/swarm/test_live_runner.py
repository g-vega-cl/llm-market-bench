"""Hermetic tests for 5-minute live intraday swarm runner (`live_spy` + `live_btc`)."""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from core.time_utils import EASTERN_TZ
from swarm.live_runner import (
    is_live_slot_active_window,
    is_tape_fresh,
    purpose_for_live_lane,
    run_swarm_live_step,
    ticker_for_live_lane,
)
from swarm.roster import SwarmLane, get_slot_spec


class _Table:
    def __init__(self, rows: list[dict], inserts: list[dict]):
        self.rows = rows
        self.inserts = inserts
        self._op = "select"
        self._filters: list[tuple[str, object]] = []
        self._payload = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args):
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
        if self._op == "insert":
            self.inserts.append(self._payload)
            return SimpleNamespace(data=[self._payload])
        if self._op == "update":
            return SimpleNamespace(data=[self._payload])
        matched = [r for r in self.rows if all(r.get(c) == v for c, v in self._filters)]
        return SimpleNamespace(data=matched)


class _FakeDB:
    def __init__(self, bars: list[dict] | None = None):
        # 2026-12-28 10:30 ET == 2026-12-28 15:30 UTC -> bars up to 15:29 UTC are fresh!
        self.bars = (
            bars
            if bars is not None
            else [
                {
                    "ticker": "BTC/USD",
                    "bar_time": f"2026-12-28T15:{m:02d}:00+00:00",
                    "open": 95000.0 + m,
                    "high": 95010.0 + m,
                    "low": 94990.0 + m,
                    "close": 95005.0 + m,
                    "volume": 12.5,
                }
                for m in range(29, 4, -1)
            ]
        )
        self.slots = [{"owner_id": "swarm-live-btc-momentum", "portfolio_id": "pid-btc", "epoch_number": 1}]
        self.news = [{"headline": "ETF inflows surge", "source": "wire", "jev_choice": "MARKET_MOVING"}]
        self.turns_inserted: list[dict] = []
        self.market_feeling_touched = False
        self.news_table_queried: str | None = None

    def table(self, name: str):
        if name == "market_feeling":
            self.market_feeling_touched = True
            raise AssertionError("Swarm live runner must never write to market_feeling")
        if name == "intraday_news":
            raise AssertionError("Must query intraday_market_news, not nonexistent intraday_news")
        if name == "live_trader_bars":
            return _Table(self.bars, [])
        if name == "intraday_market_news":
            self.news_table_queried = name
            return _Table(self.news, [])
        if name == "swarm_slots":
            return _Table(self.slots, [])
        if name == "swarm_turns":
            return _Table([], self.turns_inserted)
        return _Table([], [])


def test_live_lane_helpers_and_hours():
    spy_slot = get_slot_spec("swarm-live-spy-vwap")
    btc_slot = get_slot_spec("swarm-live-btc-momentum")
    assert spy_slot is not None and btc_slot is not None
    assert ticker_for_live_lane(SwarmLane.LIVE_SPY) == "SPY"
    assert ticker_for_live_lane(SwarmLane.LIVE_BTC) == "BTC/USD"
    assert purpose_for_live_lane(SwarmLane.LIVE_SPY) == "swarm-live-spy"
    assert purpose_for_live_lane(SwarmLane.LIVE_BTC) == "swarm-live-btc"

    sunday_night = datetime(2026, 12, 27, 21, 0, tzinfo=EASTERN_TZ)
    assert is_live_slot_active_window(btc_slot, sunday_night) is True
    assert is_live_slot_active_window(spy_slot, sunday_night) is False

    now_et = datetime(2026, 12, 28, 9, 35, tzinfo=EASTERN_TZ)
    assert is_tape_fresh([{"time": "2026-12-28T14:30:00+00:00"}], now_et) is True
    assert is_tape_fresh([{"time": "2026-12-25T20:59:00+00:00"}], now_et) is False


@pytest.mark.asyncio
async def test_run_swarm_live_step_executes_isolated_no_mirror_turn_with_real_llm_signature():
    db = _FakeDB()
    btc_slot = get_slot_spec("swarm-live-btc-momentum")
    assert btc_slot is not None

    with (
        patch(
            "swarm.live_runner.resolve_live_slot_prompt",
            new_callable=AsyncMock,
            return_value=("live sys prompt", "swarm-live-btc-v1"),
        ),
        patch(
            "swarm.live_runner.query_multi_tier_llm_raw",
            autospec=True,
            return_value={
                "content": '{"action": "BUY", "conviction": 78, "thought": "Clean breakout above VWAP."}',
                "reasoning": "Breakout confirmed.",
                "reasoning_tokens": 12,
            },
        ) as mock_llm,
        patch(
            "swarm.live_runner.execute_intraday_portfolio_turn",
            new_callable=AsyncMock,
            return_value={"status": "EXECUTED", "portfolio_id": "pid-btc", "alpaca_status": "NO_MIRROR"},
        ) as mock_exec,
        patch("swarm.live_runner.get_live_trader_position", return_value={"quantity": 0, "average_cost_basis": 0.0}),
        patch("swarm.live_runner.get_live_trader_open_shorts", return_value=[]),
    ):
        res = await run_swarm_live_step(
            btc_slot,
            sb_client=db,
            now_et=datetime(2026, 12, 28, 10, 30, tzinfo=EASTERN_TZ),
        )

    assert res["status"] == "ok"
    assert res["action"] == "BUY"
    assert res["trades_executed"] == 1
    assert db.news_table_queried == "intraday_market_news"
    call_kwargs = mock_llm.await_args.kwargs
    assert call_kwargs["purpose"] == "swarm-live-btc"
    assert call_kwargs["messages"][0]["role"] == "system"
    assert "ETF inflows surge" in call_kwargs["messages"][1]["content"]
    exec_kwargs = mock_exec.await_args.kwargs
    assert exec_kwargs["alpaca_broker"] is None
    assert exec_kwargs["reasoning_source"] == "swarm"
    assert exec_kwargs["skip_alpaca_mirror"] is True
    assert exec_kwargs["fractional"] is True
    assert db.market_feeling_touched is False
    assert len(db.turns_inserted) == 1
    assert db.turns_inserted[0]["owner_id"] == "swarm-live-btc-momentum"
    assert db.turns_inserted[0]["lane"] == "live_btc"


@pytest.mark.asyncio
async def test_run_swarm_live_step_refuses_stale_bars_when_fallback_empty():
    stale_bars = [
        {
            "ticker": "SPY",
            "bar_time": "2026-12-24T20:59:00+00:00",
            "open": 590.0,
            "high": 591.0,
            "low": 589.5,
            "close": 590.5,
            "volume": 1000.0,
        }
    ]
    db = _FakeDB(bars=stale_bars)
    spy_slot = get_slot_spec("swarm-live-spy-vwap")
    assert spy_slot is not None

    with (
        patch("swarm.live_runner._fetch_fallback_bars_from_alpaca", new_callable=AsyncMock, return_value=[]) as mock_fb,
        patch("swarm.live_runner.execute_intraday_portfolio_turn", new_callable=AsyncMock) as mock_exec,
    ):
        res = await run_swarm_live_step(
            spy_slot,
            sb_client=db,
            now_et=datetime(2026, 12, 28, 9, 35, tzinfo=EASTERN_TZ),
        )

    assert res["status"] == "stale_bars"
    assert res["action"] == "HOLD"
    mock_fb.assert_awaited_once()
    mock_exec.assert_not_awaited()


@pytest.mark.asyncio
async def test_fetch_fallback_bars_from_alpaca_matches_real_intraday_tape_signatures():
    from swarm.live_runner import SWARM_LIVE_BAR_LIMIT, _fetch_fallback_bars_from_alpaca

    spy_bar = [
        {
            "time": "2026-12-28T15:00:00+00:00",
            "open": 590.0,
            "high": 591.0,
            "low": 589.5,
            "close": 590.5,
            "volume": 100.0,
        }
    ]
    btc_bar = [
        {
            "time": "2026-12-28T15:00:00+00:00",
            "open": 95000.0,
            "high": 95100.0,
            "low": 94900.0,
            "close": 95050.0,
            "volume": 5.0,
        }
    ]

    with (
        patch("swarm.live_runner.ALPACA_API_KEY", "test-key"),
        patch("swarm.live_runner.ALPACA_SECRET_KEY", "test-secret"),
        patch("alpaca.data.historical.StockHistoricalDataClient", return_value=object()),
        patch("alpaca.data.historical.CryptoHistoricalDataClient", return_value=object()),
        patch("swarm.live_runner.fetch_intraday_bars", autospec=True, return_value=spy_bar) as mock_spy,
        patch("swarm.live_runner.fetch_crypto_intraday_bars", autospec=True, return_value=btc_bar) as mock_btc,
    ):
        assert await _fetch_fallback_bars_from_alpaca(SwarmLane.LIVE_SPY, "SPY") == spy_bar
        assert await _fetch_fallback_bars_from_alpaca(SwarmLane.LIVE_BTC, "BTC/USD") == btc_bar

    assert mock_spy.await_args.kwargs["window_minutes"] == SWARM_LIVE_BAR_LIMIT
    assert mock_btc.await_args.kwargs["window_minutes"] == SWARM_LIVE_BAR_LIMIT
