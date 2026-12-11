"""The receipt book is the truth; the trade row is a copy of it."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from audit.attestation_reconciler import canonical_by_trade, mark_duplicate_fills, stamp_trades
from execution import attestation as att


class FakeQuery:
    def __init__(self, store, mode="select", payload=None, table=None, fail=False):
        self.store = store
        self.mode = mode
        self.payload = payload
        self.table = table
        self.fail = fail
        self.filters = []

    def select(self, *_a, **_k):
        return self

    def eq(self, column=None, value=None, **_k):
        self.filters.append((column, "eq", value))
        return self

    def in_(self, column=None, values=None, **_k):
        self.filters.append((column, "in", values))
        return self

    def gte(self, column=None, value=None, **_k):
        self.filters.append((column, "gte", value))
        return self

    def lte(self, column=None, value=None, **_k):
        self.filters.append((column, "lte", value))
        return self

    def or_(self, *_a, **_k):
        return self

    def is_(self, column=None, value=None, **_k):
        self.filters.append((column, "is", value))
        return self

    def order(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def upsert(self, payload, **_k):
        return FakeQuery(self.store, "upsert", payload)

    def update(self, payload, **_k):
        return FakeQuery(self.store, "update", payload)

    def execute(self):
        if self.mode == "select":
            if self.fail:
                raise RuntimeError("postgrest blip")
            if self.table == "portfolios":
                # One portfolio per fixture: its owner is the id the sweep asked about.
                asked = next((v for c, kind, v in self.filters if c == "id" and kind == "eq"), "")
                return SimpleNamespace(data=[{"owner_id": asked}] if asked else [])
            source = "receipts" if self.table == "order_attestations" else "select_rows"
            rows = list(self.store.get(source, []))
            for column, kind, value in self.filters:
                if kind == "eq":
                    rows = [r for r in rows if r.get(column) == value]
                elif kind == "in":
                    rows = [r for r in rows if r.get(column) in value]
                elif kind == "gte":
                    rows = [r for r in rows if str(r.get(column) or "") >= value]
                elif kind == "lte":
                    rows = [r for r in rows if str(r.get(column) or "") <= value]
                elif kind == "is":
                    rows = [r for r in rows if (r.get(column) is None) == (value == "null")]
            return SimpleNamespace(data=rows)
        if self.mode == "upsert":
            self.store.setdefault("upserts", []).append(self.payload)
            return SimpleNamespace(data=[self.payload])
        self.store.setdefault("updates", []).append({"filter": list(self.filters), "payload": self.payload})
        return SimpleNamespace(data=[self.payload])


class FakeSB:
    def __init__(self, select_rows=None, fail_tables=None):
        self.store = {"select_rows": select_rows or []}
        self.fail_tables = set(fail_tables or ())

    def table(self, name):
        self.store.setdefault("tables", []).append(name)
        return FakeQuery(self.store, table=name, fail=name in self.fail_tables)


def _receipt(**kw):
    base = {
        "client_order_id": "lane__SPY__BUY__t1",
        "trade_id": "t1",
        "order_id": "ord-1",
        "status": "FILLED",
        "submitted_at": "2026-12-02T15:36:00+00:00",
        "filled_at": "2026-12-02T15:36:05+00:00",
        "filled_qty": 1,
        "filled_price": 737.79,
        "activity_id": "act-1",
    }
    base.update(kw)
    return base


# --- canonical selection --------------------------------------------------------


def test_the_newest_live_receipt_speaks_for_the_trade():
    rows = [
        _receipt(client_order_id="a", status="EXPIRED", filled_at=None, filled_price=None),
        _receipt(client_order_id="b", submitted_at="2026-12-02T15:40:00+00:00"),
    ]
    chosen = canonical_by_trade(rows)["t1"]
    assert chosen["client_order_id"] == "b"
    assert chosen["status"] == "FILLED"


def test_a_second_fill_is_excluded_by_its_duplicate_marker():
    rows = [
        _receipt(client_order_id="canon"),
        _receipt(client_order_id="second", duplicate_of="canon", submitted_at="2026-12-02T15:41:00+00:00"),
    ]
    assert canonical_by_trade(rows)["t1"]["client_order_id"] == "canon"


def test_a_superseded_receipt_never_speaks_for_the_trade():
    rows = [
        _receipt(client_order_id="old", status="SUPERSEDED"),
        _receipt(client_order_id="new", submitted_at="2026-12-02T15:41:00+00:00"),
    ]
    assert canonical_by_trade(rows)["t1"]["client_order_id"] == "new"


# --- duplicate fills ------------------------------------------------------------


def test_a_second_fill_for_one_trade_is_marked_duplicate():
    rows = [
        _receipt(client_order_id="base-r2", submitted_at="2026-12-02T15:36:04+00:00"),
        _receipt(client_order_id="base-r3", submitted_at="2026-12-02T15:36:40+00:00"),
    ]
    sb = FakeSB()
    assert mark_duplicate_fills(sb, rows) == 1
    assert sb.store["updates"][0]["payload"] == {"duplicate_of": "base-r2"}
    assert ("client_order_id", "eq", "base-r3") in sb.store["updates"][0]["filter"]


def test_one_fill_per_trade_marks_nothing():
    sb = FakeSB()
    assert mark_duplicate_fills(sb, [_receipt()]) == 0


# --- stamping -------------------------------------------------------------------


def test_stamping_puts_the_fill_on_the_trade_row():
    sb = FakeSB()
    sb.store["receipts"] = [_receipt()]
    result = stamp_trades(sb, now=datetime(2026, 12, 2, 16, 0, tzinfo=UTC))

    assert result["stamped"] == 1
    payload = sb.store["updates"][-1]["payload"]
    assert payload["alpaca_status"] == "FILLED"
    assert payload["alpaca_order_id"] == "ord-1"
    assert payload["alpaca_filled_at"] == "2026-12-02T15:36:05+00:00"
    assert "737.79" in payload["alpaca_note"] and "act-1" in payload["alpaca_note"]


def test_stamping_never_touches_the_ledgers_own_price():
    sb = FakeSB()
    sb.store["receipts"] = [_receipt()]
    stamp_trades(sb, now=datetime(2026, 12, 2, 16, 0, tzinfo=UTC))
    assert "price" not in sb.store["updates"][-1]["payload"]


def test_a_receipt_only_status_never_reaches_the_trade_row():
    """trades.alpaca_status has a CHECK constraint; ABANDONED is not in it."""
    sb = FakeSB()
    sb.store["receipts"] = [_receipt(status="ABANDONED", filled_price=None, filled_at=None)]
    stamp_trades(sb, now=datetime(2026, 12, 2, 16, 0, tzinfo=UTC))
    assert "alpaca_status" not in sb.store["updates"][-1]["payload"]


def test_a_trade_with_no_receipts_is_left_alone():
    sb = FakeSB()
    sb.store["receipts"] = [_receipt(trade_id=None)]
    assert stamp_trades(sb, now=datetime(2026, 12, 2, 16, 0, tzinfo=UTC))["stamped"] == 0


# --- unmirrored legs ------------------------------------------------------------


@pytest.mark.asyncio
async def test_todays_unmirrored_leg_gets_a_receipt(monkeypatch):
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "session_open_utc_iso", lambda *a, **k: "2026-12-02T14:30:00+00:00")
    monkeypatch.setattr(att, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-02T05:00:00+00:00")
    client = FakeClientForSweep()
    sb = FakeSB(
        [
            {
                "id": "t-short",
                "portfolio_id": "p1",
                "ticker": "TLT",
                "signal": "SHORT",
                "alpaca_status": "NO_MIRROR",
                "executed_at": "2026-12-02T14:30:00+00:00",
            },
        ]
    )

    sent = await att.drain_unattested_trades(sb=sb, broker=SimpleNamespace(client=client))

    assert sent == 1
    assert client.requests[0].symbol == "TLT"
    assert client.requests[0].qty == 1
    assert sb.store["upserts"][0]["side"] == "sell"


@pytest.mark.asyncio
async def test_a_week_old_unmirrored_leg_is_not_retro_attested(monkeypatch):
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "session_open_utc_iso", lambda *a, **k: "2026-12-02T14:30:00+00:00")
    monkeypatch.setattr(att, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-02T05:00:00+00:00")
    client = FakeClientForSweep()
    sb = FakeSB(
        [
            {
                "id": "t-old",
                "portfolio_id": "p1",
                "ticker": "TLT",
                "signal": "SHORT",
                "alpaca_status": "NO_MIRROR",
                "executed_at": "2026-11-19T14:30:00+00:00",
            },
        ]
    )

    assert await att.drain_unattested_trades(sb=sb, broker=SimpleNamespace(client=client)) == 0
    assert client.requests == []


@pytest.mark.asyncio
async def test_a_null_status_leg_outside_the_grace_is_claimed(monkeypatch):
    """A lane that inserts with no status at all is invisible to a NO_MIRROR-only selector."""
    now = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-10T05:00:00+00:00")
    client = FakeClientForSweep()
    sb = FakeSB(
        [
            {
                "id": "t-null",
                "portfolio_id": "sys-max-pain",
                "ticker": "SPY",
                "signal": "BUY",
                "alpaca_status": None,
                "executed_at": "2026-12-10T14:30:00+00:00",
            },
        ]
    )

    sent = await att.drain_unattested_trades(sb=sb, broker=SimpleNamespace(client=client), now_utc=now)

    assert sent == 1
    assert client.requests[0].symbol == "SPY"


@pytest.mark.asyncio
async def test_a_null_status_leg_inside_the_grace_is_not_claimed(monkeypatch):
    """The double-order guard: a row inside the grace may still be mid-submit in its own lane."""
    now = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-10T05:00:00+00:00")
    client = FakeClientForSweep()
    sb = FakeSB(
        [
            {
                "id": "t-fresh",
                "portfolio_id": "sys-max-pain",
                "ticker": "SPY",
                "signal": "BUY",
                "alpaca_status": None,
                "executed_at": "2026-12-10T14:59:30+00:00",  # 30 s old, inside the 60 s grace
            },
        ]
    )

    sent = await att.drain_unattested_trades(sb=sb, broker=SimpleNamespace(client=client), now_utc=now)

    assert sent == 0
    assert client.requests == []


@pytest.mark.asyncio
async def test_a_close_band_leg_is_claimable_before_the_bell(monkeypatch):
    """A 15:57 exit must be attested at 15:59 — the session gate closes at 16:00.

    The grace is spent inside the session, so a grace longer than the gap between the last
    exit and the bell makes that band permanently unattestable.
    """
    now = datetime(2026, 12, 10, 20, 59, tzinfo=UTC)  # 15:59 ET
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-10T05:00:00+00:00")
    client = FakeClientForSweep()
    sb = FakeSB(
        [
            {
                "id": "t-close",
                "portfolio_id": "sys-picks-consensus",
                "ticker": "DHI",
                "signal": "SELL",
                "alpaca_status": "NO_MIRROR",
                "executed_at": "2026-12-10T20:57:00+00:00",  # 15:57 ET
            },
        ]
    )

    sent = await att.drain_unattested_trades(sb=sb, broker=SimpleNamespace(client=client), now_utc=now)

    assert sent == 1
    assert client.requests[0].symbol == "DHI"


@pytest.mark.asyncio
async def test_an_unreadable_receipt_book_blocks_a_second_order(monkeypatch):
    """A receipt the sweep cannot read is not a receipt that does not exist."""
    now = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-10T05:00:00+00:00")
    client = FakeClientForSweep()
    sb = FakeSB(
        [
            {
                "id": "t-blind",
                "portfolio_id": "p1",
                "ticker": "TLT",
                "signal": "SHORT",
                "alpaca_status": "NO_MIRROR",
                "executed_at": "2026-12-10T14:30:00+00:00",
            },
        ],
        fail_tables={"order_attestations"},
    )

    sent = await att.drain_unattested_trades(sb=sb, broker=SimpleNamespace(client=client), now_utc=now)

    assert sent == 0
    assert client.requests == []


class FakeClientForSweep:
    def __init__(self):
        self.requests = []

    def submit_order(self, request):
        self.requests.append(request)
        return SimpleNamespace(id="order-abc")


# --- idempotency and partial fills ----------------------------------------------


@pytest.mark.asyncio
async def test_a_second_lane_spelling_does_not_send_a_second_order(monkeypatch):
    """2026-12-02: SGOV SELL was sent twice, 0.87 s apart, under two lane spellings."""
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    client = FakeClientForSweep()
    sb = FakeSB()
    sb.store["receipts"] = [
        {
            "client_order_id": "MiniMax-M3.1-Flash__SGOV__SELL__t1",
            "trade_id": "t1",
            "status": "FILLED",
            "order_id": "ord-1",
            "attest_qty": 1,
            "kind": "trade",
        }
    ]

    result = await att.attest_trade(
        lane="1c60b48a-a824-424d-9b35-eee5c0d9d014",
        ticker="SGOV",
        signal="SELL",
        trade_id="t1",
        broker=SimpleNamespace(client=client),
        sb=sb,
    )

    assert result["skipped"] == "already_attested"
    assert client.requests == []


@pytest.mark.asyncio
async def test_an_errored_receipt_is_retried_rather_than_treated_as_evidence(monkeypatch):
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    client = FakeClientForSweep()
    sb = FakeSB()
    sb.store["receipts"] = [
        {"client_order_id": "lane__SPY__BUY__t1", "trade_id": "t1", "status": "ERROR", "kind": "trade"}
    ]

    result = await att.attest_trade(
        lane="lane",
        ticker="SPY",
        signal="BUY",
        trade_id="t1",
        broker=SimpleNamespace(client=client),
        sb=sb,
    )

    assert "skipped" not in result
    assert len(client.requests) == 1


@pytest.mark.asyncio
async def test_a_first_attestation_still_sends(monkeypatch):
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    client = FakeClientForSweep()
    result = await att.attest_trade(
        lane="lane",
        ticker="SPY",
        signal="BUY",
        trade_id="t-new",
        broker=SimpleNamespace(client=client),
        sb=FakeSB(),
    )
    assert "skipped" not in result
    assert len(client.requests) == 1


def test_a_partial_expiry_never_downgrades_a_filled_trade():
    """Trade 3f96ae4f: EXPIRED row carried 3 filled shares; newest-wins picked it."""
    rows = [
        _receipt(client_order_id="expired", status="EXPIRED", filled_qty=3, submitted_at="2026-12-01T14:25:00+00:00"),
        _receipt(client_order_id="filled", status="FILLED", submitted_at="2026-12-02T15:36:00+00:00"),
    ]
    chosen = canonical_by_trade(rows)["t1"]
    assert chosen["status"] == "FILLED"


def test_an_expired_receipt_with_no_fill_still_speaks_when_nothing_filled():
    rows = [_receipt(client_order_id="expired", status="EXPIRED", filled_qty=0, filled_price=None)]
    assert canonical_by_trade(rows)["t1"]["status"] == "EXPIRED"
