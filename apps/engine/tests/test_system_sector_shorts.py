"""Hermetic tests for sys-sector-ls-* net-vote consensus, 50% cap, 30d/90d pricing, and inline attestation."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from execution.sector_horizon_trading import execute_horizon_sector_entries, execute_horizon_sector_exits
from execution.sector_trading import execute_system_sector_entry, execute_system_sector_exit
from execution.system_portfolios import resolve_sector_predictions


def test_resolve_sector_predictions_net_vote_consensus():
    """3-vs-1 majority keeps the sector on the majority side; exact 2-vs-2 ties drop."""
    predictions = [
        {"predicted_sector": "XLK", "predicted_worst_sector": "XLE"},
        {"predicted_sector": "XLK", "predicted_worst_sector": "XLE"},
        {"predicted_sector": "XLE", "predicted_worst_sector": "XLF"},
        {"predicted_sector": "XLF", "predicted_worst_sector": "XLE"},
    ]
    # XLK: +2, XLE: -3 +1 = -2, XLF: +1 -1 = 0 (tie -> dropped)
    longs, shorts = resolve_sector_predictions(predictions)
    assert longs == ["XLK"]
    assert shorts == ["XLE"]


@pytest.mark.asyncio
async def test_execute_system_sector_entry_caps_long_budget_at_50_pct_when_shorts_empty():
    """Missing or tied short picks must leave 50% in cash rather than deploying 100% long."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    for method in ("select", "insert", "update", "upsert", "eq", "in_", "gte", "lt", "range", "order"):
        getattr(mock_chain, method).return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(data=[], count=0)
    mock_client.table.return_value = mock_chain

    mock_portfolio = MagicMock(id="port-ls-cap", cash_balance=10000.0)
    predictions = [{"predicted_sector": "XLK", "predicted_worst_sector": "UNKNOWN"}]

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
        patch("core.config.ALPACA_ENABLED", False),
    ):
        res = await execute_system_sector_entry(
            week_start_date="2026-12-07",
            predictions=predictions,
            price_map={"XLK": 100.0},
            now=datetime(2026, 12, 7, 14, 35, 0, tzinfo=UTC),
        )

    assert res["status"] == "success"
    assert res["long_sectors"] == ["XLK"]
    assert res["short_sectors"] == []
    assert len(res["trades"]) == 1
    # 50% of $10,000 = $5,000 -> 49 shares @ 100.05 = $4,902.45 (cash remains ~$5,097.55, not ~$0)
    assert res["trades"][0]["shares"] == 49
    cash_updates = [
        call[0][0] for call in mock_chain.update.call_args_list if "cash_balance" in (call[0][0] if call[0] else {})
    ]
    assert cash_updates[0]["cash_balance"] == pytest.approx(10000.0 - 49 * 100.05)


