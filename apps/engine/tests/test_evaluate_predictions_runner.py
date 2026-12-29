from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tasks.evaluate_predictions import get_price_for_date, run_evaluation


@pytest.mark.asyncio
async def test_run_evaluation_runner():
    """Test that run_evaluation finds pending ripe predictions, calculates scores, and updates status using mocked DB."""
    today = datetime.now(UTC).date()
    target_date = today - timedelta(days=1)
    prediction_date = target_date - timedelta(days=7)

    test_model = "test-evaluator-temp-model"
    prompt_tag = "test-eval-tag"

    # 1. Mock prediction row
    mock_prediction = {
        "id": "mock-uuid-123456",
        "prediction_date": prediction_date.isoformat(),
        "target_date": target_date.isoformat(),
        "timeframe": "7d",
        "model_name": test_model,
        "prompt_tag": prompt_tag,
        "predicted_sector": "XLK",
        "predicted_pair": ["XLK", "XLU"],
        "reasoning": "Test reasoning.",
        "status": "pending",
    }

    # 2. Mock Supabase Client Chain
    mock_client = MagicMock()
    mock_chain = MagicMock()

    # Mocking chain: select("*").eq("status", "pending").lte("target_date", today.isoformat()).execute()
    mock_select_execute = MagicMock()
    mock_select_execute.data = [mock_prediction]

    # Mocking chain for update: update(...).eq("id", ...).execute()
    mock_update_execute = MagicMock()
    mock_update_execute.data = [{"id": "mock-uuid-123456"}]

    # Define a helper to handle the chain calls dynamically
    mock_chain.select.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.or_.return_value = mock_chain
    mock_chain.lte.return_value = mock_chain
    mock_chain.update.return_value = mock_chain

    # Control what execute() returns depending on what was last called
    def mock_execute_side_effect():
        if mock_chain.update.called:
            return mock_update_execute
        return mock_select_execute

    mock_chain.execute = mock_execute_side_effect
    mock_client.table.return_value = mock_chain

    # 3. Mock financial provider get_history
    # We want XLK to be 1st (+10%), XLU to be 2nd (+5%), all others to be 0% return.
    mock_history = {}
    sectors = ["XLK", "SMH", "XLE", "XLF", "XLV", "XLY", "XLI", "XLB", "XLU", "XLRE", "XLC", "XOP", "XME", "XBI"]
    for s in sectors:
        if s == "XLK":
            mock_history[s] = [
                {"price": 110.0, "fetched_at": target_date.isoformat()},
                {"price": 100.0, "fetched_at": prediction_date.isoformat()},
            ]
        elif s == "XLU":
            mock_history[s] = [
                {"price": 105.0, "fetched_at": target_date.isoformat()},
                {"price": 100.0, "fetched_at": prediction_date.isoformat()},
            ]
        else:
            mock_history[s] = [
                {"price": 100.0, "fetched_at": target_date.isoformat()},
                {"price": 100.0, "fetched_at": prediction_date.isoformat()},
            ]

    async def mock_get_history(ticker, days=14):
        return mock_history.get(ticker, [])

    mock_provider = AsyncMock()
    mock_provider.get_history = mock_get_history

    # 4. Run the evaluation
    with (
        patch("tasks.evaluate_predictions.get_db_client", return_value=mock_client),
        patch("tasks.evaluate_predictions.get_financial_provider", return_value=mock_provider),
    ):
        await run_evaluation()

    # 5. Verify the update assertions
    mock_chain.update.assert_called_once()
    update_args = mock_chain.update.call_args[0][0]

    # Status should be set to evaluated
    assert update_args["status"] == "evaluated"

    # XLK had return of +10%, other sectors 0%. Percentile should be 100.0
    assert update_args["sector_percentile_score"] == 100.0

    # XLK + XLU had average return of 7.5%, others 0%. Percentile should be 100.0
    assert update_args["pair_percentile_score"] == 100.0

    # Brier score should be present (default 0.25 when confidence is None and percentile >= 50)
    assert update_args["brier_score"] == pytest.approx(0.25)

    # No confidence was recorded, so there is no conviction to score.
    assert update_args["conviction_score"] is None

    # Check that it updated the correct ID
    mock_chain.eq.assert_any_call("id", "mock-uuid-123456")


