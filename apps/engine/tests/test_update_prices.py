"""
Tests for scripts.update_prices.py script, specifically the benchmark history fetching functionality.
"""

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from scripts.update_prices import (
    BENCHMARK_HISTORY_DAYS,
    BENCHMARK_TICKERS,
    _update_portfolio_metrics,
    capture_open_equity,
    fetch_benchmark_history,
    initialize_with_retry,
    update_prices,
)


class TestAsyncSleepOptimization:
    """Tests to ensure we are using non-blocking asyncio.sleep for retries."""

    @pytest.mark.asyncio
    @patch("scripts.update_prices.asyncio.sleep", new_callable=AsyncMock)
    @patch("scripts.update_prices.is_transient_db_error", return_value=True)
    async def test_initialize_with_retry_uses_async_sleep(self, mock_is_transient, mock_sleep):
        """Should await asyncio.sleep on failure before retrying."""
        from execution.portfolio import Portfolio

        with patch.object(Portfolio, "initialize", new_callable=AsyncMock) as mock_init:
            # First attempt fails, second succeeds
            mock_init.side_effect = [Exception("Transient error"), None]

            portfolio = await initialize_with_retry("test_user")

            assert mock_sleep.call_count == 1
            mock_sleep.assert_called_with(1)  # wait_time = 2 ** (1 - 1) = 1
            assert portfolio.owner_id == "test_user"

    @pytest.mark.asyncio
    @patch("scripts.update_prices.asyncio.sleep", new_callable=AsyncMock)
    @patch("scripts.update_prices.is_transient_db_error", return_value=True)
    async def test_update_prices_fetch_portfolios_uses_async_sleep(self, mock_is_transient, mock_sleep):
        """Should await asyncio.sleep if fetching portfolios fails."""
        mock_morning = datetime(2026, 9, 23, 10, 0, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch("scripts.update_prices.get_db_client") as mock_get_client,
            patch("scripts.update_prices.MarketDataManager") as mock_mdm_cls,
            patch("scripts.update_prices.datetime") as mock_dt,
            patch("execution.sector_trading.run_sector_trade", new_callable=AsyncMock),
            patch("execution.sector_horizon_trading.execute_horizon_sector_exits", new_callable=AsyncMock),
        ):
            mock_dt.now.return_value = mock_morning
            mock_mdm = mock_mdm_cls.return_value
            mock_mdm.is_market_open = AsyncMock(return_value=True)

            mock_client = mock_get_client.return_value
            mock_execute = mock_client.table.return_value.select.return_value.execute

            # First attempt fails, second returns empty data
            mock_execute.side_effect = [Exception("Transient DB error"), AsyncMock(data=[])]

            await update_prices()

            assert mock_sleep.call_count == 1
            mock_sleep.assert_called_with(1)  # wait_time = 2 ** (1 - 1) = 1

    @pytest.mark.asyncio
    async def test_hooks_trigger_friday_afternoon_sector_exit(self):
        """Should invoke run_sector_trade(action='exit') on Friday at or after 3:25 PM ET."""
        from scripts.update_prices import run_systematic_strategy_hooks

        friday_afternoon = datetime(2026, 9, 25, 15, 30, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch("execution.sector_trading.run_sector_trade", new_callable=AsyncMock) as mock_exit,
            patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock),
            patch("tasks.pead_drift_task.run_pead_drift_task", new_callable=AsyncMock),
        ):
            await run_systematic_strategy_hooks(friday_afternoon)

            mock_exit.assert_awaited_once_with(action="exit", dry_run=False)

    @pytest.mark.asyncio
    async def test_hooks_trigger_friday_sector_exit_on_a_half_day(self):
        """A 13:00 close must still exit: the gate is close-35, not a fixed 15:25.

        2026-11-27 was a 13:00 half day. The hooks loop is bounded by the session
        close (+5 min), so a 15:25 gate was unreachable and the cycle stayed open
        into the next Monday's entry.
        """
        from scripts.update_prices import run_systematic_strategy_hooks

        half_day_afternoon = datetime(2026, 11, 27, 12, 30, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch("execution.sector_trading.run_sector_trade", new_callable=AsyncMock) as mock_exit,
            patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock),
            patch("tasks.pead_drift_task.run_pead_drift_task", new_callable=AsyncMock),
            patch("tasks.sentiment_fader_task.run_sentiment_fader_task", new_callable=AsyncMock),
            patch("execution.stock_picks_trading.run_picks_trade", new_callable=AsyncMock),
        ):
            await run_systematic_strategy_hooks(half_day_afternoon)

            mock_exit.assert_awaited_once_with(action="exit", dry_run=False)

    @pytest.mark.asyncio
    async def test_hooks_do_not_exit_before_the_half_day_gate(self):
        """12:24 on a half day is still before the gate: no early exit."""
        from scripts.update_prices import run_systematic_strategy_hooks

        too_early = datetime(2026, 11, 27, 12, 24, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch("execution.sector_trading.run_sector_trade", new_callable=AsyncMock) as mock_exit,
            patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock),
            patch("tasks.pead_drift_task.run_pead_drift_task", new_callable=AsyncMock),
            patch("tasks.sentiment_fader_task.run_sentiment_fader_task", new_callable=AsyncMock),
        ):
            await run_systematic_strategy_hooks(too_early)

            mock_exit.assert_not_awaited()

    def test_sector_exit_deadline_is_calendar_aware(self):
        """15:25 ET normally, 12:25 on a 13:00 half day, and always inside the hooks window."""
        from scripts.update_prices import _sector_exit_deadline

        regular = datetime(2026, 12, 4, 12, 0, 0, tzinfo=ZoneInfo("America/New_York"))
        half_day = datetime(2026, 11, 27, 12, 0, 0, tzinfo=ZoneInfo("America/New_York"))
        assert _sector_exit_deadline(regular).strftime("%H:%M") == "15:25"
        assert _sector_exit_deadline(half_day).strftime("%H:%M") == "12:25"
        # The gate has to be reachable before `_is_hooks_window` closes (close + 5 min).
        assert _sector_exit_deadline(half_day) < datetime(2026, 11, 27, 13, 5, 0, tzinfo=ZoneInfo("America/New_York"))

    @pytest.mark.asyncio
    async def test_hooks_trigger_weekday_afternoon_horizon_exit(self):
        """Should invoke execute_horizon_sector_exits on Mon-Thu at or after 3:25 PM ET."""
        from scripts.update_prices import run_systematic_strategy_hooks

        thursday_afternoon = datetime(2026, 9, 24, 15, 30, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch(
                "execution.sector_horizon_trading.execute_horizon_sector_exits",
                new_callable=AsyncMock,
            ) as mock_horizon_exit,
            patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock),
            patch("tasks.pead_drift_task.run_pead_drift_task", new_callable=AsyncMock),
        ):
            await run_systematic_strategy_hooks(thursday_afternoon)

            mock_horizon_exit.assert_awaited_once_with(today_str="2026-09-24", price_map={})


