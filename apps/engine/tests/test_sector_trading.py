"""Tests for live weekly sector portfolio trade execution and position lifecycle."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from execution.sector_ledger import exit_leg_id, leg_id
from execution.sector_trading import (
    execute_mechanical_sector_entry,
    execute_mechanical_sector_exit,
    execute_system_sector_entry,
    execute_system_sector_exit,
    run_sector_trade,
)
from execution.system_portfolios import (
    SYS_SECTOR_UNCORR_20D_OWNER_ID,
)


@pytest.mark.asyncio
async def test_execute_system_sector_entry_creates_trades_and_positions():
    """Verify that live sector entry logs BUY/SHORT trades and creates long positions."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_chain.select.return_value = mock_chain
    mock_chain.insert.return_value = mock_chain
    mock_chain.update.return_value = mock_chain
    mock_chain.delete.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.order.return_value = mock_chain
    mock_chain.range.return_value = mock_chain
    mock_chain.in_.return_value = mock_chain
    mock_chain.gte.return_value = mock_chain
    mock_chain.lte.return_value = mock_chain
    mock_chain.upsert.return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(data=[])

    def mock_table(table_name):
        return mock_chain

    mock_client.table.side_effect = mock_table

    mock_portfolio = MagicMock()
    mock_portfolio.id = "port-sector-ls-123"
    mock_portfolio.cash_balance = 10000.0

    predictions = [
        {"predicted_sector": "XLK", "predicted_worst_sector": "XLE"},
    ]
    price_map = {
        "XLK": 100.0,
        "XLE": 50.0,
    }

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
    ):
        res = await execute_system_sector_entry(
            week_start_date="2026-09-14",
            predictions=predictions,
            price_map=price_map,
            now=datetime(2026, 9, 14, 13, 35, 20, tzinfo=UTC),
        )

    assert res["status"] == "success"
    assert res["long_sectors"] == ["XLK"]
    assert res["short_sectors"] == ["XLE"]

    # Verify trades inserted: 1 BUY and 1 SHORT
    inserted_trades = [call[0][0] for call in mock_chain.insert.call_args_list if "signal" in call[0][0]]
    assert len(inserted_trades) == 2
    signals = {t["signal"]: t for t in inserted_trades}
    assert "BUY" in signals
    assert "SHORT" in signals
    assert signals["BUY"]["ticker"] == "XLK"
    # Every leg is stamped NO_MIRROR: the unattested sweep owns the venue receipt.
    assert signals["BUY"]["alpaca_status"] == "NO_MIRROR"
    assert signals["SHORT"]["alpaca_status"] == "NO_MIRROR"
    # The stamp is the instant the cycle decided, not a fixed UTC session hour.
    assert signals["BUY"]["executed_at"] == "2026-09-14T13:35:20+00:00"
    assert signals["SHORT"]["executed_at"] == "2026-09-14T13:35:20+00:00"
    # The row id is the idempotency claim for exactly this leg.
    assert signals["BUY"]["id"] == leg_id("port-sector-ls-123", "2026-09-14", "XLK", "BUY")
    assert signals["SHORT"]["id"] == leg_id("port-sector-ls-123", "2026-09-14", "XLE", "SHORT")

    # Verify long position upserted in portfolio_positions
    upserted_positions = [call[0][0] for call in mock_chain.upsert.call_args_list if "average_cost_basis" in call[0][0]]
    assert len(upserted_positions) >= 1
    assert upserted_positions[0]["ticker"] == "XLK"
    assert upserted_positions[0]["quantity"] > 0