@pytest.mark.asyncio
async def test_sector_entry_and_exit_attest_inline_when_alpaca_enabled():
    """Both BUY and SHORT entry legs (and SELL/COVER exits) attest inline when ALPACA_ENABLED is True."""
    mock_client = MagicMock()
    mock_chain = MagicMock()
    for method in (
        "select",
        "insert",
        "update",
        "delete",
        "match",
        "upsert",
        "eq",
        "in_",
        "gte",
        "lt",
        "range",
        "order",
    ):
        getattr(mock_chain, method).return_value = mock_chain
    mock_chain.execute.return_value = MagicMock(data=[], count=0)
    mock_client.table.return_value = mock_chain

    mock_portfolio = MagicMock(id="port-ls-attest", cash_balance=10000.0)
    predictions = [{"predicted_sector": "XLK", "predicted_worst_sector": "XLE"}]
    now = datetime(2026, 12, 7, 14, 35, 0, tzinfo=UTC)

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
        patch("core.config.ALPACA_ENABLED", True),
        patch(
            "execution.attestation.attest_trade", new_callable=AsyncMock, return_value={"status": "SUBMITTED"}
        ) as mock_attest,
    ):
        res = await execute_system_sector_entry(
            week_start_date="2026-12-07",
            predictions=predictions,
            price_map={"XLK": 100.0, "XLE": 50.0},
            now=now,
        )

    assert res["status"] == "success"
    assert [(c.kwargs["ticker"], c.kwargs["signal"]) for c in mock_attest.await_args_list] == [
        ("XLK", "BUY"),
        ("XLE", "SHORT"),
    ]

    # Now test exit inline attestation for both SELL and COVER
    open_rows = [
        {
            "id": "e1",
            "portfolio_id": "port-ls-attest",
            "ticker": "XLK",
            "signal": "BUY",
            "quantity": 49,
            "price": 100.05,
            "total_cost": 4902.45,
            "executed_at": "2026-12-07T14:35:00+00:00",
            "realized_pnl": None,
        },
        {
            "id": "e2",
            "portfolio_id": "port-ls-attest",
            "ticker": "XLE",
            "signal": "SHORT",
            "quantity": 100,
            "price": 49.975,
            "total_cost": 4997.5,
            "executed_at": "2026-12-07T14:35:00+00:00",
            "realized_pnl": None,
        },
    ]
    mock_chain.execute.return_value = MagicMock(data=open_rows, count=2)
    mock_portfolio.cash_balance = 5097.55

    with (
        patch("execution.sector_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
        patch("core.config.ALPACA_ENABLED", True),
        patch(
            "execution.attestation.attest_trade", new_callable=AsyncMock, return_value={"status": "SUBMITTED"}
        ) as mock_exit_attest,
    ):
        res_exit = await execute_system_sector_exit(
            week_end_date="2026-12-11",
            price_map={"XLK": 105.0, "XLE": 48.0},
            now=datetime(2026, 12, 11, 20, 25, 0, tzinfo=UTC),
        )

    assert res_exit["status"] == "success"
    assert [(c.kwargs["ticker"], c.kwargs["signal"]) for c in mock_exit_attest.await_args_list] == [
        ("XLK", "SELL"),
        ("XLE", "COVER"),
    ]


@pytest.mark.asyncio
async def test_execute_horizon_sector_entries_resolves_missing_30d_and_90d_prices():
    """Horizon entries must resolve prices for 30d/90d worst-sector tickers absent from the 7d price_map."""
    mock_client = MagicMock()
    preds_30d = [
        {
            "prediction_date": "2026-12-06",
            "timeframe": "30d",
            "predicted_sector": "XLK",
            "predicted_worst_sector": "XLU",
        }
    ]
    preds_90d = [
        {
            "prediction_date": "2026-12-06",
            "timeframe": "90d",
            "predicted_sector": "XLF",
            "predicted_worst_sector": "XLI",
        }
    ]

    sp_calls = 0

    def _table_stateful(name):
        nonlocal sp_calls
        chain = MagicMock()
        for method in ("select", "eq", "in_", "is_", "lte", "order", "limit"):
            getattr(chain, method).return_value = chain
        if name == "sector_predictions":
            sp_calls += 1
            chain.execute.return_value = MagicMock(data=preds_30d if sp_calls == 1 else preds_90d)
        else:
            chain.execute.return_value = MagicMock(data=[])
        return chain

    mock_client.table.side_effect = _table_stateful
    mock_portfolio = MagicMock(id="port-horizon")

    with (
        patch("execution.sector_horizon_trading.get_db_client", return_value=mock_client),
        patch("execution.sector_horizon_trading.get_or_create_system_portfolio", return_value=mock_portfolio),
        patch(
            "execution.sector_horizon_trading.resolve_entry_prices",
            new_callable=AsyncMock,
            side_effect=[({"XLU": 75.0}, []), ({"XLF": 45.0, "XLI": 130.0}, [])],
        ) as mock_resolve,
        patch(
            "execution.sector_trading.execute_system_sector_entry",
            new_callable=AsyncMock,
            return_value={"status": "success"},
        ) as mock_entry,
    ):
        # Pass only XLK from 7d run
        res = await execute_horizon_sector_entries(today_str="2026-12-07", price_map={"XLK": 200.0})

    assert res["sys-sector-ls-30d"]["status"] == "success"
    assert res["sys-sector-ls-90d"]["status"] == "success"
    assert mock_resolve.await_count == 2
    entry_30d_prices = mock_entry.await_args_list[0].kwargs["price_map"]
    entry_90d_prices = mock_entry.await_args_list[1].kwargs["price_map"]
    assert entry_30d_prices["XLU"] == 75.0
    assert entry_90d_prices["XLF"] == 45.0
    assert entry_90d_prices["XLI"] == 130.0


@pytest.mark.asyncio
async def test_execute_horizon_sector_exits_resolves_matured_quotes():
    """Horizon exits fetch missing quotes for matured trades before calling execute_system_sector_exit."""
    mock_client = MagicMock()
    open_30d = [
        {"id": "tr-1", "executed_at": "2026-11-01T14:30:00Z", "ticker": "XLU", "signal": "SHORT"},
    ]
    call_idx = 0

    def _table_side_effect(name):
        nonlocal call_idx
        chain = MagicMock()
        for method in ("select", "eq", "in_", "is_"):
            getattr(chain, method).return_value = chain
        if name == "trades":
            call_idx += 1
            chain.execute.return_value = MagicMock(data=open_30d if call_idx == 1 else [])
        else:
            chain.execute.return_value = MagicMock(data=[])
        return chain

    mock_client.table.side_effect = _table_side_effect
    mock_mdm = MagicMock()
    mock_mdm.get_quotes = AsyncMock(return_value={"XLU": MagicMock(price=77.5)})

    with (
        patch("execution.sector_horizon_trading.get_db_client", return_value=mock_client),
        patch(
            "execution.sector_horizon_trading.get_or_create_system_portfolio",
            new_callable=AsyncMock,
            return_value=MagicMock(id="port-h"),
        ),
        patch("execution.market_data.MarketDataManager", return_value=mock_mdm),
        patch(
            "execution.sector_trading.execute_system_sector_exit",
            new_callable=AsyncMock,
            return_value={"status": "success"},
        ) as mock_exit,
    ):
        res = await execute_horizon_sector_exits(today_str="2026-12-07", price_map={})

    assert res["sys-sector-ls-30d"]["status"] == "success"
    assert res["sys-sector-ls-90d"]["status"] == "skipped"
    mock_mdm.get_quotes.assert_awaited_once_with(["XLU"], force_refresh=True)
    assert mock_exit.await_args.kwargs["price_map"]["XLU"] == 77.5
