"""Hermetic unit tests for execution.etoro_mirror (zero network sockets)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest

from execution.etoro_client import EtoroOrderResult, EtoroOrderStatus
from execution.etoro_mirror import (
    ETORO_MIN_ORDER_USD,
    ETORO_SLEEVE_BUDGETS,
    mirror_recent_trades,
    reconcile_pending_orders,
    run_demo_smoke,
    sync_initial_holdings,
)


@dataclass
class _FakeResponse:
    data: list[dict[str, Any]]


class _FakeQuery:
    def __init__(self, store: dict[str, list[dict[str, Any]]], table: str):
        self._store = store
        self._table = table
        self._filters: list[tuple[str, str, Any]] = []
        self._op = "select"
        self._payload: Any = None
        self._order_col: str | None = None
        self._order_desc = False
        self._limit: int | None = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload: dict[str, Any]):
        self._op = "insert"
        self._payload = dict(payload)
        return self

    def update(self, payload: dict[str, Any]):
        self._op = "update"
        self._payload = dict(payload)
        return self

    def eq(self, col: str, val: Any):
        self._filters.append(("eq", col, val))
        return self

    def in_(self, col: str, vals: list[Any]):
        self._filters.append(("in", col, set(vals)))
        return self

    def gte(self, col: str, val: Any):
        self._filters.append(("gte", col, val))
        return self

    def is_(self, col: str, val: Any):
        self._filters.append(("is", col, val))
        return self

    def order(self, col: str, desc: bool = False):
        self._order_col = col
        self._order_desc = desc
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def _matches(self, row: dict[str, Any]) -> bool:
        for kind, col, val in self._filters:
            rv = row.get(col)
            if kind == "eq" and rv != val:
                return False
            if kind == "in" and rv not in val:
                return False
            if kind == "gte" and (rv is None or str(rv) < str(val)):
                return False
            if kind == "is" and val == "null" and rv is not None:
                return False
        return True

    def execute(self) -> _FakeResponse:
        rows = self._store.setdefault(self._table, [])
        if self._op == "insert":
            # Enforce UNIQUE (trade_id, mode) on etoro_orders
            if self._table == "etoro_orders":
                for existing in rows:
                    if existing.get("trade_id") == self._payload.get("trade_id") and existing.get(
                        "mode"
                    ) == self._payload.get("mode"):
                        raise RuntimeError("duplicate key value violates unique constraint (trade_id, mode)")
            rec = {"id": str(uuid4()), **self._payload}
            rows.append(rec)
            return _FakeResponse([dict(rec)])
        if self._op == "update":
            updated = []
            for row in rows:
                if self._matches(row):
                    row.update(self._payload)
                    updated.append(dict(row))
            return _FakeResponse(updated)
        matched = [dict(r) for r in rows if self._matches(r)]
        if self._order_col:
            matched.sort(key=lambda r: str(r.get(self._order_col) or ""), reverse=self._order_desc)
        if self._limit is not None:
            matched = matched[: self._limit]
        return _FakeResponse(matched)


class _FakeDB:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]):
        self.tables = tables

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self.tables, name)


class _FakeEtoroClient:
    def __init__(self, mode: str = "demo", credit: Decimal = Decimal("3110.39")):
        self.mode = mode
        self.credit = credit
        self.opened: list[dict[str, Any]] = []
        self.closed: list[dict[str, Any]] = []
        self.order_responses: dict[int, EtoroOrderResult] = {}
        self.instruments = {"SPY": 3000, "QQQ": 3006, "SH": 3225, "PSQ": 2192, "AVGO": 4236, "AAPL": 1001, "PG": 1029}
        self._next_oid = 1000
        self._next_pid = 5000
        self.personal_positions = [
            {"positionID": 999001, "instrumentID": 4236, "amount": 500.0},
            {"positionID": 999002, "instrumentID": 3000, "amount": 800.0},
        ]

    def get_portfolio(self) -> dict[str, Any]:
        return {"credit": self.credit, "positions": list(self.personal_positions), "orders": []}

    def resolve_instrument_id(self, symbol: str) -> int | None:
        return self.instruments.get(symbol.upper())

    def open_long_by_amount(self, instrument_id: int, amount_usd: Decimal, request_id: str) -> EtoroOrderResult:
        self._next_oid += 1
        oid = self._next_oid
        self._next_pid += 1
        pid = self._next_pid
        self.opened.append({"instrument_id": instrument_id, "amount_usd": amount_usd, "request_id": request_id})
        self.personal_positions.append({"positionID": pid, "instrumentID": instrument_id, "amount": float(amount_usd)})
        self.order_responses.setdefault(
            oid,
            EtoroOrderResult(
                order_id=oid,
                status=EtoroOrderStatus.FILLED,
                position_id=pid,
                fill_price=Decimal("100.00"),
                units=(amount_usd / Decimal("100.00")).quantize(Decimal("0.000001")),
                amount_usd=amount_usd,
            ),
        )
        return EtoroOrderResult(order_id=oid, status=EtoroOrderStatus.SUBMITTED, amount_usd=amount_usd)

    def get_order(self, order_id: int) -> EtoroOrderResult:
        return self.order_responses[order_id]

    def close_position(
        self,
        position_id: int,
        instrument_id: int,
        request_id: str,
        units_to_deduct: Decimal | None = None,
    ) -> EtoroOrderResult:
        self._next_oid += 1
        self.closed.append(
            {
                "position_id": position_id,
                "instrument_id": instrument_id,
                "request_id": request_id,
                "units_to_deduct": units_to_deduct,
            }
        )
        return EtoroOrderResult(order_id=self._next_oid, status=EtoroOrderStatus.SUBMITTED, position_id=position_id)


def _seed_db(trades: list[dict[str, Any]], positions: list[dict[str, Any]] | None = None) -> _FakeDB:
    return _FakeDB(
        {
            "portfolios": [
                {"id": "p-gem", "owner_id": "gemini-flash-lite", "total_equity": 10000.0, "cash_balance": 2000.0},
                {"id": "p-mp", "owner_id": "sys-max-pain", "total_equity": 10000.0, "cash_balance": 10000.0},
                {"id": "p-other", "owner_id": "deepseek-flash", "total_equity": 10000.0, "cash_balance": 5000.0},
            ],
            "trades": trades,
            "portfolio_positions": positions or [],
            "etoro_orders": [],
        }
    )


def test_only_allowlisted_fresh_trades_are_mirrored_and_proportionally_sized():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    fresh = (now - timedelta(minutes=2)).isoformat()
    stale = (now - timedelta(minutes=30)).isoformat()
    tid_gem = str(uuid4())
    db = _seed_db(
        [
            # Allowlisted & fresh: $2,000 / $10,000 = 20% -> $300.00 of $1,500 sleeve
            {
                "id": tid_gem,
                "portfolio_id": "p-gem",
                "ticker": "AVGO",
                "signal": "BUY",
                "quantity": 5,
                "price": 400.0,
                "executed_at": fresh,
            },
            # Stale trade (> 15 min) must be ignored
            {
                "id": str(uuid4()),
                "portfolio_id": "p-gem",
                "ticker": "AAPL",
                "signal": "BUY",
                "quantity": 5,
                "price": 300.0,
                "executed_at": stale,
            },
            # Non-allowlisted portfolio must be ignored
            {
                "id": str(uuid4()),
                "portfolio_id": "p-other",
                "ticker": "AAPL",
                "signal": "BUY",
                "quantity": 5,
                "price": 300.0,
                "executed_at": fresh,
            },
        ]
    )
    client = _FakeEtoroClient(mode="demo")
    res = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res["submitted"] == 1
    assert len(client.opened) == 1
    assert client.opened[0]["instrument_id"] == 4236
    assert client.opened[0]["amount_usd"] == Decimal("300.00")

    # Re-running is idempotent (no second open!)
    res2 = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res2["submitted"] == 0
    assert len(client.opened) == 1


def test_sys_max_pain_short_routes_to_sh_and_cover_closes_managed_position_only():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    t1 = (now - timedelta(minutes=3)).isoformat()
    t2 = (now - timedelta(minutes=1)).isoformat()
    tid_short = str(uuid4())
    tid_cover = str(uuid4())
    db = _seed_db(
        [
            {
                "id": tid_short,
                "portfolio_id": "p-mp",
                "ticker": "SPY",
                "signal": "SHORT",
                "quantity": 10,
                "price": 500.0,  # 50% of $10,000 -> $750.00 of $1,500 sleeve
                "executed_at": t1,
            }
        ]
    )
    client = _FakeEtoroClient(mode="demo")
    res = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res["submitted"] == 1
    assert client.opened[0]["instrument_id"] == 3225  # SH proxy!
    assert client.opened[0]["amount_usd"] == Decimal("750.00")

    # Reconcile pending open so positionID is recorded
    rec = reconcile_pending_orders(db, client, now=now)
    assert rec["filled"] == 1
    open_row = db.tables["etoro_orders"][0]
    assert open_row["execution_ticker"] == "SH"
    assert open_row["etoro_position_id"] is not None
    managed_pid = open_row["etoro_position_id"]

    # Now COVER SPY arrives -> closes ONLY managed SH positionID, never personal 999002
    db.tables["trades"].append(
        {
            "id": tid_cover,
            "portfolio_id": "p-mp",
            "ticker": "SPY",
            "signal": "COVER",
            "quantity": 10,
            "price": 495.0,
            "executed_at": t2,
        }
    )
    res_close = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res_close["submitted"] == 1
    assert len(client.closed) == 1
    assert client.closed[0]["position_id"] == managed_pid
    assert client.closed[0]["instrument_id"] == 3225
    assert client.closed[0]["units_to_deduct"] is None
    assert db.tables["etoro_orders"][0]["closed_at"] is not None


def test_sell_without_managed_position_skips_and_never_touches_personal_positions():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    db = _seed_db(
        [
            {
                "id": str(uuid4()),
                "portfolio_id": "p-gem",
                "ticker": "AVGO",
                "signal": "SELL",
                "quantity": 5,
                "price": 400.0,
                "executed_at": (now - timedelta(minutes=1)).isoformat(),
            }
        ]
    )
    client = _FakeEtoroClient(mode="demo")
    res = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res["skipped"] == 1
    assert client.closed == []
    assert db.tables["etoro_orders"][0]["status"] == "SKIPPED"


def test_sleeve_budget_and_cash_buffer_clamps_and_min_order_skip():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    db = _seed_db(
        [
            {
                "id": str(uuid4()),
                "portfolio_id": "p-gem",
                "ticker": "AAPL",
                "signal": "BUY",
                "quantity": 10,
                "price": 300.0,  # 30% -> $450 target
                "executed_at": (now - timedelta(minutes=1)).isoformat(),
            }
        ]
    )
    # Already deployed $1,400 in gemini-flash-lite -> only $100 remaining in $1,500 sleeve
    db.tables["etoro_orders"].append(
        {
            "id": str(uuid4()),
            "trade_id": str(uuid4()),
            "mode": "demo",
            "owner_id": "gemini-flash-lite",
            "source_ticker": "AVGO",
            "source_signal": "BUY",
            "execution_ticker": "AVGO",
            "execution_action": "OPEN_LONG",
            "instrument_id": 4236,
            "x_request_id": str(uuid4()),
            "amount_usd": 1400.0,
            "remaining_amount_usd": 1400.0,
            "status": "FILLED",
            "closed_at": None,
        }
    )
    client = _FakeEtoroClient(mode="demo", credit=Decimal("3000.00"))
    res = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res["submitted"] == 1
    assert client.opened[0]["amount_usd"] == Decimal("100.00")

    # Next BUY has $0 sleeve capacity left -> SKIPPED (< ETORO_MIN_ORDER_USD)
    db.tables["trades"].append(
        {
            "id": str(uuid4()),
            "portfolio_id": "p-gem",
            "ticker": "PG",
            "signal": "BUY",
            "quantity": 5,
            "price": 175.0,
            "executed_at": now.isoformat(),
        }
    )
    res2 = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res2["skipped"] == 1
    assert ETORO_SLEEVE_BUDGETS["gemini-flash-lite"] == Decimal("1500.00")
    assert Decimal("25.00") == ETORO_MIN_ORDER_USD


def test_partial_sell_deducts_proportional_units():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    open_id = str(uuid4())
    # Benchify still holds 4 shares of AVGO after selling 2 shares (so 2/6 = 1/3 sold)
    db = _seed_db(
        trades=[
            {
                "id": str(uuid4()),
                "portfolio_id": "p-gem",
                "ticker": "AVGO",
                "signal": "SELL",
                "quantity": 2,
                "price": 400.0,
                "executed_at": (now - timedelta(minutes=1)).isoformat(),
            }
        ],
        positions=[{"portfolio_id": "p-gem", "ticker": "AVGO", "quantity": 4, "average_cost_basis": 395.0}],
    )
    db.tables["etoro_orders"].append(
        {
            "id": open_id,
            "trade_id": str(uuid4()),
            "mode": "demo",
            "owner_id": "gemini-flash-lite",
            "source_ticker": "AVGO",
            "source_signal": "BUY",
            "execution_ticker": "AVGO",
            "execution_action": "OPEN_LONG",
            "instrument_id": 4236,
            "x_request_id": str(uuid4()),
            "amount_usd": 300.0,
            "remaining_amount_usd": 300.0,
            "units": 0.75,
            "remaining_units": 0.75,
            "etoro_position_id": 777001,
            "status": "FILLED",
            "closed_at": None,
        }
    )
    client = _FakeEtoroClient(mode="demo")
    client.personal_positions.append({"positionID": 777001, "instrumentID": 4236, "amount": 300.0})
    res = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res["submitted"] == 1
    assert client.closed[0]["position_id"] == 777001
    assert client.closed[0]["units_to_deduct"] == Decimal("0.250000")
    assert db.tables["etoro_orders"][0]["closed_at"] is None
    assert Decimal(str(db.tables["etoro_orders"][0]["remaining_units"])) == Decimal("0.500000")


def test_sync_initial_holdings_dry_run_and_idempotent_confirm():
    db = _seed_db(
        trades=[],
        positions=[
            {"portfolio_id": "p-gem", "ticker": "AVGO", "quantity": 5, "average_cost_basis": 400.0},
            {"portfolio_id": "p-gem", "ticker": "AAPL", "quantity": 10, "average_cost_basis": 300.0},
        ],
    )
    client = _FakeEtoroClient(mode="demo")

    preview = sync_initial_holdings(db, client, owner_id="gemini-flash-lite", confirm=False)
    assert len(preview["planned"]) == 2
    assert client.opened == []
    assert db.tables["etoro_orders"] == []

    executed = sync_initial_holdings(db, client, owner_id="gemini-flash-lite", confirm=True)
    assert executed["submitted"] == 2
    assert len(client.opened) == 2

    # Second confirm is idempotent (same deterministic uuid5 trade_ids)
    again = sync_initial_holdings(db, client, owner_id="gemini-flash-lite", confirm=True)
    assert again["submitted"] == 0
    assert len(client.opened) == 2


def test_run_demo_smoke_refuses_real_mode():
    real_client = _FakeEtoroClient(mode="real")
    with pytest.raises(ValueError, match="demo"):
        run_demo_smoke(real_client)


def test_gemini_sleeve_skips_short_signals():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    db = _seed_db(
        [
            {
                "id": str(uuid4()),
                "portfolio_id": "p-gem",
                "ticker": "SPY",
                "signal": "SHORT",
                "quantity": 5,
                "price": 700.0,
                "executed_at": (now - timedelta(minutes=1)).isoformat(),
            }
        ]
    )
    client = _FakeEtoroClient(mode="demo")
    res = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res["skipped"] == 1
    assert client.opened == []
    assert db.tables["etoro_orders"][0]["status"] == "SKIPPED"


def test_reconcile_rejected_close_reopens_parent_position_tracking():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    parent_id = str(uuid4())
    close_id = str(uuid4())
    db = _seed_db(trades=[])
    db.tables["etoro_orders"].extend(
        [
            {
                "id": parent_id,
                "trade_id": str(uuid4()),
                "mode": "demo",
                "owner_id": "sys-max-pain",
                "source_ticker": "SPY",
                "source_signal": "SHORT",
                "execution_ticker": "SH",
                "execution_action": "OPEN_LONG",
                "instrument_id": 3225,
                "x_request_id": str(uuid4()),
                "amount_usd": 750.0,
                "remaining_amount_usd": 0.0,
                "units": 22.5,
                "remaining_units": 0.0,
                "etoro_position_id": 888001,
                "status": "FILLED",
                "closed_at": now.isoformat(),
            },
            {
                "id": close_id,
                "trade_id": str(uuid4()),
                "mode": "demo",
                "owner_id": "sys-max-pain",
                "source_ticker": "SPY",
                "source_signal": "COVER",
                "execution_ticker": "SH",
                "execution_action": "CLOSE_POSITION",
                "instrument_id": 3225,
                "x_request_id": str(uuid4()),
                "amount_usd": 750.0,
                "units": 22.5,
                "etoro_order_id": 9001,
                "etoro_position_id": 888001,
                "parent_order_row_id": parent_id,
                "status": "SUBMITTED",
            },
        ]
    )
    client = _FakeEtoroClient(mode="demo")
    client.order_responses[9001] = EtoroOrderResult(
        order_id=9001,
        status=EtoroOrderStatus.REJECTED,
        error_code=500,
        error_message="Market closed",
    )
    rec = reconcile_pending_orders(db, client, now=now)
    assert rec["rejected"] == 1
    parent = db.tables["etoro_orders"][0]
    assert parent["closed_at"] is None
    assert Decimal(str(parent["remaining_amount_usd"])) == Decimal("750.00")
    assert Decimal(str(parent["remaining_units"])) == Decimal("22.500000")
    assert db.tables["etoro_orders"][1]["status"] == "REJECTED"


def test_reconcile_rejected_partial_close_restores_parent_remaining_budget_and_units():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    parent_id = str(uuid4())
    close_id = str(uuid4())
    db = _seed_db(trades=[])
    db.tables["etoro_orders"].extend(
        [
            {
                "id": parent_id,
                "trade_id": str(uuid4()),
                "mode": "demo",
                "owner_id": "gemini-flash-lite",
                "source_ticker": "AVGO",
                "source_signal": "BUY",
                "execution_ticker": "AVGO",
                "execution_action": "OPEN_LONG",
                "instrument_id": 4236,
                "x_request_id": str(uuid4()),
                "amount_usd": 300.0,
                "remaining_amount_usd": 200.0,
                "units": 0.75,
                "remaining_units": 0.50,
                "etoro_position_id": 777001,
                "status": "FILLED",
                "closed_at": None,
            },
            {
                "id": close_id,
                "trade_id": str(uuid4()),
                "mode": "demo",
                "owner_id": "gemini-flash-lite",
                "source_ticker": "AVGO",
                "source_signal": "SELL",
                "execution_ticker": "AVGO",
                "execution_action": "CLOSE_POSITION",
                "instrument_id": 4236,
                "x_request_id": str(uuid4()),
                "amount_usd": 100.0,
                "units": 0.25,
                "etoro_order_id": 9002,
                "etoro_position_id": 777001,
                "parent_order_row_id": parent_id,
                "status": "SUBMITTED",
            },
        ]
    )
    client = _FakeEtoroClient(mode="demo")
    client.order_responses[9002] = EtoroOrderResult(
        order_id=9002, status=EtoroOrderStatus.REJECTED, error_code=500, error_message="Rejected"
    )
    rec = reconcile_pending_orders(db, client, now=now)
    assert rec["rejected"] == 1
    parent = db.tables["etoro_orders"][0]
    assert Decimal(str(parent["remaining_amount_usd"])) == Decimal("300.00")
    assert Decimal(str(parent["remaining_units"])) == Decimal("0.750000")


def test_close_defers_while_matching_open_is_still_submitted():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    t1 = (now - timedelta(minutes=2)).isoformat()
    t2 = (now - timedelta(minutes=1)).isoformat()
    db = _seed_db(
        [
            {
                "id": str(uuid4()),
                "portfolio_id": "p-mp",
                "ticker": "SPY",
                "signal": "SHORT",
                "quantity": 10,
                "price": 500.0,
                "executed_at": t1,
            },
            {
                "id": str(uuid4()),
                "portfolio_id": "p-mp",
                "ticker": "SPY",
                "signal": "COVER",
                "quantity": 10,
                "price": 498.0,
                "executed_at": t2,
            },
        ]
    )
    client = _FakeEtoroClient(mode="demo")
    # Same tick: OPEN is submitted, COVER must defer (not insert SKIPPED!)
    res1 = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res1["submitted"] == 1
    assert res1["skipped"] == 0
    assert len(db.tables["etoro_orders"]) == 1

    # Once OPEN reconciles to FILLED, next tick executes COVER cleanly
    assert reconcile_pending_orders(db, client, now=now)["filled"] == 1
    res2 = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res2["submitted"] == 1
    assert len(client.closed) == 1


def test_post_submit_db_failure_does_not_overwrite_live_order_to_error():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    db = _seed_db(
        [
            {
                "id": str(uuid4()),
                "portfolio_id": "p-gem",
                "ticker": "AVGO",
                "signal": "BUY",
                "quantity": 5,
                "price": 400.0,
                "executed_at": (now - timedelta(minutes=1)).isoformat(),
            }
        ]
    )
    orig_table = db.table

    class _FailUpdateDB:
        def table(self, name: str):
            q = orig_table(name)
            if name == "etoro_orders":
                orig_update = q.update

                def _boom(payload):
                    q2 = orig_update(payload)

                    def _fail_exec():
                        raise RuntimeError("PostgREST 502")

                    q2.execute = _fail_exec  # type: ignore[method-assign]
                    return q2

                q.update = _boom  # type: ignore[method-assign]
            return q

    client = _FakeEtoroClient(mode="demo")
    with pytest.raises(RuntimeError, match="PostgREST 502"):
        mirror_recent_trades(_FailUpdateDB(), client, now=now, start_at="2026-12-24T15:00:00+00:00")
    # Row remains SUBMITTING (not downgraded to ERROR!), keeping budget locked
    assert db.tables["etoro_orders"][0]["status"] == "SUBMITTING"


def test_reconcile_open_filled_without_position_id_stays_submitted():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    db = _seed_db(trades=[])
    db.tables["etoro_orders"].append(
        {
            "id": str(uuid4()),
            "trade_id": str(uuid4()),
            "mode": "demo",
            "owner_id": "gemini-flash-lite",
            "source_ticker": "AVGO",
            "source_signal": "BUY",
            "execution_ticker": "AVGO",
            "execution_action": "OPEN_LONG",
            "instrument_id": 4236,
            "x_request_id": str(uuid4()),
            "amount_usd": 300.0,
            "remaining_amount_usd": 300.0,
            "etoro_order_id": 9003,
            "status": "SUBMITTED",
            "closed_at": None,
        }
    )
    client = _FakeEtoroClient(mode="demo")
    client.order_responses[9003] = EtoroOrderResult(
        order_id=9003,
        status=EtoroOrderStatus.FILLED,
        position_id=None,
        fill_price=Decimal("400.00"),
        units=Decimal("0.75"),
    )
    rec = reconcile_pending_orders(db, client, now=now)
    assert rec["filled"] == 0
    assert rec["errors"] == 1
    assert db.tables["etoro_orders"][0]["status"] == "SUBMITTED"


def test_reconcile_rejected_close_leaves_close_submitted_if_parent_restore_fails():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    close_id = str(uuid4())
    db = _seed_db(trades=[])
    db.tables["etoro_orders"].append(
        {
            "id": close_id,
            "trade_id": str(uuid4()),
            "mode": "demo",
            "owner_id": "sys-max-pain",
            "source_ticker": "SPY",
            "source_signal": "COVER",
            "execution_ticker": "SH",
            "execution_action": "CLOSE_POSITION",
            "instrument_id": 3225,
            "x_request_id": str(uuid4()),
            "amount_usd": 750.0,
            "units": 22.5,
            "etoro_order_id": 9004,
            "etoro_position_id": 888002,
            "parent_order_row_id": "missing-parent-id",
            "status": "SUBMITTED",
        }
    )
    client = _FakeEtoroClient(mode="demo")
    client.order_responses[9004] = EtoroOrderResult(
        order_id=9004,
        status=EtoroOrderStatus.REJECTED,
        error_code=500,
        error_message="Rejected",
    )
    with pytest.raises(RuntimeError, match="Failed to load parent"):
        reconcile_pending_orders(db, client, now=now)
    # Close row remains SUBMITTED so next reconciliation tick retries parent restore!
    assert db.tables["etoro_orders"][0]["status"] == "SUBMITTED"


def test_fail_closed_on_null_db_lookup():
    class _BrokenQuery:
        def select(self, *_a, **_kw):
            return self

        def in_(self, *_a, **_kw):
            return self

        def execute(self):
            return _FakeResponse(data=None)  # type: ignore[arg-type]

    class _BrokenDB:
        def table(self, _name: str):
            return _BrokenQuery()

    client = _FakeEtoroClient(mode="demo")
    with pytest.raises(RuntimeError, match="Failed to load allowlisted portfolios"):
        mirror_recent_trades(_BrokenDB(), client)