@pytest.mark.asyncio
async def test_execute_mechanical_sector_entry_and_exit_lifecycle():
    """Verify that mechanical sector portfolio entries create positions and exits clear them with realized PnL."""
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
    mock_chain.in_.return_value = mock_chain
    mock_chain.gte.return_value = mock_chain
    mock_chain.lte.return_value = mock_chain
    mock_chain.upsert.return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(data=[])

    mock_client.table.return_value = mock_chain

    mock_portfolio = MagicMock()
    mock_portfolio.id = "port-uncorr-20d-123"
    mock_portfolio.cash_balance = 10000.0

    entry_prices = {"XLK": 100.0, "XLV": 50.0}

    # 1. Entry
    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
    ):
        res_entry = await execute_mechanical_sector_entry(
            owner_id=SYS_SECTOR_UNCORR_20D_OWNER_ID,
            sectors=["XLK", "XLV"],
            week_start_date="2026-09-14",
            price_map=entry_prices,
        )

    assert res_entry["status"] == "success"
    assert res_entry["sectors"] == ["XLK", "XLV"]

    # 2. Exit
    exit_prices = {"XLK": 110.0, "XLV": 55.0}  # Both gained 10%
    mock_open_trades = [
        {
            "id": "t1",
            "portfolio_id": "port-uncorr-20d-123",
            "ticker": "XLK",
            "signal": "BUY",
            "quantity": 50,
            "price": 100.05,
            "total_cost": 5002.5,
            "executed_at": "2026-09-14T13:30:00Z",
            "realized_pnl": None,
        },
        {
            "id": "t2",
            "portfolio_id": "port-uncorr-20d-123",
            "ticker": "XLV",
            "signal": "BUY",
            "quantity": 100,
            "price": 50.025,
            "total_cost": 5002.5,
            "executed_at": "2026-09-14T13:30:00Z",
            "realized_pnl": None,
        },
    ]

    mock_chain.execute.return_value = MagicMock(data=mock_open_trades, count=len(mock_open_trades))

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
    ):
        res_exit = await execute_mechanical_sector_exit(
            owner_id=SYS_SECTOR_UNCORR_20D_OWNER_ID,
            week_end_date="2026-09-18",
            price_map=exit_prices,
        )

    assert res_exit["status"] == "success"
    assert res_exit["total_realized_pnl"] > 0
    assert mock_chain.delete.called


@pytest.mark.asyncio
async def test_execute_system_sector_exit_consensus():
    """Verify that consensus sector portfolio exit handles both SELL for longs and COVER for shorts."""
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

    mock_client.table.return_value = mock_chain

    mock_portfolio = MagicMock()
    mock_portfolio.id = "port-sector-ls-123"
    mock_portfolio.cash_balance = 10000.0

    mock_open_trades = [
        {
            "id": "t1",
            "portfolio_id": "port-sector-ls-123",
            "ticker": "XLK",
            "signal": "BUY",
            "quantity": 50,
            "price": 100.05,
            "total_cost": 5002.5,
            "executed_at": "2026-09-14T13:30:00Z",
            "realized_pnl": None,
        },
        {
            "id": "t2",
            "portfolio_id": "port-sector-ls-123",
            "ticker": "XLE",
            "signal": "SHORT",
            "quantity": 100,
            "price": 50.00,
            "total_cost": 5000.0,
            "executed_at": "2026-09-14T13:30:00Z",
            "realized_pnl": None,
        },
    ]
    mock_chain.execute.return_value = MagicMock(data=mock_open_trades, count=len(mock_open_trades))

    exit_prices = {"XLK": 110.0, "XLE": 45.0}  # Long gained, Short dropped (both profitable)

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
    ):
        res_exit = await execute_system_sector_exit(
            week_end_date="2026-09-18",
            price_map=exit_prices,
            now=datetime(2026, 9, 18, 19, 27, 13, tzinfo=UTC),
        )

    assert res_exit["status"] == "success"
    assert res_exit["total_realized_pnl"] > 0
    # Both trades should be profitable
    assert len(res_exit["trades"]) == 2
    sides = {t["side"]: t for t in res_exit["trades"]}
    assert "SELL" in sides
    assert "COVER" in sides
    assert sides["SELL"]["pnl"] > 0
    assert sides["COVER"]["pnl"] > 0

    inserted = [call[0][0] for call in mock_chain.insert.call_args_list if "signal" in (call[0][0] if call[0] else {})]
    exits = {row["ticker"]: row for row in inserted}
    assert exits["XLK"]["executed_at"] == "2026-09-18T19:27:13+00:00"
    assert exits["XLK"]["alpaca_status"] == "NO_MIRROR"
    assert exits["XLE"]["alpaca_status"] == "NO_MIRROR"
    assert exits["XLK"]["id"] == exit_leg_id("port-sector-ls-123", "t1")


