"""Hermetic tests for 24/7 crypto 1m bar fetching in trading.intraday_tape."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from trading.intraday_tape import (
    fetch_active_candle,
    fetch_crypto_active_candle,
    fetch_crypto_intraday_bars,
    fetch_intraday_bars,
)


def _bar(ts: str, close: float, vol: float = 0.25):
    return SimpleNamespace(
        timestamp=datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(UTC),
        open=close - 10.0,
        high=close + 15.0,
        low=close - 20.0,
        close=close,
        volume=vol,
    )


@pytest.mark.asyncio
async def test_fetch_crypto_intraday_bars_returns_chronological_bars():
    client = MagicMock()
    # Sort.DESC returns newest first; helper must reverse to chronological ascending.
    client.get_crypto_bars.return_value = MagicMock(
        data={
            "BTC/USD": [
                _bar("2026-12-26T03:02:00Z", 49520.0),
                _bar("2026-12-26T03:01:00Z", 49500.0),
            ]
        }
    )

    bars = await fetch_crypto_intraday_bars(client, ticker="BTC/USD", window_minutes=60)

    assert len(bars) == 2
    assert bars[0]["close"] == 49500.0
    assert bars[1]["close"] == 49520.0
    assert bars[0]["time"] < bars[1]["time"]
    client.get_crypto_bars.assert_called_once()


@pytest.mark.asyncio
async def test_fetch_intraday_bars_routes_crypto_pair_to_crypto_client():
    client = MagicMock(spec=["get_crypto_bars"])
    client.get_crypto_bars.return_value = MagicMock(data={"BTC/USD": [_bar("2026-12-26T03:05:00Z", 49600.0)]})

    bars = await fetch_intraday_bars(client, ticker="BTC/USD", window_minutes=60)
    candle = await fetch_active_candle(client, ticker="BTC/USD")
    direct_candle = await fetch_crypto_active_candle(client, ticker="BTC/USD")

    assert len(bars) == 1
    assert bars[0]["close"] == 49600.0
    assert candle is not None and candle["close"] == 49600.0
    assert direct_candle is not None and direct_candle["close"] == 49600.0