class TestBenchmarkConstants:
    """Tests that benchmark ticker constants are properly defined."""

    def test_benchmark_tickers_defined(self):
        """Benchmark tickers list should be defined."""
        assert BENCHMARK_TICKERS is not None
        assert len(BENCHMARK_TICKERS) > 0

    def test_benchmark_tickers_are_strings(self):
        """All benchmark tickers should be string ticker symbols."""
        assert all(isinstance(t, str) for t in BENCHMARK_TICKERS)

    def test_benchmark_tickers_uppercase(self):
        """All benchmark tickers should be uppercase."""
        assert all(t.isupper() for t in BENCHMARK_TICKERS)

    def test_expected_benchmark_tickers_present(self):
        """Common benchmark tickers should be present in the list."""
        expected = [
            "SPY",
            "QQQ",
            "GLD",
            "VGK",
            "EWJ",
            "EEM",
            "IWM",
            "DIA",
            "URTH",
            "TLT",
            "TIP",
            "UNG",
            "BTCUSD",
            "EWU",
            "EWC",
            "CPER",
        ]
        for ticker in expected:
            assert ticker in BENCHMARK_TICKERS, f"Expected benchmark {ticker} not found"

    def test_benchmark_history_days_defined(self):
        """Benchmark history days should be defined and positive."""
        assert BENCHMARK_HISTORY_DAYS is not None
        assert BENCHMARK_HISTORY_DAYS > 0
        assert BENCHMARK_HISTORY_DAYS == 90


