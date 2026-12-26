"""Hermetic unit tests for live intraday agent daemon runner."""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from execution.alpaca_broker import AlpacaBroker
from trading.market_calendar import configure_market_calendar
from trading.runner import (
    _create_clients,
    calculate_seconds_to_market_open,
    is_market_session_active,
    main,
    run_daemon_turn,
    run_loop,
)


def test_is_market_session_active():
    """Regular hours come from the calendar; holidays are now excluded offline too."""
    et = ZoneInfo("America/New_York")

    # Wednesday 10:15 ET -> open
    assert is_market_session_active(datetime(2026, 11, 25, 10, 15, tzinfo=et)) is True
    # Sunday -> closed
    assert is_market_session_active(datetime(2026, 11, 29, 10, 15, tzinfo=et)) is False
    # Wednesday 08:00 ET (pre-market) -> closed
    assert is_market_session_active(datetime(2026, 11, 25, 8, 0, tzinfo=et)) is False
    # Thanksgiving 2026-11-26 10:15 ET -> closed by the offline holiday rules
    assert is_market_session_active(datetime(2026, 11, 26, 10, 15, tzinfo=et)) is False


def test_is_market_session_active_delegates_to_configured_clock():
    """The daemon gate must consult the Alpaca clock once it is wired."""
    client = MagicMock()
    client.get_clock.return_value.is_open = False
    configure_market_calendar(client)

    # 10:00 ET on a Friday would be open under weekday arithmetic alone.
    now = datetime(2026, 11, 27, 10, 0, tzinfo=ZoneInfo("America/New_York"))
    assert is_market_session_active(now) is False


def test_is_hooks_window_skips_market_holidays():
    """Thanksgiving: /v2/calendar returns no session, so no strategy hook runs."""
    client = MagicMock()
    client.get_calendar.return_value = []
    configure_market_calendar(client)

    from trading.runner import _is_hooks_window

    assert _is_hooks_window(datetime(2026, 11, 26, 10, 0, tzinfo=ZoneInfo("America/New_York"))) is False


def test_is_hooks_window_follows_half_day_close():
    """On the 13:00 early close, the closing-print tail ends at 13:05."""
    from datetime import time

    from trading.runner import _is_hooks_window

    entry = MagicMock()
    entry.date = datetime(2026, 11, 27).date()
    entry.open = time(9, 30)
    entry.close = time(13, 0)

    client = MagicMock()
    client.get_calendar.return_value = [entry]
    configure_market_calendar(client)

    et = ZoneInfo("America/New_York")
    assert _is_hooks_window(datetime(2026, 11, 27, 13, 4, tzinfo=et)) is True
    assert _is_hooks_window(datetime(2026, 11, 27, 13, 6, tzinfo=et)) is False


def test_calculate_seconds_to_market_open():
    """Offline math now skips holidays, not just weekends."""
    et = ZoneInfo("America/New_York")

    # Wednesday 08:30 ET -> 09:30 today
    assert calculate_seconds_to_market_open(datetime(2026, 11, 25, 8, 30, tzinfo=et)) == 3600.0
    # Friday 17:00 ET (half day) -> Monday 09:30
    assert calculate_seconds_to_market_open(datetime(2026, 11, 27, 17, 0, tzinfo=et)) > 86400
    # Saturday -> positive
    assert calculate_seconds_to_market_open(datetime(2026, 11, 28, 12, 0, tzinfo=et)) > 0
    # Thanksgiving morning -> next session is Friday 09:30, not "today at 09:30"
    secs = calculate_seconds_to_market_open(datetime(2026, 11, 26, 0, 30, tzinfo=et))
    assert secs == pytest.approx(
        (datetime(2026, 11, 27, 9, 30, tzinfo=et) - datetime(2026, 11, 26, 0, 30, tzinfo=et)).total_seconds()
    )


