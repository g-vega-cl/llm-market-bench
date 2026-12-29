import sqlite3
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from execution.providers.fmp import FMPProvider


@pytest.mark.asyncio
async def test_fmp_provider_get_history_date_parameters():
    """Test that FMPProvider.get_history uses correct date parameters."""
    provider = FMPProvider()
    provider.api_key = "test_api_key"

    ticker = "AAPL"
    days = 90

    # Calculate expected dates
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)
    expected_from = start_date.strftime("%Y-%m-%d")
    expected_to = end_date.strftime("%Y-%m-%d")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "historical": [
            {"date": "2026-04-10", "close": 150.0, "volume": 1000},
            {"date": "2026-04-11", "close": 155.0, "volume": 1100},
        ]
    }
    mock_resp.raise_for_status = MagicMock()

    # Mock the AsyncClient.get method
    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_resp
        history = await provider.get_history(ticker, days=days)

        assert len(history) == 2
        assert history[0]["price"] == 150.0
        assert history[1]["price"] == 155.0

        # Verify API call parameters
        mock_get.assert_called_once()
        args, kwargs = mock_get.call_args
        params = kwargs.get("params")

        assert params["symbol"] == ticker
        assert params["from"] == expected_from
        assert params["to"] == expected_to
        assert params["apikey"] == "test_api_key"
        assert "timeseries" not in params


@pytest.mark.asyncio
async def test_fmp_provider_get_history_empty_response():
    """Test FMPProvider.get_history with empty response."""
    provider = FMPProvider()
    provider.api_key = "test_api_key"

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"historical": []}
    mock_resp.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_resp
        history = await provider.get_history("AAPL", days=30)
        assert history == []


@pytest.mark.asyncio
async def test_fmp_provider_get_history_http_error():
    """Test FMPProvider.get_history with HTTP error."""
    provider = FMPProvider()
    provider.api_key = "test_api_key"

    with patch("httpx.AsyncClient.get", side_effect=httpx.HTTPError("API Down")):
        history = await provider.get_history("AAPL", days=30)
        assert history == []


def test_fmp_provider_init_db_success(tmp_path, monkeypatch):
    """Verify FMPProvider._init_db initializes the hourly_bars SQLite schema."""
    test_db = str(tmp_path / "hourly_cache.db")
    monkeypatch.setattr(FMPProvider, "_db_path", test_db)

    provider = FMPProvider()
    assert provider._db_path == test_db

    conn = sqlite3.connect(test_db)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='hourly_bars'")
    assert cursor.fetchone() is not None

    cursor.execute("PRAGMA table_info(hourly_bars)")
    cols = {row[1] for row in cursor.fetchall()}
    assert cols == {"ticker", "bar_date", "open", "high", "low", "close", "volume"}
    conn.close()


def test_fmp_provider_init_db_error_handling(caplog):
    """Verify FMPProvider._init_db catches and logs SQLite initialization failures."""
    with patch("sqlite3.connect", side_effect=sqlite3.OperationalError("permission denied")):
        _ = FMPProvider()
        assert "Failed to initialize SQLite hourly price cache database" in caplog.text


@pytest.mark.asyncio
async def test_fmp_provider_get_ticker_data_normalizes_crypto_symbol():
    """FMP /stable/quote requires compact BTCUSD, while results stay keyed by BTC/USD."""
    provider = FMPProvider()
    provider.api_key = "test_api_key"

    def _fake_get(_url, params=None):
        sym = (params or {}).get("symbol")
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status = MagicMock()
        if sym == "BTCUSD":
            resp.json.return_value = [
                {
                    "symbol": "BTCUSD",
                    "price": 49144.01,
                    "marketCap": 988993254118.0,
                    "currency": "USD",
                    "exchange": "CRYPTO",
                    "previousClose": 48965.51,
                    "open": 48965.51,
                    "change": 178.5,
                    "changePercentage": 0.36454,
                    "volume": 1152883062,
                }
            ]
        elif sym == "SPY":
            resp.json.return_value = [{"symbol": "SPY", "price": 738.54, "marketCap": 784e9}]
        else:
            resp.json.return_value = []
        return resp

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, side_effect=_fake_get) as mock_get:
        data = await provider.get_ticker_data("BTC/USD")
        batch = await provider.get_ticker_data_batch(["BTC/USD", "SPY"])

    assert data is not None
    assert data.ticker == "BTC/USD"
    assert data.price == 49144.01
    assert data.market_cap == 988993254118.0
    assert data.exchange == "CRYPTO"
    assert set(batch.keys()) == {"BTC/USD", "SPY"}
    assert batch["BTC/USD"].ticker == "BTC/USD"
    assert batch["BTC/USD"].price == 49144.01
    requested_symbols = [call.kwargs["params"]["symbol"] for call in mock_get.call_args_list]
    assert requested_symbols == ["BTCUSD", "BTCUSD", "SPY"]


@pytest.mark.asyncio
async def test_fmp_provider_get_history_normalizes_crypto_symbol():
    """FMP /stable/historical-price-eod/full receives compact BTCUSD for BTC/USD."""
    provider = FMPProvider()
    provider.api_key = "test_api_key"

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"historical": [{"date": "2026-12-28", "close": 49144.01, "volume": 100}]}
    mock_resp.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_resp) as mock_get:
        history = await provider.get_history("BTC/USD", days=7)

    assert len(history) == 1
    assert history[0]["price"] == 49144.01
    assert mock_get.call_args.kwargs["params"]["symbol"] == "BTCUSD"
