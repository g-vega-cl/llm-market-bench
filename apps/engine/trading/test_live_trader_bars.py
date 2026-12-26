import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from trading.live_trader_bars import (
    BTC_HISTORY_BACKFILL_BARS,
    SPY_HISTORY_BACKFILL_BARS,
    UPSERT_CHUNK_SIZE,
    build_live_trader_bar_rows,
    upsert_live_trader_bars,
)


def _bar(time: str, close: float = 100.0) -> dict[str, object]:
    return {
        "time": time,
        "open": 99.5,
        "high": 101.0,
        "low": 99.0,
        "close": close,
        "volume": 12.5,
    }


def test_build_rows_normalizes_ticker_and_dedupes_keeping_latest():
    rows = build_live_trader_bar_rows(
        "btc",
        [
            _bar("2026-12-26T04:44:00+00:00", close=100.0),
            _bar("2026-12-26T04:44:00+00:00", close=101.5),
            _bar("2026-12-26T04:45:00+00:00"),
            {"time": "", "close": 1},
        ],
    )
    assert len(rows) == 2
    assert {row["ticker"] for row in rows} == {"BTC/USD"}
    assert rows[0]["bar_time"] == "2026-12-26T04:44:00+00:00"
    assert rows[0]["close"] == 101.5
    assert rows[0]["volume"] == 12.5


def test_build_rows_skips_unparseable_numbers():
    rows = build_live_trader_bar_rows("SPY", [{"time": "2026-12-24T16:00:00Z", "close": "bad"}])
    assert rows == []


@pytest.mark.asyncio
async def test_upsert_chunks_rows_and_uses_conflict_key():
    sb_client = MagicMock()
    table = sb_client.table.return_value
    bars = [_bar(f"2026-12-26T{i // 60:02d}:{i % 60:02d}:00+00:00") for i in range(UPSERT_CHUNK_SIZE + 5)]

    written = await upsert_live_trader_bars(sb_client, "SPY", bars)

    assert written == UPSERT_CHUNK_SIZE + 5
    sb_client.table.assert_called_with("live_trader_bars")
    assert table.upsert.call_count == 2
    first_chunk = table.upsert.call_args_list[0].args[0]
    second_chunk = table.upsert.call_args_list[1].args[0]
    assert len(first_chunk) == UPSERT_CHUNK_SIZE
    assert len(second_chunk) == 5
    assert table.upsert.call_args_list[0].kwargs == {"on_conflict": "ticker,bar_time"}


@pytest.mark.asyncio
async def test_upsert_handles_missing_client_and_empty_bars():
    sb_client = MagicMock()
    assert await upsert_live_trader_bars(None, "SPY", [_bar("2026-12-26T04:44:00+00:00")]) == 0
    assert await upsert_live_trader_bars(sb_client, "SPY", []) == 0
    sb_client.table.assert_not_called()


@pytest.mark.asyncio
async def test_upsert_returns_written_rows_when_a_chunk_fails():
    sb_client = MagicMock()
    table = sb_client.table.return_value
    table.upsert.return_value.execute.side_effect = [None, RuntimeError("boom")]

    bars = [_bar(f"2026-12-26T{i:04d}") for i in range(UPSERT_CHUNK_SIZE + 1)]

    assert await upsert_live_trader_bars(sb_client, "SPY", bars) == UPSERT_CHUNK_SIZE


@pytest.mark.asyncio
async def test_spy_poller_backfills_history_then_upserts_polled_bars():
    from trading.runner import run_tape_poller_loop

    bars = [_bar("2026-12-24T16:00:00Z", close=600.0)]
    mock_fetch = AsyncMock(return_value=bars)
    mock_upsert = AsyncMock(return_value=1)

    async def mock_sleep(_duration):
        raise asyncio.CancelledError()

    with (
        patch("trading.runner.seed_broadcaster_from_db", new=AsyncMock()),
        patch("trading.runner.is_market_session_active", return_value=True),
        patch("trading.live_intraday_agent.fetch_intraday_bars", new=mock_fetch),
        patch("trading.runner.update_latest_tape_in_db", new=AsyncMock(return_value=True)),
        patch("trading.runner.upsert_live_trader_bars", new=mock_upsert),
        patch("asyncio.sleep", side_effect=mock_sleep),
        pytest.raises(asyncio.CancelledError),
    ):
        await run_tape_poller_loop(
            alpaca_data_client=MagicMock(),
            sb_client=MagicMock(),
            broadcaster=MagicMock(),
            ticker="SPY",
            tape_interval_seconds=10,
        )

    assert [call.kwargs["window_minutes"] for call in mock_fetch.await_args_list[:2]] == [
        SPY_HISTORY_BACKFILL_BARS,
        60,
    ]
    assert mock_upsert.await_count == 2


@pytest.mark.asyncio
async def test_btc_poller_backfills_24h_history_then_upserts_polled_bars():
    from trading.runner import run_btc_tape_poller_loop

    bars = [_bar("2026-12-26T04:44:00Z", close=97000.0)]
    mock_fetch = AsyncMock(return_value=bars)
    mock_upsert = AsyncMock(return_value=1)

    async def mock_sleep(_duration):
        raise asyncio.CancelledError()

    with (
        patch("trading.runner.seed_broadcaster_from_db", new=AsyncMock()),
        patch("trading.runner.fetch_crypto_intraday_bars", new=mock_fetch),
        patch("trading.runner.update_latest_tape_in_db", new=AsyncMock(return_value=True)),
        patch("trading.runner.upsert_live_trader_bars", new=mock_upsert),
        patch("asyncio.sleep", side_effect=mock_sleep),
        pytest.raises(asyncio.CancelledError),
    ):
        await run_btc_tape_poller_loop(
            crypto_data_client=MagicMock(),
            sb_client=MagicMock(),
            broadcaster=MagicMock(),
            ticker="BTC/USD",
            tape_interval_seconds=10,
        )

    assert [call.kwargs["window_minutes"] for call in mock_fetch.await_args_list[:2]] == [
        BTC_HISTORY_BACKFILL_BARS,
        60,
    ]
    assert mock_upsert.await_count == 2