@pytest.mark.asyncio
async def test_a_legacy_exit_row_still_closes_its_ticker_for_the_cycle():
    """An exit stamped with the old 20:00:00Z literal must not be repeated."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    for method in ("select", "insert", "update", "delete", "match", "order", "range", "eq", "upsert"):
        getattr(mock_chain, method).return_value = mock_chain
    mock_client.table.return_value = mock_chain
    mock_portfolio = MagicMock(id="port-sector-ls-123", cash_balance=10000.0)

    mock_chain.execute.return_value = MagicMock(
        data=[
            {
                "id": "t1",
                "ticker": "XLK",
                "signal": "BUY",
                "quantity": 50,
                "price": 100.0,
                "executed_at": "2026-09-14T13:30:00Z",
                "realized_pnl": None,
            },
            {
                "id": "x1",
                "ticker": "XLK",
                "signal": "SELL",
                "quantity": 50,
                "price": 105.0,
                "executed_at": "2026-09-18T20:00:00Z",
                "realized_pnl": 250.0,
            },
        ]
    )

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
    ):
        res = await execute_system_sector_exit(week_end_date="2026-09-18", price_map={"XLK": 105.0})

    assert res["status"] == "skipped"
    assert "No open positions" in res["reason"]


@pytest.mark.asyncio
async def test_two_open_entries_for_one_ticker_each_get_their_own_exit():
    """A stranded leg plus the next cycle's entry must both close, not collide.

    Keying the exit on (day, ticker, signal) raised a duplicate-key abort on the
    second row, which lost the cash credit and every remaining leg.
    """
    mock_client = MagicMock()
    mock_chain = MagicMock()
    for method in ("select", "insert", "update", "delete", "match", "order", "range", "eq", "upsert"):
        getattr(mock_chain, method).return_value = mock_chain
    mock_client.table.return_value = mock_chain
    mock_portfolio = MagicMock(id="port-1", cash_balance=5000.0)

    mock_chain.execute.return_value = MagicMock(
        data=[
            {
                "id": "e1",
                "ticker": "XLK",
                "signal": "BUY",
                "quantity": 10,
                "price": 100.0,
                "executed_at": "2026-12-07T14:31:00Z",
                "realized_pnl": None,
            },
            {
                "id": "e2",
                "ticker": "XLK",
                "signal": "BUY",
                "quantity": 5,
                "price": 101.0,
                "executed_at": "2026-12-14T14:31:00Z",
                "realized_pnl": None,
            },
        ]
    )

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
    ):
        res = await execute_system_sector_exit(week_end_date="2026-12-18", price_map={"XLK": 110.0})

    assert res["status"] == "success"
    assert len(res["trades"]) == 2
    exits = [call[0][0] for call in mock_chain.insert.call_args_list if "signal" in (call[0][0] if call[0] else {})]
    assert len(exits) == 2
    assert {row["id"] for row in exits} == {exit_leg_id("port-1", "e1"), exit_leg_id("port-1", "e2")}


@pytest.mark.asyncio
async def test_a_failed_entry_stamp_is_repaired_from_its_exit_row():
    """An exit row that landed but whose entry UPDATE raised must not leave it open forever."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    for method in ("select", "insert", "update", "delete", "match", "order", "range", "eq", "upsert"):
        getattr(mock_chain, method).return_value = mock_chain
    mock_client.table.return_value = mock_chain
    mock_portfolio = MagicMock(id="port-1", cash_balance=5000.0)

    mock_chain.execute.return_value = MagicMock(
        data=[
            {
                "id": "e1",
                "ticker": "XLK",
                "signal": "BUY",
                "quantity": 10,
                "price": 100.0,
                "executed_at": "2026-12-07T14:31:00Z",
                "realized_pnl": None,
            },
            {
                "id": exit_leg_id("port-1", "e1"),
                "ticker": "XLK",
                "signal": "SELL",
                "quantity": 10,
                "price": 109.55,
                "executed_at": "2026-12-11T20:27:00Z",
                "realized_pnl": 95.5,
                "realized_pnl_pct": 9.55,
            },
        ]
    )

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
    ):
        res = await execute_system_sector_exit(week_end_date="2026-12-11", price_map={"XLK": 110.0})

    assert res["status"] == "skipped"
    repairs = [
        call[0][0] for call in mock_chain.update.call_args_list if "realized_pnl" in (call[0][0] if call[0] else {})
    ]
    assert repairs and repairs[0]["realized_pnl"] == 95.5
    assert repairs[0]["realized_pnl_pct"] == 9.55