@pytest.mark.asyncio
async def test_run_evaluation_runner_force():
    """Test that run_evaluation with force=True does not add or_ filter and evaluates rows."""
    today = datetime.now(UTC).date()
    target_date = today - timedelta(days=1)
    prediction_date = target_date - timedelta(days=7)

    mock_prediction = {
        "id": "mock-uuid-force-1",
        "prediction_date": prediction_date.isoformat(),
        "target_date": target_date.isoformat(),
        "timeframe": "7d",
        "model_name": "force-model",
        "prompt_tag": "force-tag",
        "predicted_sector": "XLK",
        "predicted_pair": ["XLK", "XLU"],
        "reasoning": "Force test.",
        "status": "evaluated",
    }

    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_select_execute = MagicMock()
    mock_select_execute.data = [mock_prediction]

    mock_update_execute = MagicMock()
    mock_update_execute.data = [{"id": "mock-uuid-force-1"}]

    mock_chain.select.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.lte.return_value = mock_chain
    mock_chain.update.return_value = mock_chain

    def mock_execute_side_effect():
        if mock_chain.update.called:
            return mock_update_execute
        return mock_select_execute

    mock_chain.execute = mock_execute_side_effect
    mock_client.table.return_value = mock_chain

    mock_provider = AsyncMock()
    mock_provider.get_history.return_value = [
        {"price": 110.0, "fetched_at": target_date.isoformat()},
        {"price": 100.0, "fetched_at": prediction_date.isoformat()},
    ]

    with (
        patch("tasks.evaluate_predictions.get_db_client", return_value=mock_client),
        patch("tasks.evaluate_predictions.get_financial_provider", return_value=mock_provider),
    ):
        await run_evaluation(force=True)

    # In force mode, .or_() should NOT be called on the query chain
    mock_chain.or_.assert_not_called()
    mock_chain.update.assert_called_once()


@pytest.mark.asyncio
async def test_run_evaluation_weekend_does_not_evaluate_future_monday_target():
    """A Sunday run must not select or evaluate Monday's immature prediction."""
    from datetime import date

    sunday = date(2026, 10, 18)
    monday_target = date(2026, 10, 19)
    prediction_date = date(2026, 10, 12)

    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_select_execute = MagicMock()
    mock_select_execute.data = []

    mock_update_execute = MagicMock()
    mock_update_execute.data = [{"id": "mock-uuid-sunday-1"}]

    mock_chain.select.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.or_.return_value = mock_chain
    mock_chain.lte.return_value = mock_chain
    mock_chain.update.return_value = mock_chain

    def mock_execute_side_effect():
        if mock_chain.update.called:
            return mock_update_execute
        return mock_select_execute

    mock_chain.execute = mock_execute_side_effect
    mock_client.table.return_value = mock_chain

    mock_provider = AsyncMock()
    mock_provider.get_history.return_value = [
        {"price": 110.0, "fetched_at": monday_target.isoformat()},
        {"price": 100.0, "fetched_at": prediction_date.isoformat()},
    ]

    with (
        patch("tasks.evaluate_predictions.get_db_client", return_value=mock_client),
        patch("tasks.evaluate_predictions.get_financial_provider", return_value=mock_provider),
    ):
        await run_evaluation(date_anchor=sunday)

    # On Sunday Oct 18, lte must stop at Sunday (not include Monday's future target).
    mock_chain.lte.assert_any_call("target_date", "2026-10-18")
    assert not any(call.args == ("target_date", "2026-10-19") for call in mock_chain.lte.call_args_list)
    mock_chain.update.assert_not_called()


def _mock_eval_chain(row, history_by_ticker):
    mock_client = MagicMock()
    mock_chain = MagicMock()
    select_execute = MagicMock()
    select_execute.data = [row]
    update_execute = MagicMock()
    update_execute.data = [{"id": row["id"]}]

    mock_chain.select.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.or_.return_value = mock_chain
    mock_chain.lte.return_value = mock_chain
    mock_chain.update.return_value = mock_chain

    def mock_execute_side_effect():
        if mock_chain.update.called:
            return update_execute
        return select_execute

    mock_chain.execute = mock_execute_side_effect
    mock_client.table.return_value = mock_chain

    mock_provider = AsyncMock()

    async def mock_get_history(ticker, days=14):
        return history_by_ticker.get(ticker, [])

    mock_provider.get_history = mock_get_history
    return mock_client, mock_chain, mock_provider


def _pending_weekend_prediction():
    return {
        "id": "mock-uuid-weekend-1",
        "prediction_date": "2026-12-20",
        "target_date": "2026-12-27",
        "timeframe": "7d",
        "model_name": "weekend-model",
        "prompt_tag": "weekend-tag",
        "predicted_sector": "XLK",
        "predicted_pair": ["XLK", "XLU"],
        "reasoning": "Weekend target test.",
        "status": "pending",
    }


def _sector_history(bar_dates, xlk_end=110.0, xlu_end=105.0):
    sectors = ["XLK", "SMH", "XLE", "XLF", "XLV", "XLY", "XLI", "XLB", "XLU", "XLRE", "XLC", "XOP", "XME", "XBI"]
    history = {}
    for ticker in [*sectors, "SPY"]:
        bars = []
        for bar_date in bar_dates:
            price = 100.0
            if bar_date == bar_dates[-1]:
                price = {"XLK": xlk_end, "XLU": xlu_end}.get(ticker, 100.0)
            bars.append({"price": price, "fetched_at": bar_date})
        history[ticker] = bars
    return history