@pytest.mark.asyncio
async def test_run_daemon_turn_calls_step_and_candle():
    mock_alpaca_data = MagicMock()
    mock_alpaca_trade = MagicMock()
    mock_sb = MagicMock()

    with (
        patch("trading.runner.fetch_active_candle", new=AsyncMock(return_value={"close": 582.5})) as mock_candle,
        patch(
            "trading.runner.execute_intraday_agent_step",
            new=AsyncMock(return_value={"action": "BUY", "conviction": 80, "thought": "Bullish trend"}),
        ) as mock_step,
    ):
        result = await run_daemon_turn(
            alpaca_data_client=mock_alpaca_data,
            alpaca_broker=mock_alpaca_trade,
            sb_client=mock_sb,
            ticker="SPY",
            strata_url="http://primary-workstation:8080/v1",
            cheap_proxy_url="https://llm.clvg.uk/v1",
        )

        assert mock_step.called
        assert mock_candle.called
        assert result["action"] == "BUY"
        assert result["active_candle"]["close"] == 582.5


@pytest.mark.asyncio
async def test_run_agent_loop_publishes_turn_to_broadcaster():
    from trading.runner import _run_agent_loop

    mock_data = MagicMock()
    mock_trade = MagicMock()
    mock_sb = MagicMock()
    mock_broadcaster = MagicMock()

    turn_data = {
        "action": "BUY",
        "conviction": 85,
        "thought": "Strong breakout",
        "marketDirection": "BULLISH",
    }

    async def mock_sleep(_dur):
        raise asyncio.CancelledError()

    with (
        patch("trading.runner.is_market_session_active", return_value=True),
        patch("trading.runner.run_daemon_turn", new=AsyncMock(return_value=turn_data)),
        patch("asyncio.sleep", side_effect=mock_sleep),
        pytest.raises(asyncio.CancelledError),
    ):
        await _run_agent_loop(
            ticker="SPY",
            interval_seconds=300,
            strata_url="http://mock:8080",
            cheap_proxy_url="http://mock:8086",
            continuous_24_7=True,
            data_client=mock_data,
            broker=mock_trade,
            sb_client=mock_sb,
            broadcaster=mock_broadcaster,
        )

    assert mock_broadcaster.publish_agent_turn.called
    assert mock_broadcaster.publish_agent_turn.call_args[0][0]["action"] == "BUY"


def test_create_clients_handles_missing_keys():
    with (
        patch("trading.runner.ALPACA_API_KEY", ""),
        patch("trading.runner.ALPACA_SECRET_KEY", ""),
        # the broker falls back to its own constants when handed no client, so pin both
        patch("execution.alpaca_broker.ALPACA_API_KEY", ""),
        patch("execution.alpaca_broker.ALPACA_SECRET_KEY", ""),
        patch("trading.runner.get_db_client", return_value=MagicMock()),
    ):
        data, broker, sb = _create_clients()
        assert data is None
        assert isinstance(broker, AlpacaBroker)
        assert broker._client is None
        assert sb is not None


def test_create_clients_initializes_when_keys_present():
    with (
        patch("trading.runner.ALPACA_API_KEY", "test_key"),
        patch("trading.runner.ALPACA_SECRET_KEY", "test_secret"),
        patch("trading.runner.get_db_client", return_value=MagicMock()),
        patch("alpaca.data.historical.StockHistoricalDataClient") as mock_data_cls,
        patch("alpaca.trading.client.TradingClient") as mock_trade_cls,
    ):
        data, broker, sb = _create_clients()
        assert mock_data_cls.called
        assert mock_trade_cls.called
        assert mock_trade_cls.call_args[0][:2] == ("test_key", "test_secret")
        # paper=True is the only argument standing between this and live money
        assert mock_trade_cls.call_args.kwargs["paper"] is True
        # the broker receives the client rather than reading its own module constants
        assert broker._client is mock_trade_cls.return_value
        assert sb is not None


def test_create_clients_honours_the_alpaca_kill_switch():
    """ALPACA_ENABLED=False must leave the mirror unauthenticated even with keys present."""
    with (
        patch("trading.runner.ALPACA_API_KEY", "test_key"),
        patch("trading.runner.ALPACA_SECRET_KEY", "test_secret"),
        patch("trading.runner.ALPACA_ENABLED", False),
        patch("execution.alpaca_broker.ALPACA_ENABLED", False),
        patch("trading.runner.get_db_client", return_value=MagicMock()),
        patch("alpaca.data.historical.StockHistoricalDataClient") as mock_data_cls,
        patch("alpaca.trading.client.TradingClient") as mock_trade_cls,
    ):
        data, broker, sb = _create_clients()
        assert mock_data_cls.called, "market data is read-only and stays available"
        assert not mock_trade_cls.called, "the kill switch must stop client construction"
        assert broker._client is None


