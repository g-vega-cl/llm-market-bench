"""Unit tests for the PEAD Drift scheduled task.

Hermetic tests with zero live network calls.
"""

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from tasks.pead_drift_task import (
    evaluate_candidate_with_jev,
    run_pead_drift_task,
)


@pytest.fixture(autouse=True)
def _isolate_pead_state_path(tmp_path, monkeypatch):
    monkeypatch.setattr("tasks.pead_drift_task.PEAD_RUN_STATE_PATH", tmp_path / "pead.date")


@pytest.mark.asyncio
async def test_evaluate_candidate_with_jev_qualified():
    """Verify evaluate_candidate_with_jev parses QUALIFIED decision from OpenRouter Decisions API."""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "answers": {
            "pead_admission": {
                "type": "choice",
                "choice": "QUALIFIED",
                "confidence": 0.85,
                "probabilities": {"QUALIFIED": 0.85, "DISQUALIFIED": 0.15},
            }
        }
    }
    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)

    candidate = {
        "ticker": "NVDA",
        "sue_score": 5.2,
        "revenue_surprise_pct": 8.0,
        "sloan_accrual_ratio": 0.04,
        "report_date": "2026-09-01",
    }

    with (
        patch("tasks.pead_drift_task.httpx.AsyncClient", return_value=mock_client),
        patch("tasks.pead_drift_task.OPENROUTER_API_KEY", "test-key"),
    ):
        res = await evaluate_candidate_with_jev(candidate)
        assert res["is_qualified"] is True
        assert res["confidence"] == 85.0
        assert res["choice"] == "QUALIFIED"


@pytest.mark.asyncio
async def test_evaluate_candidate_with_jev_disqualified():
    """Verify evaluate_candidate_with_jev rejects candidates flagged DISQUALIFIED or low confidence."""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "answers": {
            "pead_admission": {
                "type": "choice",
                "choice": "DISQUALIFIED",
                "confidence": 0.90,
                "probabilities": {"QUALIFIED": 0.10, "DISQUALIFIED": 0.90},
            }
        }
    }
    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)

    candidate = {
        "ticker": "BAD1",
        "sue_score": 2.1,
        "revenue_surprise_pct": -1.0,
        "sloan_accrual_ratio": 0.15,
        "report_date": "2026-09-01",
    }

    with (
        patch("tasks.pead_drift_task.httpx.AsyncClient", return_value=mock_client),
        patch("tasks.pead_drift_task.OPENROUTER_API_KEY", "test-key"),
    ):
        res = await evaluate_candidate_with_jev(candidate)
        assert res["is_qualified"] is False
        assert res["choice"] == "DISQUALIFIED"


@pytest.mark.asyncio
async def test_run_pead_drift_task_dry_run():
    """Verify dry_run=True computes plan and does not execute database trades."""
    mock_db = MagicMock()
    mock_candidates = [
        {
            "ticker": "NVDA",
            "sue_score": 4.5,
            "revenue_surprise_pct": 5.0,
            "sloan_accrual_ratio": 0.02,
            "is_sloan_accrual_clean": True,
            "report_date": "2026-09-02",
        }
    ]

    mock_portfolio = MagicMock()
    mock_portfolio.id = "mock-pead-portfolio-id"
    mock_portfolio.cash_balance = 10000.0
    mock_portfolio.positions = {}
    mock_portfolio.initialize = AsyncMock()
    mock_portfolio.execute_trade = AsyncMock()

    mock_jev_eval = {
        "is_qualified": True,
        "confidence": 80.0,
        "choice": "QUALIFIED",
        "probabilities": {"QUALIFIED": 0.80, "DISQUALIFIED": 0.20},
    }

    with (
        patch("tasks.pead_drift_task.get_db_client", return_value=mock_db),
        patch("tasks.pead_drift_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.pead_drift_task.fetch_pead_candidates_for_evaluation", return_value=mock_candidates),
        patch("tasks.pead_drift_task.evaluate_candidate_with_jev", new_callable=AsyncMock, return_value=mock_jev_eval),
        patch("tasks.pead_drift_task.fetch_current_price", return_value=120.0),
    ):
        res = await run_pead_drift_task(dry_run=True)

        assert res["status"] == "success"
        assert res["dry_run"] is True
        assert len(res["buys"]) == 1
        assert res["buys"][0]["ticker"] == "NVDA"
        # Verify execute_trade was NOT called on portfolio
        mock_portfolio.execute_trade.assert_not_called()


