"""Unit tests for the mark-to-market holdings quote loop."""

import asyncio
from types import SimpleNamespace
from typing import cast

import execution.mtm_loop as mtm_loop


class _Response:
    def __init__(self, data):
        self.data = data


class _FakeTable:
    def __init__(self, client, name):
        self._client = client
        self._name = name
        self._mode = "select"
        self._payload = None
        self._eq = None

    def select(self, *_args, **_kwargs):
        self._mode = "select"
        return self

    def update(self, payload):
        self._mode = "update"
        self._payload = payload
        return self

    def eq(self, column, value):
        self._eq = (column, value)
        return self

    def is_(self, column, value):
        self._is = (column, value)
        return self

    def execute(self):
        if self._mode == "update":
            self._client.updates.append((self._name, self._payload, self._eq))
        return _Response(self._client.rows.get(self._name, []))


class _FakeClient:
    def __init__(self, rows):
        self.rows = rows
        self.updates = []

    def table(self, name):
        return _FakeTable(self, name)


def _quote(price, market_cap=1e9, exists=True):
    return SimpleNamespace(price=price, market_cap=market_cap, exists=exists)


def _market_data(get_quotes):
    return cast("mtm_loop.MarketDataManager", SimpleNamespace(get_quotes=get_quotes))


def test_get_all_portfolio_tickers_dedupes_uppercases_and_scopes():
    client = _FakeClient(
        {
            "portfolio_positions": [
                {"portfolio_id": "p1", "ticker": "nvda"},
                {"portfolio_id": "p1", "ticker": "NVDA"},
                {"portfolio_id": "p1", "ticker": "spy"},
                {"portfolio_id": "p2", "ticker": "tsla"},
                {"portfolio_id": "p1", "ticker": None},
            ],
            "trades": [
                {"portfolio_id": "p1", "ticker": "msft", "quantity": 3, "price": 100.0},
                {"portfolio_id": "p2", "ticker": "amd", "quantity": 1, "price": 50.0},
            ],
        }
    )

    tickers = asyncio.run(mtm_loop.get_all_portfolio_tickers(client, {"p1"}))

    assert tickers == ["MSFT", "NVDA", "SPY"]


def test_fetch_quotes_keeps_only_valid_quotes_and_bypasses_cache():
    seen = {}

    async def fake_get_quotes(tickers, force_refresh=False):
        seen["tickers"] = tickers
        seen["force_refresh"] = force_refresh
        return {"AAPL": _quote(200.0, 3e12), "BAD": _quote(0.0), "MISS": _quote(10.0, exists=False)}

    prices = asyncio.run(mtm_loop.fetch_quotes(_market_data(fake_get_quotes), ["AAPL", "BAD", "MISS"]))

    assert seen == {"tickers": ["AAPL", "BAD", "MISS"], "force_refresh": True}
    assert prices == {"AAPL": 200.0}


def test_update_portfolio_mtm_keeps_buying_power_cash_only_and_skips_archived(monkeypatch):
    monkeypatch.setattr(mtm_loop, "is_archived_portfolio", lambda owner: owner == "archived")
    client = _FakeClient(
        {
            "portfolios": [
                {"id": "p1", "owner_id": "active", "cash_balance": 1000.0},
                {"id": "p2", "owner_id": "archived", "cash_balance": 500.0},
            ],
            "portfolio_positions": [
                {"portfolio_id": "p1", "ticker": "nvda", "quantity": 2, "average_cost_basis": 80.0},
                {"portfolio_id": "p1", "ticker": "OLD", "quantity": 1, "average_cost_basis": 50.0},
                {"portfolio_id": "p2", "ticker": "MSFT", "quantity": 1, "average_cost_basis": 50.0},
            ],
        }
    )

    asyncio.run(mtm_loop.update_portfolio_mtm(client, {"NVDA": 100.0, "OLD": 50.0}))

    assert len(client.updates) == 1
    _table, payload, eq = client.updates[0]
    assert eq == ("id", "p1")
    assert payload["total_equity"] == 1250.0
    assert payload["buying_power"] == 1000.0
    assert payload["excess_liquidity"] == 1000.0
    assert "last_updated_at" in payload


def test_update_portfolio_mtm_adds_open_short_pnl():
    client = _FakeClient(
        {
            "portfolios": [{"id": "p1", "owner_id": "sys-picks-minimax-flash", "cash_balance": 1000.0}],
            "portfolio_positions": [
                {"portfolio_id": "p1", "ticker": "AAPL", "quantity": 2, "average_cost_basis": 90.0},
            ],
            "trades": [
                {"portfolio_id": "p1", "ticker": "NVDA", "quantity": 3, "price": 100.0},
            ],
        }
    )

    asyncio.run(
        mtm_loop.update_portfolio_mtm(
            client,
            {"AAPL": 110.0, "NVDA": 105.0},
            portfolios=[{"id": "p1", "cash_balance": 1000.0}],
        )
    )

    _table, payload, eq = client.updates[0]
    assert eq == ("id", "p1")
    assert payload["total_equity"] == 1205.0


def test_update_portfolio_mtm_preserves_fractional_crypto_long_and_short():
    client = _FakeClient(
        {
            "portfolios": [{"id": "p-btc", "owner_id": "live-btc-trader", "cash_balance": 10000.0}],
            "portfolio_positions": [
                {"portfolio_id": "p-btc", "ticker": "BTC/USD", "quantity": 0.025, "average_cost_basis": 100000.0},
            ],
            "trades": [
                {"portfolio_id": "p-btc", "ticker": "ETH/USD", "quantity": 0.5, "price": 3000.0},
            ],
        }
    )

    asyncio.run(
        mtm_loop.update_portfolio_mtm(
            client,
            {"BTC/USD": 104000.0, "ETH/USD": 2800.0},
            portfolios=[{"id": "p-btc", "cash_balance": 10000.0}],
        )
    )

    _table, payload, eq = client.updates[0]
    assert eq == ("id", "p-btc")
    # 10000 cash + 0.025 * 104000 (2600) + (3000 - 2800) * 0.5 (100) = 12700
    assert payload["total_equity"] == 12700.0
    assert payload["excess_liquidity"] == 10100.0


def test_run_mtm_cycle_fetches_only_active_tickers_and_marks_equity(monkeypatch):
    monkeypatch.setattr(mtm_loop, "is_archived_portfolio", lambda owner: owner == "archived")
    client = _FakeClient(
        {
            "portfolios": [
                {"id": "p1", "owner_id": "active", "cash_balance": 100.0},
                {"id": "p2", "owner_id": "archived", "cash_balance": 100.0},
            ],
            "portfolio_positions": [
                {"portfolio_id": "p1", "ticker": "AAPL", "quantity": 1, "average_cost_basis": 90.0},
                {"portfolio_id": "p2", "ticker": "MSFT", "quantity": 1, "average_cost_basis": 90.0},
            ],
        }
    )
    seen = {}

    async def fake_get_quotes(tickers, force_refresh=False):
        seen["tickers"] = tickers
        seen["force_refresh"] = force_refresh
        return {"AAPL": _quote(110.0)}

    asyncio.run(mtm_loop.run_mtm_cycle(_market_data(fake_get_quotes), client))

    assert seen == {"tickers": ["AAPL"], "force_refresh": True}
    assert len(client.updates) == 1
    _table, payload, eq = client.updates[0]
    assert eq == ("id", "p1")
    assert payload["total_equity"] == 210.0
    assert payload["buying_power"] == 100.0