@pytest.mark.asyncio
async def test_run_loop_executes_turn_when_open():
    mock_data = MagicMock()
    mock_trade = MagicMock()
    mock_sb = MagicMock()

    loop_count = 0

    async def mock_sleep(_duration):
        nonlocal loop_count
        loop_count += 1
        if loop_count >= 2:
            raise asyncio.CancelledError()

    with (
        patch("trading.runner._create_clients", return_value=(mock_data, mock_trade, mock_sb)),
        patch("trading.runner._create_crypto_data_client", return_value=None),
        patch("trading.runner.is_market_session_active", side_effect=[False, True]),
        patch("trading.runner.calculate_seconds_to_market_open", return_value=120.0),
        patch("trading.runner.run_daemon_turn", new=AsyncMock(return_value={"action": "HOLD", "conviction": 50})),
        patch("trading.runner.run_btc_tape_poller_loop", new=AsyncMock()),
        patch("trading.runner.run_btc_agent_loop", new=AsyncMock()),
        patch("trading.runner.run_market_data_loop", new=AsyncMock()),
        patch("trading.runner.run_systematic_hooks_loop", new=AsyncMock()),
        patch("trading.runner.run_qa_worker_loop", new=AsyncMock()),
        patch("trading.runner.run_news_synthesis_worker_loop", new=AsyncMock()),
        patch("trading.runner.run_receipt_loop", new=AsyncMock()),
        patch("trading.runner.run_etoro_mirror_loop", new=AsyncMock()),
        patch("asyncio.sleep", side_effect=mock_sleep),
        pytest.raises(asyncio.CancelledError),
    ):
        await run_loop(ticker="SPY", interval_seconds=10, continuous_24_7=False)


@pytest.mark.asyncio
async def test_run_loop_executes_in_24_7_off_hours_mode():
    mock_data = MagicMock()
    mock_trade = MagicMock()
    mock_sb = MagicMock()

    loop_count = 0

    async def mock_sleep(_duration):
        nonlocal loop_count
        loop_count += 1
        if loop_count >= 1:
            raise asyncio.CancelledError()

    with (
        patch("trading.runner._create_clients", return_value=(mock_data, mock_trade, mock_sb)),
        patch("trading.runner._create_crypto_data_client", return_value=None),
        patch("trading.runner.is_market_session_active", return_value=False),
        patch(
            "trading.runner.run_daemon_turn", new=AsyncMock(return_value={"action": "HOLD", "conviction": 50})
        ) as mock_turn,
        patch("trading.runner.run_btc_tape_poller_loop", new=AsyncMock()),
        patch("trading.runner.run_btc_agent_loop", new=AsyncMock()),
        patch("trading.runner.run_market_data_loop", new=AsyncMock()),
        patch("trading.runner.run_systematic_hooks_loop", new=AsyncMock()),
        patch("trading.runner.run_qa_worker_loop", new=AsyncMock()),
        patch("trading.runner.run_news_synthesis_worker_loop", new=AsyncMock()),
        patch("trading.runner.run_receipt_loop", new=AsyncMock()),
        patch("trading.runner.run_etoro_mirror_loop", new=AsyncMock()),
        patch("asyncio.sleep", side_effect=mock_sleep),
        pytest.raises(asyncio.CancelledError),
    ):
        await run_loop(ticker="SPY", interval_seconds=10, continuous_24_7=True)

        assert mock_turn.called
        # Verify the broker was passed as None during off hours
        call_kwargs = mock_turn.call_args[1]
        assert call_kwargs["alpaca_broker"] is None