class TestFetchBenchmarkHistory:
    """Tests for the fetch_benchmark_history function."""

    @pytest.mark.asyncio
    async def test_fetch_benchmark_history_success(self):
        """Should fetch and store history for all benchmark tickers successfully."""
        from core.macro_tracker import MACRO_TICKERS

        macro_tickers = set()
        for _category, items in MACRO_TICKERS.items():
            macro_tickers.update(items.keys())
        expected_tickers = sorted(list(set(BENCHMARK_TICKERS).union(macro_tickers)))

        mock_mdm = MagicMock()
        mock_mdm.client = MagicMock()
        mock_mdm.get_history = AsyncMock(
            return_value=[
                {"price": 450.00, "fetched_at": "2026-04-15"},
                {"price": 448.50, "fetched_at": "2026-04-14"},
                {"price": 447.00, "fetched_at": "2026-04-11"},
            ]
        )

        await fetch_benchmark_history(mock_mdm)

        assert mock_mdm.get_history.call_count == len(expected_tickers)

        for ticker in expected_tickers:
            mock_mdm.get_history.assert_any_call(ticker, days=BENCHMARK_HISTORY_DAYS, force_refresh=True)

    @pytest.mark.asyncio
    async def test_fetch_benchmark_history_partial_failure_continues(self):
        """Should continue fetching other tickers even if one fails."""
        from core.macro_tracker import MACRO_TICKERS

        macro_tickers = set()
        for _category, items in MACRO_TICKERS.items():
            macro_tickers.update(items.keys())
        expected_tickers = sorted(list(set(BENCHMARK_TICKERS).union(macro_tickers)))

        call_count = 0

        async def mock_get_history(ticker, days, force_refresh=False):
            nonlocal call_count
            call_count += 1
            if ticker == "QQQ":
                raise Exception("FMP API error")
            return [{"price": 450.00, "fetched_at": "2026-04-15"}] * 30

        mock_mdm = MagicMock()
        mock_mdm.client = MagicMock()
        mock_mdm.get_history = mock_get_history

        await fetch_benchmark_history(mock_mdm)

        assert call_count == len(expected_tickers)

    @pytest.mark.asyncio
    async def test_fetch_benchmark_history_insufficient_data_warning(self):
        """Should log warning when ticker has insufficient data points."""
        mock_mdm = MagicMock()
        mock_mdm.client = MagicMock()
        mock_mdm.get_history = AsyncMock(
            return_value=[
                {"price": 450.00, "fetched_at": "2026-04-15"},
                {"price": 448.50, "fetched_at": "2026-04-14"},
            ]
        )

        with patch("scripts.update_prices.logger") as mock_logger:
            await fetch_benchmark_history(mock_mdm)
            mock_logger.warning.assert_called()

    @pytest.mark.asyncio
    async def test_fetch_benchmark_history_success_log(self):
        """Should log success message when benchmark data is stored."""
        mock_mdm = MagicMock()
        mock_mdm.client = MagicMock()
        mock_mdm.get_history = AsyncMock(
            return_value=[
                {"price": 450.00, "fetched_at": "2026-04-15"},
            ]
            * 30
        )

        with patch("scripts.update_prices.logger") as mock_logger:
            await fetch_benchmark_history(mock_mdm)
            mock_logger.info.assert_called()


