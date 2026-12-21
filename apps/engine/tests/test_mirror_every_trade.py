"""The mirror-every-trade invariants: retry, cap, alert, guard, receipt write."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from execution import attestation as att
from execution import mirror_guard


class _Result:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, store, name):
        self.store = store
        self.name = name
        self.filters: list = []

    def select(self, *a, **k):
        return self

    def eq(self, col, val):
        self.filters.append((col, val))
        return self

    def is_(self, col, val):
        self.filters.append((col, val))
        return self

    def gte(self, *a):
        return self

    def lte(self, *a):
        return self

    def order(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self

    def update(self, payload):
        self.store.updates.append(payload)
        return self

    def insert(self, payload):
        self.store.rows.append(payload)
        self.store.inserted.append(payload)
        return self

    def upsert(self, payload, on_conflict=None, ignore_duplicates=False):
        key = (payload.get("trade_id"), payload.get("channel"))
        for i, row in enumerate(self.store.rows):
            if (row.get("trade_id"), row.get("channel")) == key:
                self.store.rows[i] = {**row, **payload}
                return self
        self.store.rows.append(payload)
        return self

    def execute(self):
        if self.name == "trades":
            return _Result([])
        return _Result(self.store.rows)


class Capture:
    def __init__(self):
        self.rows: list[dict] = []
        self.updates: list[dict] = []
        self.inserted: list[dict] = []

    def table(self, name):
        return _Query(self, name)


@pytest.mark.asyncio
async def test_sweep_retries_error_row(monkeypatch):
    sent = []

    async def fake_attest(**kwargs):
        sent.append(kwargs)
        return {"status": "SUBMITTED"}

    monkeypatch.setattr(
        att,
        "_unattested_rows",
        lambda sb, now, limit, statuses=None: [
            {"id": "t1", "portfolio_id": "p1", "ticker": "SPY", "signal": "BUY", "executed_at": "2026-12-14T14:30:00Z"}
        ],
    )
    monkeypatch.setattr(att, "lane_for_trade", lambda sb, trade: "sys-picks-x")
    monkeypatch.setattr(att, "existing_receipt", lambda sb, tid: {"attempts": 1, "status": "ERROR"})
    monkeypatch.setattr(att, "attest_trade", fake_attest)
    monkeypatch.setattr(att, "session_is_open", lambda now=None: True)

    assert await att.drain_unattested_trades(sb=Capture(), now_utc=datetime.now(UTC)) == 1
    assert sent and sent[0]["trade_id"] == "t1"


@pytest.mark.asyncio
async def test_sweep_alerts_at_attempt_cap(monkeypatch):
    alerted = []

    async def fail_attest(**kwargs):  # pragma: no cover - must not run
        raise AssertionError("attested past the cap")

    monkeypatch.setattr(
        att,
        "_unattested_rows",
        lambda sb, now, limit, statuses=None: [
            {"id": "t1", "portfolio_id": "p1", "ticker": "SPY", "signal": "BUY", "executed_at": "2026-12-14T14:30:00Z"}
        ],
    )
    monkeypatch.setattr(att, "lane_for_trade", lambda sb, trade: "sys-picks-x")
    monkeypatch.setattr(att, "existing_receipt", lambda sb, tid: {"attempts": 3, "status": "ERROR"})
    monkeypatch.setattr(att, "attest_trade", fail_attest)
    monkeypatch.setattr(att, "enqueue_mirror_alert", lambda sb, **kw: alerted.append(kw))
    monkeypatch.setattr(att, "session_is_open", lambda now=None: True)

    assert await att.drain_unattested_trades(sb=Capture(), now_utc=datetime.now(UTC)) == 0
    assert alerted and alerted[0]["trade"]["id"] == "t1"


def test_alert_upserts_one_digest_per_lane_session():
    sb = Capture()
    trade = {"id": "t1", "portfolio_id": "p1", "ticker": "SPY", "signal": "BUY"}
    now = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)

    assert att.enqueue_mirror_alert(sb, lane="sys-picks-x", trade=trade, now=now)
    second = {"id": "t2", "portfolio_id": "p1", "ticker": "QQQ", "signal": "SELL"}
    assert att.enqueue_mirror_alert(sb, lane="sys-picks-x", trade=second, now=now)

    assert len(sb.rows) == 1
    assert sb.rows[0]["kind"] == "mirror_alert"
    assert sb.rows[0]["channel"] == "telegram"
    assert sb.rows[0]["meta"]["trade_ids"] == ["t1", "t2"]
    assert sb.rows[0]["status"] == "pending"
    assert sb.rows[0]["deliver_by"] > now.isoformat()


def test_alert_does_not_resend_the_same_legs():
    sb = Capture()
    trade = {"id": "t1", "portfolio_id": "p1", "ticker": "SPY", "signal": "BUY"}
    now = datetime(2026, 12, 14, 21, 1, tzinfo=UTC)

    assert att.enqueue_mirror_alert(sb, lane="sys-picks-x", trade=trade, now=now)
    sb.rows[0]["status"] = "sent"

    assert att.enqueue_mirror_alert(sb, lane="sys-picks-x", trade=trade, now=now + timedelta(seconds=30)) is False
    assert len(sb.rows) == 1, "a sent digest already names this leg"


def test_alert_opens_a_new_generation_only_for_a_new_leg():
    sb = Capture()
    first = {"id": "t1", "portfolio_id": "p1", "ticker": "SPY", "signal": "BUY"}
    second = {"id": "t2", "portfolio_id": "p1", "ticker": "QQQ", "signal": "SELL"}
    now = datetime(2026, 12, 14, 21, 1, tzinfo=UTC)

    assert att.enqueue_mirror_alert(sb, lane="sys-picks-x", trade=first, now=now)
    sb.rows[0]["status"] = "sent"

    assert att.enqueue_mirror_alert(sb, lane="sys-picks-x", trade=second, now=now + timedelta(seconds=30))
    assert len(sb.rows) == 2
    assert sb.rows[1]["trade_id"] != sb.rows[0]["trade_id"]
    assert sb.rows[1]["meta"]["trade_ids"] == ["t1", "t2"]


def test_guard_logs_then_enforces(monkeypatch):
    monkeypatch.setenv("MIRROR_SESSION_GUARD", "log")
    monkeypatch.setattr(mirror_guard, "session_state", lambda now: "closed")
    mirror_guard.require_session(datetime(2026, 12, 14, 22, 0, tzinfo=UTC))

    monkeypatch.setenv("MIRROR_SESSION_GUARD", "enforce")
    with pytest.raises(mirror_guard.OutOfSessionLegError):
        mirror_guard.require_session(datetime(2026, 12, 14, 22, 0, tzinfo=UTC))


def test_guard_treats_unknown_as_nominal_hours(monkeypatch):
    monkeypatch.setenv("MIRROR_SESSION_GUARD", "enforce")
    monkeypatch.setattr(mirror_guard, "session_state", lambda now: "unknown")
    # 10:30 ET on a weekday is inside the offline window: proceed, do not refuse.
    mirror_guard.require_session(datetime(2026, 12, 14, 15, 30, tzinfo=UTC))


class _FakeVenue:
    """A TradingClient that answers submit and records whether the claim came first."""

    def __init__(self, book=None):
        self.book = book
        self.requests = []
        self.saw_claim = False

    def submit_order(self, request):
        self.saw_claim = any(r.get("status") == "SUBMITTING" for r in (self.book.rows if self.book else []))
        self.requests.append(request)
        order = type("O", (), {})()
        order.id = "venue-order-1"
        return order

    def get_order_by_client_id(self, cid):
        order = type("O", (), {})()
        order.id = "adopted-order-1"
        return order


def _broker(book, venue):
    from execution.alpaca_broker import AlpacaBroker

    broker = AlpacaBroker.__new__(AlpacaBroker)
    broker._clients = {"primary": venue}
    broker._client = venue
    broker._accounts = {}
    broker._sb = book
    return broker


@pytest.mark.asyncio
async def test_broker_claims_before_submit_and_writes_the_receipt():
    book = Capture()
    venue = _FakeVenue(book)

    result = await _broker(book, venue).submit_market_order(
        trade_id="11111111-1111-1111-1111-111111111111",
        ticker="SPY",
        quantity=5,
        signal="BUY",
        agent_id="sys-picks-x",
    )

    assert result["status"] == "SUBMITTED"
    assert venue.saw_claim, "the receipt row must exist before the venue sees the order"
    assert len(venue.requests) == 1
    assert book.rows[-1]["status"] == "SUBMITTED"
    assert book.rows[-1]["attest_qty"] == 1
    assert "attempts" not in book.rows[-1], "a broker re-write must not reset the retry counter"


class _FilterSink:
    def __init__(self):
        self.filters = []

    def table(self, name):
        return self

    def select(self, *a, **k):
        return self

    def eq(self, col, val):
        self.filters.append((col, val))
        return self

    def is_(self, col, val):
        self.filters.append((col, val))
        return self

    def gte(self, *a):
        return self

    def lte(self, *a):
        return self

    def order(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self

    def execute(self):
        return _Result([])


def test_unattested_selector_covers_error_rows():
    sink = _FilterSink()
    att._unattested_rows(sink, datetime.now(UTC), 10)
    assert ("alpaca_status", "NO_MIRROR") in sink.filters
    assert ("alpaca_status", "null") in sink.filters
    assert ("alpaca_status", "ERROR") in sink.filters


@pytest.mark.asyncio
async def test_error_retry_adopts_the_rows_own_cid_and_increments_attempts(monkeypatch):
    claimed = {}

    def fake_claim(sb, row, replace=False):
        claimed.update(row, replace=replace)
        return True

    monkeypatch.setattr(
        att,
        "existing_receipt",
        lambda sb, tid: {
            "client_order_id": "sys-picks-x__SPY__BUY__t1-r2",
            "status": "ERROR",
            "attempts": 2,
            "order_id": None,
        },
    )
    monkeypatch.setattr(att, "claim_receipt", fake_claim)
    monkeypatch.setattr(att, "session_is_open", lambda now=None: True)

    await att.attest_trade(lane="sys-picks-x", ticker="SPY", signal="BUY", trade_id="t1", sb=Capture())

    assert claimed["client_order_id"] == "sys-picks-x__SPY__BUY__t1-r2"
    assert claimed["attempts"] == 3
    assert claimed["replace"] is True


@pytest.mark.asyncio
async def test_sweep_never_retries_a_submitting_row(monkeypatch):
    monkeypatch.setattr(
        att,
        "_unattested_rows",
        lambda sb, now, limit, statuses=None: [
            {"id": "t1", "portfolio_id": "p1", "ticker": "SPY", "signal": "BUY", "executed_at": "2026-12-14T14:30:00Z"}
        ],
    )
    monkeypatch.setattr(att, "lane_for_trade", lambda sb, trade: "sys-picks-x")
    monkeypatch.setattr(att, "existing_receipt", lambda sb, tid: {"status": "SUBMITTING", "attempts": 1})
    monkeypatch.setattr(att, "session_is_open", lambda now=None: True)

    async def must_not_attest(**kwargs):  # pragma: no cover
        raise AssertionError("a SUBMITTING row may already be live")

    monkeypatch.setattr(att, "attest_trade", must_not_attest)
    assert await att.drain_unattested_trades(sb=Capture(), now_utc=datetime.now(UTC)) == 0


def test_existing_receipt_prefers_a_live_row_over_error():
    from execution import receipt_book

    class _Rows(Capture):
        def table(self, name):
            q = super().table(name)
            q.execute = lambda: _Result(
                [
                    {"client_order_id": "a", "status": "ERROR", "order_id": None, "attest_qty": 1, "attempts": 1},
                    {"client_order_id": "b", "status": "SUBMITTED", "order_id": "o", "attest_qty": 1, "attempts": 1},
                ]
            )
            return q

    row = receipt_book.existing_receipt(_Rows(), "t1")
    assert row is not None and row["status"] == "SUBMITTED"


@pytest.mark.asyncio
async def test_picks_entry_refuses_before_it_touches_the_book(monkeypatch):
    from execution import stock_picks_trading as spt

    monkeypatch.setenv("MIRROR_SESSION_GUARD", "enforce")
    monkeypatch.setattr(mirror_guard, "session_state", lambda now: "closed")

    def forbidden(*a, **k):  # pragma: no cover
        raise AssertionError("the writer touched the DB out of session")

    monkeypatch.setattr(spt, "get_db_client", forbidden)
    with pytest.raises(mirror_guard.OutOfSessionLegError):
        await spt.execute_picks_entries("2026-12-14", price_map={})
