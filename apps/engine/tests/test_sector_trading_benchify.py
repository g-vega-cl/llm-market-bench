"""Tests for real-time sector trading: single-cycle prediction scoping, cash balance updates, and Alpaca paper execution."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from execution.sector_trading import (
    execute_mechanical_sector_entry,
    execute_mechanical_sector_exit,
    execute_system_sector_entry,
    run_sector_trade,
)
from execution.system_portfolios import (
    SYS_SECTOR_UNCORR_20D_OWNER_ID,
)


@pytest.mark.asyncio
async def test_sector_prediction_single_cycle_scoping():
    """Verify that run_sector_trade(entry) only uses predictions from the latest prediction_date."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_chain.select.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.lte.return_value = mock_chain
    mock_chain.order.return_value = mock_chain
    mock_chain.range.return_value = mock_chain
    mock_chain.limit.return_value = mock_chain

    # Mock 3 different dates in the returned sector_predictions
    mock_predictions = [
        {"prediction_date": "2026-09-20", "predicted_sector": "XLK", "predicted_worst_sector": "XLE"},
        {"prediction_date": "2026-09-20", "predicted_sector": "XLE", "predicted_worst_sector": "XLV"},
        {"prediction_date": "2026-09-13", "predicted_sector": "XLF", "predicted_worst_sector": "XLI"},
        {"prediction_date": "2026-09-06", "predicted_sector": "XME", "predicted_worst_sector": "XLU"},
    ]
    mock_chain.execute.return_value = MagicMock(data=mock_predictions, count=len(mock_predictions))
    mock_client.table.return_value = mock_chain

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.market_data.MarketDataManager.get_quotes", new_callable=AsyncMock) as mock_quotes,
        patch("execution.sector_trading.execute_system_sector_entry", new_callable=AsyncMock) as mock_sys_entry,
        patch("execution.sector_trading.execute_mechanical_sector_entry", new_callable=AsyncMock),
    ):
        mock_quote = MagicMock(open=100.0, price=100.0)
        mock_quotes.return_value = {"XLK": mock_quote, "XLE": mock_quote, "XLV": mock_quote}

        await run_sector_trade(action="entry", target_date_str="2026-09-21")

        # execute_system_sector_entry must only receive predictions from 2026-09-20
        assert mock_sys_entry.called
        passed_preds = mock_sys_entry.call_args.kwargs["predictions"]
        dates = {p["prediction_date"] for p in passed_preds}
        assert dates == {"2026-09-20"}
        assert len(passed_preds) == 2


@pytest.mark.asyncio
async def test_sector_live_entry_uses_open_price_field():
    """TickerData exposes open_price; reading a nonexistent open field silently used price."""
    from datetime import date
    from types import SimpleNamespace

    mock_client = MagicMock()
    mock_chain = MagicMock()
    for method in ("select", "eq", "lte", "order", "range", "limit"):
        getattr(mock_chain, method).return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(
        data=[{"prediction_date": date.today().isoformat(), "predicted_sector": "XLF", "predicted_worst_sector": None}]
    )
    mock_client.table.return_value = mock_chain

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.is_us_trading_day", return_value=True),
        patch("execution.market_data.MarketDataManager.get_quotes", new_callable=AsyncMock) as mock_quotes,
        patch("execution.sector_trading.execute_system_sector_entry", new_callable=AsyncMock) as mock_sys_entry,
        patch("execution.sector_trading.execute_mechanical_sector_entry", new_callable=AsyncMock),
        patch("execution.sector_trading.execute_horizon_sector_entries", new_callable=AsyncMock),
    ):
        mock_quotes.return_value = {"XLF": SimpleNamespace(open_price=100.0, price=83.0)}
        await run_sector_trade(action="entry", target_date_str=date.today().isoformat())

    price_map = mock_sys_entry.call_args.kwargs["price_map"]
    assert price_map["XLF"] == 100.0


