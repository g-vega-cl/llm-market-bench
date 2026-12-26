"""Hermetic unit tests for live intraday tape SSE streaming and database updater."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from trading.tape_stream import (
    TapeBroadcaster,
    start_tape_server,
    update_latest_tape_in_db,
)


@pytest.fixture
def sample_bars():
    return [
        {
            "time": "2026-10-30T16:00:00Z",
            "open": 580.0,
            "high": 581.0,
            "low": 579.5,
            "close": 580.5,
            "volume": 1000.0,
        },
        {
            "time": "2026-10-30T16:01:00Z",
            "open": 580.5,
            "high": 581.5,
            "low": 580.2,
            "close": 581.2,
            "volume": 1500.0,
        },
    ]


def test_broadcaster_subscribe_and_snapshot(sample_bars):
    broadcaster = TapeBroadcaster()
    broadcaster.publish_bars(sample_bars)

    snapshot = broadcaster.get_snapshot_payload()
    assert len(snapshot["bars"]) == 2
    assert snapshot["technicals"]["last_close"] == 581.2
    assert "updated_at" in snapshot

    q = broadcaster.subscribe()
    assert broadcaster.client_count == 1

    broadcaster.unsubscribe(q)
    assert broadcaster.client_count == 0


@pytest.mark.asyncio
async def test_broadcaster_publish_event_delivery(sample_bars):
    broadcaster = TapeBroadcaster()
    q = broadcaster.subscribe()

    broadcaster.publish_bars(sample_bars)
    assert not q.empty()

    event_msg = await q.get()
    assert "event: bar\n" in event_msg
    assert "581.2" in event_msg

    broadcaster.unsubscribe(q)


def test_broadcaster_publish_agent_turn_delivery():
    broadcaster = TapeBroadcaster()
    q = broadcaster.subscribe()

    agent_data = {
        "action": "BUY",
        "conviction": 85,
        "thought": "Breakout above VWAP with rising volume.",
        "marketDirection": "BULLISH",
    }
    broadcaster.publish_agent_turn(agent_data)

    snapshot = broadcaster.get_snapshot_payload()
    assert snapshot["agent_state"] == agent_data

    assert not q.empty()
    event_msg = q.get_nowait()
    assert "event: agent_turn\n" in event_msg
    assert "Breakout above VWAP" in event_msg

    broadcaster.unsubscribe(q)


@pytest.mark.asyncio
async def test_seed_broadcaster_from_db(sample_bars):
    from trading.tape_stream import seed_broadcaster_from_db

    broadcaster = TapeBroadcaster()
    mock_sb = MagicMock()
    mock_select = MagicMock()
    mock_select.data = [
        {
            "id": "row-uuid-123",
            "trades_summary": {
                "bars": sample_bars,
                "action": "BUY",
                "conviction": 80,
                "thought": "Testing seed",
            },
            "market_direction": "BULLISH",
            "sentiment_label": "Accumulating Dips",
            "confidence_score": 80,
            "why_explanation": "Testing seed",
            "created_at": "2026-10-30T16:01:00Z",
        }
    ]
    mock_sb.table().select().eq().order().limit().execute.return_value = mock_select

    success = await seed_broadcaster_from_db(mock_sb, broadcaster)
    assert success is True
    snapshot = broadcaster.get_snapshot_payload()
    assert len(snapshot["bars"]) == 2
    assert snapshot["technicals"]["last_close"] == 581.2
    assert snapshot["agent_state"]["action"] == "BUY"
    assert snapshot["agent_state"]["thought"] == "Testing seed"


@pytest.mark.asyncio
async def test_update_latest_tape_in_db_success(sample_bars):
    mock_sb = MagicMock()
    mock_select = MagicMock()
    mock_select.data = [
        {
            "id": "row-uuid-123",
            "trades_summary": {
                "action": "BUY",
                "allocation_pct": 10,
                "why_explanation": "Bullish momentum",
            },
        }
    ]
    mock_sb.table().select().eq().order().limit().execute.return_value = mock_select
    mock_sb.table().update().eq().execute.return_value = MagicMock()

    result = await update_latest_tape_in_db(mock_sb, sample_bars)
    assert result is True

    update_call = mock_sb.table().update.call_args[0][0]
    trades_summary = update_call["trades_summary"]
    assert trades_summary["bars"] == sample_bars
    assert trades_summary["bars_count"] == 2
    assert trades_summary["action"] == "BUY"
    assert "technicals" in trades_summary
    assert trades_summary["technicals"]["last_close"] == 581.2


@pytest.mark.asyncio
async def test_update_latest_tape_in_db_empty_or_none():
    assert await update_latest_tape_in_db(None, []) is False
    assert await update_latest_tape_in_db(MagicMock(), []) is False

    mock_sb = MagicMock()
    mock_select = MagicMock()
    mock_select.data = []
    mock_sb.table().select().eq().order().limit().execute.return_value = mock_select
    assert await update_latest_tape_in_db(mock_sb, [{"close": 580.0}]) is False


@pytest.mark.asyncio
async def test_tape_http_server_health_and_cors():
    broadcaster = TapeBroadcaster()
    server, port = await start_tape_server(broadcaster, host="127.0.0.1", port=0)

    try:
        # 1. Health check
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GET /api/tape/health HTTP/1.1\r\nHost: localhost\r\n\r\n")
        await writer.drain()

        data = await reader.read(1024)
        response_text = data.decode()
        assert "200 OK" in response_text
        assert '"status": "ok"' in response_text
        writer.close()
        await writer.wait_closed()

        # 2. CORS OPTIONS check
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"OPTIONS /api/tape/stream HTTP/1.1\r\nHost: localhost\r\n\r\n")
        await writer.drain()

        data = await reader.read(1024)
        response_text = data.decode()
        assert "204 No Content" in response_text
        assert "Access-Control-Allow-Origin: *" in response_text
        writer.close()
        await writer.wait_closed()
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_tape_http_server_sse_stream_snapshot_and_delta(sample_bars):
    broadcaster = TapeBroadcaster()
    broadcaster.publish_bars(sample_bars)
    server, port = await start_tape_server(broadcaster, host="127.0.0.1", port=0)

    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GET /api/tape/stream HTTP/1.1\r\nHost: localhost\r\n\r\n")
        await writer.drain()

        # Read initial SSE headers + snapshot
        data = await asyncio.wait_for(reader.read(4096), timeout=2.0)
        response_text = data.decode()
        assert "text/event-stream" in response_text
        assert "event: snapshot" in response_text
        assert "581.2" in response_text

        # Yield to let server enter its queue wait loop
        await asyncio.sleep(0.01)

        # Publish a new delta while client is connected
        new_bars = sample_bars + [
            {
                "time": "2026-10-30T16:02:00Z",
                "open": 581.2,
                "high": 582.0,
                "low": 581.0,
                "close": 581.8,
                "volume": 2000.0,
            }
        ]
        broadcaster.publish_bars(new_bars)

        # Read bar delta
        delta_data = await asyncio.wait_for(reader.read(2048), timeout=2.0)
        delta_text = delta_data.decode()
        assert "event: bar" in delta_text
        assert "581.8" in delta_text

        writer.close()
        await writer.wait_closed()
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_tape_health_reports_loop_status():
    import json

    broadcaster = TapeBroadcaster()
    broadcaster.record_loop_ok("agent", 300)
    broadcaster.record_loop_error("marks", "TimeoutError", 900)
    server, port = await start_tape_server(broadcaster, host="127.0.0.1", port=0)

    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GET /api/tape/health?check=1 HTTP/1.1\r\nHost: localhost\r\n\r\n")
        await writer.drain()

        raw = await reader.read(2048)
        body = raw.decode().split("\r\n\r\n", 1)[1]
        payload = json.loads(body)
        assert payload["status"] == "degraded"
        assert payload["loops"]["agent"]["consecutive_failures"] == 0
        assert payload["loops"]["agent"]["last_ok_at"]
        assert payload["loops"]["marks"]["consecutive_failures"] == 1
        assert payload["loops"]["marks"]["last_error_type"] == "TimeoutError"
        assert "last_error" not in payload["loops"]["marks"]
        writer.close()
        await writer.wait_closed()
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_tape_http_server_times_out_idle_request():
    from trading.tape_stream import TapeHttpServer

    handler = TapeHttpServer(TapeBroadcaster())
    handler.HEADER_READ_TIMEOUT_SECONDS = 0.05

    class _HangingReader:
        async def readline(self):
            await asyncio.Event().wait()

    writer = MagicMock()
    writer.wait_closed = AsyncMock()

    await asyncio.wait_for(handler.handle_client(_HangingReader(), writer), timeout=0.5)
    writer.close.assert_called_once()
    writer.wait_closed.assert_awaited_once()


@pytest.mark.asyncio
async def test_tape_http_server_enforces_header_line_cap_and_header_loop_timeout():
    from trading.tape_stream import TapeHttpServer

    # 1. Timeout inside the header loop after receiving the request line
    handler = TapeHttpServer(TapeBroadcaster())
    handler.HEADER_READ_TIMEOUT_SECONDS = 0.05

    class _HeaderHangReader:
        def __init__(self):
            self._calls = 0

        async def readline(self):
            self._calls += 1
            if self._calls == 1:
                return b"GET /api/tape/health HTTP/1.1\r\n"
            await asyncio.Event().wait()

    w1 = MagicMock()
    w1.wait_closed = AsyncMock()
    await asyncio.wait_for(handler.handle_client(_HeaderHangReader(), w1), timeout=0.5)
    w1.close.assert_called_once()

    # 2. Exceeding MAX_HEADER_LINES closes connection cleanly
    handler2 = TapeHttpServer(TapeBroadcaster())
    handler2.MAX_HEADER_LINES = 2

    class _ManyHeadersReader:
        def __init__(self):
            self._lines = [
                b"GET /api/tape/health HTTP/1.1\r\n",
                b"X-A: 1\r\n",
                b"X-B: 2\r\n",
                b"X-C: 3\r\n",
                b"\r\n",
            ]

        async def readline(self):
            return self._lines.pop(0) if self._lines else b""

    w2 = MagicMock()
    w2.wait_closed = AsyncMock()
    await asyncio.wait_for(handler2.handle_client(_ManyHeadersReader(), w2), timeout=0.5)
    w2.close.assert_called_once()

    # 3. Multi-line slow-drip sharing one total deadline closes promptly instead of resetting per line
    handler3 = TapeHttpServer(TapeBroadcaster())
    handler3.HEADER_READ_TIMEOUT_SECONDS = 10.0

    fake_clock = {"t": 100.0}

    class _FakeLoop:
        def time(self):
            return fake_clock["t"]

    class _SlowDripReader:
        def __init__(self):
            self._idx = 0

        async def readline(self):
            self._idx += 1
            if self._idx == 1:
                return b"GET /api/tape/health HTTP/1.1\r\n"
            fake_clock["t"] += 6.0
            return f"X-H{self._idx}: ok\r\n".encode()

    w3 = MagicMock()
    w3.wait_closed = AsyncMock()
    with patch("trading.tape_stream.asyncio.get_running_loop", return_value=_FakeLoop()):
        await asyncio.wait_for(handler3.handle_client(_SlowDripReader(), w3), timeout=0.5)
    w3.close.assert_called_once()
