"""Hermetic tests for swarm predictor open-entry and close-settlement execution."""

from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from execution.system_shorts import OpenShort
from swarm.predictor_execution import (
    _compute_realized_return_pct,
    compute_prediction_score,
    run_swarm_predictor_entry,
    run_swarm_predictor_exit,
)


def test_compute_prediction_score_directional_and_spread():
    hit, brier = compute_prediction_score(lane="daily_spy", direction="UP", confidence=80.0, actual_return_pct=0.6)
    assert hit is True
    assert brier == pytest.approx(0.04, abs=1e-4)

    miss, brier_down = compute_prediction_score(
        lane="daily_tlt", direction="DOWN", confidence=70.0, actual_return_pct=0.5
    )
    assert miss is False
    assert brier_down == pytest.approx(0.49, abs=1e-4)

    hold_hit, hold_brier = compute_prediction_score(
        lane="daily_spy", direction="HOLD", confidence=50.0, actual_return_pct=0.5
    )
    assert hold_hit is None and hold_brier is None

    spread_hit, spread_brier = compute_prediction_score(
        lane="weekly_sector", direction="LONG_SHORT", confidence=60.0, actual_return_pct=1.25
    )
    assert spread_hit is True
    assert spread_brier == pytest.approx(0.16, abs=1e-4)


def test_compute_realized_return_pct_long_short_spread():
    pred = {
        "lane": "weekly_sector",
        "ticker": "XLK",
        "direction": "LONG_SHORT",
        "payload_json": {"best_sector": "XLK", "worst_sector": "XLE"},
    }
    ret = _compute_realized_return_pct(
        pred,
        entry_prices={"XLK": 100.0, "XLE": 100.0},
        exit_prices={"XLK": 104.0, "XLE": 98.0},
    )
    # Long +4%, Short +2% -> equal-weight portfolio return = +3.0%
    assert ret == pytest.approx(3.0, abs=1e-4)


@pytest.mark.asyncio
async def test_predictor_entry_and_exit_skip_alpaca_mirror_and_stamp_swarm_source():
    pred_rows = [
        {
            "id": "pred-1",
            "owner_id": "swarm-pred-sector-macro",
            "lane": "weekly_sector",
            "target_date": "2026-12-28",
            "ticker": "XLK",
            "direction": "LONG_SHORT",
            "confidence": 75.0,
            "payload_json": {"best_sector": "XLK", "worst_sector": "XLE"},
            "status": "pending",
        }
    ]
    updates: list[dict] = []

    class _Table:
        def __init__(self, name: str):
            self.name = name
            self._op = "select"
            self._payload = None

        def select(self, *_a):
            self._op = "select"
            return self

        def eq(self, *_a):
            return self

        def update(self, payload):
            self._op = "update"
            self._payload = dict(payload)
            return self

        def upsert(self, payload, **_kw):
            self._op = "upsert"
            self._payload = dict(payload)
            return self

        def execute(self):
            if self._op == "update" and self.name == "swarm_predictions":
                updates.append(self._payload)
                pred_rows[0].update(self._payload)
                return SimpleNamespace(data=[pred_rows[0]])
            if self.name == "swarm_predictions":
                return SimpleNamespace(data=list(pred_rows))
            return SimpleNamespace(data=[])

    class _DB:
        def table(self, name: str):
            return _Table(name)

    fake_port = SimpleNamespace(
        id="pid-sec",
        owner_id="swarm-pred-sector-macro",
        cash_balance=10000.0,
        total_equity=10000.0,
        positions={},
        initialize=AsyncMock(),
        execute_trade=AsyncMock(return_value="trade-long-1"),
    )

    with (
        patch("swarm.predictor_execution.get_db_client", return_value=_DB()),
        patch("swarm.predictor_execution.Portfolio", return_value=fake_port),
        patch(
            "swarm.predictor_execution._fetch_price_map",
            new_callable=AsyncMock,
            return_value={"XLK": 100.0, "XLE": 50.0},
        ),
        patch(
            "swarm.predictor_execution.execute_short_entry",
            new_callable=AsyncMock,
            return_value="trade-short-1",
        ) as mock_short_entry,
    ):
        entry_res = await run_swarm_predictor_entry(target_date=date(2026, 12, 28))

    assert entry_res[0]["status"] == "entered"
    assert entry_res[0]["trades"] == 2
    assert fake_port.execute_trade.await_args.kwargs["skip_alpaca_mirror"] is True
    assert fake_port.execute_trade.await_args.kwargs["reasoning_source"] == "swarm"
    assert mock_short_entry.await_args.kwargs["skip_alpaca_mirror"] is True
    assert mock_short_entry.await_args.kwargs["reasoning_source"] == "swarm"

    # Now settle on Friday 2027-01-01.
    fake_port.positions = {"XLK": SimpleNamespace(quantity=50, average_cost_basis=100.0)}
    open_short = OpenShort(trade_id="trade-short-1", ticker="XLE", quantity=100, entry_price=50.0)

    with (
        patch("swarm.predictor_execution.get_db_client", return_value=_DB()),
        patch("swarm.predictor_execution.Portfolio", return_value=fake_port),
        patch(
            "swarm.predictor_execution._fetch_price_map",
            new_callable=AsyncMock,
            return_value={"XLK": 104.0, "XLE": 48.0},
        ),
        patch("swarm.predictor_execution.load_open_shorts", return_value=[open_short]),
        patch(
            "swarm.predictor_execution.execute_short_cover",
            new_callable=AsyncMock,
            return_value="trade-cover-1",
        ) as mock_cover,
    ):
        # 2026-12-31 is Thursday (last trading day of week before Jan 1 New Year's Day!)
        exit_res = await run_swarm_predictor_exit(as_of=date(2026, 12, 31))

    assert exit_res[0]["status"] == "settled"
    assert exit_res[0]["is_correct"] is True
    assert exit_res[0]["actual_return_pct"] == pytest.approx(4.0, abs=1e-4)
    assert mock_cover.await_args.kwargs["skip_alpaca_mirror"] is True
    assert mock_cover.await_args.kwargs["reasoning_source"] == "swarm"