@pytest.mark.asyncio
async def test_sector_historical_entry_uses_session_bar_not_live_quote():
    """A weekly sector backfill must price from the seeded session bar, not today's quote."""
    from types import SimpleNamespace

    def _query(data):
        chain = MagicMock()
        for method in ("select", "eq", "lte", "order", "range", "limit", "in_", "gte"):
            getattr(chain, method).return_value = chain
        chain.execute.return_value = MagicMock(data=data, count=len(data))
        return chain

    predictions = [{"prediction_date": "2026-09-20", "predicted_sector": "XLF", "predicted_worst_sector": "XLU"}]
    bars = [
        {"ticker": "XLF", "fetched_at": "2026-09-21T13:30:00Z", "open": 100.0, "price": 101.0},
        {"ticker": "XLU", "fetched_at": "2026-09-21T13:30:00Z", "open": 50.0, "price": 51.0},
    ]
    mock_client = MagicMock()

    def _table(name):
        if name == "sector_predictions":
            return _query(predictions)
        if name == "price_history":
            return _query(bars)
        return _query([])

    mock_client.table.side_effect = _table

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.market_data.MarketDataManager.get_quotes", new_callable=AsyncMock) as mock_quotes,
        patch("execution.sector_trading.execute_system_sector_entry", new_callable=AsyncMock) as mock_sys_entry,
        patch("execution.sector_trading.execute_mechanical_sector_entry", new_callable=AsyncMock),
        patch("execution.sector_trading.execute_horizon_sector_entries", new_callable=AsyncMock),
    ):
        mock_quotes.return_value = {
            "XLF": SimpleNamespace(open_price=None, price=83.0),
            "XLU": SimpleNamespace(open_price=None, price=83.0),
        }
        await run_sector_trade(action="entry", target_date_str="2026-09-21")

    price_map = mock_sys_entry.call_args.kwargs["price_map"]
    assert price_map["XLF"] == 100.0
    assert price_map["XLU"] == 50.0


@pytest.mark.asyncio
async def test_mechanical_entry_deducts_cash_and_books_no_mirror_legs():
    """Verify that mechanical entry updates cash_balance and books NO_MIRROR legs.

    The venue receipt is the unattested sweep's job: the lane must not submit its
    own limit order at the open print.
    """
    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_chain.select.return_value = mock_chain
    mock_chain.insert.return_value = mock_chain
    mock_chain.update.return_value = mock_chain
    mock_chain.upsert.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(data=[])
    mock_client.table.return_value = mock_chain

    mock_portfolio = MagicMock()
    mock_portfolio.id = "port-uncorr-123"
    mock_portfolio.cash_balance = 10000.0

    entry_prices = {"XLK": 100.0, "XLV": 50.0}

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
        patch("execution.alpaca_broker.AlpacaBroker.submit_limit_order", new_callable=AsyncMock) as mock_alpaca_order,
    ):
        res = await execute_mechanical_sector_entry(
            owner_id=SYS_SECTOR_UNCORR_20D_OWNER_ID,
            sectors=["XLK", "XLV"],
            week_start_date="2026-09-21",
            price_map=entry_prices,
            dry_run=False,
        )

    assert res["status"] == "success"
    # Budget per sector: 5000. XLK: 49 shares @ ~100.05 = ~4902.45; XLV: 99 shares @ ~50.025 = ~4952.47
    total_spent = sum(t["shares"] * t["entry_price"] for t in res["trades"])
    assert total_spent > 9000.0

    # Verify that portfolio cash_balance was deducted
    update_calls = [call[0][0] for call in mock_chain.update.call_args_list if "cash_balance" in call[0][0]]
    assert len(update_calls) >= 1
    new_cash = update_calls[0]["cash_balance"]
    assert pytest.approx(new_cash, abs=1.0) == 10000.0 - total_spent

    # Both legs are booked NO_MIRROR; no order is submitted from the lane.
    inserted = [call[0][0] for call in mock_chain.insert.call_args_list if "signal" in (call[0][0] if call[0] else {})]
    assert {(row["ticker"], row["signal"], row["alpaca_status"]) for row in inserted} == {
        ("XLK", "BUY", "NO_MIRROR"),
        ("XLV", "BUY", "NO_MIRROR"),
    }
    assert not mock_alpaca_order.called