@pytest.mark.asyncio
async def test_an_unsizable_leg_does_not_keep_the_cycle_open_or_redebit_it():
    """A planned ticker that sizes to 0 shares is never booked, so the guard must
    judge only the legs the sizing can write — otherwise every rerun re-debits."""
    mock_port = MagicMock(id="p1", cash_balance=5000.0)

    def _client(rows):
        client = MagicMock()
        chain = MagicMock()
        for method in ("select", "insert", "upsert", "update", "eq", "in_", "gte", "lt", "range"):
            getattr(chain, method).return_value = chain
        chain.execute.return_value = MagicMock(data=rows, count=len(rows))
        client.table.return_value = chain
        return client, chain

    price_map = {"XLK": 100.0, "XLB": 20_000.0}

    first, chain_first = _client([])
    with (
        patch("execution.sector_trading.get_db_client", return_value=first),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_port),
    ):
        res_first = await execute_mechanical_sector_entry(
            owner_id=SYS_SECTOR_UNCORR_20D_OWNER_ID,
            sectors=["XLK", "XLB"],
            week_start_date="2026-12-07",
            price_map=price_map,
        )

    assert res_first["status"] == "success"
    assert [(t["ticker"], t["shares"]) for t in res_first["trades"]] == [("XLK", 24)]
    assert any("cash_balance" in (call[0][0] if call[0] else {}) for call in chain_first.update.call_args_list)

    second, chain_second = _client([{"ticker": "XLK", "signal": "BUY", "total_cost": 2401.2}])
    with (
        patch("execution.sector_trading.get_db_client", return_value=second),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_port),
    ):
        res_second = await execute_mechanical_sector_entry(
            owner_id=SYS_SECTOR_UNCORR_20D_OWNER_ID,
            sectors=["XLK", "XLB"],
            week_start_date="2026-12-07",
            price_map=price_map,
        )

    assert res_second["status"] == "skipped"
    assert not chain_second.insert.called
    assert not [
        call for call in chain_second.update.call_args_list if "cash_balance" in (call[0][0] if call[0] else {})
    ]


