"""Regression tests for Slice 1: engine money, equity, and receipt guards.

All tests are hermetic (<100ms, zero sockets/DNS/sleep).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

ET = ZoneInfo("America/New_York")


@pytest.fixture(autouse=True)
def _clear_account_cache(monkeypatch):
    monkeypatch.setattr("execution.alpaca_broker._ACCOUNT_NUMBERS", {})


# ---------------------------------------------------------------------------
# 1. PEAD: fail closed on missing quote + once-per-day ET idempotency + ET date
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pead_skips_candidate_when_live_price_missing(tmp_path, monkeypatch):
    from tasks import pead_drift_task as task

    monkeypatch.setattr(task, "PEAD_RUN_STATE_PATH", tmp_path / "pead.date")
    mock_db = MagicMock()
    mock_portfolio = MagicMock(
        id="pf-pead",
        owner_id="sys-pead-drift",
        cash_balance=10000.0,
        sma=10000.0,
        positions={},
        metrics=MagicMock(buying_power=10000.0, realized=10000.0, total_equity=10000.0, excess_liquidity=10000.0),
    )
    mock_portfolio.initialize = AsyncMock()
    mock_portfolio.execute_trade = AsyncMock()
    mock_portfolio.save_metrics = AsyncMock()
    cands = [
        {
            "ticker": "MISS",
            "sue_score": 4.0,
            "report_date": "2026-12-15",
            "target_consensus_price": 250.0,
        }
    ]
    jev_eval = {"is_qualified": True, "confidence": 85.0, "choice": "QUALIFIED"}

    with (
        patch("tasks.pead_drift_task.get_db_client", return_value=mock_db),
        patch("tasks.pead_drift_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.pead_drift_task.load_open_shorts", return_value=[]),
        patch("tasks.pead_drift_task._refresh_pead_history", new_callable=AsyncMock),
        patch("tasks.pead_drift_task.fetch_pead_candidates_for_evaluation", return_value=cands),
        patch("tasks.pead_drift_task.fetch_pead_short_candidates_for_evaluation", return_value=[]),
        patch("tasks.pead_drift_task.evaluate_candidate_with_jev", new_callable=AsyncMock, return_value=jev_eval),
        patch("tasks.pead_drift_task.fetch_current_price", return_value=0.0),
    ):
        res = await task.run_pead_drift_task(dry_run=False, now=datetime(2026, 12, 16, 10, 0, tzinfo=ET))

    assert res["status"] == "success"
    assert res["buys"] == []
    mock_portfolio.execute_trade.assert_not_called()


@pytest.mark.asyncio
async def test_pead_runs_once_per_et_day(tmp_path, monkeypatch):
    from tasks import pead_drift_task as task

    monkeypatch.setattr(task, "PEAD_RUN_STATE_PATH", tmp_path / "pead.date")
    mock_db = MagicMock()
    mock_portfolio = MagicMock(
        id="pf-pead",
        owner_id="sys-pead-drift",
        cash_balance=10000.0,
        sma=10000.0,
        positions={},
        metrics=MagicMock(buying_power=10000.0, realized=10000.0, total_equity=10000.0, excess_liquidity=10000.0),
    )
    mock_portfolio.initialize = AsyncMock()
    mock_portfolio.save_metrics = AsyncMock()
    jev_mock = AsyncMock(return_value={"is_qualified": False, "confidence": 40.0, "choice": "DISQUALIFIED"})

    with (
        patch("tasks.pead_drift_task.get_db_client", return_value=mock_db),
        patch("tasks.pead_drift_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.pead_drift_task.load_open_shorts", return_value=[]),
        patch("tasks.pead_drift_task._refresh_pead_history", new_callable=AsyncMock),
        patch("tasks.pead_drift_task.fetch_pead_candidates_for_evaluation", return_value=[]),
        patch("tasks.pead_drift_task.fetch_pead_short_candidates_for_evaluation", return_value=[]),
        patch("tasks.pead_drift_task.evaluate_candidate_with_jev", jev_mock),
    ):
        first = await task.run_pead_drift_task(dry_run=False, now=datetime(2026, 12, 16, 9, 40, tzinfo=ET))
        second = await task.run_pead_drift_task(dry_run=False, now=datetime(2026, 12, 16, 9, 45, tzinfo=ET))

    assert first["status"] == "success"
    assert second["status"] == "skipped"
    assert second["reason"] == "already_ran_today"


# ---------------------------------------------------------------------------
# 2. mtm_loop: TOCTOU, unpriced skip, short excess_liquidity, heartbeat
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mtm_cycle_fetches_fresh_portfolios_after_quotes_and_writes_heartbeat(tmp_path, monkeypatch):
    from execution import mtm_loop

    hb = tmp_path / "mtm_loop.heartbeat"
    monkeypatch.setattr(mtm_loop, "HEARTBEAT_PATH", hb)

    calls: list[str] = []

    class _FakeTable:
        def __init__(self, name: str, store: dict):
            self.name = name
            self.store = store
            self.updated = None
            self.eq_id = None

        def select(self, *_a, **_k):
            return self

        def eq(self, col, val):
            if col == "id":
                self.eq_id = val
            return self

        def is_(self, *_a, **_k):
            return self

        def update(self, payload):
            self.updated = payload
            return self

        def execute(self):
            if self.updated is not None:
                self.store["updates"].append((self.eq_id, self.updated))
                return SimpleNamespace(data=[self.updated])
            if self.name == "portfolios":
                calls.append("portfolios")
                cash = 10000.0 if calls.count("portfolios") == 1 else 6000.0
                return SimpleNamespace(
                    data=[{"id": "p1", "owner_id": "deepseek-flash", "cash_balance": cash, "total_equity": 10000.0}]
                )
            if self.name == "portfolio_positions":
                return SimpleNamespace(
                    data=[{"portfolio_id": "p1", "ticker": "AAPL", "quantity": 20, "average_cost_basis": 190.0}]
                )
            if self.name == "trades":
                return SimpleNamespace(data=[{"portfolio_id": "p1", "ticker": "SPY", "quantity": 10, "price": 500.0}])
            return SimpleNamespace(data=[])

    store: dict = {"updates": []}
    client = SimpleNamespace(table=lambda name: _FakeTable(name, store))

    async def _fake_quotes(_tickers, force_refresh=True):
        calls.append("quotes")
        return {
            "AAPL": SimpleNamespace(exists=True, price=200.0, market_cap=3e12),
            "SPY": SimpleNamespace(exists=True, price=490.0, market_cap=5e11),
        }

    mdm = SimpleNamespace(get_quotes=_fake_quotes)
    await mtm_loop.run_mtm_cycle(mdm, client)

    assert calls.index("portfolios") < calls.index("quotes")
    assert calls.count("portfolios") == 2
    assert len(store["updates"]) == 1
    _pid, payload = store["updates"][0]
    # Fresh cash=6000 + AAPL (20*200=4000) + SPY short unrealized ((500-490)*10=+100) = 10100
    assert payload["total_equity"] == pytest.approx(10100.0)
    assert payload["excess_liquidity"] == pytest.approx(6100.0)
    assert hb.is_file()
    assert "T" in hb.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_mtm_update_skips_portfolio_when_held_ticker_unpriced():
    from execution import mtm_loop

    updates: list[dict] = []

    class _FakeTable:
        def __init__(self, name: str):
            self.name = name
            self.updated = None

        def select(self, *_a, **_k):
            return self

        def eq(self, *_a, **_k):
            return self

        def is_(self, *_a, **_k):
            return self

        def update(self, payload):
            self.updated = payload
            return self

        def execute(self):
            if self.updated is not None:
                updates.append(self.updated)
                return SimpleNamespace(data=[self.updated])
            if self.name == "portfolios":
                return SimpleNamespace(
                    data=[{"id": "p1", "owner_id": "deepseek-flash", "cash_balance": 2000.0, "total_equity": 10500.0}]
                )
            if self.name == "portfolio_positions":
                return SimpleNamespace(
                    data=[
                        {"portfolio_id": "p1", "ticker": "AAPL", "quantity": 10, "average_cost_basis": 100.0},
                        {"portfolio_id": "p1", "ticker": "MSFT", "quantity": 10, "average_cost_basis": 200.0},
                    ]
                )
            return SimpleNamespace(data=[])

    client = SimpleNamespace(table=lambda name: _FakeTable(name))
    await mtm_loop.update_portfolio_mtm(client, {"AAPL": 150.0})

    assert updates == []


@pytest.mark.asyncio
async def test_mtm_writes_heartbeat_when_no_active_portfolios(tmp_path, monkeypatch):
    from execution import mtm_loop

    hb = tmp_path / "mtm_idle.heartbeat"
    monkeypatch.setattr(mtm_loop, "HEARTBEAT_PATH", hb)
    client = MagicMock()
    client.table.return_value.select.return_value.execute.return_value = SimpleNamespace(data=[])

    await mtm_loop.run_mtm_cycle(SimpleNamespace(), client)
    assert hb.is_file()


# ---------------------------------------------------------------------------
# 3. sector_execution: partial-retry cash + unpriced exit equity guard
# ---------------------------------------------------------------------------


class _SectorEntryFakeTable:
    def __init__(self, name: str, prior_leg: dict, inserted_trades: list[dict], portfolio_updates: list[dict]):
        self.name = name
        self.prior_leg = prior_leg
        self.inserted_trades = inserted_trades
        self.portfolio_updates = portfolio_updates
        self.op: str | None = None
        self.payload: dict | None = None

    def select(self, *_a, **_k):
        self.op = "select"
        return self

    def eq(self, *_a, **_k):
        return self

    def in_(self, *_a, **_k):
        return self

    def gte(self, *_a, **_k):
        return self

    def lt(self, *_a, **_k):
        return self

    def order(self, *_a, **_k):
        return self

    def range(self, *_a, **_k):
        return self

    def insert(self, payload):
        self.op = "insert"
        self.payload = payload
        return self

    def upsert(self, payload, **_k):
        self.op = "upsert"
        self.payload = payload
        return self

    def update(self, payload):
        self.op = "update"
        self.payload = payload
        return self

    def execute(self):
        if self.op == "insert" and self.name == "trades" and self.payload is not None:
            self.inserted_trades.append(self.payload)
            return SimpleNamespace(data=[self.payload])
        if self.op == "update" and self.name == "portfolios" and self.payload is not None:
            self.portfolio_updates.append(self.payload)
            return SimpleNamespace(data=[self.payload])
        if self.op == "select" and self.name == "trades":
            return SimpleNamespace(data=[self.prior_leg], count=1)
        return SimpleNamespace(data=[], count=0)


@pytest.mark.asyncio
async def test_sector_entry_partial_retry_derives_cash_from_full_ledger():
    from execution import sector_execution as se

    portfolio_updates: list[dict] = []
    inserted_trades: list[dict] = []
    prior_leg = {
        "id": "leg-xlf",
        "portfolio_id": "p1",
        "ticker": "XLF",
        "signal": "BUY",
        "quantity": 10,
        "price": 50.0,
        "total_cost": 500.0,
        "executed_at": "2026-12-07T14:35:00+00:00",
        "realized_pnl": None,
    }
    client = SimpleNamespace(
        table=lambda name: _SectorEntryFakeTable(name, prior_leg, inserted_trades, portfolio_updates)
    )
    portfolio = SimpleNamespace(id="p1", cash_balance=10000.0)

    res = await se.execute_mechanical_sector_entry_impl(
        owner_id="sys-sector-naive-momentum",
        sectors=["XLF", "XLK"],
        week_start_date="2026-12-07",
        price_map={"XLF": 50.0, "XLK": 100.0},
        slippage_bps=0.0,
        now=datetime(2026, 12, 7, 10, 0, tzinfo=ET),
        get_db_fn=lambda: client,
        get_portfolio_fn=AsyncMock(return_value=portfolio),
    )

    assert res["status"] == "success"
    assert [t["ticker"] for t in inserted_trades] == ["XLK"]
    assert portfolio_updates
    # Initial 10000 - XLF (500, already booked before crash) - XLK (5000) = 4500
    assert portfolio_updates[-1]["cash_balance"] == pytest.approx(4500.0)
    assert portfolio_updates[-1]["total_equity"] == pytest.approx(10000.0)


@pytest.mark.asyncio
async def test_sector_exit_does_not_overwrite_equity_when_open_leg_unpriced():
    from execution import sector_execution as se

    portfolio_updates: list[dict] = []
    perf_upserts: list[dict] = []
    rows = [
        {
            "id": "e1",
            "portfolio_id": "p1",
            "ticker": "XLF",
            "signal": "BUY",
            "quantity": 10,
            "price": 100.0,
            "total_cost": 1000.0,
            "executed_at": "2026-12-07T14:35:00+00:00",
            "realized_pnl": None,
        },
        {
            "id": "e2",
            "portfolio_id": "p1",
            "ticker": "XLK",
            "signal": "BUY",
            "quantity": 10,
            "price": 200.0,
            "total_cost": 2000.0,
            "executed_at": "2026-12-07T14:35:00+00:00",
            "realized_pnl": None,
        },
    ]

    class _FakeTable:
        def __init__(self, name: str):
            self.name = name
            self.op = None
            self.payload = None

        def select(self, *_a, **_k):
            self.op = "select"
            return self

        def eq(self, *_a, **_k):
            return self

        def order(self, *_a, **_k):
            return self

        def range(self, *_a, **_k):
            return self

        def match(self, *_a, **_k):
            return self

        def delete(self):
            self.op = "delete"
            return self

        def insert(self, payload):
            self.op = "insert"
            self.payload = payload
            return self

        def update(self, payload):
            self.op = "update"
            self.payload = payload
            return self

        def upsert(self, payload, **_k):
            self.op = "upsert"
            self.payload = payload
            return self

        def execute(self):
            if self.op == "select" and self.name == "trades":
                return SimpleNamespace(data=rows, count=len(rows))
            if self.op == "update" and self.name == "portfolios":
                portfolio_updates.append(self.payload)
            if self.op == "upsert" and self.name == "portfolio_performance":
                perf_upserts.append(self.payload)
            return SimpleNamespace(data=[], count=0)

    client = SimpleNamespace(table=lambda name: _FakeTable(name))
    portfolio = SimpleNamespace(id="p1", cash_balance=7000.0)

    await se.execute_mechanical_sector_exit_impl(
        owner_id="sys-sector-naive-momentum",
        week_end_date="2026-12-11",
        price_map={"XLF": 110.0},  # XLK intentionally unpriced
        slippage_bps=0.0,
        now=datetime(2026, 12, 11, 15, 30, tzinfo=ET),
        get_db_fn=lambda: client,
        get_portfolio_fn=AsyncMock(return_value=portfolio),
    )

    assert all("total_equity" not in u for u in portfolio_updates)
    assert perf_upserts == []


# ---------------------------------------------------------------------------
# 4. UTC -> America/New_York date check in intraday_portfolio
# ---------------------------------------------------------------------------


def test_et_today_date_uses_new_york_not_utc():
    from tasks import frontier_tech_task, max_pain_task, pead_drift_task, smid_compounder_task
    from trading import intraday_portfolio

    # Verify modules import EASTERN_TZ or use America/New_York in source
    for mod in (pead_drift_task, max_pain_task, smid_compounder_task, frontier_tech_task, intraday_portfolio):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        assert "date.today()" not in src, f"{mod.__name__} still uses UTC date.today()"
        assert 'now.strftime("%Y-%m-%d")' not in src, f"{mod.__name__} still formats UTC now"


# ---------------------------------------------------------------------------
# 5. attestation, flatten, receipt_loop, migration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_drain_pending_receipts_enforces_shortability_preflight(monkeypatch):
    from execution import attestation as att

    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "session_open_utc_iso", lambda *a, **k: "2026-12-07T14:30:00+00:00")
    parked = [
        {
            "client_order_id": "sys-pead-drift__HARD__SHORT__t-1",
            "trade_id": "t-1",
            "symbol": "HARD",
            "side": "sell",
            "ledger_signal": "SHORT",
            "status": att.PENDING_OPEN,
        }
    ]
    from tests.test_receipt_routing import FakeClient, FakeSB, _broker

    primary = FakeClient(account="PA3PRIMARY", shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = FakeSB(parked=parked)

    sent = await att.drain_pending_receipts(sb=sb, broker=broker, now_utc=datetime(2026, 12, 7, 15, 0, tzinfo=UTC))

    assert sent == 0
    assert primary.requests == []
    assert secondary.requests == []
    assert any(r.get("status") == "REJECTED" for r in sb.written)


@pytest.mark.asyncio
async def test_drain_pending_receipts_claims_before_submit(monkeypatch):
    from execution import attestation as att
    from tests.test_receipt_routing import FakeClient, FakeSB, _broker

    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "session_open_utc_iso", lambda *a, **k: "2026-12-07T14:30:00+00:00")
    monkeypatch.setattr(att, "claim_receipt", lambda *a, **k: False)
    parked = [
        {
            "client_order_id": "deepseek-flash__SPY__BUY__t-1",
            "trade_id": "t-1",
            "symbol": "SPY",
            "side": "buy",
            "ledger_signal": "BUY",
            "status": att.PENDING_OPEN,
        }
    ]
    primary = FakeClient(account="PA3PRIMARY")
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = FakeSB(parked=parked)

    sent = await att.drain_pending_receipts(sb=sb, broker=broker, now_utc=datetime(2026, 12, 7, 15, 0, tzinfo=UTC))
    assert sent == 0
    assert primary.requests == []


@pytest.mark.asyncio
async def test_flatten_fails_closed_when_attempts_read_fails():
    from execution import flatten as fl
    from tests.test_receipt_routing import FakeClient, FakeSB, _broker

    primary = FakeClient(account="PA3PRIMARY", positions=[("QQQ", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = FakeSB(fail_tables={"order_attestations"})
    now = datetime(2026, 12, 7, 20, 58, tzinfo=UTC)

    assert fl._flatten_attempts(sb, now) is None
    res = await fl.flatten_receipts(broker=broker, sb=sb, now_utc=now)
    assert res == []
    assert primary.requests == []


@pytest.mark.asyncio
async def test_flatten_refreshes_keep_targets_each_round(monkeypatch):
    from execution import flatten as fl
    from tests.test_receipt_routing import FakeClient, FakeSB, _broker

    primary = FakeClient(account="PA3PRIMARY", positions=[("XBI", 1), ("QQQ", 1)], shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = FakeSB(portfolios=[{"id": "p1", "owner_id": "deepseek-flash"}], portfolio_positions=[])
    calls = 0

    def _fake_keep(_sb, _client):
        nonlocal calls
        calls += 1
        return {"XBI": 1} if calls >= 2 else {}

    monkeypatch.setattr(fl, "keep_targets", _fake_keep)
    await fl.flatten_receipts(broker=broker, sb=sb, now_utc=datetime(2026, 12, 7, 20, 58, tzinfo=UTC))
    assert calls >= 2


@pytest.mark.asyncio
async def test_receipt_loop_drains_before_flatten_in_close_window():
    from execution import receipt_loop

    order: list[str] = []
    now_et = datetime(2026, 12, 7, 15, 58, 0, tzinfo=ET)
    close_et = datetime(2026, 12, 7, 16, 0, 0, tzinfo=ET)

    class _FakeCal:
        def session_for(self, _d):
            return (datetime(2026, 12, 7, 9, 30, 0, tzinfo=ET), close_et)

    seen_kwargs: list[dict] = []

    async def _drain_unattested(**kwargs):
        order.append("drain_unattested")
        seen_kwargs.append(kwargs)
        return 0

    async def _drain_pending():
        order.append("drain_pending")
        return 0

    async def _flatten(close_et=None):
        order.append("flatten")
        return []

    async def _stop(_secs):
        raise asyncio.CancelledError

    fake_dt = MagicMock()
    fake_dt.now.return_value = now_et
    with (
        patch("execution.receipt_loop.datetime", fake_dt),
        patch("execution.receipt_loop.asyncio.sleep", side_effect=_stop),
        patch("trading.market_calendar.get_market_calendar", return_value=_FakeCal()),
        patch("execution.attestation.drain_unattested_trades", side_effect=_drain_unattested),
        patch("execution.attestation.drain_pending_receipts", side_effect=_drain_pending),
        patch("execution.attestation.flatten_receipts", side_effect=_flatten),
        patch("execution.attestation.alert_unmirrored_session", return_value=0),
        patch("core.db.get_db_client", return_value=None),
        pytest.raises(asyncio.CancelledError),
    ):
        await receipt_loop.run_receipt_loop(interval_seconds=30)

    assert order == ["drain_unattested", "flatten"]
    assert seen_kwargs == [{"statuses": (None, "ERROR"), "close_et": close_et}]


def test_receipt_conflict_fails_closed_on_label_fallback():
    from execution import flatten as fl
    from execution.venue_side import PRIMARY
    from tests.test_receipt_routing import FakeSB

    sb = FakeSB(
        recent_trades=[
            {
                "symbol": "SPY",
                "venue_account": "PA3PRIMARY",
                "status": "SUBMITTING",
                "submitted_at": "2026-12-07T20:57:00+00:00",
                "refreshed_at": "2026-12-07T20:57:00+00:00",
            }
        ]
    )
    reason = fl._receipt_conflict(sb, datetime(2026, 12, 7, 20, 58, tzinfo=UTC), PRIMARY, "SPY")
    assert reason is not None


def test_write_row_refuses_downgrade_from_filled():
    from execution import receipt_book

    upserts: list[dict] = []

    class _FakeTable:
        def __init__(self):
            self.op = None

        def select(self, *_a, **_k):
            self.op = "select"
            return self

        def eq(self, *_a, **_k):
            return self

        def limit(self, *_a, **_k):
            return self

        def upsert(self, row, **_k):
            self.op = "upsert"
            upserts.append(row)
            return self

        def execute(self):
            if self.op == "select":
                return SimpleNamespace(data=[{"status": "FILLED"}])
            return SimpleNamespace(data=[])

    sb = SimpleNamespace(table=lambda _name: _FakeTable())
    receipt_book.write_row(sb, {"client_order_id": "cid-1", "status": "SUBMITTED"})
    assert upserts == []


def test_migration_20261220160000_contents():
    mig = (
        Path(__file__).resolve().parents[3]
        / "db"
        / "migrations"
        / "20261220160000_harden_order_attestations_and_rpc_fixes.sql"
    )
    assert mig.is_file()
    sql = mig.read_text(encoding="utf-8")
    assert "CHECK" in sql and "NOT VALID" in sql
    assert "BEFORE UPDATE" in sql and "order_attestations" in sql
    assert "close_daily_session_leg" in sql
    assert "v_entry_cost" in sql
    assert "REVOKE ALL ON FUNCTION public.close_daily_session_leg" in sql
    assert "GRANT EXECUTE ON FUNCTION public.close_daily_session_leg" in sql
