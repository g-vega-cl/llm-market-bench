"""The receipt book is the truth; the trade row is a copy of it."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from audit.attestation_reconciler import canonical_by_trade, mark_duplicate_fills, stamp_trades
from execution import attestation as att


class FakeQuery:
    def __init__(self, store, mode="select", payload=None):
        self.store = store
        self.mode = mode
        self.payload = payload
        self.filters = []

    def select(self, *_a, **_k):
        return self

    def eq(self, column=None, value=None, **_k):
        self.filters.append((column, "eq", value))
        return self

    def in_(self, column=None, values=None, **_k):
        self.filters[column] = ("in", values)
        return self

    def gte(self, column=None, value=None, **_k):
        self.filters.append((column, "gte", value))
        return self

    def lte(self, column=None, value=None, **_k):
        self.filters.append((column, "lte", value))
        return self

    def or_(self, *_a, **_k):
        return self

    def is_(self, *_a, **_k):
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
            rows = list(self.store.get("select_rows", []))
            for column, kind, value in self.filters:
                if kind == "eq":
                    rows = [r for r in rows if r.get(column) == value]
                elif kind == "in":
                    rows = [r for r in rows if r.get(column) in value]
                elif kind == "gte":
                    rows = [r for r in rows if str(r.get(column) or "") >= value]
                elif kind == "lte":
                    rows = [r for r in rows if str(r.get(column) or "") <= value]
            return SimpleNamespace(data=rows)
        if self.mode == "upsert":
            self.store.setdefault("upserts", []).append(self.payload)
            return SimpleNamespace(data=[self.payload])
        self.store.setdefault("updates", []).append({"filter": list(self.filters), "payload": self.payload})
        return SimpleNamespace(data=[self.payload])


class FakeSB:
    def __init__(self, select_rows=None):
        self.store = {"select_rows": select_rows or []}

    def table(self, name):
        self.store.setdefault("tables", []).append(name)
        return FakeQuery(self.store)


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
    sb = FakeSB([_receipt()])
    result = stamp_trades(sb, now=datetime(2026, 12, 2, 16, 0, tzinfo=UTC))

    assert result["stamped"] == 1
    payload = sb.store["updates"][-1]["payload"]
    assert payload["alpaca_status"] == "FILLED"
    assert payload["alpaca_order_id"] == "ord-1"
    assert payload["alpaca_filled_at"] == "2026-12-02T15:36:05+00:00"
    assert "737.79" in payload["alpaca_note"] and "act-1" in payload["alpaca_note"]


def test_stamping_never_touches_the_ledgers_own_price():
    sb = FakeSB([_receipt()])
    stamp_trades(sb, now=datetime(2026, 12, 2, 16, 0, tzinfo=UTC))
    assert "price" not in sb.store["updates"][-1]["payload"]


def test_a_receipt_only_status_never_reaches_the_trade_row():
    """trades.alpaca_status has a CHECK constraint; ABANDONED is not in it."""
    sb = FakeSB([_receipt(status="ABANDONED", filled_price=None, filled_at=None)])
    stamp_trades(sb, now=datetime(2026, 12, 2, 16, 0, tzinfo=UTC))
    assert "alpaca_status" not in sb.store["updates"][-1]["payload"]


def test_a_trade_with_no_receipts_is_left_alone():
    sb = FakeSB([_receipt(trade_id=None)])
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


class FakeClientForSweep:
    def __init__(self):
        self.requests = []

    def submit_order(self, request):
        self.requests.append(request)
        return SimpleNamespace(id="order-abc")