@pytest.mark.asyncio
async def test_an_empty_price_map_skips_without_touching_cash():
    """A provider outage returns a partial/empty map; that is not a trade cycle."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    for method in ("select", "insert", "upsert", "update", "eq", "in_", "gte", "lt", "range"):
        getattr(mock_chain, method).return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(data=[])
    mock_client.table.return_value = mock_chain
    mock_port = MagicMock(id="p1", cash_balance=10000.0)

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_port),
    ):
        res = await execute_system_sector_entry(
            week_start_date="2026-12-07",
            predictions=[{"predicted_sector": "XLK", "predicted_worst_sector": "XLE"}],
            price_map={},
        )

    assert res["status"] == "skipped"
    assert res["reason"] == "No sized legs"
    assert not mock_chain.insert.called
    assert not [call for call in mock_chain.update.call_args_list if "cash_balance" in (call[0][0] if call[0] else {})]


@pytest.mark.asyncio
async def test_a_rerun_that_adds_a_long_leg_charges_only_that_leg():
    """A completed earlier run already paid for what it booked; the rerun must not re-charge it."""
    mock_port = MagicMock(id="p1", cash_balance=2598.8)

    client = MagicMock()
    chain = MagicMock()
    for method in ("select", "insert", "upsert", "update", "eq", "in_", "gte", "lt", "range"):
        getattr(chain, method).return_value = chain
    chain.execute.return_value = MagicMock(data=[{"ticker": "XLK", "signal": "BUY"}])
    client.table.return_value = chain

    with (
        patch("execution.sector_trading.get_db_client", return_value=client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_port),
    ):
        res = await execute_mechanical_sector_entry(
            owner_id=SYS_SECTOR_UNCORR_20D_OWNER_ID,
            sectors=["XLK", "XLV"],
            week_start_date="2026-12-07",
            price_map={"XLK": 100.0, "XLV": 50.0},
        )

    assert res["status"] == "success"
    assert [t["ticker"] for t in res["trades"]] == ["XLV"]
    cash_updates = [
        call[0][0] for call in chain.update.call_args_list if "cash_balance" in (call[0][0] if call[0] else {})
    ]
    assert cash_updates[0]["cash_balance"] == pytest.approx(2598.8 - 25 * 50.025)


@pytest.mark.asyncio
async def test_run_sector_trade_orchestrator():
    """Verify high-level orchestration of run_sector_trade for entry and exit actions."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_chain.select.return_value = mock_chain
    mock_chain.order.return_value = mock_chain
    mock_chain.range.return_value = mock_chain
    mock_chain.limit.return_value = mock_chain
    mock_chain.lte.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain

    # Mock predictions
    mock_preds = [{"predicted_sector": "XLK", "predicted_worst_sector": "XLE"}]
    # Mock correlation run
    mock_corr_run = [{"id": "run-1", "tickers": ["XLK", "XLE", "XLV"]}]
    # Mock correlation data
    mock_corr_data = [
        {"ticker_a": "XLK", "ticker_b": "XLV", "pearson_corr": 0.1, "returns_a_7d": 2.0, "returns_b_7d": 1.0}
    ]

    def mock_table_routing(table_name):
        c = MagicMock()
        c.select.return_value = c
        c.order.return_value = c
        c.range.return_value = c
        c.limit.return_value = c
        c.lte.return_value = c
        c.eq.return_value = c
        if table_name == "sector_predictions":
            c.execute.return_value = MagicMock(data=mock_preds, count=len(mock_preds))
        elif table_name == "correlation_runs":
            c.execute.return_value = MagicMock(data=mock_corr_run, count=len(mock_corr_run))
        elif table_name == "correlation_data":
            c.execute.return_value = MagicMock(data=mock_corr_data, count=len(mock_corr_data))
        else:
            c.execute.return_value = MagicMock(data=[])
        return c

    mock_client.table.side_effect = mock_table_routing

    mock_mdm = MagicMock()
    quote_mock = MagicMock()
    quote_mock.price = 100.0
    quote_mock.open = 99.5
    mock_mdm.get_quotes = AsyncMock(return_value={"XLK": quote_mock, "XLE": quote_mock, "XLV": quote_mock})

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.market_data.MarketDataManager", return_value=mock_mdm),
        patch("execution.sector_trading.execute_system_sector_entry", new_callable=AsyncMock) as mock_sys_entry,
        patch("execution.sector_trading.execute_mechanical_sector_entry", new_callable=AsyncMock) as mock_mech_entry,
        patch(
            "execution.sector_trading.execute_horizon_sector_entries",
            new_callable=AsyncMock,
            return_value={"sys-sector-ls-30d": {"status": "success"}},
        ),
    ):
        mock_sys_entry.return_value = {"status": "success"}
        mock_mech_entry.return_value = {"status": "success"}

        res = await run_sector_trade(action="entry", target_date_str="2026-09-14")

    assert res["status"] == "success"
    assert res["action"] == "entry"
    assert mock_sys_entry.called
    assert mock_mech_entry.called


