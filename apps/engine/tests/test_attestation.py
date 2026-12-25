"""Tests for the one-share venue receipt book.

Hermetic: a fake TradingClient records order requests and a fake Supabase records
row writes. No network, no sleeps, no real credentials.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import pytest as _pytest

from execution import attestation as att


@_pytest.fixture(autouse=True)
def _session_open(monkeypatch):
    """Most tests describe an order sent during the session; parking has its own tests."""
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "session_open_utc_iso", lambda *a, **k: "2026-12-02T14:30:00+00:00")
    monkeypatch.setattr("execution.alpaca_broker._ACCOUNT_NUMBERS", {})


class FakeClient:
    def __init__(self, positions: list[tuple[str, float]] | None = None, raises: Exception | None = None):
        self.requests: list = []
        self._positions = positions or []
        self._raises = raises

    def submit_order(self, request):
        if self._raises is not None:
            raise self._raises
        self.requests.append(request)
        # Market orders fill at once: a repeat flatten round must see the position it
        # closed, not the same snapshot twice.
        side = getattr(getattr(request, "side", None), "value", getattr(request, "side", ""))
        delta = float(request.qty) * (1 if str(side).lower() == "buy" else -1)
        self._positions = [(s, q + (delta if s == request.symbol else 0)) for s, q in self._positions]
        return SimpleNamespace(id=f"order-{len(self.requests)}")

    def get_all_positions(self):
        return [SimpleNamespace(symbol=s, qty=str(q)) for s, q in self._positions]

    def get_open_position(self, ticker):
        """The flatten re-reads the position after cancelling open orders."""
        for symbol, qty in self._positions:
            if symbol.upper() == str(ticker).upper():
                return SimpleNamespace(symbol=symbol, qty=str(qty))
        raise LookupError(f"no position for {ticker}")

    def get_orders(self, filter=None):
        """No resting orders in these fixtures: the flatten has nothing to cancel."""
        return []


class FakeQuery:
    def __init__(self, store: dict, table: str, mode: str, payload=None):
        self.store = store
        self.table_name = table
        self.mode = mode
        self.payload = payload
        self.status_filter = None
        self.gte_calls = []

    def select(self, *_a, **_k):
        self.mode = "select"
        return self

    def eq(self, column=None, value=None, *_a, **_k):
        if column == "status":
            self.status_filter = ("eq", value)
        return self

    def like(self, *_a, **_k):
        return self

    def in_(self, column=None, values=None, *_a, **_k):
        if column == "status":
            self.status_filter = ("in", values)
        return self

    def gte(self, column=None, value=None, *_a, **_k):
        self.gte_calls.append((column, value))
        return self

    def is_(self, *_a, **_k):
        return self

    @property
    def not_(self):
        return self

    def order(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def upsert(self, row, on_conflict=None, ignore_duplicates=False):
        self.store.setdefault("upserts", []).append(row)
        self.mode = "upsert"
        self.upsert_ignored = ignore_duplicates
        self._claimed = row
        return self

    def update(self, payload):
        self.payload = payload
        self.mode = "update"
        return self

    def execute(self):
        if self.mode == "select":
            rows = self.store.get("select_rows", [])
            if self.status_filter:
                kind, wanted = self.status_filter
                if kind == "eq":
                    rows = [r for r in rows if r.get("status") == wanted]
                else:
                    rows = [r for r in rows if r.get("status") in wanted]
            for column, value in self.gte_calls:
                rows = [r for r in rows if (r.get(column) or "") >= value]
            return SimpleNamespace(data=rows)
        if self.payload and self.table_name == "trades":
            self.store.setdefault("trade_updates", []).append(self.payload)
        if self.mode == "upsert":
            # `resolution=ignore-duplicates` returns the row it inserted, so the claim wins.
            return SimpleNamespace(data=[getattr(self, "_claimed", {})])
        if self.mode == "update" and self.table_name == "order_attestations" and self.status_filter:
            kind, wanted = self.status_filter
            rows = self.store.get("select_rows", [])
            matched = [r for r in rows if (r.get("status") == wanted if kind == "eq" else r.get("status") in wanted)]
            return SimpleNamespace(data=matched)
        return SimpleNamespace(data=None)


class FakeSB:
    def __init__(self, select_rows: list[dict] | None = None):
        self.store: dict = {"select_rows": select_rows or []}

    def table(self, name: str):
        return FakeQuery(self.store, name, "insert")

    def select_table(self, name: str):  # helper for flatten attempt reads
        return FakeQuery(self.store, name, "select")


def _sb(select_rows=None):
    sb = FakeSB(select_rows)

    class _SB(FakeSB):
        def table(self, name):  # every call may be a read or a write
            q = FakeQuery(sb.store, name, "insert")
            return q

    return sb


def test_venue_side_maps_every_signal():
    assert att.venue_side("BUY") == "buy"
    assert att.venue_side("COVER") == "buy"
    assert att.venue_side("SHORT") == "sell"
    assert att.venue_side("SELL") == "sell"
    with pytest.raises(ValueError):
        att.venue_side("HOLD")


def test_client_order_id_is_parseable_and_bounded():
    cid = att.client_order_id("live-spy-trader", "spy", "buy", "abc-123")
    assert cid == "live-spy-trader__SPY__BUY__abc-123"
    with pytest.raises(ValueError):
        att.client_order_id("x" * 140, "SPY", "BUY", "1")


def test_flatten_client_order_id_carries_day_and_sequence():
    cid = att.flatten_client_order_id("spy", datetime(2026, 12, 2, tzinfo=UTC), 2, "A")
    assert cid == "flatten__SPY__20261202__A__2"


def test_flatten_window_opens_after_the_last_exit_family():
    close = datetime(2026, 12, 2, 16, 0, tzinfo=UTC)
    assert not att.in_flatten_window(datetime(2026, 12, 2, 15, 50, tzinfo=UTC), close)
    assert not att.in_flatten_window(datetime(2026, 12, 2, 15, 57, tzinfo=UTC), close)
    # The boundary itself, to the second: a lead that drifts to 60 s or 180 s fails here.
    assert not att.in_flatten_window(datetime(2026, 12, 2, 15, 57, 29, tzinfo=UTC), close)
    assert att.in_flatten_window(datetime(2026, 12, 2, 15, 57, 30, tzinfo=UTC), close)
    assert att.in_flatten_window(datetime(2026, 12, 2, 15, 58, tzinfo=UTC), close)
    assert att.in_flatten_window(datetime(2026, 12, 2, 15, 59, 59, tzinfo=UTC), close)
    assert not att.in_flatten_window(close, close)
    assert not att.in_flatten_window(datetime(2026, 12, 2, 16, 5, tzinfo=UTC), close)


@pytest.mark.asyncio
async def test_attest_buy_sends_one_share_and_writes_evidence():
    client = FakeClient()
    sb = FakeSB()
    result = await att.attest_trade(
        lane="live-spy-trader",
        ticker="SPY",
        signal="BUY",
        trade_id="trade-1",
        broker=SimpleNamespace(client=client),
        sb=sb,
    )
    assert result["status"] == "SUBMITTED"
    assert result["order_id"] == "order-1"
    req = client.requests[0]
    assert req.qty == 1
    assert req.symbol == "SPY"
    assert req.client_order_id == "live-spy-trader__SPY__BUY__trade-1"
    assert sb.store["trade_updates"][0]["alpaca_status"] == "SUBMITTED"
    assert sb.store["trade_updates"][0]["alpaca_order_id"] == "order-1"
    assert sb.store["upserts"][0]["kind"] == "trade"
    assert sb.store["upserts"][0]["attest_qty"] == 1


@pytest.mark.asyncio
async def test_attest_short_is_a_sell_receipt():
    client = FakeClient()
    await att.attest_trade(
        lane="sector-lane",
        ticker="XLU",
        signal="SHORT",
        trade_id="trade-2",
        broker=SimpleNamespace(client=client),
        sb=FakeSB(),
    )
    assert client.requests[0].side.value == "sell"
    assert client.requests[0].qty == 1


@pytest.mark.asyncio
async def test_attest_failure_is_recorded_and_never_raises():
    client = FakeClient(raises=RuntimeError("venue down"))
    sb = FakeSB()
    result = await att.attest_trade(
        lane="lane",
        ticker="GLD",
        signal="BUY",
        trade_id="trade-3",
        broker=SimpleNamespace(client=client),
        sb=sb,
    )
    assert result["status"] == "ERROR"
    assert sb.store["trade_updates"][0]["alpaca_status"] == "ERROR"
    assert "venue down" in sb.store["trade_updates"][0]["alpaca_note"]


@pytest.mark.asyncio
async def test_attest_without_client_is_disabled_and_submits_nothing():
    client = FakeClient()
    result = await att.attest_trade(
        lane="lane",
        ticker="SPY",
        signal="BUY",
        trade_id="trade-4",
        broker=SimpleNamespace(client=None),
        sb=FakeSB(),
    )
    assert result["status"] == "DISABLED"
    assert client.requests == []


@pytest.mark.asyncio
async def test_attest_requires_an_identifier():
    with pytest.raises(ValueError):
        await att.attest_trade(
            lane="lane", ticker="SPY", signal="BUY", broker=SimpleNamespace(client=FakeClient()), sb=FakeSB()
        )


@pytest.mark.asyncio
async def test_recipe_fill_uses_slot_suffix_instead_of_trade_id():
    client = FakeClient()
    await att.attest_trade(
        lane="recipe-005120ea",
        ticker="CBRS",
        signal="SELL",
        suffix="20261201T193010Z",
        broker=SimpleNamespace(client=client),
        sb=FakeSB(),
    )
    assert client.requests[0].client_order_id == "recipe-005120ea__CBRS__SELL__20261201T193010Z"


@pytest.mark.asyncio
async def test_flatten_closes_every_non_zero_position():
    client = FakeClient(positions=[("SPY", 3), ("GLD", -2), ("QQQ", 0)])
    sb = FakeSB()
    results = await att.flatten_receipts(
        broker=SimpleNamespace(client=client),
        sb=sb,
        now_utc=datetime(2026, 12, 2, 15, 55, tzinfo=UTC),
    )
    assert [(r["ticker"], r["qty"], r["status"]) for r in results] == [("SPY", 3, "SUBMITTED"), ("GLD", 2, "SUBMITTED")]
    sides = {r.client_order_id: r.side.value for r in client.requests}
    assert sides["flatten__SPY__20261202__A__1"] == "sell"
    assert sides["flatten__GLD__20261202__A__1"] == "buy"
    assert all(row["kind"] == "flatten" and row["trade_id"] is None for row in sb.store["upserts"])


@pytest.mark.asyncio
async def test_flatten_stops_after_max_attempts_per_ticker():
    client = FakeClient(positions=[("SPY", 1)])
    existing = [
        {
            "symbol": "SPY",
            "client_order_id": f"flatten__SPY__20261202__A__{i}",
            "venue_account": "primary",
            "kind": "flatten",
            "status": "FILLED",
        }
        for i in (1, 2, 3)
    ]
    sb = FakeSB(select_rows=existing)
    results = await att.flatten_receipts(
        broker=SimpleNamespace(client=client),
        sb=sb,
        now_utc=datetime(2026, 12, 2, 15, 55, tzinfo=UTC),
    )
    assert results == []
    assert client.requests == []


@pytest.mark.asyncio
async def test_flatten_is_a_noop_without_a_client():
    assert await att.flatten_receipts(broker=SimpleNamespace(client=None), sb=FakeSB()) == []


@pytest.mark.asyncio
async def test_a_pre_open_trade_parks_instead_of_sending_an_order_that_expires(monkeypatch):
    """2026-12-02: two SPY receipts sent 09:24 ET expired at 09:30:36 without filling."""
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: False)
    client = FakeClient()
    sb = FakeSB()

    result = await att.attest_trade(
        lane="sys-daily-spy",
        ticker="SPY",
        signal="BUY",
        trade_id="trade-park",
        broker=SimpleNamespace(client=client),
        sb=sb,
    )

    assert result["status"] == att.PENDING_OPEN
    assert client.requests == []
    row = sb.store["upserts"][0]
    assert row["status"] == att.PENDING_OPEN
    assert row["submitted_at"] is None
    parked = sb.store["trade_updates"][0]
    assert parked["alpaca_status"] == "PENDING_OPEN"
    assert parked["alpaca_order_id"] is None
    assert "parked" in parked["alpaca_note"]
    assert "order_id" not in sb.store["upserts"][0] or sb.store["upserts"][0]["order_id"] is None


@pytest.mark.asyncio
async def test_force_sends_even_when_the_session_reports_closed(monkeypatch):
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: False)
    client = FakeClient()
    result = await att.attest_trade(
        lane="lane",
        ticker="SPY",
        signal="BUY",
        trade_id="t-force",
        broker=SimpleNamespace(client=client),
        sb=FakeSB(),
        force=True,
    )
    assert result["status"] == "SUBMITTED"
    assert len(client.requests) == 1


@pytest.mark.asyncio
async def test_drain_is_inert_while_the_session_is_closed(monkeypatch):
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: False)
    sb = FakeSB(select_rows=[{"client_order_id": "c1", "trade_id": "t1", "symbol": "SPY", "side": "buy"}])
    assert await att.drain_pending_receipts(sb=sb, broker=SimpleNamespace(client=FakeClient())) == 0


@pytest.mark.asyncio
async def test_drain_submits_a_parked_receipt_at_the_open(monkeypatch):
    monkeypatch.setattr(att, "_attempt_count", lambda *a, **k: 0)
    client = FakeClient()
    from datetime import UTC, datetime

    parked = {
        "client_order_id": "sys-daily-spy__SPY__BUY__t1",
        "trade_id": "t1",
        "symbol": "SPY",
        "side": "buy",
        "ledger_signal": "BUY",
        "status": att.PENDING_OPEN,
        "refreshed_at": datetime.now(UTC).isoformat(),
    }
    sb = FakeSB(select_rows=[parked])

    sent = await att.drain_pending_receipts(sb=sb, broker=SimpleNamespace(client=client))

    assert sent == 1
    assert client.requests[0].qty == 1
    assert client.requests[0].client_order_id == "sys-daily-spy__SPY__BUY__t1"
    assert sb.store["trade_updates"][0]["alpaca_status"] == "SUBMITTED"


@pytest.mark.asyncio
async def test_drain_retries_a_dropped_receipt_with_a_new_suffix(monkeypatch):
    monkeypatch.setattr(att, "_attempt_count", lambda *a, **k: 2)
    client = FakeClient()
    expired = {
        "client_order_id": "sys-daily-spy__SPY__BUY__t1",
        "trade_id": "t1",
        "symbol": "SPY",
        "side": "buy",
        "ledger_signal": "BUY",
        "status": "EXPIRED",
        "submitted_at": "2026-12-02T14:40:00+00:00",
    }
    sb = FakeSB(select_rows=[expired])  # two earlier attempts exist for this trade

    sent = await att.drain_pending_receipts(sb=sb, broker=SimpleNamespace(client=client))

    assert sent == 1
    assert client.requests[0].client_order_id == "sys-daily-spy__SPY__BUY__t1-r3"


@pytest.mark.asyncio
async def test_drain_abandons_after_three_attempts(monkeypatch):
    monkeypatch.setattr(att, "_attempt_count", lambda *a, **k: 3)
    client = FakeClient()
    row = {
        "client_order_id": "lane__SPY__BUY__t1-r3",
        "trade_id": "t1",
        "symbol": "SPY",
        "side": "buy",
        "ledger_signal": "BUY",
        "status": "EXPIRED",
    }
    sb = FakeSB(select_rows=[row])

    sent = await att.drain_pending_receipts(sb=sb, broker=SimpleNamespace(client=client))

    assert sent == 0
    assert client.requests == []


@pytest.mark.asyncio
async def test_a_week_old_expiry_is_not_re_attested_at_todays_price():
    """Retries are bounded to today's session: proof for an old trade would be fiction."""
    client = FakeClient()
    old = {
        "client_order_id": "lane__SPY__BUY__old",
        "trade_id": "t-old",
        "symbol": "SPY",
        "side": "buy",
        "ledger_signal": "BUY",
        "status": "EXPIRED",
        "submitted_at": "2026-11-25T14:31:00+00:00",
    }
    sb = FakeSB(select_rows=[old])

    sent = await att.drain_pending_receipts(sb=sb, broker=SimpleNamespace(client=client))

    assert sent == 0
    assert client.requests == []


@pytest.mark.asyncio
async def test_drain_suffix_receipt_increments_attempt_and_abandons_at_limit():
    """Non-trade_id suffix receipts must count attempts from the raw cid, mint -r2, and stop at max_attempts."""
    client = FakeClient()
    first_expired = {
        "client_order_id": "lane__SPY__BUY__s1",
        "trade_id": None,
        "symbol": "SPY",
        "side": "buy",
        "ledger_signal": "BUY",
        "status": "EXPIRED",
        "submitted_at": "2026-12-02T14:40:00+00:00",
    }
    sb = FakeSB(select_rows=[first_expired])
    sent = await att.drain_pending_receipts(sb=sb, broker=SimpleNamespace(client=client))
    assert sent == 1
    assert client.requests[0].client_order_id == "lane__SPY__BUY__s1-r2"

    client2 = FakeClient()
    maxed = {
        **first_expired,
        "client_order_id": "lane__SPY__BUY__s1-r3",
    }
    sb2 = FakeSB(select_rows=[maxed])
    sent2 = await att.drain_pending_receipts(sb=sb2, broker=SimpleNamespace(client=client2))
    assert sent2 == 0
    assert client2.requests == []
