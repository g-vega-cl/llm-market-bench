"""Hermetic tests for the venue -> order_attestations reconciler."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from audit.attestation_reconciler import (
    apply_fill,
    build_rows,
    order_row,
    refresh_attestations,
    upsert_rows,
    venue_status,
)

NOW = datetime(2026, 12, 2, 15, 55, tzinfo=UTC)


def _order(cid: str, *, status="filled", symbol="SPY", side="sell", qty="1", price="739.33", oid="order-1"):
    return SimpleNamespace(
        id=oid,
        client_order_id=cid,
        symbol=symbol,
        side=type("S", (), {"value": side})(),
        status=type("St", (), {"value": status})(),
        filled_qty=qty,
        filled_avg_price=price,
        submitted_at=datetime(2026, 12, 2, 15, 50, tzinfo=UTC),
        filled_at=datetime(2026, 12, 2, 15, 50, 4, tzinfo=UTC),
    )


def test_venue_status_maps_enum_values():
    assert venue_status(_order("x__SPY__BUY__1", status="filled")) == "FILLED"
    assert venue_status(_order("x__SPY__BUY__1", status="canceled")) == "CANCELED"
    assert venue_status(_order("x__SPY__BUY__1", status="new")) == "SUBMITTED"
    assert venue_status(_order("x__SPY__BUY__1", status="some_new_state")) == "SUBMITTED"


def test_order_row_links_a_trade_id_and_marks_flatten_rows():
    trade_id = str(uuid4())
    row = order_row(_order(f"live-spy-trader__SPY__SELL__{trade_id}"), now=NOW)
    assert row is not None
    assert row["trade_id"] == trade_id
    assert row["kind"] == "trade"
    assert row["status"] == "FILLED"
    assert row["submitted_at"].startswith("2026-12-02T15:50")

    flat = order_row(_order("flatten__SPY__20261202__1"), now=NOW)
    assert flat["kind"] == "flatten"
    assert flat["trade_id"] is None


def test_order_row_without_client_order_id_is_skipped():
    assert order_row(_order(""), now=NOW) is None


def test_build_rows_folds_the_fill_activity_by_order_id():
    order = _order("recipe-1234abcd__CBRS__BUY__20261201T193015Z", oid="order-9")
    activity = {
        "activity_type": "FILL",
        "id": "20261201193015::abc",
        "order_id": "order-9",
        "qty": "1",
        "price": "81.44",
        "transaction_time": "2026-12-01T19:30:15.9Z",
    }
    rows = build_rows([order], [activity], now=NOW)
    assert len(rows) == 1
    assert rows[0]["activity_id"] == "20261201193015::abc"
    assert rows[0]["filled_price"] == 81.44
    assert rows[0]["filled_at"] == "2026-12-01T19:30:15.9Z"


def test_apply_fill_never_invents_missing_values():
    row = {"client_order_id": "x", "status": "SUBMITTED", "filled_price": 10.0}
    merged = apply_fill(row, {"id": "a1", "qty": None, "price": None})
    assert merged["filled_price"] == 10.0
    assert merged["filled_qty"] is None
    assert merged["status"] == "FILLED"


class _SB:
    def __init__(self):
        self.upserts = []

    def table(self, name):
        store = self

        class _Q:
            def upsert(self, payload, on_conflict=None):
                store.upserts.append((name, on_conflict, payload))
                return self

            def select(self, *_a, **_k):
                return self

            def or_(self, *_a, **_k):
                return self

            def update(self, payload, **_k):
                return self

            def eq(self, *_a, **_k):
                return self

            def execute(self):
                return SimpleNamespace(data=None)

        return _Q()


def test_upsert_rows_keys_on_client_order_id_and_drops_none_fields():
    sb = _SB()
    written = upsert_rows(
        sb,
        [{"client_order_id": "c1", "order_id": "o1", "activity_id": None, "symbol": "SPY"}],
    )
    assert written == 1
    _, conflict, payload = sb.upserts[0]
    assert conflict == "client_order_id"
    payload = payload[0] if isinstance(payload, list) else payload
    assert "activity_id" not in payload


class _BulkSB:
    """Records each upsert call's payload; serves empty reads."""

    def __init__(self):
        self.calls: list = []

    def table(self, _name):
        store = self

        class _Q:
            def upsert(self, payload, on_conflict=None):
                store.calls.append(payload)
                return self

            def select(self, *_a, **_k):
                return self

            def in_(self, *_a, **_k):
                return self

            def is_(self, *_a, **_k):
                return self

            def execute(self):
                return SimpleNamespace(data=None)

        return _Q()


def test_upsert_rows_writes_in_batches():
    sb = _BulkSB()
    rows = [{"client_order_id": f"c{i}", "symbol": "SPY"} for i in range(450)]

    assert upsert_rows(sb, rows) == 450
    assert [len(call) for call in sb.calls] == [200, 200, 50], "one request per 200 rows"


def test_upsert_rows_never_mixes_key_sets_in_one_batch():
    """A mixed batch would NULL columns absent from a row (postgrest ?columns=union)."""
    sb = _BulkSB()
    rows = [
        {"client_order_id": "c1", "symbol": "SPY", "activity_id": "a1", "filled_price": 10.0},
        {"client_order_id": "c2", "symbol": "QQQ"},
        {"client_order_id": "c3", "symbol": "IWM", "activity_id": "a3", "filled_price": 11.0},
    ]

    assert upsert_rows(sb, rows) == 3
    assert sorted(len(call) for call in sb.calls) == [1, 2]
    for call in sb.calls:
        assert len({frozenset(row) for row in call}) == 1, "one key-set per request"


def test_refresh_attestations_accepts_injected_venue_records():
    sb = _SB()
    counts = refresh_attestations(
        sb,
        client=None,
        orders=[_order("sector-lane__XLU__SELL__" + str(uuid4()))],
        activities=[],
        now=NOW,
    )
    assert counts["venue_records"] == 1 and counts["written"] == 1
    payload = sb.upserts[0][2]
    payload = payload[0] if isinstance(payload, list) else payload
    assert payload["symbol"] == "SPY"


@pytest.mark.parametrize("status", ["filled", "rejected", "expired", "canceled"])
def test_terminal_statuses_survive_the_projection(status):
    row = order_row(_order("lane__SPY__BUY__" + str(uuid4()), status=status), now=NOW)
    assert row["status"] == status.upper()


class _FkFailingSB:
    """First upsert raises the FK violation; the retry without trade_id succeeds."""

    def __init__(self):
        self.calls: list[dict] = []

    def table(self, _name):
        store = self

        class _Q:
            def upsert(self, payload, on_conflict=None):
                if isinstance(payload, list):
                    store.calls.extend(dict(row) for row in payload)
                else:
                    store.calls.append(dict(payload))
                return self

            def execute(self):
                if "trade_id" in store.calls[-1]:
                    raise RuntimeError(
                        '{"code":"23503","message":"insert or update on table violates foreign key constraint"}'
                    )
                return SimpleNamespace(data=None)

        return _Q()


def test_a_receipt_for_a_deleted_ledger_row_lands_without_the_trade_link():
    """Receipts outlive ledger rows: dropping the row would erase the only venue record."""
    sb = _FkFailingSB()
    written = upsert_rows(sb, [{"client_order_id": "c1", "trade_id": "gone", "symbol": "AAA"}])

    assert written == 1
    assert sb.calls[-1].get("trade_id") is None
    assert sb.calls[-2].get("trade_id") == "gone"