@pytest.mark.asyncio
async def test_execute_system_sector_entry_idempotency():
    """Verify that a fully booked cycle skips re-entry."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    for method in ("select", "eq", "in_", "gte", "lt", "range"):
        getattr(mock_chain, method).return_value = mock_chain
    # Both legs of the cycle are already in the ledger for this session day.
    mock_chain.execute.return_value = MagicMock(
        data=[
            {"ticker": "XLK", "signal": "BUY"},
            {"ticker": "XLE", "signal": "SHORT"},
        ]
    )
    mock_client.table.return_value = mock_chain

    mock_port = MagicMock(id="port-123", cash_balance=10000.0)

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_port),
    ):
        res = await execute_system_sector_entry(
            week_start_date="2026-09-14",
            predictions=[{"predicted_sector": "XLK", "predicted_worst_sector": "XLE"}],
            price_map={"XLK": 100.0, "XLE": 50.0},
        )

    assert res["status"] == "skipped"
    assert "Already entered" in res["reason"]
    assert not [call for call in mock_chain.insert.call_args_list if "signal" in (call[0][0] if call[0] else {})]


@pytest.mark.asyncio
async def test_a_partially_booked_cycle_enters_only_the_missing_leg():
    """A crash after one leg must not strand the rest of the cycle.

    The old guard skipped the whole cycle when *any* row existed at the stamp,
    so an interrupted entry was never completed.
    """
    mock_client = MagicMock()
    mock_chain = MagicMock()
    for method in ("select", "eq", "in_", "gte", "lt", "insert", "upsert", "update", "range"):
        getattr(mock_chain, method).return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(data=[{"ticker": "XLK", "signal": "BUY", "total_cost": 4902.45}])
    mock_client.table.return_value = mock_chain

    mock_port = MagicMock(id="port-123", cash_balance=10000.0)

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_port),
    ):
        res = await execute_system_sector_entry(
            week_start_date="2026-09-14",
            predictions=[{"predicted_sector": "XLK", "predicted_worst_sector": "XLE"}],
            price_map={"XLK": 100.0, "XLE": 50.0},
        )

    assert res["status"] == "success"
    inserted = [call[0][0] for call in mock_chain.insert.call_args_list if "signal" in (call[0][0] if call[0] else {})]
    assert [(t["ticker"], t["signal"]) for t in inserted] == [("XLE", "SHORT")]
    # Only rows this run writes move cash: the XLK long was paid by the run that
    # booked it, and the short costs nothing, so the debit here is zero.
    cash_updates = [call[0][0] for call in mock_chain.update.call_args_list if "cash_balance" in call[0][0]]
    assert len(cash_updates) == 1
    assert cash_updates[0]["cash_balance"] == pytest.approx(10000.0)


@pytest.mark.asyncio
async def test_execute_mechanical_sector_entry_idempotency():
    """Verify that a fully booked mechanical cycle skips re-entry."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    for method in ("select", "eq", "in_", "gte", "lt", "range"):
        getattr(mock_chain, method).return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(
        data=[{"ticker": "XLK", "signal": "BUY"}, {"ticker": "XLV", "signal": "BUY"}]
    )
    mock_client.table.return_value = mock_chain

    mock_port = MagicMock(id="port-mech-123", cash_balance=10000.0)

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_port),
    ):
        res = await execute_mechanical_sector_entry(
            owner_id=SYS_SECTOR_UNCORR_20D_OWNER_ID,
            sectors=["XLK", "XLV"],
            week_start_date="2026-09-14",
            price_map={"XLK": 100.0, "XLV": 50.0},
        )

    assert res["status"] == "skipped"
    assert "Already entered" in res["reason"]