class TestBenchmarkTickerConsistency:
    """Tests to ensure benchmark tickers match the frontend selector."""

    def test_tickers_match_frontend_benchmark_selector(self):
        """BENCHMARK_TICKERS should match the frontend BENCHMARK_OPTIONS ticker list.

        Frontend selector is defined in:
        apps/web/src/features/portfolios/components/BenchmarkSelector.tsx
        """
        frontend_tickers = [
            "SPY",
            "QQQ",
            "URTH",
            "GLD",
            "CPER",
            "UNG",
            "TLT",
            "TIP",
            "BTCUSD",
            "VGK",
            "EWJ",
            "EWU",
            "EWC",
            "EEM",
            "IWM",
            "DIA",
        ]

        assert set(BENCHMARK_TICKERS) == set(frontend_tickers), (
            f"BENCHMARK_TICKERS {BENCHMARK_TICKERS} does not match frontend tickers {frontend_tickers}"
        )


class TestSystematicStrategyHooks:
    """Tests for run_systematic_strategy_hooks in update_prices."""

    @pytest.mark.asyncio
    async def test_hooks_max_pain_entry_and_pead_rebalance_morning(self):
        """Should trigger Max Pain entry and PEAD drift rebalance during morning open."""
        from scripts.update_prices import run_systematic_strategy_hooks

        morning_time = datetime(2026, 10, 6, 10, 0, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock) as mock_max_pain,
            patch("tasks.pead_drift_task.run_pead_drift_task", new_callable=AsyncMock) as mock_pead,
            patch("tasks.sentiment_fader_task.run_sentiment_fader_task", new_callable=AsyncMock) as mock_fader,
            patch("tasks.allocation_books_task.run_allocation_books_task", new_callable=AsyncMock) as mock_alloc,
        ):
            await run_systematic_strategy_hooks(morning_time)
            mock_max_pain.assert_awaited_with(action="entry", dry_run=False)
            mock_pead.assert_awaited_once_with(dry_run=False)
            mock_fader.assert_awaited_once_with(dry_run=False)
            mock_alloc.assert_awaited_once_with(dry_run=False)

    @pytest.mark.asyncio
    async def test_hooks_max_pain_entry_before_1550_deadline(self):
        """Before 15:50 ET the hook keeps evaluating entries, not forced exits."""
        from scripts.update_prices import run_systematic_strategy_hooks

        pre_deadline = datetime(2026, 10, 6, 15, 30, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock) as mock_max_pain,
            patch("execution.sector_horizon_trading.execute_horizon_sector_exits", new_callable=AsyncMock),
            patch("tasks.sentiment_fader_task.run_sentiment_fader_task", new_callable=AsyncMock),
        ):
            await run_systematic_strategy_hooks(pre_deadline)
            mock_max_pain.assert_awaited_with(action="entry", dry_run=False)

    @pytest.mark.asyncio
    async def test_hooks_max_pain_exit_at_1550_deadline(self):
        """At 15:50 ET the hook forces a liquidation pass."""
        from scripts.update_prices import run_systematic_strategy_hooks

        at_deadline = datetime(2026, 10, 6, 15, 50, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock) as mock_max_pain,
            patch("execution.sector_horizon_trading.execute_horizon_sector_exits", new_callable=AsyncMock),
            patch("tasks.sentiment_fader_task.run_sentiment_fader_task", new_callable=AsyncMock),
        ):
            await run_systematic_strategy_hooks(at_deadline)
            mock_max_pain.assert_awaited_with(action="exit", dry_run=False)

    @pytest.mark.asyncio
    async def test_hooks_max_pain_exit_at_half_day_deadline(self):
        """Half days exit at close-10 (12:50 for a 13:00 close)."""
        from scripts.update_prices import run_systematic_strategy_hooks

        half_day = datetime(2026, 11, 27, 12, 50, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock) as mock_max_pain,
            patch("tasks.sentiment_fader_task.run_sentiment_fader_task", new_callable=AsyncMock),
        ):
            await run_systematic_strategy_hooks(half_day)
            mock_max_pain.assert_awaited_with(action="exit", dry_run=False)

    def test_max_pain_exit_deadline_calendar_aware(self):
        """Deadline is 15:50 ET normally and close-10 on early-close days."""
        from scripts.update_prices import _max_pain_exit_deadline

        regular = datetime(2026, 10, 6, 12, 0, 0, tzinfo=ZoneInfo("America/New_York"))
        half_day = datetime(2026, 11, 27, 12, 0, 0, tzinfo=ZoneInfo("America/New_York"))
        assert _max_pain_exit_deadline(regular).strftime("%H:%M") == "15:50"
        assert _max_pain_exit_deadline(half_day).strftime("%H:%M") == "12:50"

    @pytest.mark.asyncio
    async def test_hooks_run_picks_entry_in_morning_window(self):
        """Daily stock pick portfolios open at 09:31-10:00 ET."""
        from scripts.update_prices import run_systematic_strategy_hooks

        entry_time = datetime(2026, 11, 19, 9, 40, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock),
            patch("tasks.pead_drift_task.run_pead_drift_task", new_callable=AsyncMock),
            patch("tasks.sentiment_fader_task.run_sentiment_fader_task", new_callable=AsyncMock),
            patch("execution.stock_picks_trading.run_picks_trade", new_callable=AsyncMock) as mock_picks,
        ):
            await run_systematic_strategy_hooks(entry_time)
            mock_picks.assert_awaited_once_with(action="entry", dry_run=False)

    @pytest.mark.asyncio
    async def test_hooks_run_picks_exit_in_pre_close_window(self):
        """Daily stock pick portfolios close at 15:57-16:00 ET: the exit has to be written
        while the session is still open, or its one-share venue receipt never fills."""
        from scripts.update_prices import run_systematic_strategy_hooks

        exit_time = datetime(2026, 11, 19, 15, 58, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock),
            patch("execution.sector_horizon_trading.execute_horizon_sector_exits", new_callable=AsyncMock),
            patch("execution.stock_picks_trading.run_picks_trade", new_callable=AsyncMock) as mock_picks,
        ):
            await run_systematic_strategy_hooks(exit_time)
            mock_picks.assert_awaited_once_with(action="exit", dry_run=False)

    @pytest.mark.asyncio
    async def test_hooks_do_not_close_picks_after_the_bell(self):
        """A 16:02 exit parks a receipt the session-gated sweep can never attest."""
        from scripts.update_prices import run_systematic_strategy_hooks

        after_bell = datetime(2026, 11, 19, 16, 2, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock),
            patch("execution.sector_horizon_trading.execute_horizon_sector_exits", new_callable=AsyncMock),
            patch("execution.stock_picks_trading.run_picks_trade", new_callable=AsyncMock) as mock_picks,
        ):
            await run_systematic_strategy_hooks(after_bell)
            mock_picks.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_hooks_skip_picks_outside_windows(self):
        """Mid-session and after-cutoff ticks never touch the picks portfolios."""
        from scripts.update_prices import run_systematic_strategy_hooks

        mid_session = datetime(2026, 11, 19, 12, 30, 0, tzinfo=ZoneInfo("America/New_York"))
        late_morning = datetime(2026, 11, 19, 10, 5, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock),
            patch("tasks.pead_drift_task.run_pead_drift_task", new_callable=AsyncMock),
            patch("tasks.sentiment_fader_task.run_sentiment_fader_task", new_callable=AsyncMock),
            patch("execution.stock_picks_trading.run_picks_trade", new_callable=AsyncMock) as mock_picks,
        ):
            await run_systematic_strategy_hooks(mid_session)
            await run_systematic_strategy_hooks(late_morning)
            mock_picks.assert_not_awaited()


