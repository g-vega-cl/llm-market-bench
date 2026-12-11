"""Two-account receipt routing: buys to the primary, sells to the secondary.

The fault these tests pin down: one account received every receipt, so a long and a
short decision for the same symbol in the same tick meant two open orders of opposite
side on one account, which Alpaca refuses as a wash trade (40310000). Hermetic — no
network, no credentials, no sleeps.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from core.time_utils import EASTERN_TZ
from execution import attestation as att
from execution.alpaca_broker import AlpacaBroker, _resolve_order_side

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _session_open(monkeypatch):
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "session_open_utc_iso", lambda *a, **k: "2026-12-07T14:30:00+00:00")
    # The account-number cache is process-wide; clear it so one test's venues do not
    # answer for the next one's.
    monkeypatch.setattr("execution.alpaca_broker._ACCOUNT_NUMBERS", {})


class FakeClient:
    """A paper account: records what was submitted, answers positions and orders."""

    def __init__(
        self,
        *,
        account: str,
        positions: list[tuple[str, float]] | None = None,
        open_orders: list[tuple[str, str]] | None = None,
        raises: Exception | None = None,
    ) -> None:
        self.account = account
        self.requests: list = []
        self.cancelled: list[str] = []
        self._positions = positions or []
        self._open_orders = open_orders or []
        self._raises = raises

    # --- orders -----------------------------------------------------------
    def submit_order(self, request):
        if self._raises is not None:
            raise self._raises
        self.requests.append(request)
        return SimpleNamespace(id=f"{self.account}-order-{len(self.requests)}")

    def get_orders(self, filter=None):
        return [
            SimpleNamespace(id=f"open-{i}", client_order_id=cid, symbol=sym)
            for i, (sym, cid) in enumerate(self._open_orders)
        ]

    def cancel_order_by_id(self, order_id):
        self.cancelled.append(order_id)
        self._open_orders = [order for i, order in enumerate(self._open_orders) if f"open-{i}" != order_id]

    # --- account state ----------------------------------------------------
    def get_all_positions(self):
        return [SimpleNamespace(symbol=s, qty=str(q)) for s, q in self._positions]

    def get_open_position(self, ticker):
        from alpaca.common.exceptions import APIError

        for symbol, qty in self._positions:
            if symbol == ticker:
                return SimpleNamespace(symbol=symbol, qty=str(qty))
        raise APIError({"message": "position does not exist"})

    def get_account(self):
        return SimpleNamespace(
            id="acct-1",
            account_number=self.account,
            status="ACTIVE",
            account_blocked=False,
            shorting_enabled=True,
        )


class FakeQuery:
    def __init__(self, sb: FakeSB, table: str) -> None:
        self.sb = sb
        self.table_name = table
        self.filters: dict[str, object] = {}
        self.kind: str | None = None

    def select(self, *_a, **_k):
        return self

    def eq(self, column=None, value=None, **_k):
        self.filters[column] = value
        if column == "kind":
            self.kind = value
        return self

    def in_(self, column=None, values=None, **_k):
        self.filters[column] = list(values or [])
        return self

    def like(self, *_a, **_k):
        self.filters["like"] = True
        return self

    def gte(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def order(self, *_a, **_k):
        return self

    def upsert(self, row, on_conflict=None, ignore_duplicates=False):
        self.sb.written.append(dict(row))
        self.sb.on_conflict = on_conflict
        self.upsert_ignored = ignore_duplicates
        self._upserted = dict(row)
        return self

    def update(self, payload):
        self.sb.updated.append(dict(payload))
        return self

    def execute(self):
        if getattr(self, "_upserted", None) is not None:
            # The claim's `resolution=ignore-duplicates` insert returns the row it wrote.
            return SimpleNamespace(data=[self._upserted])
        status = self.filters.get("status")
        if status == att.PENDING_OPEN:
            return SimpleNamespace(data=[dict(r) for r in self.sb.parked])
        if isinstance(status, list):
            return SimpleNamespace(data=[dict(r) for r in self.sb.dropped])
        if self.filters.get("like"):
            return SimpleNamespace(data=[dict(r) for r in self.sb.flatten_rows])
        return SimpleNamespace(data=[])


class FakeSB:
    """Just enough Supabase: records writes, serves queued receipt rows."""

    def __init__(
        self,
        *,
        parked: list[dict] | None = None,
        dropped: list[dict] | None = None,
        flatten_rows: list[dict] | None = None,
    ) -> None:
        self.parked = parked or []
        self.dropped = dropped or []
        self.flatten_rows = flatten_rows or []
        self.written: list[dict] = []
        self.updated: list[dict] = []
        self.on_conflict: str | None = None

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)

    def rows(self, kind: str | None = None) -> list[dict]:
        return [r for r in self.written if kind is None or r.get("kind") == kind]


def _side(request) -> str:
    value = getattr(getattr(request, "side", None), "value", getattr(request, "side", None))
    return str(value).lower()


def _cids(client: FakeClient) -> set[str]:
    return {str(getattr(r, "client_order_id", "")) for r in client.requests}


def _sides(client: FakeClient) -> set[str]:
    return {_side(r) for r in client.requests}


async def _broker(primary: FakeClient, secondary: FakeClient | None) -> AlpacaBroker:
    broker = AlpacaBroker(client=primary, secondary=secondary)
    await broker.verify_accounts()
    return broker


# ---------------------------------------------------------------- routing


async def test_a_mixed_tick_never_puts_both_sides_on_one_account():
    primary = FakeClient(account="PA3PRIMARY")
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = FakeSB(
        parked=[
            {
                "client_order_id": "daily__SPY__BUY__t1",
                "trade_id": "t1",
                "symbol": "SPY",
                "side": "buy",
                "ledger_signal": "BUY",
                "status": att.PENDING_OPEN,
            },
            {
                "client_order_id": "daily__SPY__SELL__t2",
                "trade_id": "t2",
                "symbol": "SPY",
                "side": "sell",
                "ledger_signal": "SELL",
                "status": att.PENDING_OPEN,
            },
        ]
    )

    await att.attest_trade(lane="daily", ticker="SPY", signal="SELL", trade_id="t3", broker=broker, sb=sb)
    await att.attest_trade(lane="daily", ticker="SPY", signal="COVER", trade_id="t4", broker=broker, sb=sb)
    await att.drain_pending_receipts(sb=sb, broker=broker)

    assert _sides(primary) == {"buy"}, "the primary must never submit a sell for SPY"
    assert _sides(secondary) == {"sell"}, "the secondary must never submit a buy for SPY"


async def test_drain_batch_routes_each_row_by_side():
    primary = FakeClient(account="PA3PRIMARY")
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = FakeSB(
        parked=[
            {
                "client_order_id": "daily__SPY__COVER__t1",
                "trade_id": "t1",
                "symbol": "SPY",
                "side": "buy",
                "ledger_signal": "COVER",
                "status": att.PENDING_OPEN,
            },
            {
                "client_order_id": "daily__SPY__EXIT__t2",
                "trade_id": "t2",
                "symbol": "SPY",
                "side": "sell",
                "ledger_signal": "EXIT",
                "status": att.PENDING_OPEN,
            },
        ]
    )

    await att.drain_pending_receipts(sb=sb, broker=broker)

    assert _cids(primary) == {"daily__SPY__COVER__t1"}
    assert _cids(secondary) == {"daily__SPY__EXIT__t2"}


async def test_limit_orders_route_through_the_same_choke_point():
    primary = FakeClient(account="PA3PRIMARY")
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)

    await broker.submit_limit_order(
        trade_id="11111111-1111-1111-1111-111111111111",
        ticker="NVDA",
        quantity=5,
        signal="SELL",
        limit_price=100.0,
        agent_id="sector-momentum",
    )

    assert primary.requests == []
    assert _sides(secondary) == {"sell"}


async def test_recipe_receipt_uses_the_shared_route(monkeypatch):
    from recipes import alpaca_mirror

    primary = FakeClient(account="PA3PRIMARY")
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    # The receipt book resolves itself when a caller passes none; give it a local one.
    monkeypatch.setattr(att, "get_db_client", lambda: FakeSB())
    monkeypatch.setattr(
        alpaca_mirror,
        "compute_fills",
        lambda before, state: [{"ticker": "AAPL", "shares": 3, "action": "SELL"}],
    )

    await alpaca_mirror.mirror_recipe_fills(
        recipe_id="abcd1234-0000-0000-0000-000000000000",
        slot_label="slot-1",
        slot_key="slot-1",
        before={"AAPL": 3},
        state=SimpleNamespace(positions=[]),
        broker=broker,
    )

    assert _sides(secondary) == {"sell"}
    assert not hasattr(alpaca_mirror, "_build_client"), "no local client construction"


async def test_injected_primary_still_builds_the_secondary_from_env(monkeypatch):
    primary = FakeClient(account="PA3PRIMARY")
    built = FakeClient(account="PA3SECOND")
    calls: list[tuple] = []

    def fake_build(key, secret):
        calls.append((key, secret))
        return built

    monkeypatch.setattr(AlpacaBroker, "_build", staticmethod(fake_build))
    monkeypatch.setattr("execution.alpaca_broker.SECONDARY_ACCOUNT_ENABLED", True)
    monkeypatch.setattr("execution.alpaca_broker.ALPACA_API_KEY_ACC0002", "secondary-key")
    monkeypatch.setattr("execution.alpaca_broker.ALPACA_SECRET_KEY_ACC0002", "secondary-secret")

    broker = AlpacaBroker(client=primary)

    # The point of the test: an injected primary must NOT stop the secondary being built.
    assert broker.client_for_side("sell") is built
    assert broker.client_for_side("buy") is primary
    assert calls == [("secondary-key", "secondary-secret")]


async def test_signal_to_side_map_is_single_and_total(monkeypatch):
    from execution.venue_side import account_for, venue_side

    for signal in ("BUY", "LONG", "COVER", "buy", "Cover"):
        assert venue_side(signal) == "buy"
        assert account_for(signal) == "primary"
        assert _resolve_order_side(signal).value == "buy"
    for signal in ("SELL", "SHORT", "EXIT", "sell", "Exit"):
        assert venue_side(signal) == "sell"
        assert account_for(signal) == "secondary"
        assert _resolve_order_side(signal).value == "sell"
    with pytest.raises(ValueError):
        venue_side("HOLD")
    with pytest.raises(ValueError):
        _resolve_order_side("HOLD")


async def test_no_secondary_refuses_sell_receipts(caplog):
    primary = FakeClient(account="PA3PRIMARY")
    broker = await _broker(primary, None)
    sb = FakeSB()

    sell = await att.attest_trade(lane="daily", ticker="SPY", signal="SELL", trade_id="t1", broker=broker, sb=sb)
    buy = await att.attest_trade(lane="daily", ticker="SPY", signal="BUY", trade_id="t2", broker=broker, sb=sb)

    assert sell["status"] == "REJECTED"
    assert _sides(primary) == {"buy"}
    assert buy["status"] == "SUBMITTED"
    # The claim row comes first; the row that carries the verdict is the SELL's outcome row.
    rejected = [r for r in sb.written if r.get("ledger_signal") == "SELL" and r.get("status") == "REJECTED"]
    assert rejected, sb.written
    assert "no secondary" in (rejected[0].get("raw") or {}).get("note", "").lower()


async def test_venue_account_is_stamped_on_the_submit_path():
    primary = FakeClient(account="PA3PRIMARY")
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = FakeSB()

    await att.attest_trade(lane="daily", ticker="SPY", signal="SELL", trade_id="t1", broker=broker, sb=sb)
    await att.attest_trade(lane="daily", ticker="SPY", signal="BUY", trade_id="t2", broker=broker, sb=sb)

    stamped = {row["ledger_signal"]: row.get("venue_account") for row in sb.rows("trade")}
    assert stamped == {"SELL": "PA3SECOND", "BUY": "PA3PRIMARY"}

    # The drain writes through the same choke point and must stamp too: it picks its
    # client per row, so a row's account is decided inside the loop, not by the caller.
    drain_sb = FakeSB(
        parked=[
            {
                "client_order_id": "daily__SPY__EXIT__t3",
                "trade_id": "t3",
                "symbol": "SPY",
                "side": "sell",
                "ledger_signal": "EXIT",
                "status": att.PENDING_OPEN,
            }
        ]
    )
    await att.drain_pending_receipts(sb=drain_sb, broker=broker)
    assert [row.get("venue_account") for row in drain_sb.rows("trade")] == ["PA3SECOND"]


async def test_maintenance_ticks_faster_inside_the_closing_window(monkeypatch):
    """A 150 s flatten window against a 300 s loop would be missed most sessions."""
    from recipes import receipt_flatten

    close_et = datetime(2026, 12, 7, 16, 0, tzinfo=EASTERN_TZ)
    monkeypatch.setattr(
        receipt_flatten, "get_market_calendar", lambda: SimpleNamespace(session_for=lambda _d: (None, close_et))
    )

    assert receipt_flatten.maintenance_tick_seconds(datetime(2026, 12, 7, 12, 0, tzinfo=EASTERN_TZ), 300) == 300
    assert receipt_flatten.maintenance_tick_seconds(datetime(2026, 12, 7, 15, 52, tzinfo=EASTERN_TZ), 300) == 30
    assert receipt_flatten.maintenance_tick_seconds(datetime(2026, 12, 7, 15, 59, tzinfo=EASTERN_TZ), 300) == 30

    monkeypatch.setattr(
        receipt_flatten,
        "get_market_calendar",
        lambda: SimpleNamespace(session_for=lambda _d: (_ for _ in ()).throw(RuntimeError("calendar down"))),
    )
    assert receipt_flatten.maintenance_tick_seconds(datetime(2026, 12, 7, 15, 59, tzinfo=EASTERN_TZ), 300) == 300


# ---------------------------------------------------------------- flatten


async def test_flatten_submits_on_the_account_holding_the_position():
    primary = FakeClient(account="PA3PRIMARY", positions=[("SPY", 2)])
    secondary = FakeClient(account="PA3SECOND", positions=[("SPY", -3)])
    broker = await _broker(primary, secondary)
    sb = FakeSB()

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58"))

    assert _sides(primary) == {"sell"}
    assert _sides(secondary) == {"buy"}
    assert len(results) == 2
    ids = {r["client_order_id"] for r in results}
    assert len(ids) == 2, "each account needs its own flatten id"
    assert {r["venue_account"] for r in sb.rows("flatten")} == {"PA3PRIMARY", "PA3SECOND"}


async def test_flatten_cancels_that_accounts_open_orders_first():
    primary = FakeClient(
        account="PA3PRIMARY",
        positions=[("SPY", 2)],
        open_orders=[("SPY", "sector__SPY__SELL__abc")],
    )
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)

    await att.flatten_receipts(broker=broker, sb=FakeSB(), now_utc=_at("15:58"))

    assert primary.cancelled == ["open-0"]
    assert len(primary.requests) == 1


async def test_flatten_budget_is_per_account():
    primary = FakeClient(account="PA3PRIMARY", positions=[("SPY", 2)])
    secondary = FakeClient(account="PA3SECOND", positions=[("SPY", -3)])
    broker = await _broker(primary, secondary)
    spent = [
        {"symbol": "SPY", "client_order_id": f"flatten__SPY__20261207__A__{i}", "venue_account": "PA3PRIMARY"}
        for i in (1, 2, 3)
    ]
    sb = FakeSB(flatten_rows=spent)

    await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58"))

    assert primary.requests == [], "the primary budget is exhausted"
    assert _sides(secondary) == {"buy"}, "the secondary has its own budget"


async def test_flatten_waits_for_the_last_exit_family(monkeypatch):
    """Both the window and the entry point that consults it: 15:52 is inert, 15:58 acts."""
    from recipes import receipt_flatten

    close = datetime(2026, 12, 7, 16, 0, tzinfo=UTC)
    assert not att.in_flatten_window(_et("15:52"), close)
    assert not att.in_flatten_window(_et("15:57"), close)
    # To the second: a 60 s or 180 s lead would fail one of these.
    assert not att.in_flatten_window(_et("15:57") + timedelta(seconds=29), close)
    assert att.in_flatten_window(_et("15:57") + timedelta(seconds=30), close)
    assert att.in_flatten_window(_et("15:58"), close)
    assert not att.in_flatten_window(close, close)

    calls: list[datetime] = []

    async def fake_flatten(**kwargs):
        calls.append(kwargs.get("now_utc"))
        return []

    monkeypatch.setattr(receipt_flatten, "flatten_receipts", fake_flatten)
    monkeypatch.setattr(
        receipt_flatten,
        "get_market_calendar",
        # The calendar speaks ET, as the real one does: close is 16:00 ET.
        lambda: SimpleNamespace(session_for=lambda _d: (None, datetime(2026, 12, 7, 16, 0, tzinfo=EASTERN_TZ))),
    )

    assert await receipt_flatten.flatten_receipt_book_if_due(FakeSB(), now=_at("15:52")) == []
    await receipt_flatten.flatten_receipt_book_if_due(FakeSB(), now=_at("15:58"))
    assert len(calls) == 1, "the flatten must not run before its window opens"


def _et(hhmm: str) -> datetime:
    hour, minute = (int(p) for p in hhmm.split(":"))
    return datetime(2026, 12, 7, hour, minute, tzinfo=UTC)


def _at(hhmm: str) -> datetime:
    """UTC instant for an ET wall clock on 2026-12-07 (EST, UTC-5)."""
    return _et(hhmm) + timedelta(hours=5)