@pytest.mark.asyncio
async def test_run_tape_poller_loop_polls_and_publishes():
    from trading.runner import run_tape_poller_loop

    mock_alpaca = MagicMock()
    mock_sb = MagicMock()
    mock_broadcaster = MagicMock()

    sample_bars = [{"time": "2026-10-30T16:00:00Z", "close": 582.0}]

    async def mock_sleep(_dur):
        raise asyncio.CancelledError()

    with (
        patch("trading.runner.is_market_session_active", return_value=True),
        patch("trading.live_intraday_agent.fetch_intraday_bars", new=AsyncMock(return_value=sample_bars)) as mock_bars,
        patch("trading.runner.update_latest_tape_in_db", new=AsyncMock(return_value=True)) as mock_db,
        patch("asyncio.sleep", side_effect=mock_sleep),
        pytest.raises(asyncio.CancelledError),
    ):
        await run_tape_poller_loop(
            alpaca_data_client=mock_alpaca,
            sb_client=mock_sb,
            broadcaster=mock_broadcaster,
            ticker="SPY",
            tape_interval_seconds=10,
        )

        assert mock_bars.called
        assert mock_broadcaster.publish_bars.called
        assert mock_db.called


@pytest.mark.asyncio
async def test_run_qa_worker_loop_processes_queue():
    from trading.runner import run_qa_worker_loop

    mock_sb = MagicMock()

    async def mock_sleep(_dur):
        raise asyncio.CancelledError()

    with (
        patch(
            "trading.qa_loop.process_pending_queue_item",
            new=AsyncMock(return_value={"id": "q-1", "author": "Trader", "message": "Why hold cash?"}),
        ) as mock_qa,
        patch("asyncio.sleep", side_effect=mock_sleep),
        pytest.raises(asyncio.CancelledError),
    ):
        await run_qa_worker_loop(
            sb_client=mock_sb,
            strata_url="http://mock:8080",
            cheap_proxy_url="http://mock:8086",
            interval_seconds=300,
        )

        assert mock_qa.called


def test_main_cli_once():
    with (
        patch.object(sys, "argv", ["runner.py", "--once", "--ticker", "SPY"]),
        patch("trading.runner._create_clients", return_value=(None, None, MagicMock())),
        patch(
            "trading.runner.run_daemon_turn",
            new=AsyncMock(return_value={"action": "BUY", "conviction": 75}),
        ),
    ):
        main()


def test_main_cli_loop():
    with (
        patch.object(sys, "argv", ["runner.py", "--loop", "--interval", "60"]),
        patch("trading.runner.run_loop", new=AsyncMock()) as mock_run_loop,
    ):
        main()
        assert mock_run_loop.called


@pytest.mark.asyncio
async def test_synthesize_recent_news_updates_market_feeling():
    from trading.runner import synthesize_recent_news

    mock_sb = MagicMock()
    mock_news_table = MagicMock()
    wire_rows = [
        {
            "headline": "Jobs Report Beats Expectations with 250k Additions",
            "source": "Alpaca Benzinga",
            "event_timestamp": "2026-11-01T19:30:00Z",
        },
        {
            "headline": "Semiconductor Sector Rallies on Hyperscaler Demand",
            "source": "Polygon Wire",
            "event_timestamp": "2026-11-01T19:40:00Z",
        },
    ]

    def _news_eq(_field, value):
        chain = MagicMock()
        chain.gte.return_value = chain
        chains[str(value)] = chain
        chain.order.return_value.limit.return_value.execute.return_value = MagicMock(
            data=wire_rows if value == "MARKET_MOVING" else []
        )
        return chain

    chains: dict[str, MagicMock] = {}
    mock_news_table.select.return_value.eq.side_effect = _news_eq

    mock_feeling_table = MagicMock()
    mf_chain = mock_feeling_table.select.return_value
    mf_chain.eq.return_value = mf_chain
    mf_chain.order.return_value.limit.return_value.execute.return_value = MagicMock(data=[{"id": "feeling_001"}])
    mock_update_chain = MagicMock()
    mock_feeling_table.update.return_value.eq.return_value = mock_update_chain

    def table_router(table_name):
        if table_name == "intraday_market_news":
            return mock_news_table
        if table_name == "market_feeling":
            return mock_feeling_table
        return MagicMock()

    mock_sb.table.side_effect = table_router

    mock_http = AsyncMock()

    with patch(
        "trading.runner.query_multi_tier_llm",
        new=AsyncMock(return_value="Strong labor data and semiconductor resilience support risk-on momentum."),
    ):
        result = await synthesize_recent_news(
            sb_client=mock_sb,
            http_client=mock_http,
            strata_url="http://mock:8080",
            cheap_proxy_url="http://mock:8086",
        )

        assert result == "Strong labor data and semiconductor resilience support risk-on momentum."
        assert [c.args for c in mock_news_table.select.return_value.eq.call_args_list] == [
            ("jev_choice", "MARKET_MOVING"),
            ("jev_choice", "RESEARCH_CLAIM"),
        ]
        # The claims query is bounded, so a pre-2015 knowledge row cannot be injected into the
        # "recent news" prompt as an unverified claim; the wire query keeps its 15-row limit.
        claim_gte = chains["RESEARCH_CLAIM"].gte.call_args
        assert claim_gte[0][0] == "event_timestamp"
        age = datetime.now(ZoneInfo("America/New_York")) - datetime.fromisoformat(claim_gte[0][1])
        assert 23 * 3600 < age.total_seconds() < 25 * 3600
        chains["MARKET_MOVING"].gte.assert_not_called()
        mock_feeling_table.update.assert_called_with(
            {"news_summary": "Strong labor data and semiconductor resilience support risk-on momentum."}
        )


