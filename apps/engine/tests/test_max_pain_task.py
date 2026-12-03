"""Unit tests for the Daily Options Max Pain scheduled task.

Hermetic tests with zero live network calls.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tasks.max_pain_task import (
    evaluate_candidate_with_jev,
    fetch_max_pain_snapshot,
    run_max_pain_task,
)


@pytest.mark.asyncio
async def test_evaluate_candidate_with_jev_qualified():
    """Verify evaluate_candidate_with_jev parses QUALIFIED decision from OpenRouter Decisions API."""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "answers": {
            "max_pain_admission": {
                "type": "choice",
                "choice": "QUALIFIED",
                "confidence": 0.88,
                "probabilities": {"QUALIFIED": 0.88, "DISQUALIFIED": 0.12},
            }
        }
    }
    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)

    candidate = {
        "ticker": "SPY",
        "price": 555.0,
        "max_pain_strike": 560.0,
        "discount_pct": 0.90,
        "put_call_oi_ratio": 1.15,
        "atm_implied_volatility": 0.14,
    }

    with (
        patch("tasks.max_pain_task.httpx.AsyncClient", return_value=mock_client),
        patch("tasks.max_pain_task.OPENROUTER_API_KEY", "test-key"),
    ):
        res = await evaluate_candidate_with_jev(candidate)
        assert res["is_qualified"] is True
        assert res["confidence"] == 88.0
        assert res["choice"] == "QUALIFIED"


@pytest.mark.asyncio
async def test_evaluate_candidate_with_jev_disqualified():
    """Verify evaluate_candidate_with_jev rejects candidates flagged DISQUALIFIED or low confidence."""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "answers": {
            "max_pain_admission": {
                "type": "choice",
                "choice": "DISQUALIFIED",
                "confidence": 0.95,
                "probabilities": {"QUALIFIED": 0.05, "DISQUALIFIED": 0.95},
            }
        }
    }
    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)

    candidate = {
        "ticker": "QQQ",
        "price": 485.0,
        "max_pain_strike": 480.0,
        "discount_pct": -1.03,
    }

    with (
        patch("tasks.max_pain_task.httpx.AsyncClient", return_value=mock_client),
        patch("tasks.max_pain_task.OPENROUTER_API_KEY", "test-key"),
    ):
        res = await evaluate_candidate_with_jev(candidate)
        assert res["is_qualified"] is False
        assert res["choice"] == "DISQUALIFIED"


@pytest.mark.asyncio
async def test_fetch_max_pain_snapshot_uses_verified_alpaca_chain():
    """Max Pain comes only from the full Alpaca open-interest chain, never the Massive free-tier sample."""
    verified = {
        "max_pain": 755.0,
        "expiration": "2026-10-22",
        "n_strikes": 40,
        "n_contracts": 80,
        "put_call_oi_ratio": 1.3,
        "open_interest_date": "2026-10-21",
    }
    with patch("tasks.max_pain_task.get_verified_max_pain", new_callable=AsyncMock, return_value=verified) as gv:
        metrics = await fetch_max_pain_snapshot("SPY")
    assert metrics is not None
    assert metrics["max_pain"] == 755.0
    assert metrics["expiration"] == "2026-10-22"
    assert metrics["put_call_oi_ratio"] == 1.3
    assert gv.await_args.kwargs["min_dte"] == 0


@pytest.mark.asyncio
async def test_fetch_max_pain_snapshot_returns_none_when_unverified():
    """No verified chain -> None, so the strategy sits out instead of trading a bogus strike."""
    with patch("tasks.max_pain_task.get_verified_max_pain", new_callable=AsyncMock, return_value=None):
        assert await fetch_max_pain_snapshot("SPY") is None


@pytest.mark.asyncio
async def test_run_max_pain_task_skips_non_0dte_expiration_and_logs_reason(caplog):
    """A max pain strike from a later expiration is not a same-day pin and must not trade."""
    mock_portfolio = MagicMock()
    mock_portfolio.positions = {}
    mock_portfolio.cash_balance = 10000.00
    mock_portfolio.id = "mock-portfolio-id"
    mock_portfolio.initialize = AsyncMock()
    metrics = {"max_pain": 560.0, "expiration": "1999-01-01"}
    jev = AsyncMock()

    with (
        patch("tasks.max_pain_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=metrics),
        patch("tasks.max_pain_task.evaluate_candidate_with_jev", jev),
        patch("tasks.max_pain_task.fetch_current_price", return_value=555.0),
        caplog.at_level("INFO", logger="engine"),
    ):
        res = await run_max_pain_task(dry_run=True, tickers=["SPY"])
    assert res["buys"] == []
    jev.assert_not_called()
    assert "not 0DTE" in caplog.text


@pytest.mark.asyncio
async def test_run_max_pain_task_logs_discount_rejection(caplog):
    """Out-of-range discounts are logged at info level with the numbers involved."""
    mock_portfolio = MagicMock()
    mock_portfolio.positions = {}
    mock_portfolio.cash_balance = 10000.00
    mock_portfolio.id = "mock-portfolio-id"
    mock_portfolio.initialize = AsyncMock()
    metrics = {"max_pain": 555.1}

    with (
        patch("tasks.max_pain_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=metrics),
        patch("tasks.max_pain_task.fetch_current_price", return_value=555.0),
        caplog.at_level("INFO", logger="engine"),
    ):
        res = await run_max_pain_task(dry_run=True, tickers=["SPY"])
    assert res["buys"] == []
    assert "outside 0.25%-2.5%" in caplog.text


@pytest.mark.asyncio
async def test_run_max_pain_task_dry_run():
    """Verify dry_run=True computes plan and does not execute database trades."""
    mock_portfolio = MagicMock()
    mock_portfolio.positions = {}
    mock_portfolio.cash_balance = 10000.00
    mock_portfolio.id = "mock-portfolio-id"
    mock_portfolio.initialize = AsyncMock()

    mock_metrics = {
        "max_pain": 560.0,
        "underlying_price": 555.0,
        "put_call_oi_ratio": 1.1,
        "atm_implied_volatility": 0.15,
        "total_contracts_analyzed": 120,
    }

    mock_jev = {"is_qualified": True, "confidence": 85.0, "choice": "QUALIFIED"}

    with (
        patch("tasks.max_pain_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=mock_metrics),
        patch("tasks.max_pain_task.evaluate_candidate_with_jev", new_callable=AsyncMock, return_value=mock_jev),
        patch("tasks.max_pain_task.fetch_current_price", return_value=555.0),
    ):
        res = await run_max_pain_task(dry_run=True, tickers=["SPY"])
        assert res["status"] == "success"
        assert res["dry_run"] is True
        assert len(res["buys"]) == 1
        assert res["buys"][0]["ticker"] == "SPY"
        mock_portfolio.execute_trade.assert_not_called()


@pytest.mark.asyncio
async def test_run_max_pain_task_live_execution():
    """Verify live execution executes trades via portfolio and upserts performance."""
    mock_supabase = MagicMock()
    mock_table = MagicMock()
    mock_upsert = MagicMock()
    mock_exec = MagicMock()

    mock_upsert.execute.return_value = mock_exec
    mock_table.upsert.return_value = mock_upsert
    mock_supabase.table.return_value = mock_table

    mock_portfolio = MagicMock()
    mock_portfolio.positions = {}
    mock_portfolio.cash_balance = 10000.00
    mock_portfolio.id = "mock-portfolio-id"
    mock_portfolio.initialize = AsyncMock()
    mock_portfolio.execute_trade = AsyncMock()
    mock_portfolio.save_metrics = AsyncMock()

    mock_metrics = {
        "max_pain": 560.0,
        "underlying_price": 555.0,
        "put_call_oi_ratio": 1.1,
        "atm_implied_volatility": 0.15,
        "total_contracts_analyzed": 120,
    }

    mock_jev = {"is_qualified": True, "confidence": 85.0, "choice": "QUALIFIED"}

    with (
        patch("tasks.max_pain_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.max_pain_task.get_supabase_client", return_value=mock_supabase),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=mock_metrics),
        patch("tasks.max_pain_task.evaluate_candidate_with_jev", new_callable=AsyncMock, return_value=mock_jev),
        patch("tasks.max_pain_task.fetch_current_price", return_value=555.0),
    ):
        res = await run_max_pain_task(dry_run=False, tickers=["SPY"])
        assert res["status"] == "success"
        assert res["dry_run"] is False
        assert len(res["buys"]) == 1
        mock_portfolio.execute_trade.assert_called_once()
        mock_portfolio.save_metrics.assert_called_once()
        mock_supabase.table.assert_called_with("portfolio_performance")


@pytest.mark.asyncio
async def test_run_max_pain_task_error_isolation():
    """Verify portfolio init failure returns graceful error status without unhandled exception."""
    with patch("tasks.max_pain_task.Portfolio", side_effect=RuntimeError("Database offline")):
        res = await run_max_pain_task(dry_run=True)
        assert res["status"] == "error"
        assert "Database offline" in res["error"]


def test_fetch_current_price_success():
    """Verify fetch_current_price extracts price from successful quote response."""
    from tasks.max_pain_task import fetch_current_price

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [{"symbol": "SPY", "price": 558.50}]
    mock_client = MagicMock()
    mock_client.get.return_value = mock_resp

    price = fetch_current_price(mock_client, "SPY", "test-key")
    assert price == 558.50


def test_fetch_current_price_missing_key_or_error():
    """Verify fetch_current_price returns 0.0 when key is missing or request fails."""
    from tasks.max_pain_task import fetch_current_price

    mock_client = MagicMock()
    assert fetch_current_price(mock_client, "SPY", "") == 0.0

    mock_client.get.side_effect = RuntimeError("Network timeout")
    assert fetch_current_price(mock_client, "SPY", "key") == 0.0


@pytest.mark.asyncio
async def test_evaluate_candidate_with_jev_missing_key():
    """Verify evaluate_candidate_with_jev defaults to disqualified when key is not set."""
    with patch("tasks.max_pain_task.OPENROUTER_API_KEY", ""):
        res = await evaluate_candidate_with_jev({"ticker": "SPY"})
        assert res["is_qualified"] is False
        assert res["choice"] == "DISQUALIFIED"


@pytest.mark.asyncio
async def test_evaluate_candidate_with_jev_network_error():
    """Verify evaluate_candidate_with_jev handles network exception gracefully."""
    mock_client = MagicMock()
    mock_client.post = AsyncMock(side_effect=RuntimeError("Connection refused"))
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)

    with (
        patch("tasks.max_pain_task.httpx.AsyncClient", return_value=mock_client),
        patch("tasks.max_pain_task.OPENROUTER_API_KEY", "test-key"),
    ):
        res = await evaluate_candidate_with_jev({"ticker": "SPY"})
        assert res["is_qualified"] is False
        assert res["choice"] == "DISQUALIFIED"


@pytest.mark.asyncio
async def test_run_max_pain_task_exits_at_target_strike_when_session_high_touches_max_pain():
    """Verify held position uses verified Alpaca Max Pain strike and session_high, selling at target strike on touch."""
    mock_pos = MagicMock()
    mock_pos.quantity = 10
    mock_pos.average_cost_basis = 763.00
    mock_pos.last_updated_at = "2026-10-23T14:00:00Z"

    mock_portfolio = MagicMock()
    mock_portfolio.positions = {"SPY": mock_pos}
    mock_portfolio.cash_balance = 2370.00
    mock_portfolio.id = "mock-portfolio-id"
    mock_portfolio.initialize = AsyncMock()

    mock_metrics = {
        "max_pain": 769.00,
        "expiration": None,
        "put_call_oi_ratio": 1.1,
    }
    mock_quote = {"price": 765.00, "day_high": 769.10, "day_low": 762.50}

    with (
        patch("tasks.max_pain_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=mock_metrics),
        patch("tasks.max_pain_task.fetch_quote_snapshot", return_value=mock_quote),
        patch("tasks.max_pain_task.has_entered_today", return_value=True),
    ):
        res = await run_max_pain_task(dry_run=True, action="entry", tickers=["SPY"])
        assert res["status"] == "success"
        assert len(res["sales"]) == 1
        assert res["sales"][0]["ticker"] == "SPY"
        assert "Target strike $769.00 reached" in res["sales"][0]["reason"]
        assert round(res["sales"][0]["execution_price"], 4) == round(769.00 * (1.0 - 0.0001), 4)
        # Should not re-enter SPY on the same session after exiting
        assert res["buys"] == []


@pytest.mark.asyncio
async def test_run_max_pain_task_skips_same_day_reentry(caplog):
    """Once a ticker has already entered today, it must not re-enter later the same session."""
    mock_portfolio = MagicMock()
    mock_portfolio.positions = {}
    mock_portfolio.cash_balance = 10000.00
    mock_portfolio.id = "mock-portfolio-id"
    mock_portfolio.initialize = AsyncMock()
    jev = AsyncMock()

    with (
        patch("tasks.max_pain_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.max_pain_task.has_entered_today", return_value=True),
        patch("tasks.max_pain_task.evaluate_candidate_with_jev", jev),
        caplog.at_level("INFO", logger="engine"),
    ):
        res = await run_max_pain_task(dry_run=True, action="entry", tickers=["SPY"])
    assert res["buys"] == []
    jev.assert_not_called()
    assert "already entered" in caplog.text


def test_fetch_quote_snapshot_and_has_entered_today():
    """Verify fetch_quote_snapshot extracts price/dayHigh/dayLow and has_entered_today queries trades safely."""
    from tasks.max_pain_task import fetch_quote_snapshot, has_entered_today

    mock_client = MagicMock()
    assert fetch_quote_snapshot(mock_client, "SPY", "") == {"price": 0.0, "day_high": 0.0, "day_low": 0.0}

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [{"symbol": "SPY", "price": 765.0, "dayHigh": 769.2, "dayLow": 762.1}]
    mock_client.get.return_value = mock_resp
    snap = fetch_quote_snapshot(mock_client, "SPY", "key")
    assert snap == {"price": 765.0, "day_high": 769.2, "day_low": 762.1}

    mock_client.get.side_effect = RuntimeError("timeout")
    assert fetch_quote_snapshot(mock_client, "SPY", "key") == {"price": 0.0, "day_high": 0.0, "day_low": 0.0}

    assert has_entered_today(None, "SPY", "2026-10-23") is False
    assert has_entered_today("mock-portfolio-id", "SPY", "2026-10-23") is False

    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.eq.return_value.eq.return_value.gte.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[{"id": "t-1"}]
    )
    with patch("tasks.max_pain_task.get_supabase_client", return_value=mock_sb):
        assert has_entered_today("real-uuid-123", "SPY", "2026-10-23") is True


# --- Max Pain audit trail -------------------------------------------------------

MAX_PAIN_HISTORY_METRICS = {
    "max_pain": 644.0,
    "expiration": None,
    "put_call_oi_ratio": 1.4,
    "oi_date": "2026-11-25",
    "oi_age_days": 2,
    "n_strikes": 138,
    "n_contracts": 229,
    "source": "alpaca_open_interest",
    "oi_by_strike": {"644.0": {"c": 1800, "p": 4200}},
}


def _capture_attempts(captured):
    """Delegate to the real builder while recording every attempt a dry run produces."""
    from execution.max_pain_history import build_attempt as real_build_attempt

    def _spy(*args, **kwargs):
        row = real_build_attempt(*args, **kwargs)
        captured.append(row)
        return row

    return patch("tasks.max_pain_task.build_attempt", side_effect=_spy)


def _portfolio_mock():
    mock_portfolio = MagicMock()
    mock_portfolio.positions = {}
    mock_portfolio.cash_balance = 10000.00
    mock_portfolio.id = "mock-portfolio-id"
    mock_portfolio.initialize = AsyncMock()
    mock_portfolio.execute_trade = AsyncMock()
    mock_portfolio.save_metrics = AsyncMock()
    return mock_portfolio


@pytest.mark.asyncio
async def test_non_0dte_tick_is_recorded_as_skip_not_0dte():
    captured: list[dict] = []
    metrics = {"max_pain": 560.0, "expiration": "1999-01-01"}
    with (
        _capture_attempts(captured),
        patch("tasks.max_pain_task.Portfolio", return_value=_portfolio_mock()),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=metrics),
        patch("tasks.max_pain_task.fetch_current_price", return_value=555.0),
    ):
        await run_max_pain_task(dry_run=True, tickers=["SPY"])

    assert [a["outcome"] for a in captured] == ["skip_not_0dte"]
    assert captured[0]["phase"] == "screen"
    assert "not 0DTE" in captured[0]["skip_reason"]


@pytest.mark.asyncio
async def test_discount_rejection_records_spot_and_discount():
    captured: list[dict] = []
    metrics = {"max_pain": 555.1}
    with (
        _capture_attempts(captured),
        patch("tasks.max_pain_task.Portfolio", return_value=_portfolio_mock()),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=metrics),
        patch("tasks.max_pain_task.fetch_current_price", return_value=555.0),
    ):
        await run_max_pain_task(dry_run=True, tickers=["SPY"])

    assert [a["outcome"] for a in captured] == ["skip_discount"]
    assert captured[0]["spot"] == 555.0
    assert round(captured[0]["discount_pct"], 4) == 0.018
    assert captured[0]["n_strikes"] is None


@pytest.mark.asyncio
async def test_qualified_candidate_records_entered_with_jev_verdict():
    captured: list[dict] = []
    jev = {"is_qualified": True, "confidence": 85.0, "choice": "QUALIFIED"}
    with (
        _capture_attempts(captured),
        patch("tasks.max_pain_task.Portfolio", return_value=_portfolio_mock()),
        patch(
            "tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=MAX_PAIN_HISTORY_METRICS
        ),
        patch("tasks.max_pain_task.fetch_current_price", return_value=641.0),
        patch("tasks.max_pain_task.evaluate_candidate_with_jev", new_callable=AsyncMock, return_value=jev),
    ):
        await run_max_pain_task(dry_run=True, tickers=["SPY"])

    assert [a["outcome"] for a in captured] == ["entered"]
    assert captured[0]["jev_choice"] == "QUALIFIED"
    assert captured[0]["jev_confidence"] == 85.0
    assert captured[0]["strike"] == 644.0
    assert captured[0]["trade_id"] is None


@pytest.mark.asyncio
async def test_already_entered_ticker_is_recorded():
    captured: list[dict] = []
    with (
        _capture_attempts(captured),
        patch("tasks.max_pain_task.Portfolio", return_value=_portfolio_mock()),
        patch("tasks.max_pain_task.has_entered_today", return_value=True),
    ):
        await run_max_pain_task(dry_run=True, action="entry", tickers=["SPY"])

    assert [a["outcome"] for a in captured] == ["skip_already_entered"]


@pytest.mark.asyncio
async def test_pin_touch_is_recorded_as_holding_exit():
    captured: list[dict] = []
    mock_pos = MagicMock()
    mock_pos.quantity = 10
    mock_pos.average_cost_basis = 763.00
    mock_portfolio = _portfolio_mock()
    mock_portfolio.positions = {"SPY": mock_pos}
    metrics = {"max_pain": 769.00, "expiration": None}
    quote = {"price": 765.00, "day_high": 769.10, "day_low": 762.50}

    with (
        _capture_attempts(captured),
        patch("tasks.max_pain_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=metrics),
        patch("tasks.max_pain_task.fetch_quote_snapshot", return_value=quote),
        patch("tasks.max_pain_task.has_entered_today", return_value=True),
    ):
        await run_max_pain_task(dry_run=True, action="entry", tickers=["SPY"])

    holds = [a for a in captured if a["phase"] == "hold"]
    screens = [a for a in captured if a["phase"] == "screen"]
    assert [a["outcome"] for a in holds] == ["holding_exit"]
    assert [a["outcome"] for a in screens] == ["skip_already_entered"]
    assert holds[0]["should_exit"] is True
    assert "Target strike" in holds[0]["exit_reason"]
    assert holds[0]["entry_price"] == 763.00
    assert holds[0]["strike"] == 769.00


@pytest.mark.asyncio
async def test_dry_run_never_writes_history():
    with (
        patch("tasks.max_pain_task.Portfolio", return_value=_portfolio_mock()),
        patch("tasks.max_pain_task.record_max_pain_history") as record,
        patch(
            "tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=MAX_PAIN_HISTORY_METRICS
        ),
        patch("tasks.max_pain_task.fetch_current_price", return_value=641.0),
        patch(
            "tasks.max_pain_task.evaluate_candidate_with_jev",
            new_callable=AsyncMock,
            return_value={"is_qualified": True, "confidence": 85.0, "choice": "QUALIFIED"},
        ),
    ):
        await run_max_pain_task(dry_run=True, tickers=["SPY"])
    record.assert_not_called()


@pytest.mark.asyncio
async def test_live_run_writes_history_once_before_the_performance_upsert():
    mock_supabase = MagicMock()
    mock_supabase.table.return_value.upsert.return_value.execute.return_value = MagicMock()
    mock_portfolio = _portfolio_mock()
    mock_portfolio.execute_trade = AsyncMock(return_value="11111111-1111-1111-1111-111111111111")

    with (
        patch("tasks.max_pain_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.max_pain_task.get_supabase_client", return_value=mock_supabase),
        patch("tasks.max_pain_task.record_max_pain_history", return_value=1) as record,
        patch(
            "tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=MAX_PAIN_HISTORY_METRICS
        ),
        patch("tasks.max_pain_task.fetch_current_price", return_value=641.0),
        patch(
            "tasks.max_pain_task.evaluate_candidate_with_jev",
            new_callable=AsyncMock,
            return_value={"is_qualified": True, "confidence": 85.0, "choice": "QUALIFIED"},
        ),
    ):
        res = await run_max_pain_task(dry_run=False, tickers=["SPY"])

    assert res["status"] == "success"
    record.assert_called_once()
    kwargs = record.call_args.kwargs
    assert kwargs["portfolio_id"] == "mock-portfolio-id"
    assert [a["outcome"] for a in kwargs["attempts"]] == ["entered"]
    assert kwargs["attempts"][0]["trade_id"] == "11111111-1111-1111-1111-111111111111"
    # The performance upsert must remain the last table write of the tick.
    assert mock_supabase.table.call_args.args[0] == "portfolio_performance"


@pytest.mark.asyncio
async def test_history_failure_does_not_break_the_run():
    with (
        patch("tasks.max_pain_task.Portfolio", return_value=_portfolio_mock()),
        patch("tasks.max_pain_task.get_supabase_client", return_value=MagicMock()),
        patch("tasks.max_pain_task.record_max_pain_history", side_effect=RuntimeError("audit table missing")),
        patch(
            "tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=MAX_PAIN_HISTORY_METRICS
        ),
        patch("tasks.max_pain_task.fetch_current_price", return_value=641.0),
        patch(
            "tasks.max_pain_task.evaluate_candidate_with_jev",
            new_callable=AsyncMock,
            return_value={"is_qualified": True, "confidence": 85.0, "choice": "QUALIFIED"},
        ),
    ):
        res = await run_max_pain_task(dry_run=False, tickers=["SPY"])

    assert res["status"] == "success"


@pytest.mark.asyncio
async def test_no_verified_chain_is_recorded():
    captured: list[dict] = []
    with (
        _capture_attempts(captured),
        patch("tasks.max_pain_task.Portfolio", return_value=_portfolio_mock()),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=None),
        patch("tasks.max_pain_task.fetch_current_price", return_value=555.0),
    ):
        await run_max_pain_task(dry_run=True, tickers=["SPY"])

    assert [a["outcome"] for a in captured] == ["skip_no_chain"]
    assert captured[0]["strike"] is None


@pytest.mark.asyncio
async def test_missing_strike_is_recorded():
    captured: list[dict] = []
    with (
        _capture_attempts(captured),
        patch("tasks.max_pain_task.Portfolio", return_value=_portfolio_mock()),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value={"max_pain": 0}),
        patch("tasks.max_pain_task.fetch_current_price", return_value=555.0),
    ):
        await run_max_pain_task(dry_run=True, tickers=["SPY"])

    assert [a["outcome"] for a in captured] == ["skip_no_strike"]


@pytest.mark.asyncio
async def test_missing_spot_is_recorded():
    captured: list[dict] = []
    with (
        _capture_attempts(captured),
        patch("tasks.max_pain_task.Portfolio", return_value=_portfolio_mock()),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value={"max_pain": 560.0}),
        patch("tasks.max_pain_task.fetch_current_price", return_value=0.0),
    ):
        await run_max_pain_task(dry_run=True, tickers=["SPY"])

    assert [a["outcome"] for a in captured] == ["skip_no_spot"]


@pytest.mark.asyncio
async def test_jev_rejection_is_recorded_with_the_verdict():
    captured: list[dict] = []
    with (
        _capture_attempts(captured),
        patch("tasks.max_pain_task.Portfolio", return_value=_portfolio_mock()),
        patch(
            "tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=MAX_PAIN_HISTORY_METRICS
        ),
        patch("tasks.max_pain_task.fetch_current_price", return_value=641.0),
        patch(
            "tasks.max_pain_task.evaluate_candidate_with_jev",
            new_callable=AsyncMock,
            return_value={"is_qualified": False, "confidence": 55.0, "choice": "DISQUALIFIED"},
        ),
    ):
        await run_max_pain_task(dry_run=True, tickers=["SPY"])

    assert [a["outcome"] for a in captured] == ["skip_jev"]
    assert captured[0]["jev_choice"] == "DISQUALIFIED"
    assert captured[0]["jev_confidence"] == 55.0
    assert "DISQUALIFIED" in captured[0]["skip_reason"]


@pytest.mark.asyncio
async def test_holding_without_a_trigger_is_recorded_as_holding_keep():
    captured: list[dict] = []
    mock_pos = MagicMock()
    mock_pos.quantity = 10
    mock_pos.average_cost_basis = 763.00
    mock_portfolio = _portfolio_mock()
    mock_portfolio.positions = {"SPY": mock_pos}

    with (
        _capture_attempts(captured),
        patch("tasks.max_pain_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value={"max_pain": 790.0}),
        patch(
            "tasks.max_pain_task.fetch_quote_snapshot",
            return_value={"price": 765.0, "day_high": 765.5, "day_low": 764.0},
        ),
        patch("tasks.max_pain_task.has_entered_today", return_value=True),
    ):
        await run_max_pain_task(dry_run=True, action="entry", tickers=["SPY"])

    holds = [a for a in captured if a["phase"] == "hold"]
    assert [a["outcome"] for a in holds] == ["holding_keep"]
    assert holds[0]["should_exit"] is False


@pytest.mark.asyncio
async def test_qualified_but_unallocated_candidate_is_not_labelled_entered():
    captured: list[dict] = []
    with (
        _capture_attempts(captured),
        patch("tasks.max_pain_task.Portfolio", return_value=_portfolio_mock()),
        patch(
            "tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=MAX_PAIN_HISTORY_METRICS
        ),
        patch("tasks.max_pain_task.fetch_current_price", return_value=641.0),
        patch(
            "tasks.max_pain_task.evaluate_candidate_with_jev",
            new_callable=AsyncMock,
            return_value={"is_qualified": True, "confidence": 85.0, "choice": "QUALIFIED"},
        ),
    ):
        res = await run_max_pain_task(dry_run=True, max_holdings=1, tickers=["SPY", "QQQ"])

    assert len(res["buys"]) == 1
    outcomes = {a["ticker"]: a["outcome"] for a in captured}
    assert outcomes == {"SPY": "entered", "QQQ": "skip_no_order"}


@pytest.mark.asyncio
async def test_entry_without_a_ledger_trade_is_recorded_as_entry_failed():
    captured: list[dict] = []
    mock_portfolio = _portfolio_mock()
    mock_portfolio.execute_trade = AsyncMock(return_value=None)

    def _record(_client, **kwargs):
        captured.extend(kwargs["attempts"])
        return len(kwargs["attempts"])

    with (
        patch("tasks.max_pain_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.max_pain_task.get_supabase_client", return_value=MagicMock()),
        patch("tasks.max_pain_task.record_max_pain_history", side_effect=_record),
        patch(
            "tasks.max_pain_task.fetch_max_pain_snapshot", new_callable=AsyncMock, return_value=MAX_PAIN_HISTORY_METRICS
        ),
        patch("tasks.max_pain_task.fetch_current_price", return_value=641.0),
        patch(
            "tasks.max_pain_task.evaluate_candidate_with_jev",
            new_callable=AsyncMock,
            return_value={"is_qualified": True, "confidence": 85.0, "choice": "QUALIFIED"},
        ),
    ):
        await run_max_pain_task(dry_run=False, tickers=["SPY"])

    assert len(captured) == 1
    assert captured[0]["outcome"] == "entry_failed"
    assert captured[0]["trade_id"] is None
