"""Session-stamp regression tests for the live daily SPY lane.

The lane used to write fixed UTC session hours into `trades.executed_at`:
`T13:30:00Z` for the entry (09:30 ET only under EDT, i.e. 08:30 ET in winter, which
renders as a pre-market trade) and `T19:30:00Z` for both exits. Entries now take the
edge from `trading.market_calendar.session_edge_utc`; exits stamp the instant the
sale is written.
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

ET = ZoneInfo("America/New_York")


def _session_calendar(open_hour: int = 9, close_hour: int = 16) -> SimpleNamespace:
    """Calendar double: regular 09:30-16:00 ET unless a test asks for a half day."""

    def session_for(day):
        return (
            datetime(day.year, day.month, day.day, open_hour, 30, tzinfo=ET),
            datetime(day.year, day.month, day.day, close_hour, 0, tzinfo=ET),
        )

    return SimpleNamespace(session_for=session_for)


def _trade_router(rows_by_table: dict[str, list[dict]], inserted: list[dict]) -> MagicMock:
    """Supabase double that records insert payloads and answers reads per table."""

    def table_router(table_name):
        t = MagicMock()
        for method in ("select", "upsert", "eq", "gte", "lte", "like", "order", "limit", "delete"):
            getattr(t, method).return_value = t

        def record_insert(payload):
            if table_name == "trades":
                inserted.append(payload)
            builder = MagicMock()
            builder.execute.return_value = MagicMock(data=[payload])
            return builder

        def record_update(payload):
            builder = MagicMock()
            builder.eq.return_value = builder
            builder.execute.return_value = MagicMock(data=[payload])
            return builder

        t.insert.side_effect = record_insert
        t.update.side_effect = record_update
        t.execute.return_value = MagicMock(data=rows_by_table.get(table_name, []))
        return t

    client = MagicMock()
    client.table.side_effect = table_router
    return client


@pytest.mark.asyncio
async def test_moo_entry_stamps_the_real_open_in_winter():
    """Regression: a December entry was stamped 13:30Z, which renders as 08:30 ET (pre-market)."""
    from execution.daily_live_trading import execute_daily_moo_entries

    target_date = "2026-12-02"
    inserted: list[dict] = []
    supabase = _trade_router(
        {
            "daily_predictions": [
                {
                    "id": "pred-up",
                    "model_name": "deepseek-flash",
                    "predicted_direction": "UP",
                    "expected_return_pct": 0.85,
                    "target_date": target_date,
                    "ticker": "SPY",
                },
                {
                    "id": "pred-down",
                    "model_name": "MiniMax-M3.1-Flash",
                    "predicted_direction": "DOWN",
                    "expected_return_pct": -0.6,
                    "target_date": target_date,
                    "ticker": "SPY",
                },
            ]
        },
        inserted,
    )

    portfolio = MagicMock()
    portfolio.id = uuid4()
    portfolio.cash_balance = 10000.0

    with (
        patch("execution.daily_trading.get_supabase_client", return_value=supabase),
        patch("execution.daily_trading.get_or_create_system_portfolio", new=AsyncMock(return_value=portfolio)),
        patch("execution.market_data.MarketDataManager.get_quote", new=AsyncMock(return_value=MagicMock(price=500.0))),
        patch("execution.alpaca_broker.AlpacaBroker.submit_market_order", new=AsyncMock()),
        patch("trading.market_calendar.get_market_calendar", return_value=_session_calendar()),
    ):
        result = await execute_daily_moo_entries(target_date=target_date)

    assert result["status"] == "success"
    stamps = {p["executed_at"] for p in inserted if p.get("ticker") == "SPY"}
    assert stamps == {f"{target_date}T14:30:00Z"}
    signals = {p["signal"] for p in inserted if p.get("ticker") == "SPY"}
    assert signals == {"BUY", "SHORT"}
    short_leg = next(p for p in inserted if p.get("signal") == "SHORT")
    assert short_leg["alpaca_status"] == "NO_MIRROR"


@pytest.mark.asyncio
async def test_close_exit_stamps_the_moment_of_the_sale():
    """The exit fires at the 15:50 ET deadline; 19:30Z would render as 14:30 ET in EST."""
    from execution.daily_live_trading import execute_daily_close_exits

    target_date = "2026-12-02"
    portfolio_id = uuid4()
    inserted: list[dict] = []
    supabase = _trade_router(
        {
            "portfolios": [
                {
                    "id": str(portfolio_id),
                    "owner_id": "sys-daily-spy-close-deepseek-flash",
                    "cash_balance": 0.0,
                }
            ],
            "portfolio_positions": [
                {
                    "portfolio_id": str(portfolio_id),
                    "ticker": "SPY",
                    "quantity": 13,
                    "average_cost_basis": 733.53,
                }
            ],
            "trades": [
                {
                    "id": str(uuid4()),
                    "portfolio_id": str(portfolio_id),
                    "ticker": "SPY",
                    "signal": "BUY",
                    "quantity": 13,
                    "price": 733.53,
                    "executed_at": f"{target_date}T14:30:00Z",
                }
            ],
        },
        inserted,
    )

    before = datetime.now(UTC)
    with (
        patch("execution.daily_trading.get_supabase_client", return_value=supabase),
        patch("execution.market_data.MarketDataManager.get_quote", new=AsyncMock(return_value=MagicMock(price=733.53))),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock()),
        patch("execution.alpaca_broker.AlpacaBroker.submit_market_order", new=AsyncMock()),
    ):
        result = await execute_daily_close_exits(target_date=target_date)
    after = datetime.now(UTC)

    assert result["status"] == "success"
    exits = [p for p in inserted if p.get("signal") == "SELL"]
    assert len(exits) == 1
    stamp = datetime.fromisoformat(exits[0]["executed_at"])
    assert stamp.tzinfo is not None
    assert before <= stamp <= after, f"exit stamped {stamp}, expected inside {before}..{after}"


@pytest.mark.asyncio
async def test_short_cover_already_written_after_midnight_utc_is_not_repeated():
    """A close run after 19:00 ET stamps the COVER on the next UTC date.

    The day-range read cannot see that row, so the cover guard has to look from the
    entry stamp forward; otherwise the next evening run covers again and credits the
    PnL to cash twice.
    """
    from execution.daily_live_trading import execute_daily_close_exits

    target_date = "2026-12-02"
    portfolio_id = uuid4()
    entry_trade = {
        "id": str(uuid4()),
        "portfolio_id": str(portfolio_id),
        "ticker": "SPY",
        "signal": "SHORT",
        "quantity": 13,
        "price": 733.53,
        "executed_at": f"{target_date}T14:30:00Z",
    }
    inserted: list[dict] = []
    # Each `client.table("trades")` is a fresh builder, so track reads across builders:
    # 1st read = today's rows (the SHORT), 2nd = covers since the entry stamp.
    reads = {"n": 0}

    def trades_execute():
        reads["n"] += 1
        if reads["n"] == 1:
            return MagicMock(data=[entry_trade])
        return MagicMock(data=[{"id": "cover-from-last-night", "signal": "COVER"}])

    def table_router(table_name):
        t = MagicMock()
        for method in ("select", "upsert", "eq", "gte", "lte", "like", "order", "limit", "delete"):
            getattr(t, method).return_value = t
        t.update.side_effect = lambda payload: MagicMock(eq=lambda *_: MagicMock(execute=lambda: MagicMock(data=[])))

        def record_insert(payload):
            if table_name == "trades":
                inserted.append(payload)
            return MagicMock(execute=lambda: MagicMock(data=[payload]))

        t.insert.side_effect = record_insert
        if table_name == "portfolios":
            t.execute.return_value = MagicMock(
                data=[
                    {"id": str(portfolio_id), "owner_id": "sys-daily-spy-close-deepseek-flash", "cash_balance": 10000.0}
                ]
            )
        elif table_name == "portfolio_positions":
            t.execute.return_value = MagicMock(data=[])
        elif table_name == "trades":
            t.execute.side_effect = trades_execute
        else:
            t.execute.return_value = MagicMock(data=[])
        return t

    supabase = MagicMock()
    supabase.table.side_effect = table_router

    with (
        patch("execution.daily_trading.get_supabase_client", return_value=supabase),
        patch("execution.market_data.MarketDataManager.get_quote", new=AsyncMock(return_value=MagicMock(price=733.53))),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock()),
        patch("execution.alpaca_broker.AlpacaBroker.submit_market_order", new=AsyncMock()),
    ):
        result = await execute_daily_close_exits(target_date=target_date)

    assert result["status"] == "success"
    assert not [p for p in inserted if p.get("signal") == "COVER"], "already-covered short was covered twice"


@pytest.mark.asyncio
async def test_short_cover_exit_stamps_the_moment_of_the_cover():
    """The COVER leg carried the same fixed 19:30Z literal and needs the same treatment."""
    from execution.daily_live_trading import execute_daily_close_exits

    target_date = "2026-12-02"
    portfolio_id = uuid4()
    inserted: list[dict] = []
    supabase = _trade_router(
        {
            "portfolios": [
                {
                    "id": str(portfolio_id),
                    "owner_id": "sys-daily-spy-close-deepseek-flash",
                    "cash_balance": 10000.0,
                }
            ],
            "portfolio_positions": [],
            "trades": [
                {
                    "id": str(uuid4()),
                    "portfolio_id": str(portfolio_id),
                    "ticker": "SPY",
                    "signal": "SHORT",
                    "quantity": 13,
                    "price": 733.53,
                    "realized_pnl": None,
                    "executed_at": f"{target_date}T14:30:00Z",
                }
            ],
        },
        inserted,
    )

    before = datetime.now(UTC)
    with (
        patch("execution.daily_trading.get_supabase_client", return_value=supabase),
        patch("execution.market_data.MarketDataManager.get_quote", new=AsyncMock(return_value=MagicMock(price=733.53))),
        patch("execution.alpaca_broker.AlpacaBroker.cancel_open_orders_for_agent", new=AsyncMock()),
        patch("execution.alpaca_broker.AlpacaBroker.submit_market_order", new=AsyncMock()),
    ):
        result = await execute_daily_close_exits(target_date=target_date)
    after = datetime.now(UTC)

    assert result["status"] == "success"
    covers = [p for p in inserted if p.get("signal") == "COVER"]
    assert len(covers) == 1
    stamp = datetime.fromisoformat(covers[0]["executed_at"])
    assert before <= stamp <= after, f"cover stamped {stamp}, expected inside {before}..{after}"