class TestPicksShortBook:
    """The marks loop must mark open SHORT legs of sys-picks-* portfolios."""

    @pytest.mark.asyncio
    async def test_collect_portfolios_includes_picks_shorts(self):
        from scripts.update_prices import _collect_portfolios_and_tickers

        class _Port:
            def __init__(self, owner, pid):
                self.owner_id = owner
                self.id = pid
                self.positions = {}

        async def _fake_init(owner):
            return _Port(owner, "pf-picks")

        client = MagicMock()
        rows = [{"ticker": "GLD", "price": 371.0, "quantity": 16}]

        def _table(name):
            table = MagicMock()
            if name == "trades":
                table.select.return_value.eq.return_value.eq.return_value.is_.return_value.execute.return_value.data = (
                    rows
                )
            return table

        client.table.side_effect = _table

        with patch("scripts.update_prices.initialize_with_retry", side_effect=_fake_init):
            portfolios, tickers, shorts = await _collect_portfolios_and_tickers(["sys-picks-consensus"], client)

        assert [p.owner_id for p in portfolios] == ["sys-picks-consensus"]
        assert "GLD" in tickers
        assert shorts["pf-picks"] == rows


@pytest.mark.asyncio
async def test_capture_open_equity_skips_when_active_rows_are_captured():
    from execution.picks_fakes import FakeSupabase

    today = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    store = FakeSupabase(
        {
            "portfolios": [
                {"id": "p1", "owner_id": "gpt-luna"},
                {"id": "p2", "owner_id": "gpt-5.6-luna"},  # archived
                {"id": "p3", "owner_id": "sys-daily-spy-openai"},  # unapproved
            ],
            "portfolio_performance": [
                {"portfolio_id": "p1", "date": today, "open_equity": 10000.0},
                {"portfolio_id": "p2", "date": today, "open_equity": None},
                {"portfolio_id": "p3", "date": today, "open_equity": None},
            ],
        }
    )
    with patch("scripts.update_prices.refresh_portfolio_marks", new_callable=AsyncMock) as marks:
        assert await capture_open_equity(store, MagicMock()) == 0

    marks.assert_not_awaited()