def test_fetch_pead_candidates_for_evaluation():
    """Verify fetch_pead_candidates_for_evaluation calls Supabase with correct filters."""
    from tasks.pead_drift_task import fetch_pead_candidates_for_evaluation

    mock_db = MagicMock()
    mock_db.table.return_value.select.return_value.gte.return_value.lte.return_value.order.return_value.order.return_value.limit.return_value.execute.return_value.data = [
        {"ticker": "NVDA", "sue_score": 5.2}
    ]

    res = fetch_pead_candidates_for_evaluation(mock_db, min_sue=2.0, max_days_since_report=5, limit=10)
    assert len(res) == 1
    assert res[0]["ticker"] == "NVDA"


@pytest.mark.asyncio
async def test_run_pead_drift_task_live_execution():
    """Verify live mode executes trades and updates performance."""
    mock_db = MagicMock()
    mock_candidates = [
        {
            "ticker": "AAPL",
            "sue_score": 3.0,
            "revenue_surprise_pct": 4.0,
            "sloan_accrual_ratio": 0.01,
            "is_sloan_accrual_clean": True,
            "report_date": "2026-09-02",
        }
    ]

    mock_portfolio = MagicMock()
    mock_portfolio.id = "pead-live-uuid"
    mock_portfolio.cash_balance = 5000.0
    mock_portfolio.positions = {}
    mock_portfolio.initialize = AsyncMock()
    mock_portfolio.execute_trade = AsyncMock()
    mock_portfolio.save_metrics = AsyncMock()

    mock_jev_eval = {
        "is_qualified": True,
        "confidence": 75.0,
        "choice": "QUALIFIED",
        "probabilities": {"QUALIFIED": 0.75, "DISQUALIFIED": 0.25},
    }

    with (
        patch("tasks.pead_drift_task.get_db_client", return_value=mock_db),
        patch("tasks.pead_drift_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.pead_drift_task.fetch_pead_candidates_for_evaluation", return_value=mock_candidates),
        patch("tasks.pead_drift_task.evaluate_candidate_with_jev", new_callable=AsyncMock, return_value=mock_jev_eval),
        patch("tasks.pead_drift_task.fetch_current_price", return_value=200.0),
    ):
        res = await run_pead_drift_task(
            dry_run=False, now=datetime(2026, 12, 16, 10, 0, tzinfo=ZoneInfo("America/New_York"))
        )

        assert res["status"] == "success"
        assert res["dry_run"] is False
        assert len(res["buys"]) == 1
        assert res["buys"][0]["ticker"] == "AAPL"
        # Verify execute_trade was called on portfolio
        mock_portfolio.execute_trade.assert_called_once()
        mock_portfolio.save_metrics.assert_called_once()
        assert mock_db.table.return_value.upsert.called


@pytest.mark.asyncio
async def test_run_pead_drift_task_skips_outside_morning_window():
    """A late workflow fire at 20:51 ET must not rebalance or touch the database."""
    with (
        patch("tasks.pead_drift_task.get_db_client") as mock_db,
        patch("tasks.pead_drift_task.Portfolio") as mock_portfolio,
    ):
        res = await run_pead_drift_task(
            dry_run=False, now=datetime(2026, 12, 16, 20, 51, tzinfo=ZoneInfo("America/New_York"))
        )

    assert res["status"] == "skipped"
    assert res["reason"] == "outside_pead_rebalance_window"
    mock_portfolio.assert_not_called()
    mock_db.assert_not_called()


