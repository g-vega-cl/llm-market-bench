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
        shortable: bool = True,
    ) -> None:
        self.account = account
        self.requests: list = []
        self.cancelled: list[str] = []
        self._positions = positions or []
        self._open_orders = open_orders or []
        self._raises = raises
        self._shortable = shortable

    # --- orders -----------------------------------------------------------
    def submit_order(self, request):
        if self._raises is not None:
            raise self._raises
        self.requests.append(request)
        # Market orders fill at once: a repeat flatten round must see the position it
        # closed, not the same snapshot twice.
        side = getattr(getattr(request, "side", None), "value", getattr(request, "side", ""))
        delta = float(request.qty) * (1 if str(side).lower() == "buy" else -1)
        self._positions = [(s, q + (delta if s == request.symbol else 0)) for s, q in self._positions]
        return SimpleNamespace(id=f"{self.account}-order-{len(self.requests)}")

    def get_orders(self, filter=None):
        symbols = getattr(filter, "symbols", None)
        return [
            SimpleNamespace(id=f"open-{i}", client_order_id=cid, symbol=sym)
            for i, (sym, cid) in enumerate(self._open_orders)
            if not symbols or sym in symbols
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

    def get_asset(self, symbol):
        return SimpleNamespace(symbol=symbol, shortable=self._shortable)


class FakeQuery:
    def __init__(self, sb: FakeSB, table: str) -> None:
        self.sb = sb
        self.table_name = table
        self.filters: dict[str, object] = {}
        self.kind: str | None = None
        self.is_select = False

    def select(self, *_a, **_k):
        self.is_select = True
        return self

    def eq(self, column=None, value=None, **_k):
        self.filters[column] = value
        if column == "kind":
            self.kind = value
        return self

    def in_(self, column=None, values=None, **_k):
        if getattr(self, "negate_next", False):
            self.negate_next = False
            self.filters[f"not.in.{column or ''}"] = list(values or [])
        else:
            self.filters[column or ""] = list(values or [])
        return self

    @property
    def not_(self):
        self.negate_next = True
        return self

    def like(self, *_a, **_k):
        self.filters["like"] = True
        return self

    def gte(self, column=None, value=None, **_k):
        self.filters[f"gte.{column}"] = value
        return self

    def is_(self, column=None, value=None, **_k):
        self.filters[f"is.{column}"] = value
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
        if self.is_select and self.table_name == "trades":
            return SimpleNamespace(data=self._trades_rows())
        if self.is_select and self.table_name == "portfolios":
            return SimpleNamespace(data=self._portfolio_rows())
        if self.is_select and self.table_name == "portfolio_positions":
            return SimpleNamespace(data=[dict(r) for r in self.sb.portfolio_positions])
        status = self.filters.get("status")
        if status == att.PENDING_OPEN:
            return SimpleNamespace(data=[dict(r) for r in self.sb.parked])
        if isinstance(status, list):
            return SimpleNamespace(data=[dict(r) for r in self.sb.dropped])
        if self.filters.get("like"):
            return SimpleNamespace(data=[dict(r) for r in self.sb.flatten_rows])
        if self.kind == "trade":
            rows = [dict(r) for r in self.sb.recent_trades]
            symbol = self.filters.get("symbol")
            if symbol:
                rows = [r for r in rows if r.get("symbol") == symbol]
            excluded = self.filters.get("not.in.status")
            if isinstance(excluded, list) and excluded:
                excluded_set = {str(s).upper() for s in excluded}
                rows = [r for r in rows if str(r.get("status") or "").upper() not in excluded_set]
            return SimpleNamespace(data=rows)
        return SimpleNamespace(data=[])

    def _trades_rows(self) -> list[dict]:
        rows = [dict(r) for r in self.sb.day_trades]
        ticker = self.filters.get("ticker")
        if ticker:
            rows = [r for r in rows if r.get("ticker") == ticker]
        floors = {key.split(".", 1)[1]: val for key, val in self.filters.items() if key.startswith("gte.")}
        for column, floor in floors.items():
            cutoff = _parse_stamp(floor)
            if cutoff is None:
                continue
            rows = [r for r in rows if (stamp := _parse_stamp(r.get(column))) is not None and stamp >= cutoff]
        portfolios = self.filters.get("portfolio_id")
        if isinstance(portfolios, list):
            rows = [r for r in rows if r.get("portfolio_id") in portfolios]
        if "is.alpaca_status" in self.filters:
            rows = [r for r in rows if r.get("alpaca_status") is None]
        if "is.realized_pnl" in self.filters:
            rows = [r for r in rows if r.get("realized_pnl") is None]
        signals = self.filters.get("signal")
        if isinstance(signals, list):
            rows = [r for r in rows if r.get("signal") in signals]
        return rows

    def _portfolio_rows(self) -> list[dict]:
        rows = [dict(r) for r in self.sb.portfolios]
        owners = self.filters.get("owner_id")
        if isinstance(owners, list):
            rows = [r for r in rows if r.get("owner_id") in owners]
        return rows


def _parse_stamp(value: object) -> datetime | None:
    """Parse a PostgREST timestamp the way the query's ``gte.`` filter compares it."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class FakeSB:
    """Just enough Supabase: records writes, serves queued receipt rows."""

    def __init__(
        self,
        *,
        parked: list[dict] | None = None,
        dropped: list[dict] | None = None,
        flatten_rows: list[dict] | None = None,
        recent_trades: list[dict] | None = None,
        day_trades: list[dict] | None = None,
        portfolios: list[dict] | None = None,
        portfolio_positions: list[dict] | None = None,
        fail_tables: set[str] | None = None,
    ) -> None:
        self.parked = parked or []
        self.dropped = dropped or []
        self.flatten_rows = flatten_rows or []
        self.recent_trades = recent_trades or []
        self.day_trades = day_trades or []
        self.portfolios = portfolios or []
        self.portfolio_positions = portfolio_positions or []
        self.fail_tables = fail_tables or set()
        self.written: list[dict] = []
        self.updated: list[dict] = []
        self.on_conflict: str | None = None

    def table(self, name: str) -> FakeQuery:
        query = FakeQuery(self, name)
        if name in self.fail_tables:

            def _raise() -> None:
                raise RuntimeError(f"{name} read failed")

            query.execute = _raise  # type: ignore[method-assign]
        return query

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
    from unittest.mock import MagicMock

    broker = AlpacaBroker(client=primary, secondary=secondary, sb_client=MagicMock())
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


async def test_flatten_never_cancels_a_trade_order_and_skips_that_symbol():
    primary = FakeClient(
        account="PA3PRIMARY",
        positions=[("SPY", 2), ("QQQ", 1)],
        open_orders=[("SPY", "sector__SPY__SELL__abc")],
    )
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)

    results = await att.flatten_receipts(broker=broker, sb=FakeSB(), now_utc=_at("15:58"))

    assert primary.cancelled == [], "a trade receipt's order is not the flatten's to cancel"
    assert [r["ticker"] for r in results] == ["QQQ"]
    assert [str(r.symbol) for r in primary.requests] == ["QQQ"]


async def test_flatten_skips_a_symbol_with_its_own_order_still_open():
    primary = FakeClient(
        account="PA3PRIMARY",
        positions=[("SPY", 2), ("QQQ", 1)],
        open_orders=[("SPY", "flatten__SPY__20261207__A__1")],
    )
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)

    results = await att.flatten_receipts(broker=broker, sb=FakeSB(), now_utc=_at("15:58"))

    assert primary.cancelled == [], "a retiring flatten order is already closing the position"
    assert [r["ticker"] for r in results] == ["QQQ"]
    assert [str(r.symbol) for r in primary.requests] == ["QQQ"]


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


async def test_short_receipt_is_refused_when_the_asset_is_not_shortable():
    primary = FakeClient(account="PA3PRIMARY")
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = FakeSB()

    result = await att.attest_trade(
        lane="sys-picks-x", ticker="USO", signal="SHORT", trade_id="t1", broker=broker, sb=sb
    )

    assert result["status"] == "REJECTED"
    assert secondary.requests == [], "no venue call for a non-shortable asset"
    rejected = [r for r in sb.written if r.get("ledger_signal") == "SHORT" and r.get("status") == "REJECTED"]
    assert rejected, sb.written
    assert "not shortable" in (rejected[0].get("raw") or {}).get("note", "").lower()


async def test_flatten_stops_at_the_pre_close_deadline():
    primary = FakeClient(account="PA3PRIMARY", positions=[("AAPL", 1), ("MSFT", 1), ("NVDA", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    # clock: pre-loop, post-cancel, pre-submit (all before close-5s), then a late tick.
    ticks = iter([_at("15:59:30"), _at("15:59:31"), _at("15:59:35"), _at("15:59:56"), _at("15:59:57")])

    results = await att.flatten_receipts(
        broker=broker,
        sb=FakeSB(),
        now_utc=_at("15:58"),
        close_et=_at("16:00"),
        clock=lambda: next(ticks),
    )

    assert [r["ticker"] for r in results] == ["AAPL"], "once the deadline hits, no further order is sent"
    assert len(primary.requests) == 1


async def test_flatten_rechecks_the_clock_before_submitting():
    primary = FakeClient(account="PA3PRIMARY", positions=[("AAPL", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    ticks = iter([_at("15:59:50"), _at("15:59:51"), _at("15:59:56")])

    results = await att.flatten_receipts(
        broker=broker,
        sb=FakeSB(),
        now_utc=_at("15:58"),
        close_et=_at("16:00"),
        clock=lambda: next(ticks),
    )

    assert results == []
    assert primary.requests == [], "the clock is checked again immediately before the submit"


async def test_flatten_skips_a_symbol_with_an_unsettled_receipt():
    primary = FakeClient(account="PA3PRIMARY", positions=[("SPY", 2), ("QQQ", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = FakeSB(
        recent_trades=[
            {
                "symbol": "SPY",
                "venue_account": "PA3PRIMARY",
                "status": "SUBMITTING",
                "submitted_at": "2026-12-07T20:57:55+00:00",
            }
        ]
    )

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58"))

    assert [r["ticker"] for r in results] == ["QQQ"]
    request_symbols = [str(getattr(r, "symbol", "")) for r in primary.requests]
    assert request_symbols == ["QQQ"], "a receipt still being submitted owns the symbol"


async def test_a_stale_transient_receipt_from_a_prior_session_does_not_block():
    """2026-12-01 ERROR left behind must not retire every later close for SPY."""
    primary = FakeClient(account="PA3PRIMARY", positions=[("SPY", 2)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = FakeSB(
        recent_trades=[
            {
                "symbol": "SPY",
                "venue_account": "PA3PRIMARY",
                "status": "ERROR",
                "submitted_at": "2026-12-04T20:57:55+00:00",
                "refreshed_at": "2026-12-04T20:57:55+00:00",
            }
        ]
    )

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58"))

    assert [r["ticker"] for r in results] == ["SPY"]


async def test_a_claim_row_with_no_submitted_at_is_judged_by_refreshed_at():
    """A SUBMITTING claim has submitted_at NULL; today's claim blocks, a stale one does not."""
    primary = FakeClient(account="PA3PRIMARY", positions=[("SPY", 2), ("QQQ", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    today = FakeSB(
        recent_trades=[
            {
                "symbol": "SPY",
                "venue_account": "PA3PRIMARY",
                "status": "SUBMITTING",
                "submitted_at": None,
                "refreshed_at": "2026-12-07T20:57:55+00:00",
            }
        ]
    )

    results = await att.flatten_receipts(broker=broker, sb=today, now_utc=_at("15:58"))
    assert [r["ticker"] for r in results] == ["QQQ"]

    stale_primary = FakeClient(account="PA3PRIMARY", positions=[("SPY", 2)])
    stale_secondary = FakeClient(account="PA3SECOND")
    stale_broker = await _broker(stale_primary, stale_secondary)
    stale = FakeSB(
        recent_trades=[
            {
                "symbol": "SPY",
                "venue_account": "PA3PRIMARY",
                "status": "PENDING_OPEN",
                "submitted_at": None,
                "refreshed_at": "2026-12-04T20:57:55+00:00",
            }
        ]
    )

    results = await att.flatten_receipts(broker=stale_broker, sb=stale, now_utc=_at("15:58"))
    assert [r["ticker"] for r in results] == ["SPY"]


async def test_flatten_does_not_skip_a_symbol_after_its_receipt_filled():
    primary = FakeClient(account="PA3PRIMARY", positions=[("SPY", 2)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = FakeSB(
        recent_trades=[
            {
                "symbol": "SPY",
                "venue_account": "PA3PRIMARY",
                "status": "FILLED",
                "submitted_at": "2026-12-07T20:57:55+00:00",
            }
        ]
    )

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58"))

    assert [r["ticker"] for r in results] == ["SPY"], "a filled receipt cannot collide with the flatten"


async def test_flatten_skips_a_ledger_trade_whose_receipt_is_not_claimed_yet():
    primary = FakeClient(account="PA3PRIMARY", positions=[("SPY", 2), ("QQQ", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = FakeSB(
        day_trades=[
            {
                "id": "t-live",
                "ticker": "SPY",
                "signal": "BUY",
                "alpaca_status": None,
                "executed_at": "2026-12-07T14:35:05+00:00",
            }
        ],
    )

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58"))

    assert [r["ticker"] for r in results] == ["QQQ"]
    assert [str(r.symbol) for r in primary.requests] == ["QQQ"]


async def test_flatten_re_reads_positions_and_catches_a_late_position():
    primary = FakeClient(account="PA3PRIMARY", positions=[("AAPL", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    original_submit = primary.submit_order

    def submit_and_a_late_trade_lands(request):
        order = original_submit(request)
        # A late receipt fills after the first round read the book.
        primary._positions = [("V", -1.0)]
        return order

    primary.submit_order = submit_and_a_late_trade_lands

    results = await att.flatten_receipts(broker=broker, sb=FakeSB(), now_utc=_at("15:58"))

    assert [r["ticker"] for r in results] == ["AAPL", "V"], "a second round catches what landed mid-pass"


async def test_flatten_never_sends_a_second_order_for_the_same_symbol_in_one_pass():
    primary = FakeClient(account="PA3PRIMARY", positions=[("SPY", 2)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)

    def submit_without_fill(request):
        primary.requests.append(request)
        return SimpleNamespace(id=f"no-fill-{len(primary.requests)}")

    primary.submit_order = submit_without_fill

    results = await att.flatten_receipts(broker=broker, sb=FakeSB(), now_utc=_at("15:58"))

    assert [r["ticker"] for r in results] == ["SPY"]
    assert len(primary.requests) == 1, "a position is not sold twice while its order is settling"


async def test_a_null_trade_blocks_the_ticker_on_every_account():
    from execution import flatten as fl

    unsettled = [("SPY", "sell", "trade t1 has no receipt yet")]

    assert fl._unsettled_reason(unsettled, "SPY") == "trade t1 has no receipt yet"
    assert fl._unsettled_reason(unsettled, "QQQ") is None


def _et(hhmm: str) -> datetime:
    parts = [int(p) for p in hhmm.split(":")]
    hour, minute = parts[0], parts[1]
    second = parts[2] if len(parts) > 2 else 0
    return datetime(2026, 12, 7, hour, minute, second, tzinfo=UTC)


def _at(hhmm: str) -> datetime:
    """UTC instant for an ET wall clock on 2026-12-07 (EST, UTC-5)."""
    return _et(hhmm) + timedelta(hours=5)
