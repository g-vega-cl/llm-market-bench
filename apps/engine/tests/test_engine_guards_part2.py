"""Regression tests (part 2) for Slice 1: engine money, equity, and receipt guards.

All tests are hermetic (<100ms, zero sockets/DNS/sleep).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest


@pytest.fixture(autouse=True)
def _clear_account_cache(monkeypatch):
    monkeypatch.setattr("execution.alpaca_broker._ACCOUNT_NUMBERS", {})


# ---------------------------------------------------------------------------
# 6. attestation_reconciler: -rN suffix, duplicate_of SELECT, pagination
# ---------------------------------------------------------------------------


def test_reconciler_strips_retry_suffix_and_selects_duplicate_of():
    from audit import attestation_reconciler as rec

    tid = str(uuid4())
    assert rec._trade_id_from_client_order_id(f"deepseek-flash__SPY__BUY__{tid}-r2") == tid
    assert rec._trade_id_from_client_order_id(f"deepseek-flash__SPY__BUY__{tid}-r12") == tid

    selected: list[str] = []

    class _FakeTable:
        def select(self, cols):
            selected.append(cols)
            return self

        def or_(self, *_a):
            return self

        def execute(self):
            return SimpleNamespace(data=[])

    rec.stamp_trades(SimpleNamespace(table=lambda _n: _FakeTable()))
    assert selected and "duplicate_of" in selected[0]


def test_reconciler_fetch_venue_records_paginates_activities():
    from audit import attestation_reconciler as rec

    page1 = [{"id": f"act-{i}", "activity_type": "FILL", "order_id": f"o-{i}"} for i in range(100)]
    page2 = [{"id": "act-100", "activity_type": "FILL", "order_id": "o-100"}]
    seen_tokens: list[str | None] = []

    def _fake_get(_url, headers=None, params=None, timeout=30):
        seen_tokens.append(params.get("page_token"))
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.json.return_value = page2 if params.get("page_token") else page1
        return resp

    fake_client = SimpleNamespace(get_orders=lambda _req: [])
    with patch("requests.get", side_effect=_fake_get):
        _orders, activities = rec.fetch_venue_records(fake_client, key="k", secret="s")

    assert len(activities) == 101
    assert seen_tokens == [None, "act-99"]


# ---------------------------------------------------------------------------
# 7. alpaca_broker: UNKNOWN not written to trades, SHORT preflight, ERROR replace
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_alpaca_broker_does_not_write_unknown_to_trades():
    from execution.alpaca_broker import AlpacaBroker
    from execution.receipt_book import RECEIPT_UNKNOWN
    from execution.venue_side import PRIMARY, SECONDARY

    primary = MagicMock()
    secondary = MagicMock()
    broker = AlpacaBroker(client=primary, secondary=secondary, sb_client=MagicMock())
    broker._clients = {PRIMARY: primary, SECONDARY: secondary}
    broker._update_trade = AsyncMock(return_value=True)

    with (
        patch("execution.alpaca_broker.existing_receipt", return_value={"status": RECEIPT_UNKNOWN}),
        patch("execution.attestation.session_is_open", return_value=True),
    ):
        res = await broker.submit_market_order("t-1", "SPY", 1, "BUY", "deepseek-flash")

    assert res["status"] == RECEIPT_UNKNOWN
    broker._update_trade.assert_not_awaited()
    primary.submit_order.assert_not_called()


@pytest.mark.asyncio
async def test_alpaca_broker_submitting_prior_returns_without_second_claim():
    from execution.alpaca_broker import AlpacaBroker
    from execution.receipt_book import SUBMITTING
    from execution.venue_side import PRIMARY, SECONDARY

    primary = MagicMock()
    secondary = MagicMock()
    broker = AlpacaBroker(client=primary, secondary=secondary, sb_client=MagicMock())
    broker._clients = {PRIMARY: primary, SECONDARY: secondary}
    broker._update_trade = AsyncMock(return_value=True)

    with (
        patch("execution.alpaca_broker.existing_receipt", return_value={"status": SUBMITTING, "order_id": None}),
        patch("execution.alpaca_broker.claim_receipt") as mock_claim,
        patch("execution.attestation.session_is_open", return_value=True),
    ):
        res = await broker.submit_market_order("t-1", "SPY", 1, "BUY", "deepseek-flash")

    assert res["skipped"] == "already_claimed"
    mock_claim.assert_not_called()


# ---------------------------------------------------------------------------
# 8. sync_alpaca_orders: retry CID and primary fallback for non-shortable SELL
# ---------------------------------------------------------------------------


ET = ZoneInfo("America/New_York")


def test_sync_lookup_checks_retry_suffix_and_primary_fallback():
    from scripts import sync_alpaca_orders as sync

    class _NotFound(Exception):
        status_code = 404

    with patch.object(sync, "APIError", _NotFound):
        err_404 = _NotFound('{"message": "not found"}')
        found_order = SimpleNamespace(id="ord-r2", status="filled")

        primary = MagicMock()
        primary.get_order_by_client_id.side_effect = [err_404, found_order]
        secondary = MagicMock()
        secondary.get_order_by_client_id.side_effect = err_404

        counts = {"skipped": 0, "errors": 0}
        order = sync._lookup_order_by_client_id_with_fallbacks(
            {"primary": primary, "secondary": secondary},
            "t-1",
            "sys-pead-drift__XBI__SELL__t-1",
            counts,
        )
    assert order is found_order


# ---------------------------------------------------------------------------
# 9. daily_session_reads.latest_trade orders descending and limits 1
# ---------------------------------------------------------------------------


def test_latest_trade_orders_desc_and_limits_one():
    from execution import daily_session_reads as reads

    calls: list[tuple] = []

    class _FakeTable:
        def select(self, *_a):
            return self

        def eq(self, *_a):
            return self

        def order(self, col, desc=False):
            calls.append(("order", col, desc))
            return self

        def limit(self, n):
            calls.append(("limit", n))
            return self

        def execute(self):
            return SimpleNamespace(data=[{"id": "t2", "executed_at": "2026-12-10T15:00:00Z"}])

    row = reads.latest_trade(SimpleNamespace(table=lambda _n: _FakeTable()), "pf-1", "BUY")
    assert row and row["id"] == "t2"
    assert ("order", "executed_at", True) in calls
    assert ("limit", 1) in calls


# ---------------------------------------------------------------------------
# 10. system_shorts: FIFO desync fix + realized preservation + pagination
# ---------------------------------------------------------------------------


def test_load_open_shorts_does_not_desync_on_closed_short_and_paginates():
    from execution.system_shorts import load_open_shorts

    filler = [
        {
            "id": f"fill-{i}",
            "ticker": "ZZZ",
            "signal": "SHORT",
            "quantity": 1,
            "price": 10.0,
            "realized_pnl": 1.0,
            "executed_at": "2026-11-01T14:30:00Z",
        }
        for i in range(1000)
    ]
    rows = [
        *filler,
        {
            "id": "s1",
            "ticker": "SPY",
            "signal": "SHORT",
            "quantity": 10,
            "price": 500.0,
            "realized_pnl": 20.0,
            "executed_at": "2026-12-01T14:30:00Z",
        },
        {
            "id": "s2",
            "ticker": "SPY",
            "signal": "SHORT",
            "quantity": 5,
            "price": 510.0,
            "realized_pnl": None,
            "executed_at": "2026-12-02T14:30:00Z",
        },
        {
            "id": "c1",
            "ticker": "SPY",
            "signal": "COVER",
            "quantity": 10,
            "price": 498.0,
            "realized_pnl": 20.0,
            "executed_at": "2026-12-03T14:30:00Z",
        },
    ]
    range_calls: list[tuple[int, int]] = []

    class _FakeTable:
        def select(self, *_a):
            return self

        def eq(self, *_a):
            return self

        def in_(self, *_a):
            return self

        def order(self, *_a, **_k):
            return self

        def range(self, start, end):
            range_calls.append((start, end))
            self._slice = (start, end + 1)
            return self

        def execute(self):
            s, e = getattr(self, "_slice", (0, len(rows)))
            return SimpleNamespace(data=rows[s:e])

    shorts = load_open_shorts(SimpleNamespace(table=lambda _n: _FakeTable()), "pf-1")
    assert range_calls == [(0, 999), (1000, 1999)]
    assert len(shorts) == 1
    assert shorts[0].trade_id == "s2"
    assert shorts[0].quantity == 5


@pytest.mark.asyncio
async def test_execute_short_cover_preserves_realized_when_longs_open():
    from execution.system_shorts import OpenShort, execute_short_cover

    portfolio_updates: list[dict] = []

    class _FakeTable:
        def __init__(self, name: str):
            self.name = name
            self.op = None
            self.payload = None

        def insert(self, payload):
            self.op = "insert"
            self.payload = payload
            return self

        def update(self, payload):
            self.op = "update"
            self.payload = payload
            return self

        def select(self, *_a):
            self.op = "select"
            return self

        def eq(self, *_a):
            return self

        def execute(self):
            if self.op == "select" and self.name == "portfolio_positions":
                return SimpleNamespace(data=[{"ticker": "AAPL", "quantity": 5}])
            if self.op == "update" and self.name == "portfolios":
                portfolio_updates.append(self.payload)
            return SimpleNamespace(data=[])

    portfolio = SimpleNamespace(id="pf-1", owner_id="sys-pead-drift", cash_balance=5000.0, positions={})
    lot = OpenShort(trade_id="s-1", ticker="SPY", quantity=2, entry_price=500.0)
    await execute_short_cover(
        SimpleNamespace(table=lambda n: _FakeTable(n)),
        portfolio,
        open_short=lot,
        price=490.0,
        skip_alpaca_mirror=True,
    )
    assert portfolio_updates and "realized" not in portfolio_updates[0]
    assert portfolio_updates[0]["cash_balance"] == pytest.approx(5020.0)


@pytest.mark.asyncio
async def test_daily_session_settle_stale_short_submits_cover_receipt():
    from execution import daily_session_orders as dso

    lane = SimpleNamespace(ticker="SPY", mirror=True)
    short_row = {"id": "sh-1", "executed_at": "2026-12-01T14:30:00Z", "quantity": 3, "price": 500.0}
    with (
        patch.object(dso, "reconcile_pending", return_value=([], [])),
        patch.object(dso.reads, "position", return_value=None),
        patch.object(dso.reads, "open_short", return_value=short_row),
        patch.object(dso, "close_short", return_value=(30.0, "settle-cov", True)),
        patch.object(dso, "_submit", new_callable=AsyncMock) as mock_submit,
    ):
        settled = await dso._settle_stale_leg(
            lane,
            MagicMock(),
            {"id": "pf-1", "owner_id": "sys-daily-spy-deepseek-flash"},
            490.0,
            date(2026, 12, 7),
            "ts",
        )
    assert settled is True
    mock_submit.assert_awaited_once()
    assert mock_submit.await_args.args[4] == "COVER"


@pytest.mark.asyncio
async def test_horizon_entry_defers_reentry_when_exit_fails():
    from execution import sector_horizon_trading as sht

    open_row = {"id": "t-1", "ticker": "XLF", "executed_at": "2026-10-01T14:35:00Z", "signal": "BUY"}
    pf = SimpleNamespace(id="p1")

    class _FakeTable:
        def __init__(self, name: str):
            self.name = name

        def select(self, *_a):
            return self

        def eq(self, *_a):
            return self

        def in_(self, *_a):
            return self

        def is_(self, *_a):
            return self

        def execute(self):
            if self.name == "trades":
                return SimpleNamespace(data=[open_row])
            return SimpleNamespace(data=[])

    with (
        patch.object(sht, "get_db_client", return_value=SimpleNamespace(table=lambda n: _FakeTable(n))),
        patch.object(sht, "get_or_create_system_portfolio", new_callable=AsyncMock, return_value=pf),
        patch(
            "execution.sector_trading.execute_system_sector_exit",
            new_callable=AsyncMock,
            return_value={"status": "skipped"},
        ),
        patch("execution.sector_trading.execute_system_sector_entry", new_callable=AsyncMock) as mock_entry,
    ):
        res = await sht.execute_horizon_sector_entries("2026-12-10", {"XLF": 50.0})

    mock_entry.assert_not_awaited()
    assert all(v["status"] == "skipped" for v in res.values())


# ---------------------------------------------------------------------------
# 11. update_prices: picks exit window respects early close
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_picks_hook_runs_on_early_close_day():
    from scripts import update_prices

    early_exit = datetime(2026, 11, 27, 12, 58, 0, tzinfo=ET)
    with patch("execution.stock_picks_trading.run_picks_trade", new_callable=AsyncMock) as mock_run:
        await update_prices._run_picks_portfolio_hook(early_exit, dry_run=False)
    mock_run.assert_awaited_once_with(action="exit", dry_run=False)


# ---------------------------------------------------------------------------
# 12. mirror_alerts: sending dedupe + no 50-row generation collision
# ---------------------------------------------------------------------------


def test_mirror_alerts_dedupes_sending_and_avoids_limit_50_collision():
    from execution import mirror_alerts

    history = [
        {
            "trade_id": f"d-{i}",
            "status": "sending" if i == 0 else "sent",
            "meta": {"trade_ids": [f"t-{i}"]},
            "quantity": 1,
        }
        for i in range(55)
    ]
    upserted: list[dict] = []

    class _FakeTable:
        def select(self, *_a, **_k):
            return self

        def eq(self, *_a):
            return self

        def gte(self, *_a):
            return self

        def order(self, *_a, **_k):
            return self

        def limit(self, n):
            self._limit = n
            return self

        def upsert(self, row, **_k):
            upserted.append(row)
            return self

        def execute(self):
            lim = getattr(self, "_limit", None)
            data = history[:lim] if lim is not None else history
            return SimpleNamespace(data=data, count=len(history))

    sb = SimpleNamespace(table=lambda _n: _FakeTable())
    # Leg t-0 is currently 'sending' -> must NOT re-enqueue
    assert (
        mirror_alerts.enqueue_mirror_alert(
            sb,
            lane="deepseek-flash",
            trade={"id": "t-0", "ticker": "SPY", "portfolio_id": "p1"},
            now=datetime(2026, 12, 7, 20, 0, tzinfo=UTC),
        )
        is False
    )
    # New leg t-new must use generation > 55, not collide at 51
    assert (
        mirror_alerts.enqueue_mirror_alert(
            sb,
            lane="deepseek-flash",
            trade={"id": "t-new", "ticker": "QQQ", "portfolio_id": "p1"},
            now=datetime(2026, 12, 7, 20, 0, tzinfo=UTC),
        )
        is True
    )
    expected_gen_56 = str(
        __import__("uuid").uuid5(__import__("uuid").NAMESPACE_URL, "deepseek-flash|2026-12-07|first|56")
    )
    assert upserted[-1]["trade_id"] == expected_gen_56


# ---------------------------------------------------------------------------
# 13. news_synthesis timeout, market_calendar cache, checks, config, horizon, cli
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_news_synthesis_loop_times_out_hung_synthesize():
    from trading import news_synthesis as ns

    async def _hang(**_k):
        await asyncio.Event().wait()

    broadcaster = MagicMock()

    async def _stop(_secs):
        raise asyncio.CancelledError

    with (
        patch("trading.news_synthesis.run_monid_stage", new_callable=AsyncMock),
        pytest.raises(asyncio.CancelledError),
    ):
        await ns.run_news_synthesis_worker_loop_impl(
            sb_client=object(),
            broadcaster=broadcaster,
            synthesize_fn=_hang,
            sleep_fn=_stop,
            timeout_seconds=0.05,
        )
    broadcaster.record_loop_error.assert_called_once()


def test_market_calendar_bounds_session_cache_and_uses_caller_now():
    from datetime import timedelta

    from trading.market_calendar import MAX_SESSION_CACHE_SIZE, MarketCalendar

    cal = MarketCalendar(client=None)
    start = date(2026, 1, 1)
    for offset in range(MAX_SESSION_CACHE_SIZE + 10):
        cal.session_for(start + timedelta(days=offset))
    assert len(cal._sessions) <= MAX_SESSION_CACHE_SIZE


def test_audit_checks_include_new_statuses_and_orphan_performance():
    from core.audit.checks import AUDIT_CHECKS

    status_check = next(c for c in AUDIT_CHECKS if c["id"] == "invalid_decision_status")
    for status in ("REJECTED_POSITION_CAP", "EXECUTED_DRY_RUN", "ERROR_EXECUTION"):
        assert status in status_check["query"]
    assert any(c["id"] == "orphan_portfolio_performance" for c in AUDIT_CHECKS)


def test_is_archived_portfolio_normalizes_case_and_separators():
    from core.config import is_archived_portfolio

    assert is_archived_portfolio("SYS_DAILY_TLT_CLOSE_GPT_5.6_LUNA") is True
    assert is_archived_portfolio("minimax m3") is True
    assert is_archived_portfolio("deepseek-flash") is False


def test_sync_model_epochs_reopens_old_epoch_when_insert_fails():
    from cli import audit as cli_audit

    updates: list[dict] = []

    class _FakeTable:
        def __init__(self, name: str):
            self.name = name
            self.op = None
            self.payload = None

        def select(self, *_a):
            self.op = "select"
            return self

        def eq(self, *_a):
            return self

        def order(self, *_a, **_k):
            return self

        def update(self, payload):
            self.op = "update"
            self.payload = payload
            return self

        def insert(self, payload):
            self.op = "insert"
            self.payload = payload
            return self

        def execute(self):
            if self.op == "select" and self.name == "portfolios":
                return SimpleNamespace(data=[{"id": "p1", "owner_id": "claude-haiku"}])
            if self.op == "select" and self.name == "portfolio_model_epochs":
                return SimpleNamespace(
                    data=[{"id": "ep-1", "model_id": "old-model", "started_at": "2026-01-01T00:00:00+00:00"}]
                )
            if self.op == "update":
                updates.append(self.payload)
                return SimpleNamespace(data=[self.payload])
            if self.op == "insert":
                raise RuntimeError("insert boom")
            return SimpleNamespace(data=[])

    with pytest.raises(RuntimeError, match="insert boom"):
        cli_audit.sync_model_epochs("claude-haiku", client=SimpleNamespace(table=lambda n: _FakeTable(n)))

    assert updates[0]["ended_at"] is not None
    assert updates[1]["ended_at"] is None