@pytest.mark.asyncio
async def test_predictor_exit_refuses_to_overwrite_equity_on_failed_close():
    pred_rows = [
        {
            "id": "pred-fail",
            "owner_id": "swarm-pred-spy-macro",
            "lane": "daily_spy",
            "target_date": "2026-12-28",
            "ticker": "SPY",
            "direction": "UP",
            "confidence": 75.0,
            "payload_json": {"entry_prices": {"SPY": 590.0}},
            "status": "entered",
        }
    ]
    touched_writes: list[str] = []

    class _Table:
        def __init__(self, name: str):
            self.name = name
            self._op = "select"

        def select(self, *_a):
            self._op = "select"
            return self

        def eq(self, *_a):
            return self

        def update(self, *_a):
            self._op = "update"
            touched_writes.append(f"update:{self.name}")
            return self

        def upsert(self, *_a, **_kw):
            self._op = "upsert"
            touched_writes.append(f"upsert:{self.name}")
            return self

        def execute(self):
            return SimpleNamespace(data=list(pred_rows) if self.name == "swarm_predictions" else [])

    class _DB:
        def table(self, name: str):
            return _Table(name)

    fake_port = SimpleNamespace(
        id="pid-spy",
        owner_id="swarm-pred-spy-macro",
        cash_balance=100.0,
        total_equity=10000.0,
        positions={"SPY": SimpleNamespace(quantity=16, average_cost_basis=590.0)},
        initialize=AsyncMock(),
        execute_trade=AsyncMock(return_value=None),  # SELL fails!
    )

    with (
        patch("swarm.predictor_execution.get_db_client", return_value=_DB()),
        patch("swarm.predictor_execution.Portfolio", return_value=fake_port),
        patch(
            "swarm.predictor_execution._fetch_price_map",
            new_callable=AsyncMock,
            return_value={"SPY": 595.0},
        ),
        patch("swarm.predictor_execution.load_open_shorts", return_value=[]),
    ):
        res = await run_swarm_predictor_exit(as_of=date(2026, 12, 28))

    assert res[0]["status"] == "partial_exit_error"
    assert res[0]["failed_closes"] == 1
    assert touched_writes == []

    # Missing exit quote (price_map empty) also fails closed without settling at cost basis.
    with (
        patch("swarm.predictor_execution.get_db_client", return_value=_DB()),
        patch("swarm.predictor_execution.Portfolio", return_value=fake_port),
        patch("swarm.predictor_execution._fetch_price_map", new_callable=AsyncMock, return_value={}),
        patch("swarm.predictor_execution.load_open_shorts", return_value=[]),
    ):
        res_missing = await run_swarm_predictor_exit(as_of=date(2026, 12, 28))

    assert res_missing[0]["status"] == "partial_exit_error"
    assert res_missing[0]["failed_closes"] == 1
    assert touched_writes == []


@pytest.mark.asyncio
async def test_predictor_entry_and_exit_skip_us_market_holidays():
    with patch("swarm.predictor_execution.get_db_client") as mock_db:
        assert await run_swarm_predictor_entry(target_date=date(2026, 1, 19)) == []
        assert await run_swarm_predictor_exit(as_of=date(2026, 1, 19)) == []
    mock_db.return_value.table.assert_not_called()