@pytest.mark.asyncio
async def test_run_news_synthesis_worker_loop_triggers_synthesizer():
    from trading.runner import run_news_synthesis_worker_loop

    mock_sb = MagicMock()

    async def mock_sleep(_dur):
        raise asyncio.CancelledError()

    with (
        patch(
            "trading.runner.synthesize_recent_news",
            new=AsyncMock(return_value="Macro catalysts remain balanced."),
        ) as mock_synth,
        patch("asyncio.sleep", side_effect=mock_sleep),
        pytest.raises(asyncio.CancelledError),
    ):
        await run_news_synthesis_worker_loop(
            sb_client=mock_sb,
            strata_url="http://mock:8080",
            cheap_proxy_url="http://mock:8086",
            interval_seconds=1800,
        )

        assert mock_synth.called


@pytest.mark.asyncio
async def test_qa_loop_records_error_in_broadcaster_health():
    from trading.runner import run_qa_worker_loop
    from trading.tape_stream import TapeBroadcaster

    broadcaster = TapeBroadcaster()

    async def mock_sleep(_dur):
        raise asyncio.CancelledError()

    with (
        patch("trading.qa_loop.process_pending_queue_item", side_effect=RuntimeError("boom")),
        patch("asyncio.sleep", side_effect=mock_sleep),
        pytest.raises(asyncio.CancelledError),
    ):
        await run_qa_worker_loop(
            sb_client=MagicMock(),
            interval_seconds=300,
            broadcaster=broadcaster,
        )

    assert broadcaster.loop_health["qa"]["consecutive_failures"] == 1
    assert broadcaster.loop_health["qa"]["last_error_type"] == "RuntimeError"


def test_daily_session_phase_windows():
    """09:31-09:35 is the entry lane; close-11m..close is the exit lane; nothing else."""
    from trading.runner import _daily_session_phase

    et = ZoneInfo("America/New_York")

    assert _daily_session_phase(datetime(2026, 12, 4, 9, 30, 59, tzinfo=et)) is None
    assert _daily_session_phase(datetime(2026, 12, 4, 9, 31, tzinfo=et)) == "entry"
    assert _daily_session_phase(datetime(2026, 12, 4, 9, 35, 59, tzinfo=et)) == "entry"
    assert _daily_session_phase(datetime(2026, 12, 4, 9, 36, tzinfo=et)) is None
    assert _daily_session_phase(datetime(2026, 12, 4, 11, 0, tzinfo=et)) is None
    assert _daily_session_phase(datetime(2026, 12, 4, 15, 48, 59, tzinfo=et)) is None
    assert _daily_session_phase(datetime(2026, 12, 4, 15, 49, tzinfo=et)) == "exit"
    assert _daily_session_phase(datetime(2026, 12, 4, 16, 0, tzinfo=et)) == "exit"
    assert _daily_session_phase(datetime(2026, 12, 4, 16, 1, tzinfo=et)) is None
    # Holiday: no lane at all.
    assert _daily_session_phase(datetime(2026, 11, 26, 9, 31, tzinfo=et)) is None
    # Half day: the exit lane follows the 13:00 close.
    assert _daily_session_phase(datetime(2026, 12, 24, 12, 57, tzinfo=et)) == "exit"
    assert _daily_session_phase(datetime(2026, 12, 24, 15, 56, tzinfo=et)) is None