@pytest.mark.asyncio
async def test_run_evaluation_scores_weekend_target_with_last_close_before_target():
    """A Sunday run must score a Sunday target with the last close before it (Friday/Thursday)."""
    from datetime import date

    row = _pending_weekend_prediction()
    history = _sector_history(["2026-12-18", "2026-12-24"])
    mock_client, mock_chain, mock_provider = _mock_eval_chain(row, history)

    with (
        patch("tasks.evaluate_predictions.get_db_client", return_value=mock_client),
        patch("tasks.evaluate_predictions.get_financial_provider", return_value=mock_provider),
    ):
        await run_evaluation(date_anchor=date(2026, 12, 27))

    mock_chain.update.assert_called_once()
    update_args = mock_chain.update.call_args[0][0]
    assert update_args["status"] == "evaluated"
    audit = update_args["evaluation_audit_data"]
    assert audit["sector"]["end_price"] == 110.0
    assert audit["sector"]["start_price"] == 100.0


@pytest.mark.asyncio
async def test_run_evaluation_prefers_forward_close_when_market_data_reached_target():
    """Once data exists on/after target, forward-only pricing still wins over prior close."""
    from datetime import date

    row = _pending_weekend_prediction()
    history = _sector_history(["2026-12-18", "2026-12-24", "2026-12-28"], xlk_end=120.0)
    mock_client, mock_chain, mock_provider = _mock_eval_chain(row, history)

    with (
        patch("tasks.evaluate_predictions.get_db_client", return_value=mock_client),
        patch("tasks.evaluate_predictions.get_financial_provider", return_value=mock_provider),
    ):
        await run_evaluation(date_anchor=date(2027, 1, 3))

    mock_chain.update.assert_called_once()
    audit = mock_chain.update.call_args[0][0]["evaluation_audit_data"]
    assert audit["sector"]["end_price"] == 120.0


@pytest.mark.asyncio
async def test_run_evaluation_leaves_row_pending_when_market_data_is_stale():
    """A target far beyond the newest bar must not be scored with stale prices."""
    from datetime import date

    row = _pending_weekend_prediction()
    history = _sector_history(["2026-12-14"])
    mock_client, mock_chain, mock_provider = _mock_eval_chain(row, history)

    with (
        patch("tasks.evaluate_predictions.get_db_client", return_value=mock_client),
        patch("tasks.evaluate_predictions.get_financial_provider", return_value=mock_provider),
    ):
        await run_evaluation(date_anchor=date(2026, 12, 27))

    mock_chain.update.assert_not_called()


def test_get_price_for_date_edge_cases():
    """Verify get_price_for_date handles empty lists, malformed dates, exact hits, and closest fallbacks."""
    from datetime import date

    target = date(2026, 8, 10)

    # 1. Empty history
    assert get_price_for_date([], target) is None

    # 2. History with malformed entries only
    malformed_history = [
        {"price": 100.0, "fetched_at": "invalid-date"},
        {"price": 105.0},
        {"invalid": "entry"},
    ]
    assert get_price_for_date(malformed_history, target) is None

    # 3. History with some malformed entries and one valid
    mixed_history = [
        {"price": 99.0, "fetched_at": "bad"},
        {"price": 150.0, "fetched_at": "2026-08-10T14:30:00Z"},
    ]
    assert get_price_for_date(mixed_history, target) == 150.0

    # 4. Exact match among multiple dates
    history = [
        {"price": 140.0, "fetched_at": "2026-08-08T00:00:00Z"},
        {"price": 145.0, "fetched_at": "2026-08-09T00:00:00Z"},
        {"price": 150.0, "fetched_at": "2026-08-10T00:00:00Z"},
        {"price": 155.0, "fetched_at": "2026-08-11T00:00:00Z"},
    ]
    assert get_price_for_date(history, target) == 150.0

    # 5. Missing target date: falls back to closest available date
    # Target: 2026-08-10. Available: 2026-08-07 (diff 3) and 2026-08-11 (diff 1)
    gap_history = [
        {"price": 130.0, "fetched_at": "2026-08-07T00:00:00Z"},
        {"price": 155.0, "fetched_at": "2026-08-11T00:00:00Z"},
    ]
    assert get_price_for_date(gap_history, target) == 155.0

    # 6. on_or_after settles Sunday/holiday targets on the next trading bar, never on prior Friday.
    weekend_target = date(2026, 8, 9)  # Sunday
    friday_only = [{"price": 130.0, "fetched_at": "2026-08-07T00:00:00Z"}]
    assert get_price_for_date(friday_only, weekend_target, on_or_after=True) is None
    friday_and_monday = [
        {"price": 130.0, "fetched_at": "2026-08-07T00:00:00Z"},
        {"price": 150.0, "fetched_at": "2026-08-10T00:00:00Z"},
    ]
    assert get_price_for_date(friday_and_monday, weekend_target, on_or_after=True) == 150.0