@pytest.mark.asyncio
async def test_mechanical_exit_credits_cash_and_books_no_mirror_exit():
    """Verify that mechanical exit credits proceeds and books a NO_MIRROR SELL row."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_chain.select.return_value = mock_chain
    mock_chain.insert.return_value = mock_chain
    mock_chain.update.return_value = mock_chain
    mock_chain.delete.return_value = mock_chain
    mock_chain.match.return_value = mock_chain
    mock_chain.order.return_value = mock_chain
    mock_chain.range.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.upsert.return_value = mock_chain

    # Open entries
    mock_open_trades = [
        {
            "id": "t1",
            "portfolio_id": "port-uncorr-123",
            "ticker": "XLK",
            "signal": "BUY",
            "quantity": 50,
            "price": 100.0,
            "total_cost": 5000.0,
            "executed_at": "2026-09-21T13:30:00Z",
            "realized_pnl": None,
        },
    ]
    mock_chain.execute.return_value = MagicMock(data=mock_open_trades, count=len(mock_open_trades))
    mock_client.table.return_value = mock_chain

    # Portfolio cash after entry was 5000.0
    mock_portfolio = MagicMock()
    mock_portfolio.id = "port-uncorr-123"
    mock_portfolio.cash_balance = 5000.0

    exit_prices = {"XLK": 110.0}  # Proceeds: 50 * 109.945 = 5497.25

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
        patch("execution.alpaca_broker.AlpacaBroker.submit_limit_order", new_callable=AsyncMock) as mock_alpaca_order,
    ):
        res = await execute_mechanical_sector_exit(
            owner_id=SYS_SECTOR_UNCORR_20D_OWNER_ID,
            week_end_date="2026-09-25",
            price_map=exit_prices,
            dry_run=False,
        )

    assert res["status"] == "success"
    # Cash must be credited with total proceeds (5000 initial remaining + ~5497.25 proceeds)
    update_calls = [call[0][0] for call in mock_chain.update.call_args_list if "cash_balance" in call[0][0]]
    assert len(update_calls) >= 1
    new_cash = update_calls[0]["cash_balance"]
    assert new_cash > 10000.0

    # The exit is booked NO_MIRROR; the sweep sends the receipt, the lane does not.
    inserted = [call[0][0] for call in mock_chain.insert.call_args_list if "signal" in (call[0][0] if call[0] else {})]
    assert [(row["ticker"], row["signal"], row["alpaca_status"]) for row in inserted] == [("XLK", "SELL", "NO_MIRROR")]
    assert not mock_alpaca_order.called


@pytest.mark.asyncio
async def test_system_sector_entry_deducts_cash_and_books_no_mirror_legs():
    """Verify that consensus sector entry deducts cash for long purchases and books every leg NO_MIRROR."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_chain.select.return_value = mock_chain
    mock_chain.insert.return_value = mock_chain
    mock_chain.update.return_value = mock_chain
    mock_chain.upsert.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(data=[])
    mock_client.table.return_value = mock_chain

    mock_portfolio = MagicMock()
    mock_portfolio.id = "port-ls-123"
    mock_portfolio.cash_balance = 10000.0

    predictions = [
        {"predicted_sector": "XLK", "predicted_worst_sector": "XLE"},
    ]
    price_map = {"XLK": 100.0, "XLE": 50.0}

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
        patch("execution.alpaca_broker.AlpacaBroker.submit_limit_order", new_callable=AsyncMock) as mock_alpaca_order,
    ):
        res = await execute_system_sector_entry(
            week_start_date="2026-09-21",
            predictions=predictions,
            price_map=price_map,
            dry_run=False,
        )

    assert res["status"] == "success"
    # Verify cash deduction for long leg
    update_calls = [call[0][0] for call in mock_chain.update.call_args_list if "cash_balance" in call[0][0]]
    assert len(update_calls) >= 1
    new_cash = update_calls[0]["cash_balance"]
    assert new_cash < 10000.0

    # Both the long and the short are booked NO_MIRROR; the sweep receipts each
    # by side, so the lane submits nothing.
    inserted = [call[0][0] for call in mock_chain.insert.call_args_list if "signal" in (call[0][0] if call[0] else {})]
    assert {(row["ticker"], row["signal"], row["alpaca_status"]) for row in inserted} == {
        ("XLK", "BUY", "NO_MIRROR"),
        ("XLE", "SHORT", "NO_MIRROR"),
    }
    assert not mock_alpaca_order.called