@pytest.mark.asyncio
async def test_execute_sector_entry_before_start_date():
    """Verify that windows before SYS_SECTOR_START_DATE (2026-08-17) are cleanly skipped."""
    res = await execute_system_sector_entry(
        week_start_date="2026-08-01",
        predictions=[{"predicted_sector": "XLK"}],
        price_map={"XLK": 100.0},
    )
    assert res["status"] == "skipped"
    assert "Before start date" in res["reason"]


@pytest.mark.asyncio
async def test_execute_system_sector_exit_dry_run():
    """Verify that dry_run skips DB deletions and insertions during exit."""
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

    mock_client.table.return_value = mock_chain
    mock_portfolio = MagicMock(id="port-sector-ls-123", cash_balance=10000.0)

    mock_open_trades = [
        {
            "id": "t1",
            "portfolio_id": "port-sector-ls-123",
            "ticker": "XLK",
            "signal": "BUY",
            "quantity": 50,
            "price": 100.0,
            "total_cost": 5000.0,
            "executed_at": "2026-09-14T13:30:00Z",
            "realized_pnl": None,
        },
    ]
    mock_chain.execute.return_value = MagicMock(data=mock_open_trades, count=len(mock_open_trades))

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
    ):
        res = await execute_system_sector_exit(
            week_end_date="2026-09-18",
            price_map={"XLK": 105.0},
            dry_run=True,
        )

    assert res["status"] == "success"
    assert res["dry_run"] is True
    assert not mock_chain.insert.called
    assert not mock_chain.delete.called
    assert not mock_chain.update.called


@pytest.mark.asyncio
async def test_run_sector_trade_status():
    """Verify that action='status' queries all 5 portfolios and returns summary without trading."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    mock_chain.select.return_value = mock_chain
    mock_chain.eq.return_value = mock_chain
    mock_chain.is_.return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(data=[])
    mock_client.table.return_value = mock_chain

    mock_portfolio = MagicMock(id="p-1", cash_balance=10000.0, total_equity=10000.0)

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
    ):
        res = await run_sector_trade(action="status")

    assert res["status"] == "success"
    assert res["action"] == "status"
    assert len(res["portfolios"]) == 7
    assert "sys-sector-ls-30d" in res["portfolios"]
    assert "sys-sector-ls-90d" in res["portfolios"]


def test_sector_run_status_surfaces_horizon_errors_and_ignores_benign_skips():
    from execution.sector_trading import _sector_run_status

    benign = _sector_run_status(
        set(),
        [
            ("consensus", {"status": "skipped", "reason": "Already entered for this cycle"}),
            ("mechanical:sys-sector-momentum", {"status": "skipped", "reason": "No open positions to exit"}),
            ("horizon:sys-sector-ls-30d", {"status": "skipped", "reason": "Active positions exist"}),
            ("horizon:sys-sector-ls-90d", {"status": "skipped", "reason": "No open trades"}),
        ],
    )
    assert benign == {"status": "success", "failed": []}

    errored = _sector_run_status(
        {"sys-sector-momentum"},
        [
            ("consensus", {"status": "success"}),
            ("horizon:sys-sector-ls-30d", {"status": "error", "reason": "db timeout"}),
            ("mechanical:sys-sector-momentum", {"status": "skipped", "reason": "Stranded sector legs"}),
        ],
    )
    assert errored["status"] == "partial"
    assert "horizon:sys-sector-ls-30d" in errored["failed"]
    assert "blocked:sys-sector-momentum" in errored["failed"]
    assert "mechanical:sys-sector-momentum" in errored["failed"]
