"""Hermetic tests for the shared session pre-market price helper.

`get_daily_session_open_price` survives because the TLT bond lane still sizes and
reconciles off a pre-market session open. The SPY lane no longer uses it: it prices
off the live quote at 09:31 and exits off the live quote at 15:57, so the
reconciliation pass that rewrote a SPY entry price was deleted with it.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from execution.daily_reconciliation import get_daily_session_open_price


@pytest.fixture
def mock_db():
    """Mock Supabase client for hermetic execution tests."""
    client = MagicMock()
    table_mock = MagicMock()
    client.table.return_value = table_mock
    table_mock.select.return_value = table_mock
    table_mock.eq.return_value = table_mock
    table_mock.execute.return_value = MagicMock(data=[])
    return client


@pytest.mark.asyncio
async def test_get_daily_session_open_price_from_predictions(mock_db):
    """Verify get_daily_session_open_price pulls open_price from daily_predictions."""
    table_mock = MagicMock()
    table_mock.select.return_value = table_mock
    table_mock.eq.return_value = table_mock
    table_mock.execute.return_value = MagicMock(data=[{"open_price": 770.58}])
    mock_db.table.return_value = table_mock

    open_p = await get_daily_session_open_price("TLT", "2026-10-02", client=mock_db)
    assert open_p == 770.58


@pytest.mark.asyncio
async def test_get_daily_session_open_price_fallback_to_intraday(mock_db):
    """Verify get_daily_session_open_price falls back to fetch_intraday_prices when prediction has no open."""
    table_mock = MagicMock()
    table_mock.select.return_value = table_mock
    table_mock.eq.return_value = table_mock
    table_mock.execute.return_value = MagicMock(data=[])
    mock_db.table.return_value = table_mock

    with patch(
        "tasks.evaluate_daily_predictions.fetch_intraday_prices",
        new=AsyncMock(return_value=(768.42, 770.0, 765.0, 769.0)),
    ):
        open_p = await get_daily_session_open_price("TLT", "2026-10-02", client=mock_db)
        assert open_p == 768.42


@pytest.mark.asyncio
async def test_get_daily_session_open_price_falls_back_to_the_quote_open(mock_db):
    """Tier 3: when no prediction open and no bars exist yet, use the quote's open field."""
    table_mock = MagicMock()
    table_mock.select.return_value = table_mock
    table_mock.eq.return_value = table_mock
    table_mock.execute.return_value = MagicMock(data=[])
    mock_db.table.return_value = table_mock

    quote = MagicMock()
    quote.open_price = 701.25

    with (
        patch(
            "tasks.evaluate_daily_predictions.fetch_intraday_prices",
            new=AsyncMock(return_value=(None, None, None, None)),
        ),
        patch("execution.market_data.MarketDataManager.get_quote", new=AsyncMock(return_value=quote)),
    ):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        today_et = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
        open_p = await get_daily_session_open_price("TLT", today_et, client=mock_db)
        assert open_p == 701.25


@pytest.mark.asyncio
async def test_get_daily_session_open_price_returns_none_when_every_tier_is_empty(mock_db):
    """No prediction open, no bars, and a quote without an open field must not invent a price."""
    table_mock = MagicMock()
    table_mock.select.return_value = table_mock
    table_mock.eq.return_value = table_mock
    table_mock.execute.return_value = MagicMock(data=[])
    mock_db.table.return_value = table_mock

    quote = MagicMock()
    quote.open_price = None

    with (
        patch(
            "tasks.evaluate_daily_predictions.fetch_intraday_prices",
            new=AsyncMock(return_value=(None, None, None, None)),
        ),
        patch("execution.market_data.MarketDataManager.get_quote", new=AsyncMock(return_value=quote)),
    ):
        assert await get_daily_session_open_price("TLT", "2026-10-02", client=mock_db) is None