@pytest.mark.asyncio
async def test_run_pead_drift_task_skips_on_a_market_holiday():
    """Christmas has no session, so the 09:35-10:35 clock window does not open it."""
    with (
        patch("tasks.pead_drift_task.get_db_client") as mock_db,
        patch("tasks.pead_drift_task.Portfolio") as mock_portfolio,
    ):
        res = await run_pead_drift_task(
            dry_run=False, now=datetime(2026, 12, 25, 10, 0, tzinfo=ZoneInfo("America/New_York"))
        )

    assert res["status"] == "skipped"
    mock_portfolio.assert_not_called()
    mock_db.assert_not_called()


def _position(quantity, average_cost_basis):
    from types import SimpleNamespace

    return SimpleNamespace(quantity=quantity, average_cost_basis=average_cost_basis)


def test_load_pead_holding_context_uses_ledger_age_and_price_extremes():
    """Long age comes from the last flat-to-long transition; peak/trough from daily bars after it."""
    from datetime import date
    from types import SimpleNamespace

    from execution.picks_fakes import FakeSupabase
    from tasks.pead_drift_task import _load_pead_holding_context

    store = FakeSupabase(
        {
            "trades": [
                {
                    "ticker": "PLD",
                    "signal": "BUY",
                    "quantity": 34,
                    "executed_at": "2026-10-16T14:30:00Z",
                    "portfolio_id": "pf-1",
                },
                {
                    "ticker": "LOW",
                    "signal": "BUY",
                    "quantity": 5,
                    "executed_at": "2026-11-20T14:35:00Z",
                    "portfolio_id": "pf-1",
                },
                {
                    "ticker": "LOW",
                    "signal": "BUY",
                    "quantity": 5,
                    "executed_at": "2026-11-25T14:35:00Z",
                    "portfolio_id": "pf-1",
                },
                {
                    "ticker": "LOW",
                    "signal": "SELL",
                    "quantity": 5,
                    "executed_at": "2026-11-26T14:35:00Z",
                    "portfolio_id": "pf-1",
                },
                {
                    "ticker": "CEG",
                    "signal": "BUY",
                    "quantity": 5,
                    "executed_at": "2026-11-20T14:35:00Z",
                    "portfolio_id": "pf-1",
                },
                {
                    "ticker": "CEG",
                    "signal": "SELL",
                    "quantity": 5,
                    "executed_at": "2026-11-25T14:35:00Z",
                    "portfolio_id": "pf-1",
                },
                {
                    "ticker": "CEG",
                    "signal": "BUY",
                    "quantity": 5,
                    "executed_at": "2026-11-25T14:35:01Z",
                    "portfolio_id": "pf-1",
                },
            ],
            "price_history": [
                {"ticker": "PLD", "high": 132.6, "low": 118.0, "fetched_at": "2026-10-17T00:00:00Z"},
                {"ticker": "LOW", "high": 243.48, "low": 212.46, "fetched_at": "2026-11-27T00:00:00Z"},
                {"ticker": "LOW", "high": 250.0, "low": 200.0, "fetched_at": "2026-11-20T00:00:00Z"},
                {"ticker": "CEG", "high": 269.38, "low": 225.43, "fetched_at": "2026-11-26T00:00:00Z"},
            ],
        }
    )
    portfolio = SimpleNamespace(
        id="pf-1",
        positions={
            "PLD": _position(34, 125.81),
            "LOW": _position(5, 225.28),
            "CEG": _position(5, 232.92),
        },
    )

    ctx = _load_pead_holding_context(store, portfolio, [], today=date(2026, 12, 16))

    assert ctx["PLD"]["holding_days"] == 42
    assert ctx["PLD"]["peak_price"] == 132.6
    assert ctx["LOW"]["holding_days"] == 17  # never went flat; the entry day stays 2026-11-20
    assert ctx["LOW"]["peak_price"] == 243.48  # bars before the entry date are excluded
    assert ctx["CEG"]["holding_days"] == 14  # sold flat on 11-25 and re-opened the same day
    assert ctx["CEG"]["peak_price"] == 269.38


