"""A new cycle may not buy on top of a cycle the Friday exit never closed.

The failure this pins (live, 2026-11-27 -> 2026-11-30): a 13:00 half day made the
Friday exit unreachable, the next Monday's entry bought XLV again, and the
``portfolio_positions`` upsert replaced the older lot's row while both lots' cash
had been debited. The mark then valued one lot against two lots' cash, and the
7-day chip on /portfolios read +34.8% off a corrupted row.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

from execution.system_portfolios import MECHANICAL_SECTOR_OWNER_IDS, SYS_SECTOR_LS_OWNER_ID


class _Query:
    def __init__(self, client, table):
        self.client = client
        self.table = table
        self.op = "select"
        self.payload = None
        self.filters: dict[str, str] = {}
        self.window: tuple[int, int] | None = None

    def select(self, *args, **kwargs):
        return self

    def eq(self, column, value):
        self.filters[column] = value
        return self

    def in_(self, *args):
        return self

    def gte(self, *args):
        return self

    def lt(self, *args):
        return self

    def order(self, *args, **kwargs):
        return self

    def range(self, start, end):
        # PostgREST is inclusive on both ends; the fake must slice the same way or a
        # paging test would pass on a client that never pages.
        self.window = (start, end)
        return self

    def limit(self, *args):
        return self

    def insert(self, payload):
        self.op = "insert"
        self.payload = payload
        return self

    def update(self, payload):
        self.op = "update"
        self.payload = payload
        return self

    def upsert(self, payload, **kwargs):
        self.op = "upsert"
        self.payload = payload
        return self

    def delete(self):
        self.op = "delete"
        return self

    def execute(self):
        if self.op != "select":
            self.client.writes.append((self.table, self.op, self.payload))
            return SimpleNamespace(data=[])
        rows = self.client.rows.get(self.table, [])
        for column, value in self.filters.items():
            rows = [r for r in rows if str(r.get(column)) == str(value)]
        total = len(rows)
        if self.window is not None:
            start, end = self.window
            rows = rows[start : end + 1]
        return SimpleNamespace(data=[dict(r) for r in rows], count=total)


class _FakeClient:
    def __init__(self, trades=None, portfolios=None):
        self.rows = {"trades": list(trades or []), "portfolios": list(portfolios or [])}
        self.writes: list[tuple[str, str, Any]] = []

    def table(self, name):
        return _Query(self, name)

    def mark_closed(self):
        """What a real exit does to the entry rows it books."""
        for row in self.rows["trades"]:
            if row.get("signal") in ("BUY", "SHORT"):
                row["realized_pnl"] = 1.0


def _portfolio(owner_id, pid):
    return {"id": pid, "owner_id": owner_id}


def _open_buy(pid, ticker="XLV", day="2026-11-23T13:30:00+00:00"):
    return {
        "id": f"entry-{ticker}",
        "portfolio_id": pid,
        "ticker": ticker,
        "signal": "BUY",
        "quantity": 13,
        "price": 179.14,
        "executed_at": day,
        "realized_pnl": None,
    }


def test_consensus_entry_refuses_while_the_previous_cycle_is_open(monkeypatch):
    from execution import sector_trading

    client = _FakeClient(
        trades=[_open_buy("pid-1")],
        portfolios=[_portfolio(SYS_SECTOR_LS_OWNER_ID, "pid-1")],
    )
    monkeypatch.setattr(sector_trading, "get_db_client", lambda: client)
    monkeypatch.setattr(
        sector_trading,
        "get_or_create_system_portfolio",
        AsyncMock(return_value=SimpleNamespace(id="pid-1", cash_balance=4805.84, positions={"XLV": 13})),
    )

    result = asyncio.run(
        sector_trading.execute_system_sector_entry(
            week_start_date="2026-11-30",
            predictions=[{"predicted_sector": "XLV", "predicted_worst_sector": "XLK"}],
            price_map={"XLV": 184.62, "XLK": 161.40},
        )
    )

    assert result["status"] == "skipped"
    assert "open" in result["reason"].lower()
    # Nothing written: no trade row, no position upsert, no cash debit.
    assert client.writes == []


def test_mechanical_entry_refuses_while_the_previous_cycle_is_open(monkeypatch):
    from execution import sector_trading

    client = _FakeClient(
        trades=[_open_buy("pid-2", "XLU")],
        portfolios=[_portfolio(MECHANICAL_SECTOR_OWNER_IDS[0], "pid-2")],
    )
    monkeypatch.setattr(sector_trading, "get_db_client", lambda: client)
    monkeypatch.setattr(
        sector_trading,
        "get_or_create_system_portfolio",
        AsyncMock(return_value=SimpleNamespace(id="pid-2", cash_balance=8405.13, positions={"XLU": 108})),
    )

    result = asyncio.run(
        sector_trading.execute_mechanical_sector_entry(
            owner_id=MECHANICAL_SECTOR_OWNER_IDS[0],
            sectors=["XLU"],
            week_start_date="2026-11-30",
            price_map={"XLU": 42.96},
        )
    )

    assert result["status"] == "skipped"
    assert "open" in result["reason"].lower()
    assert client.writes == []


def test_a_partial_same_session_run_is_not_treated_as_stranded(monkeypatch):
    """A rerun must finish today's own legs, not close them at today's entry print."""
    from execution import sector_trading

    todays_leg = _open_buy("pid-1", "XLV", day="2026-11-30T14:56:12+00:00")
    client = _FakeClient(trades=[todays_leg], portfolios=[_portfolio(SYS_SECTOR_LS_OWNER_ID, "pid-1")])
    monkeypatch.setattr(sector_trading, "get_db_client", lambda: client)
    monkeypatch.setattr(
        sector_trading,
        "get_or_create_system_portfolio",
        AsyncMock(return_value=SimpleNamespace(id="pid-1", cash_balance=4805.84, positions={"XLV": 13})),
    )

    result = asyncio.run(
        sector_trading.execute_system_sector_entry(
            week_start_date="2026-11-30",
            predictions=[{"predicted_sector": "XLV", "predicted_worst_sector": "XLK"}],
            price_map={"XLV": 184.62, "XLK": 161.40},
        )
    )

    # Today's leg is booked, not stranded: the rerun completes only the missing leg.
    assert result["status"] == "success"
    inserted = [payload for table, op, payload in client.writes if table == "trades" and op == "insert"]
    assert [row["ticker"] for row in inserted] == ["XLK"]
    assert not [row for row in inserted if row.get("signal") in ("SELL", "COVER")]


def test_settlement_closes_every_owner_that_left_a_leg_open(monkeypatch):
    from execution import sector_trading
    from execution.sector_settlement import open_legs_by_owner, settle_stranded_sector_cycles

    client = _FakeClient(
        trades=[_open_buy("pid-1", "XLV"), _open_buy("pid-3", "XLC")],
        portfolios=[
            _portfolio(SYS_SECTOR_LS_OWNER_ID, "pid-1"),
            _portfolio(MECHANICAL_SECTOR_OWNER_IDS[1], "pid-3"),
        ],
    )
    stranded, _ = open_legs_by_owner(client, "2026-11-30")
    assert sorted(stranded) == sorted([SYS_SECTOR_LS_OWNER_ID, MECHANICAL_SECTOR_OWNER_IDS[1]])

    calls: list[tuple[str, dict]] = []

    async def _fake_system_exit(**kwargs):
        calls.append(("consensus", kwargs))
        client.mark_closed()
        return {"status": "success"}

    async def _fake_mechanical_exit(**kwargs):
        calls.append((kwargs["owner_id"], kwargs))
        client.mark_closed()
        return {"status": "success"}

    monkeypatch.setattr(sector_trading, "execute_system_sector_exit", _fake_system_exit)
    monkeypatch.setattr(sector_trading, "execute_mechanical_sector_exit", _fake_mechanical_exit)

    result = asyncio.run(settle_stranded_sector_cycles(client, "2026-11-30", {"XLV": 184.0, "XLC": 60.0}, stranded))

    assert result["status"] == "success"
    assert result["remaining_open"] == 0
    assert [name for name, _ in calls] == ["consensus", MECHANICAL_SECTOR_OWNER_IDS[1]]
    # Every exit is booked on the session day it ran, at the quote it was handed.
    for _, kwargs in calls:
        assert kwargs["week_end_date"] == "2026-11-30"
        assert kwargs["price_map"] == {"XLV": 184.0, "XLC": 60.0}


def test_settlement_reports_legs_it_could_not_price(monkeypatch):
    from execution import sector_trading
    from execution.sector_settlement import open_legs_by_owner, settle_stranded_sector_cycles

    client = _FakeClient(
        trades=[_open_buy("pid-1", "XLV")],
        portfolios=[_portfolio(SYS_SECTOR_LS_OWNER_ID, "pid-1")],
    )
    stranded, _ = open_legs_by_owner(client, "2026-11-30")

    async def _no_op_exit(**kwargs):
        return {"status": "skipped", "reason": "missing price"}

    monkeypatch.setattr(sector_trading, "execute_system_sector_exit", _no_op_exit)

    result = asyncio.run(settle_stranded_sector_cycles(client, "2026-11-30", {}, stranded))

    assert result["status"] == "error"
    assert result["remaining_open"] == 1


def test_open_legs_are_read_without_creating_a_portfolio():
    from execution.sector_settlement import open_legs_by_owner

    client = _FakeClient(trades=[], portfolios=[])

    assert open_legs_by_owner(client, "2026-11-30") == ({}, set())
    assert client.writes == []


class _FakeMDM:
    def __init__(self, quotes):
        self.quotes = quotes
        self.calls: list[list[str]] = []

    async def get_quotes(self, tickers, force_refresh=False):
        self.calls.append(list(tickers))
        return {t: SimpleNamespace(price=p) for t, p in self.quotes.items() if t in tickers}


def test_settle_before_new_cycle_refuses_the_entry_when_an_exit_raises(monkeypatch):
    """One raising exit must not let the entry buy on top of the leg it failed to close."""
    from execution import sector_trading
    from execution.sector_settlement import settle_before_new_cycle

    client = _FakeClient(
        trades=[_open_buy("pid-1", "XLV"), _open_buy("pid-1", "XLU")],
        portfolios=[_portfolio(SYS_SECTOR_LS_OWNER_ID, "pid-1")],
    )

    async def _boom(**kwargs):
        raise RuntimeError("postgrest down")

    monkeypatch.setattr(sector_trading, "execute_system_sector_exit", _boom)
    mdm = _FakeMDM({"XLV": 184.0, "XLU": 43.5})

    blocked = asyncio.run(settle_before_new_cycle(client, mdm, "2026-11-30"))

    assert blocked == {SYS_SECTOR_LS_OWNER_ID}
    # Only the stranded tickers were quoted, not the whole universe.
    assert [set(call) for call in mdm.calls] == [{"XLV", "XLU"}]


def test_settle_before_new_cycle_is_a_noop_when_the_book_is_flat(monkeypatch):
    from execution import sector_trading
    from execution.sector_settlement import settle_before_new_cycle

    client = _FakeClient(trades=[], portfolios=[_portfolio(SYS_SECTOR_LS_OWNER_ID, "pid-1")])

    async def _never(**kwargs):
        raise AssertionError("no exit may run on a flat book")

    monkeypatch.setattr(sector_trading, "execute_system_sector_exit", _never)
    mdm = _FakeMDM({})

    assert asyncio.run(settle_before_new_cycle(client, mdm, "2026-11-30")) == set()
    assert mdm.calls == []


def test_a_later_session_leg_is_the_live_cycle_not_a_stranding():
    """A backdated run must never hand a later cycle's leg to an exit.

    ``plan_exits`` closes every open entry it is handed, so treating a 12-07 leg as
    stranded on a ``--target-date 2026-11-30`` run would sell the live basket at
    today's print and rewrite the 11-30 performance row.
    """
    from execution.sector_settlement import open_legs_by_owner

    client = _FakeClient(
        trades=[_open_buy("pid-1", "XLV", day="2026-12-07T14:36:12+00:00")],
        portfolios=[_portfolio(SYS_SECTOR_LS_OWNER_ID, "pid-1")],
    )

    assert open_legs_by_owner(client, "2026-11-30") == ({}, set())
    assert open_legs_by_owner(client, "2026-12-07") == ({}, set())
    assert list(open_legs_by_owner(client, "2026-12-14")[0]) == [SYS_SECTOR_LS_OWNER_ID]


def test_a_backdated_or_off_cycle_run_does_not_settle():
    """Settlement protects the live Monday session, however it was invoked."""
    from datetime import date

    from execution.sector_settlement import should_settle_before_entry

    monday = date(2026, 12, 7)
    wednesday = date(2026, 12, 9)
    assert should_settle_before_entry(monday, monday) is True  # scheduled or --target-date <today>
    assert should_settle_before_entry(monday, date(2026, 12, 14)) is False  # backdated run
    assert should_settle_before_entry(wednesday, wednesday) is False  # off-cycle dispatch


def test_a_close_that_raised_before_crediting_cash_blocks_that_entry(monkeypatch):
    """The ledger is flat after that failure, so only the exit's status can see it.

    Sequence: SELL row written, entry stamped, position deleted, then the ``portfolios``
    cash update raises. ``open_legs_by_owner`` reads clean, so a post-condition built on
    open legs alone would let the entry size against cash that was never credited.
    """
    from execution import sector_trading
    from execution.sector_settlement import open_legs_by_owner, settle_before_new_cycle

    client = _FakeClient(
        trades=[_open_buy("pid-1", "XLV")],
        portfolios=[_portfolio(SYS_SECTOR_LS_OWNER_ID, "pid-1")],
    )

    async def _closes_then_raises(**kwargs):
        client.mark_closed()  # ledger looks flat ...
        raise RuntimeError("cash write failed")  # ... but the proceeds were never credited

    monkeypatch.setattr(sector_trading, "execute_system_sector_exit", _closes_then_raises)

    blocked = asyncio.run(settle_before_new_cycle(client, _FakeMDM({"XLV": 184.0}), "2026-11-30"))

    assert open_legs_by_owner(client, "2026-11-30") == ({}, set())
    assert blocked == {SYS_SECTOR_LS_OWNER_ID}


def test_a_backdated_entry_is_refused_while_the_live_cycle_is_open(monkeypatch):
    """The guard covers *later* sessions too: that is the row the upsert would replace.

    Settlement is gated off for a ``--target-date`` run, so the entry write has to
    carry the refusal on its own, or a backdated run replaces the live lot's
    ``portfolio_positions`` row and debits cash a second time.
    """
    from execution import sector_trading

    client = _FakeClient(
        trades=[_open_buy("pid-1", "XLV", day="2026-11-30T14:36:12+00:00")],
        portfolios=[_portfolio(SYS_SECTOR_LS_OWNER_ID, "pid-1")],
    )
    monkeypatch.setattr(sector_trading, "get_db_client", lambda: client)
    monkeypatch.setattr(
        sector_trading,
        "get_or_create_system_portfolio",
        AsyncMock(return_value=SimpleNamespace(id="pid-1", cash_balance=4805.84, positions={"XLV": 13})),
    )

    result = asyncio.run(
        sector_trading.execute_system_sector_entry(
            week_start_date="2026-11-23",
            predictions=[{"predicted_sector": "XLV", "predicted_worst_sector": "XLK"}],
            price_map={"XLV": 120.0, "XLK": 161.40},
        )
    )

    assert result["status"] == "skipped"
    assert result["open_legs"][0]["session"] == "2026-11-30"
    assert client.writes == []


def test_plan_exits_narrows_to_the_leg_ids_it_is_given():
    """The exit closes the legs it is handed, not every open row it happens to find."""
    from execution.sector_exit import plan_exits

    trades = [
        {
            "id": "friday-leg",
            "ticker": "XLV",
            "signal": "BUY",
            "quantity": 13,
            "price": 179.14,
            "executed_at": "2026-12-04T20:27:00+00:00",
            "realized_pnl": None,
        },
        {
            "id": "monday-partial",
            "ticker": "XLV",
            "signal": "BUY",
            "quantity": 20,
            "price": 120.06,
            "executed_at": "2026-12-07T14:36:12+00:00",
            "realized_pnl": None,
        },
    ]

    assert [e["id"] for e in plan_exits(trades, "pid-1", "2026-12-07", ("BUY",)).open_entries] == [
        "friday-leg",
        "monday-partial",
    ]
    narrowed = plan_exits(trades, "pid-1", "2026-12-07", ("BUY",), only_entry_ids={"friday-leg"})
    assert [e["id"] for e in narrowed.open_entries] == ["friday-leg"]


def test_settlement_closes_only_the_legs_it_identified(monkeypatch):
    """A partially-written same-session lot must survive settlement and be completed.

    The exit re-plans every open entry, so a settlement that passed no ids would also
    sell today's half-written basket at its own entry print and leave the week flat.
    """
    from execution import sector_trading
    from execution.sector_settlement import open_legs_by_owner, settle_stranded_sector_cycles

    friday = _open_buy("pid-1", "XLV", day="2026-12-04T20:27:00+00:00")
    friday["id"] = "friday-leg"
    todays = _open_buy("pid-1", "XLV", day="2026-12-07T14:36:12+00:00")
    todays["id"] = "monday-partial"
    client = _FakeClient(trades=[friday, todays], portfolios=[_portfolio(SYS_SECTOR_LS_OWNER_ID, "pid-1")])

    stranded, _ = open_legs_by_owner(client, "2026-12-07")
    assert [leg["id"] for leg in stranded[SYS_SECTOR_LS_OWNER_ID]] == ["friday-leg"]

    seen: dict = {}

    async def _fake_exit(**kwargs):
        seen.update(kwargs)
        client.rows["trades"][0]["realized_pnl"] = -1.0
        return {"status": "success"}

    monkeypatch.setattr(sector_trading, "execute_system_sector_exit", _fake_exit)

    asyncio.run(settle_stranded_sector_cycles(client, "2026-12-07", {"XLV": 121.0}, stranded))

    assert seen["only_entry_ids"] == {"friday-leg"}
    # Today's lot is untouched and still open, so its rerun can finish it.
    assert todays["realized_pnl"] is None


def test_an_unpriced_owner_is_not_partially_closed(monkeypatch):
    """One priced and one unpriced leg must leave the book whole, not half-closed."""
    from execution import sector_trading
    from execution.sector_settlement import open_legs_by_owner, settle_before_new_cycle

    client = _FakeClient(
        trades=[_open_buy("pid-1", "XLV"), _open_buy("pid-1", "XLE")],
        portfolios=[_portfolio(SYS_SECTOR_LS_OWNER_ID, "pid-1")],
    )

    async def _never(**kwargs):
        raise AssertionError("a partly-priced owner must not be closed at all")

    monkeypatch.setattr(sector_trading, "execute_system_sector_exit", _never)

    blocked = asyncio.run(settle_before_new_cycle(client, _FakeMDM({"XLV": 184.0}), "2026-11-30"))

    assert blocked == {SYS_SECTOR_LS_OWNER_ID}
    assert len(open_legs_by_owner(client, "2026-11-30")[0][SYS_SECTOR_LS_OWNER_ID]) == 2


def test_one_stranded_lane_does_not_block_the_other_four(monkeypatch):
    """An unpriced leg on one owner must not freeze the book's four healthy lanes."""
    from execution import sector_trading
    from execution.sector_settlement import settle_before_new_cycle

    client = _FakeClient(
        trades=[
            _open_buy("pid-1", "XLV"),  # consensus: cannot be priced
            _open_buy("pid-3", "XLC"),  # mechanical: settles fine
        ],
        portfolios=[
            _portfolio(SYS_SECTOR_LS_OWNER_ID, "pid-1"),
            _portfolio(MECHANICAL_SECTOR_OWNER_IDS[1], "pid-3"),
        ],
    )

    async def _fails(**kwargs):
        return {"status": "error", "reason": "exit blew up"}

    async def _closes(**kwargs):
        for row in client.rows["trades"]:
            if row["portfolio_id"] == "pid-3":
                row["realized_pnl"] = 1.0
        return {"status": "success"}

    monkeypatch.setattr(sector_trading, "execute_system_sector_exit", _fails)
    monkeypatch.setattr(sector_trading, "execute_mechanical_sector_exit", _closes)

    blocked = asyncio.run(settle_before_new_cycle(client, _FakeMDM({"XLV": 184.0, "XLC": 60.0}), "2026-11-30"))

    assert blocked == {SYS_SECTOR_LS_OWNER_ID}
