"""Hermetic tests for the allocation books rebalance task."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest

from execution.allocation_books import (
    CASH_TICKER,
    SYS_FACTOR_CORE_OWNER_ID,
    SYS_SECTOR_MOM_VOLSCALED_OWNER_ID,
    SYS_TREND_TSM_OWNER_ID,
    TSM_UNIVERSE,
    monthly_decision_id,
)
from tasks.allocation_books_task import (
    _align_histories,
    _extract_series_by_date,
    allocation_rebalance_window_open,
    run_allocation_books_task,
)


def _history_rows(n: int = 270, drift: float = 0.0005, swing: float = 0.008) -> list[dict]:
    """Newest-first history rows matching FMP / market_cache ordering."""
    closes = [100.0]
    for i in range(1, n):
        closes.append(closes[-1] * (1.0 + drift + (swing if i % 2 else -swing)))
    # Emit newest first with synthetic YYYY-MM-DD dates.
    rows = []
    for idx in range(n - 1, -1, -1):
        year = 2025 + idx // 360
        day_of_year = idx % 360
        month = day_of_year // 30 + 1
        day = day_of_year % 30 + 1
        rows.append({"fetched_at": f"{year:04d}-{month:02d}-{day:02d}", "close": closes[idx], "price": closes[idx]})
    return rows


class _FakeQuery:
    def __init__(self, rows: list[dict]):
        self._rows = list(rows)
        self._filters: dict[str, object] = {}
        self.upserts: list[dict] = []

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, key: str, value: object):
        self._filters[key] = value
        return self

    def limit(self, _n: int):
        return self

    def upsert(self, payload: dict, on_conflict: str | None = None):
        self.upserts.append(payload)
        return self

    def execute(self):
        matched = [row for row in self._rows if all(str(row.get(k)) == str(v) for k, v in self._filters.items())]
        self._filters.clear()
        return SimpleNamespace(data=matched)


class _FakeDB:
    def __init__(self, trades: list[dict] | None = None):
        self.trades_query = _FakeQuery(trades or [])
        self.perf_query = _FakeQuery([])
        self.tables_touched: list[str] = []

    def table(self, name: str):
        self.tables_touched.append(name)
        if name == "trades":
            return self.trades_query
        if name == "portfolio_performance":
            return self.perf_query
        return _FakeQuery([])


class _FakePortfolio:
    def __init__(self, owner_id: str, pid: str | None = "00000000-0000-0000-0000-000000000001", cash: float = 10_000.0):
        self.owner_id = owner_id
        self.id = UUID(pid) if pid else None
        self.cash_balance = cash
        self.positions: dict[str, SimpleNamespace] = {}
        self.sma = 0.0
        self.metrics = None
        self.executed: list[dict] = []
        self.snapshots: list[dict] = []

    async def initialize(self):
        return None

    async def record_performance_snapshot(self, current_prices: dict[str, float]):
        self.snapshots.append(dict(current_prices))

    async def execute_trade(self, **kwargs):
        self.executed.append(kwargs)
        ticker = kwargs["ticker"]
        qty = kwargs["quantity"]
        price = kwargs["price"]
        if kwargs["signal"] == "BUY":
            self.cash_balance -= qty * price
            prev = self.positions[ticker].quantity if ticker in self.positions else 0
            self.positions[ticker] = SimpleNamespace(ticker=ticker, quantity=prev + qty, average_cost_basis=price)
        else:
            self.cash_balance += qty * price
            prev = self.positions[ticker].quantity if ticker in self.positions else 0
            if prev - qty <= 0:
                self.positions.pop(ticker, None)
            else:
                self.positions[ticker].quantity = prev - qty
        return "trade-uuid-1"


class _FakeMDM:
    def __init__(self, histories: dict[str, list[dict]] | None = None, quotes: dict[str, float | None] | None = None):
        self._histories = histories or {}
        self._quotes = quotes if quotes is not None else {}

    async def get_history(self, ticker: str, days: int = 420, force_refresh: bool = False):
        return self._histories.get(ticker, _history_rows())

    async def get_fresh_quote(self, ticker: str):
        if ticker in self._quotes:
            px = self._quotes[ticker]
            return None if px is None else SimpleNamespace(ticker=ticker, price=px)
        return SimpleNamespace(ticker=ticker, price=100.0)


def test_extract_series_by_date_dedupes_drops_intraday_and_aligns():
    rows = [
        {"fetched_at": "2026-01-04T10:00:00Z", "close": 104.0},  # today's partial bar dropped
        {"fetched_at": "2026-01-03T16:00:00Z", "close": 103.0},
        {"fetched_at": "2026-01-01T16:00:00Z", "close": 101.0},
        {"fetched_at": "2026-01-02T16:00:00Z", "close": 0.0},  # non-positive dropped
        {"fetched_at": "2026-01-02T17:00:00Z", "close": None, "price": 102.0},
    ]
    series = _extract_series_by_date(rows, before_date="2026-01-04")
    assert series == {"2026-01-01": 101.0, "2026-01-02": 102.0, "2026-01-03": 103.0}
    aligned, dates = _align_histories({"A": series, "B": {"2026-01-01": 10.0, "2026-01-03": 12.0}})
    assert dates == ["2026-01-01", "2026-01-03"]
    assert aligned == {"A": [101.0, 103.0], "B": [10.0, 12.0]}


@pytest.mark.asyncio
async def test_unaligned_history_dates_skip_book_without_trading():
    from core.time_utils import EASTERN_TZ

    now = datetime(2027, 1, 4, 10, 0, tzinfo=EASTERN_TZ)
    db = _FakeDB()
    portfolio = _FakePortfolio(SYS_TREND_TSM_OWNER_ID)
    shifted_rows = [
        {"fetched_at": f"2024-{(i // 30) + 1:02d}-{(i % 30) + 1:02d}", "close": 100.0 + i * 0.1} for i in range(270)
    ]
    histories = {**{t: _history_rows() for t in TSM_UNIVERSE}, "GLD": shifted_rows, CASH_TICKER: _history_rows()}

    with (
        patch("tasks.allocation_books_task.get_db_client", return_value=db),
        patch("tasks.allocation_books_task.get_or_create_system_portfolio", AsyncMock(return_value=portfolio)),
        patch("tasks.allocation_books_task.MarketDataManager", return_value=_FakeMDM(histories=histories)),
    ):
        res = await run_allocation_books_task(owners=[SYS_TREND_TSM_OWNER_ID], now=now)

    assert res["books"][SYS_TREND_TSM_OWNER_ID]["status"] == "skipped"
    assert res["books"][SYS_TREND_TSM_OWNER_ID]["reason"] == "insufficient_history"
    assert portfolio.executed == []


def test_rebalance_window_checks_trading_day_and_morning_bounds():
    # Mon 2027-01-04 is the first trading session of Jan 2027 (Fri Jan 1 holiday).
    assert allocation_rebalance_window_open(datetime(2027, 1, 4, 9, 44, tzinfo=UTC).astimezone()) is False
    from core.time_utils import EASTERN_TZ

    assert allocation_rebalance_window_open(datetime(2027, 1, 4, 9, 45, tzinfo=EASTERN_TZ)) is True
    assert allocation_rebalance_window_open(datetime(2027, 1, 4, 10, 30, tzinfo=EASTERN_TZ)) is True
    assert allocation_rebalance_window_open(datetime(2027, 1, 4, 10, 31, tzinfo=EASTERN_TZ)) is False
    assert allocation_rebalance_window_open(datetime(2027, 1, 2, 10, 0, tzinfo=EASTERN_TZ)) is False  # Saturday


@pytest.mark.asyncio
async def test_monthly_book_skips_when_decision_id_already_traded():
    from core.time_utils import EASTERN_TZ

    now = datetime(2027, 1, 4, 10, 0, tzinfo=EASTERN_TZ)
    pid = "00000000-0000-0000-0000-000000000010"
    dec_id = monthly_decision_id(SYS_TREND_TSM_OWNER_ID, now.date())
    db = _FakeDB(trades=[{"id": "t1", "portfolio_id": pid, "decision_id": dec_id}])
    portfolio = _FakePortfolio(SYS_TREND_TSM_OWNER_ID, pid=pid)

    with (
        patch("tasks.allocation_books_task.get_db_client", return_value=db),
        patch("tasks.allocation_books_task.get_or_create_system_portfolio", AsyncMock(return_value=portfolio)),
        patch("tasks.allocation_books_task.MarketDataManager", return_value=_FakeMDM()),
    ):
        res = await run_allocation_books_task(owners=[SYS_TREND_TSM_OWNER_ID], now=now)

    assert res["books"][SYS_TREND_TSM_OWNER_ID]["status"] == "skipped"
    assert res["books"][SYS_TREND_TSM_OWNER_ID]["reason"] == "already_rebalanced_this_month"
    assert portfolio.executed == []


@pytest.mark.asyncio
async def test_missing_history_skips_book_without_trading():
    from core.time_utils import EASTERN_TZ

    now = datetime(2027, 1, 4, 10, 0, tzinfo=EASTERN_TZ)
    db = _FakeDB()
    portfolio = _FakePortfolio(SYS_TREND_TSM_OWNER_ID)
    short = {**{t: _history_rows() for t in TSM_UNIVERSE}, "GLD": _history_rows(n=50), CASH_TICKER: _history_rows()}

    with (
        patch("tasks.allocation_books_task.get_db_client", return_value=db),
        patch("tasks.allocation_books_task.get_or_create_system_portfolio", AsyncMock(return_value=portfolio)),
        patch("tasks.allocation_books_task.MarketDataManager", return_value=_FakeMDM(histories=short)),
    ):
        res = await run_allocation_books_task(owners=[SYS_TREND_TSM_OWNER_ID], now=now)

    assert res["books"][SYS_TREND_TSM_OWNER_ID]["status"] == "skipped"
    assert res["books"][SYS_TREND_TSM_OWNER_ID]["reason"] == "insufficient_history"
    assert portfolio.executed == []


@pytest.mark.asyncio
async def test_missing_fresh_quote_skips_book_without_trading():
    from core.time_utils import EASTERN_TZ

    now = datetime(2027, 1, 4, 10, 0, tzinfo=EASTERN_TZ)
    db = _FakeDB()
    portfolio = _FakePortfolio(SYS_FACTOR_CORE_OWNER_ID)
    mdm = _FakeMDM(quotes={"VT": 130.0, "AVGE": None, "IEF": 95.0})

    with (
        patch("tasks.allocation_books_task.get_db_client", return_value=db),
        patch("tasks.allocation_books_task.get_or_create_system_portfolio", AsyncMock(return_value=portfolio)),
        patch("tasks.allocation_books_task.MarketDataManager", return_value=mdm),
    ):
        res = await run_allocation_books_task(owners=[SYS_FACTOR_CORE_OWNER_ID], now=now)

    assert res["books"][SYS_FACTOR_CORE_OWNER_ID]["status"] == "skipped"
    assert res["books"][SYS_FACTOR_CORE_OWNER_ID]["reason"] == "missing_quote"
    assert portfolio.executed == []


@pytest.mark.asyncio
async def test_factor_core_within_bands_emits_zero_orders():
    from core.time_utils import EASTERN_TZ

    now = datetime(2027, 1, 6, 10, 0, tzinfo=EASTERN_TZ)
    db = _FakeDB()
    portfolio = _FakePortfolio(SYS_FACTOR_CORE_OWNER_ID, cash=0.0)
    portfolio.positions = {
        "VT": SimpleNamespace(ticker="VT", quantity=60, average_cost_basis=100.0),
        "AVGE": SimpleNamespace(ticker="AVGE", quantity=20, average_cost_basis=100.0),
        "IEF": SimpleNamespace(ticker="IEF", quantity=20, average_cost_basis=100.0),
    }

    with (
        patch("tasks.allocation_books_task.get_db_client", return_value=db),
        patch("tasks.allocation_books_task.get_or_create_system_portfolio", AsyncMock(return_value=portfolio)),
        patch("tasks.allocation_books_task.MarketDataManager", return_value=_FakeMDM()),
    ):
        res = await run_allocation_books_task(owners=[SYS_FACTOR_CORE_OWNER_ID], now=now)

    book = res["books"][SYS_FACTOR_CORE_OWNER_ID]
    assert book["status"] == "skipped"
    assert book["reason"] == "within_bands"
    assert portfolio.executed == []


@pytest.mark.asyncio
async def test_dry_run_writes_nothing_and_does_not_create_portfolio():
    from core.time_utils import EASTERN_TZ

    now = datetime(2027, 1, 4, 10, 0, tzinfo=EASTERN_TZ)
    db = _FakeDB()
    unpersisted = _FakePortfolio(SYS_FACTOR_CORE_OWNER_ID, pid=None)
    get_or_create = AsyncMock()

    with (
        patch("tasks.allocation_books_task.get_db_client", return_value=db),
        patch("tasks.allocation_books_task.Portfolio", return_value=unpersisted),
        patch("tasks.allocation_books_task.get_or_create_system_portfolio", get_or_create),
        patch("tasks.allocation_books_task.MarketDataManager", return_value=_FakeMDM()),
    ):
        unpersisted.initialize = AsyncMock(side_effect=AssertionError("initialize() must not run on dry_run"))
        res = await run_allocation_books_task(owners=[SYS_FACTOR_CORE_OWNER_ID], dry_run=True, now=now)

    get_or_create.assert_not_called()
    assert res["books"][SYS_FACTOR_CORE_OWNER_ID]["status"] == "dry_run"
    assert {b["ticker"] for b in res["books"][SYS_FACTOR_CORE_OWNER_ID]["buys"]} == {"VT", "AVGE", "IEF"}
    assert unpersisted.executed == []
    assert db.perf_query.upserts == []


@pytest.mark.asyncio
async def test_live_run_executes_trades_stamps_decision_id_and_upserts_performance():
    from core.time_utils import EASTERN_TZ

    now = datetime(2027, 1, 4, 10, 0, tzinfo=EASTERN_TZ)
    db = _FakeDB()
    portfolio = _FakePortfolio(SYS_SECTOR_MOM_VOLSCALED_OWNER_ID)

    with (
        patch("tasks.allocation_books_task.get_db_client", return_value=db),
        patch("tasks.allocation_books_task.get_or_create_system_portfolio", AsyncMock(return_value=portfolio)),
        patch("tasks.allocation_books_task.MarketDataManager", return_value=_FakeMDM()),
    ):
        res = await run_allocation_books_task(owners=[SYS_SECTOR_MOM_VOLSCALED_OWNER_ID], now=now)

    book = res["books"][SYS_SECTOR_MOM_VOLSCALED_OWNER_ID]
    assert res["status"] == "success"
    assert book["status"] == "executed"
    assert len(portfolio.executed) >= 1
    expected_dec = monthly_decision_id(SYS_SECTOR_MOM_VOLSCALED_OWNER_ID, now.date())
    assert all(call["decision_id"] == expected_dec for call in portfolio.executed)
    assert all(call["reasoning_source"] == "mechanical" for call in portfolio.executed)
    assert len(portfolio.snapshots) == 1
    assert book["remaining_cash"] == pytest.approx(portfolio.cash_balance)


@pytest.mark.asyncio
async def test_one_book_exception_does_not_block_siblings():
    from core.time_utils import EASTERN_TZ

    now = datetime(2027, 1, 4, 10, 0, tzinfo=EASTERN_TZ)
    db = _FakeDB()
    good = _FakePortfolio(SYS_FACTOR_CORE_OWNER_ID)

    async def _loader(owner_id: str):
        if owner_id == SYS_TREND_TSM_OWNER_ID:
            raise RuntimeError("boom")
        return good

    with (
        patch("tasks.allocation_books_task.get_db_client", return_value=db),
        patch("tasks.allocation_books_task.get_or_create_system_portfolio", side_effect=_loader),
        patch("tasks.allocation_books_task.MarketDataManager", return_value=_FakeMDM()),
    ):
        res = await run_allocation_books_task(owners=[SYS_TREND_TSM_OWNER_ID, SYS_FACTOR_CORE_OWNER_ID], now=now)

    assert res["status"] == "partial"
    assert res["books"][SYS_TREND_TSM_OWNER_ID]["status"] == "error"
    assert res["books"][SYS_FACTOR_CORE_OWNER_ID]["status"] == "executed"


@pytest.mark.asyncio
async def test_failed_execute_trade_reports_error_status():
    from core.time_utils import EASTERN_TZ

    now = datetime(2027, 1, 4, 10, 0, tzinfo=EASTERN_TZ)
    db = _FakeDB()
    portfolio = _FakePortfolio(SYS_FACTOR_CORE_OWNER_ID)
    portfolio.execute_trade = AsyncMock(return_value=None)  # type: ignore[method-assign]

    with (
        patch("tasks.allocation_books_task.get_db_client", return_value=db),
        patch("tasks.allocation_books_task.get_or_create_system_portfolio", AsyncMock(return_value=portfolio)),
        patch("tasks.allocation_books_task.MarketDataManager", return_value=_FakeMDM()),
    ):
        res = await run_allocation_books_task(owners=[SYS_FACTOR_CORE_OWNER_ID], now=now)

    assert res["status"] == "error"
    assert res["books"][SYS_FACTOR_CORE_OWNER_ID]["status"] == "error"
    assert portfolio.snapshots == []


@pytest.mark.asyncio
async def test_failed_sell_aborts_buys_and_skips_snapshot():
    from core.time_utils import EASTERN_TZ

    now = datetime(2027, 1, 4, 10, 0, tzinfo=EASTERN_TZ)
    db = _FakeDB()
    portfolio = _FakePortfolio(SYS_FACTOR_CORE_OWNER_ID, cash=0.0)
    portfolio.positions = {"SPY": SimpleNamespace(ticker="SPY", quantity=100, average_cost_basis=100.0)}
    calls: list[str] = []

    async def _fail_sells(**kwargs):
        calls.append(f"{kwargs['signal']}:{kwargs['ticker']}")
        return None if kwargs["signal"] == "SELL" else "trade-uuid-buy"

    portfolio.execute_trade = _fail_sells  # type: ignore[method-assign]

    with (
        patch("tasks.allocation_books_task.get_db_client", return_value=db),
        patch("tasks.allocation_books_task.get_or_create_system_portfolio", AsyncMock(return_value=portfolio)),
        patch("tasks.allocation_books_task.MarketDataManager", return_value=_FakeMDM()),
    ):
        res = await run_allocation_books_task(owners=[SYS_FACTOR_CORE_OWNER_ID], now=now)

    assert res["status"] == "error"
    assert calls == ["SELL:SPY"]
    assert portfolio.snapshots == []


@pytest.mark.asyncio
async def test_force_allows_resuming_partially_rebalanced_monthly_book():
    from core.time_utils import EASTERN_TZ

    now = datetime(2027, 1, 4, 10, 0, tzinfo=EASTERN_TZ)
    pid = "00000000-0000-0000-0000-000000000010"
    dec_id = monthly_decision_id(SYS_TREND_TSM_OWNER_ID, now.date())
    db = _FakeDB(trades=[{"id": "t1", "portfolio_id": pid, "decision_id": dec_id}])
    portfolio = _FakePortfolio(SYS_TREND_TSM_OWNER_ID, pid=pid)

    with (
        patch("tasks.allocation_books_task.get_db_client", return_value=db),
        patch("tasks.allocation_books_task.get_or_create_system_portfolio", AsyncMock(return_value=portfolio)),
        patch("tasks.allocation_books_task.MarketDataManager", return_value=_FakeMDM()),
    ):
        res = await run_allocation_books_task(owners=[SYS_TREND_TSM_OWNER_ID], now=now, force=True)

    assert res["books"][SYS_TREND_TSM_OWNER_ID]["status"] == "executed"
    assert len(portfolio.executed) > 0