def test_evaluate_pead_holdings_uses_context_age_and_true_peak(monkeypatch):
    """The task's exit evaluation must apply the real holding age and post-entry peak."""
    from datetime import date
    from types import SimpleNamespace

    from execution.picks_fakes import FakeSupabase
    from tasks import pead_drift_task as task

    store = FakeSupabase(
        {
            "trades": [
                {
                    "ticker": "PLD",
                    "signal": "BUY",
                    "quantity": 34,
                    "executed_at": "2026-10-16T14:30:00Z",
                    "portfolio_id": "pf-1",
                },
            ],
            "price_history": [
                {"ticker": "PLD", "high": 132.6, "low": 118.0, "fetched_at": "2026-10-17T00:00:00Z"},
            ],
        }
    )
    portfolio = SimpleNamespace(id="pf-1", positions={"PLD": _position(34, 125.81)})
    ctx = task._load_pead_holding_context(store, portfolio, [], today=date(2026, 12, 16))
    monkeypatch.setattr(task, "fetch_current_price", lambda *args, **kwargs: 126.0)

    holdings, evaluations, _ = task._evaluate_pead_holdings(
        object(),
        portfolio,
        [],
        max_holding_days=30,
        trailing_stop_pct=5.0,
        holding_context=ctx,
    )

    assert holdings[0]["holding_days"] == 42
    assert holdings[0]["peak_price"] == 132.6
    assert evaluations["PLD"]["should_exit"] is True
    assert "Holding horizon expired" in evaluations["PLD"]["reason"]


def test_evaluate_pead_holdings_trailing_stop_uses_peak_not_entry(monkeypatch):
    """A position above its entry but 5% below its post-entry high must exit."""
    from datetime import date
    from types import SimpleNamespace

    from execution.picks_fakes import FakeSupabase
    from tasks import pead_drift_task as task

    store = FakeSupabase(
        {
            "trades": [
                {
                    "ticker": "LOW",
                    "signal": "BUY",
                    "quantity": 5,
                    "executed_at": "2026-11-20T14:35:00Z",
                    "portfolio_id": "pf-1",
                },
            ],
            "price_history": [
                {"ticker": "LOW", "high": 243.48, "low": 212.46, "fetched_at": "2026-11-27T00:00:00Z"},
            ],
        }
    )
    portfolio = SimpleNamespace(id="pf-1", positions={"LOW": _position(5, 215.76)})
    ctx = task._load_pead_holding_context(store, portfolio, [], today=date(2026, 12, 16))
    monkeypatch.setattr(task, "fetch_current_price", lambda *args, **kwargs: 215.76)

    _, evaluations, _ = task._evaluate_pead_holdings(
        object(),
        portfolio,
        [],
        max_holding_days=30,
        trailing_stop_pct=5.0,
        holding_context=ctx,
    )

    assert evaluations["LOW"]["should_exit"] is True
    assert "Trailing stop triggered" in evaluations["LOW"]["reason"]


@pytest.mark.asyncio
async def test_refresh_pead_history_covers_held_tickers(monkeypatch):
    """Held tickers must be pulled through the market-data cache so post-entry bars exist."""
    from datetime import date, datetime
    from types import SimpleNamespace
    from typing import Any
    from zoneinfo import ZoneInfo

    from execution.picks_fakes import FakeSupabase
    from tasks import pead_drift_task as task

    store = FakeSupabase(
        {
            "trades": [
                {
                    "ticker": "PLD",
                    "signal": "BUY",
                    "quantity": 34,
                    "portfolio_id": "pf-1",
                    "executed_at": "2026-10-16T14:30:00Z",
                }
            ]
        }
    )
    portfolio: Any = SimpleNamespace(id="pf-1", positions={"PLD": _position(34, 125.81)})
    requested: dict[str, int] = {}

    class FakeMDM:
        async def get_history(self, ticker, days=14, force_refresh=False):
            requested[ticker] = days
            return []

    monkeypatch.setattr("execution.market_data.MarketDataManager", FakeMDM)
    await task._refresh_pead_history(store, portfolio, [])

    today = datetime.now(ZoneInfo("America/New_York")).date()
    assert requested == {"PLD": max((today - date(2026, 10, 16)).days + 5, 14)}

    # Nothing held: the market-data cache is not touched at all.
    requested.clear()
    empty: Any = SimpleNamespace(id="pf-1", positions={})
    await task._refresh_pead_history(store, empty, [])
    assert requested == {}