@pytest.mark.asyncio
async def test_evaluate_predictions_zero_backfill():
    """Verify evaluate_predictions scores predictions without triggering retroactive portfolio rebalances."""
    from tasks.evaluate_predictions import run_evaluation

    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_chain.select.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.lte.return_value = mock_chain
    mock_chain.order.return_value = mock_chain
    mock_chain.range.return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(data=[])
    mock_pending = [
        {
            "id": "pred-1",
            "prediction_date": "2026-09-13",
            "target_date": "2026-09-20",
            "timeframe": "7d",
            "predicted_sector": "XLK",
            "predicted_worst_sector": "XLE",
            "predicted_pair": ["XLK", "XLV"],
            "confidence": 80.0,
            "status": "pending",
        }
    ]

    def mock_table_routing(table_name):
        c = MagicMock()
        c.select.return_value = c
        c.eq.return_value = c
        c.lte.return_value = c
        c.order.return_value = c
        c.range.return_value = c
        c.update.return_value = c
        if table_name == "sector_predictions":
            c.execute.return_value = MagicMock(data=mock_pending, count=len(mock_pending))
        else:
            c.execute.return_value = MagicMock(data=[])
        return c

    mock_client.table.side_effect = mock_table_routing

    mock_provider = MagicMock()
    mock_provider.get_history = AsyncMock(
        return_value=[
            {"date": "2026-09-13", "close": 100.0},
            {"date": "2026-09-20", "close": 105.0},
        ]
    )

    with (
        patch("tasks.evaluate_predictions.get_db_client", return_value=mock_client),
        patch("tasks.evaluate_predictions.get_financial_provider", return_value=mock_provider),
    ):
        await run_evaluation()

    # Verify sector_predictions was updated, but trades/portfolios were never touched
    table_names_called = [call[0][0] for call in mock_client.table.call_args_list]
    assert "sector_predictions" in table_names_called
    assert "trades" not in table_names_called
    assert "portfolios" not in table_names_called
    assert "portfolio_positions" not in table_names_called


@pytest.mark.asyncio
async def test_mechanical_exit_books_the_row_before_clearing_the_position():
    """The SELL row must be booked before portfolio_positions is cleared.

    The row is the ledger's record of the exit; clearing the book first loses the
    position with nothing to point at. The lane sends no order — the sweep does.
    """
    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_chain.select.return_value = mock_chain
    mock_chain.update.return_value = mock_chain
    mock_chain.match.return_value = mock_chain
    mock_chain.order.return_value = mock_chain
    mock_chain.range.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.upsert.return_value = mock_chain

    mock_open_trades = [
        {
            "id": "t-1",
            "portfolio_id": "port-123",
            "ticker": "XLK",
            "signal": "BUY",
            "quantity": 10,
            "price": 100.0,
            "total_cost": 1000.0,
            "executed_at": "2026-09-21T13:30:00Z",
            "realized_pnl": None,
        }
    ]
    mock_chain.execute.return_value = MagicMock(data=mock_open_trades, count=len(mock_open_trades))
    mock_client.table.return_value = mock_chain

    mock_portfolio = MagicMock()
    mock_portfolio.id = "port-123"
    mock_portfolio.cash_balance = 5000.0

    inserted: list[dict] = []
    inserted_at_delete: list[list[str | None]] = []

    mock_chain.insert.side_effect = lambda payload: (inserted.append(payload), mock_chain)[1]
    mock_chain.delete.side_effect = lambda: (
        inserted_at_delete.append([row.get("signal") for row in inserted]),
        mock_chain,
    )[1]

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
        patch("execution.alpaca_broker.AlpacaBroker.submit_limit_order", new_callable=AsyncMock) as mock_submit,
    ):
        await execute_mechanical_sector_exit(
            owner_id=SYS_SECTOR_UNCORR_20D_OWNER_ID,
            week_end_date="2026-09-25",
            price_map={"XLK": 110.0},
            dry_run=False,
        )

    assert inserted_at_delete == [["SELL"]], "the SELL row must exist before the position is cleared"
    assert inserted[0]["alpaca_status"] == "NO_MIRROR"
    assert not mock_submit.called