@pytest.mark.asyncio
async def test_capture_open_equity_refreshes_while_an_active_row_is_missing():
    from execution.picks_fakes import FakeSupabase

    today = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    store = FakeSupabase(
        {
            "portfolios": [
                {"id": "p1", "owner_id": "gpt-luna"},
                {"id": "p2", "owner_id": "deepseek-flash"},
            ],
            "portfolio_performance": [
                {"portfolio_id": "p1", "date": today, "open_equity": 10000.0},
                {"portfolio_id": "p2", "date": today, "open_equity": None},
            ],
        }
    )
    mdm = MagicMock()
    with patch("scripts.update_prices.refresh_portfolio_marks", new_callable=AsyncMock, return_value=2) as marks:
        assert await capture_open_equity(store, mdm) == 2

    marks.assert_awaited_once_with(store, mdm, capture_open=True)


@pytest.mark.asyncio
async def test_update_portfolio_metrics_captures_open_equity_only_when_asked():
    p = MagicMock()
    p.owner_id = "gpt-luna"
    p.id = "p1"
    p.calculate_reg_t_metrics = MagicMock()
    p.save_metrics = AsyncMock()
    p.record_performance_snapshot = AsyncMock()
    p.record_open_equity_snapshot = AsyncMock()

    assert await _update_portfolio_metrics([p], {"SPY": 1.0}, {}) == 1
    p.record_open_equity_snapshot.assert_not_awaited()

    assert await _update_portfolio_metrics([p], {"SPY": 1.0}, {}, capture_open=True) == 1
    p.record_open_equity_snapshot.assert_awaited_once()


@pytest.mark.asyncio
async def test_capture_open_equity_returns_zero_without_active_portfolios():
    from execution.picks_fakes import FakeSupabase

    store = FakeSupabase({"portfolios": [{"id": "p1", "owner_id": "gpt-5.6-luna"}]})
    with patch("scripts.update_prices.refresh_portfolio_marks", new_callable=AsyncMock) as marks:
        assert await capture_open_equity(store, MagicMock()) == 0

    marks.assert_not_awaited()