@pytest.mark.asyncio
async def test_system_sector_exit_books_the_row_before_clearing_the_position():
    """Same ordering contract for the consensus exit; no order leaves the lane."""
    from execution.sector_trading import execute_system_sector_exit

    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_chain.select.return_value = mock_chain
    mock_chain.update.return_value = mock_chain
    mock_chain.match.return_value = mock_chain
    mock_chain.order.return_value = mock_chain
    mock_chain.range.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.upsert.return_value = mock_chain

    mock_open_trades = [
        {
            "id": "t-sys-1",
            "portfolio_id": "port-sys-123",
            "ticker": "XLK",
            "signal": "BUY",
            "quantity": 10,
            "price": 100.0,
            "total_cost": 1000.0,
            "executed_at": "2026-09-21T13:30:00Z",
            "realized_pnl": None,
        }
    ]
    mock_chain.execute.return_value = MagicMock(data=mock_open_trades, count=len(mock_open_trades))
    mock_client.table.return_value = mock_chain

    mock_portfolio = MagicMock()
    mock_portfolio.id = "port-sys-123"
    mock_portfolio.cash_balance = 5000.0

    inserted: list[dict] = []
    inserted_at_delete: list[list[str | None]] = []

    mock_chain.insert.side_effect = lambda payload: (inserted.append(payload), mock_chain)[1]
    mock_chain.delete.side_effect = lambda: (
        inserted_at_delete.append([row.get("signal") for row in inserted]),
        mock_chain,
    )[1]

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
        patch("execution.alpaca_broker.AlpacaBroker.submit_limit_order", new_callable=AsyncMock) as mock_submit,
    ):
        await execute_system_sector_exit(
            week_end_date="2026-09-25",
            price_map={"XLK": 110.0},
            dry_run=False,
        )

    assert inserted_at_delete == [["SELL"]]
    assert inserted[0]["alpaca_status"] == "NO_MIRROR"
    assert not mock_submit.called


@pytest.mark.asyncio
async def test_friday_exit_hook_runs_from_daemon_hooks():
    """Verify the Friday 3:30 PM ET sector exit fires from run_systematic_strategy_hooks.

    The hook is invoked by the MiniPC daemon (trading.runner), not by the price update script.
    """
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from scripts.update_prices import run_systematic_strategy_hooks

    friday_330pm = datetime(2026, 9, 25, 15, 30, 0, tzinfo=ZoneInfo("America/New_York"))

    with (
        patch("execution.sector_trading.run_sector_trade", new_callable=AsyncMock) as mock_sector_exit,
        patch("tasks.max_pain_task.run_max_pain_task", new_callable=AsyncMock),
        patch("tasks.pead_drift_task.run_pead_drift_task", new_callable=AsyncMock),
    ):
        await run_systematic_strategy_hooks(friday_330pm)

    assert mock_sector_exit.called
    assert mock_sector_exit.call_args.kwargs["action"] == "exit"


@pytest.mark.asyncio
async def test_friday_exit_hook_in_main_ingest():
    """Verify that main.run_ingest triggers sector exit on Friday at or after 3:00 PM ET."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    import main

    friday_330pm = datetime(2026, 9, 25, 15, 30, 0, tzinfo=ZoneInfo("America/New_York"))

    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_chain.select.return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(data=[])
    mock_client.table.return_value = mock_chain

    with (
        patch("main.get_db_client", return_value=mock_client),
        patch("main.datetime") as mock_dt,
        patch("main._stage_dust_cleanup", new_callable=AsyncMock),
        patch("main._stage_ingest_and_snapshot", new_callable=AsyncMock, return_value=({"test": "data"}, mock_client)),
        patch("main._stage_analysis_and_consensus", new_callable=AsyncMock, return_value=([], [], {}, {})),
        patch("main._stage_decision_processing", new_callable=AsyncMock),
        patch("main._stage_snapshots_and_pca", new_callable=AsyncMock),
        patch("main.analyze_market_feeling", new_callable=AsyncMock, return_value=None),
        patch("execution.sector_trading.run_sector_trade", new_callable=AsyncMock) as mock_sector_exit,
    ):
        mock_dt.now.return_value = friday_330pm
        await main.run_ingest(force=True)

    assert mock_sector_exit.called
    assert mock_sector_exit.call_args.kwargs["action"] == "exit"
