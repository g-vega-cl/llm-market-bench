"""In-memory fixtures for the Daily Stock Picker Arena (sys-picks-*) portfolio tests.

Kept out of ``test_stock_picks_trading.py`` so the test module stays under the
LOC ceiling; the fakes hold no assertions of their own.
"""

from typing import Any
from uuid import uuid4

from execution.portfolio import Portfolio
from execution.stock_picks_trading import PICKS_MODEL_TRACKS

SESSION = "2026-11-19"
LONG_TICKERS = ["AAA", "BBB", "CCC"]
SHORT_TICKERS = ["DDD", "EEE", "FFF"]


class _Response:
    def __init__(self, data):
        self.data = data

    def execute(self):
        """rpc() returns a builder in the real client; the fake applies effects eagerly."""
        return self


def _match_or_expr(row: dict[str, Any], expr: str) -> bool:
    """Evaluate a PostgREST `or(...)` expression supporting `like`, `is.null`, and `and(...)`."""

    def _atom(atom: str) -> bool:
        if atom.startswith("and(") and atom.endswith(")"):
            return all(_atom(sub) for sub in atom[4:-1].split(","))
        col, sub_op, sub_val = atom.split(".", 2)
        if sub_op == "like":
            return str(row.get(col) or "").startswith(sub_val.rstrip("%"))
        return sub_op == "is" and sub_val.lower() == "null" and row.get(col) is None

    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in expr:
        depth += (ch == "(") - (ch == ")")
        if ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf))
    return any(_atom(p) for p in parts)


class _Query:
    """Minimal PostgREST-style query builder over an in-memory table store."""

    def __init__(self, store, table):
        self.store = store
        self.table = table
        self.filters = []
        self.action = "select"
        self.payload = None
        self.conflict = None
        self._order: list[tuple[str, bool]] = []
        self._limit = None
        self._range = None

    def select(self, *args, **_kwargs):
        self.action = "select"
        # Recorded, not applied: a fake that ignores the projection hides the
        # "selected a column the caller never asked for" / "forgot a column it needs"
        # class of defect, which is precisely how the void verifier shipped blind.
        self.store.selections.append((self.table, args[0] if args else None))
        return self

    def insert(self, payload):
        self.action = "insert"
        self.payload = payload
        return self

    def update(self, payload):
        self.action = "update"
        self.payload = payload
        return self

    def upsert(self, payload, on_conflict=None):
        self.action = "upsert"
        self.payload = payload
        self.conflict = on_conflict
        return self

    def delete(self):
        self.action = "delete"
        return self

    def eq(self, column, value):
        self.filters.append(("eq", column, value))
        return self

    def in_(self, column, values):
        self.filters.append(("in", column, set(values)))
        return self

    def is_(self, column, value):
        self.filters.append(("is", column, value))
        return self

    def gte(self, column, value):
        self.filters.append(("gte", column, value))
        return self

    def lte(self, column, value):
        self.filters.append(("lte", column, value))
        return self

    def like(self, column, pattern):
        self.filters.append(("like", column, pattern))
        return self

    def or_(self, expr):
        self.filters.append(("or", expr, None))
        return self

    def match(self, mapping):
        for key, value in mapping.items():
            self.filters.append(("eq", key, value))
        return self

    def order(self, column, desc=False, **_kwargs):
        # Applied at execute() so a test can tell an ordered query from an unordered one.
        # Chained calls are honoured in call order (successive stable sorts).
        self._order.append((column, bool(desc)))
        return self

    def limit(self, count, **_kwargs):
        self._limit = int(count)
        return self

    def range(self, start, end, **_kwargs):
        # PostgREST paging: applied after order() so a paged read can be tested for gaps.
        self._range = (int(start), int(end))
        return self

    def _matches(self, row):
        for op, column, value in self.filters:
            cell = row.get(column)
            if op == "eq" and str(cell) != str(value):
                return False
            if op == "in" and cell not in value:
                return False
            if op == "is" and str(value).lower() == "null" and cell is not None:
                return False
            if op == "gte" and str(cell)[:10] < str(value)[:10]:
                return False
            if op == "lte" and str(cell)[:10] > str(value)[:10]:
                return False
            if op == "like":
                prefix = str(value).rstrip("%")
                if not str(cell or "").startswith(prefix):
                    return False
            if op == "or" and not _match_or_expr(row, str(column)):
                return False
        return True

    def execute(self):
        rows = self.store.rows.setdefault(self.table, [])
        if self.action == "select":
            selected = [dict(r) for r in rows if self._matches(r)]
            for column, desc in reversed(self._order):
                selected.sort(key=lambda r, c=column: str(r.get(c) or ""), reverse=desc)
            if self._range is not None:
                start, end = self._range
                selected = selected[start : end + 1]
            if self._limit is not None:
                selected = selected[: self._limit]
            return _Response(selected)
        if self.action == "insert":
            items = self.payload if isinstance(self.payload, list) else [self.payload]
            inserted = []
            for item in items:
                row = dict(item)
                row.setdefault("id", str(uuid4()))
                rows.append(row)
                inserted.append(dict(row))
            return _Response(inserted)
        if self.action == "update":
            updated = []
            for row in rows:
                if self._matches(row):
                    row.update(self.payload)
                    updated.append(dict(row))
            return _Response(updated)
        if self.action == "upsert":
            items = self.payload if isinstance(self.payload, list) else [self.payload]
            keys = [k.strip() for k in (self.conflict or "id").split(",")]
            stored = []
            for item in items:
                match = next((r for r in rows if all(str(r.get(k)) == str(item.get(k)) for k in keys)), None)
                if match is not None:
                    match.update(item)
                    stored.append(dict(match))
                else:
                    row = dict(item)
                    row.setdefault("id", str(uuid4()))
                    rows.append(row)
                    stored.append(dict(row))
            return _Response(stored)
        if self.action == "delete":
            removed = [dict(r) for r in rows if self._matches(r)]
            self.store.rows[self.table] = [r for r in rows if not self._matches(r)]
            return _Response(removed)
        raise AssertionError(f"unsupported action {self.action}")


class FakeSupabase:
    def __init__(self, rows=None):
        self.rows = {name: [dict(r) for r in data] for name, data in (rows or {}).items()}
        self.selections: list[tuple[str, str | None]] = []

    def table(self, name):
        return _Query(self, name)

    # -- the atomic daily-session legs -------------------------------------
    # The production functions live in
    # db/migrations/20261204190000_atomic_daily_session_legs.sql; this mirrors
    # their contract (idempotency by leg id, cash as a delta, one snapshot upsert) so
    # the tests exercise the same semantics the database enforces.

    def rpc(self, name, params):
        handler = {
            "open_daily_session_leg": self._rpc_open_leg,
            "close_daily_session_leg": self._rpc_close_leg,
        }.get(name)
        if handler is None:
            raise AssertionError(f"unsupported rpc {name}")
        return _Response(handler(params))

    def _portfolio(self, portfolio_id):
        for row in self.rows.setdefault("portfolios", []):
            if str(row["id"]) == str(portfolio_id):
                return row
        raise AssertionError(f"portfolio {portfolio_id} not found")

    def _upsert_position(self, portfolio_id, ticker, quantity, basis):
        rows = self.rows.setdefault("portfolio_positions", [])
        match = next((r for r in rows if str(r["portfolio_id"]) == str(portfolio_id) and r["ticker"] == ticker), None)
        if match is None:
            rows.append(
                {
                    "id": f"pos-{portfolio_id}-{ticker}",
                    "portfolio_id": portfolio_id,
                    "ticker": ticker,
                    "quantity": quantity,
                    "average_cost_basis": basis,
                }
            )
        else:
            match.update({"quantity": quantity, "average_cost_basis": basis})

    def _upsert_perf(self, portfolio_id, day, equity, cash):
        rows = self.rows.setdefault("portfolio_performance", [])
        match = next(
            (r for r in rows if str(r["portfolio_id"]) == str(portfolio_id) and str(r["date"]) == str(day)), None
        )
        payload = {
            "portfolio_id": portfolio_id,
            "date": day,
            "total_equity": equity,
            "cash_balance": cash,
            "buying_power": cash,
            "sma": 0.0,
            "realized": cash,
        }
        if match is None:
            rows.append(dict(payload))
        else:
            match.update(payload)

    def _rpc_open_leg(self, p):
        trades = self.rows.setdefault("trades", [])
        if next((t for t in trades if str(t["id"]) == str(p["p_trade_id"])), None) is not None:
            return {"already": True, "cash_balance": self._portfolio(p["p_portfolio_id"])["cash_balance"]}
        cash = float(self._portfolio(p["p_portfolio_id"])["cash_balance"])
        new_cash = cash - p["p_quantity"] * p["p_price"] if p["p_signal"] == "BUY" else cash
        trades.append(
            {
                "id": p["p_trade_id"],
                "portfolio_id": p["p_portfolio_id"],
                "ticker": p["p_ticker"],
                "signal": p["p_signal"],
                "quantity": p["p_quantity"],
                "price": p["p_price"],
                "total_cost": p["p_quantity"] * p["p_price"],
                "alpaca_status": p["p_alpaca_status"],
                "executed_at": p["p_executed_at"],
                "ledger_note": f"session-entry:cash:{new_cash:.2f}",
                "reasoning": p.get("p_reasoning"),
                "reasoning_source": p.get("p_reasoning_source"),
                "realized_pnl": None,
            }
        )
        portfolio = self._portfolio(p["p_portfolio_id"])
        portfolio.update({"cash_balance": new_cash, "buying_power": new_cash, "excess_liquidity": new_cash})
        if p["p_signal"] == "BUY":
            self._upsert_position(p["p_portfolio_id"], p["p_ticker"], p["p_quantity"], p["p_price"])
        self._upsert_perf(p["p_portfolio_id"], p["p_perf_date"], cash, new_cash)
        return {"already": False, "cash_balance": new_cash}

    def _rpc_close_leg(self, p):
        trades = self.rows.setdefault("trades", [])
        portfolio = self._portfolio(p["p_portfolio_id"])
        existing = next((t for t in trades if str(t["id"]) == str(p["p_trade_id"])), None)
        if existing is not None:
            return {
                "already": True,
                "realized_pnl": existing.get("realized_pnl"),
                "cash_balance": portfolio["cash_balance"],
            }
        cash = float(portfolio["cash_balance"])
        new_cash = cash + p["p_credit"]
        trades.append(
            {
                "id": p["p_trade_id"],
                "portfolio_id": p["p_portfolio_id"],
                "ticker": p["p_ticker"],
                "signal": p["p_signal"],
                "quantity": p["p_quantity"],
                "price": p["p_price"],
                "total_cost": p["p_quantity"] * p["p_price"],
                "realized_pnl": p["p_realized"],
                "alpaca_status": p["p_alpaca_status"],
                "executed_at": p["p_executed_at"],
                "ledger_note": "session-exit:credited",
                "reasoning": p.get("p_reasoning"),
                "reasoning_source": p.get("p_reasoning_source"),
            }
        )
        portfolio.update(
            {
                "cash_balance": new_cash,
                "total_equity": new_cash,
                "realized": new_cash,
                "buying_power": new_cash,
                "excess_liquidity": new_cash,
            }
        )
        if p["p_entry_id"]:
            for trade in trades:
                if (
                    str(trade["id"]) == str(p["p_entry_id"])
                    and str(trade.get("portfolio_id")) == str(p["p_portfolio_id"])
                    and trade.get("realized_pnl") is None
                ):
                    trade["realized_pnl"] = p["p_realized"]
        if p["p_clear_position"]:
            self.rows["portfolio_positions"] = [
                r
                for r in self.rows.get("portfolio_positions", [])
                if not (str(r["portfolio_id"]) == str(p["p_portfolio_id"]) and r["ticker"] == p["p_ticker"])
            ]
        self._upsert_perf(p["p_portfolio_id"], p["p_perf_date"], new_cash, new_cash)
        return {"already": False, "realized_pnl": p["p_realized"], "cash_balance": new_cash}

    def count(self, name, **filters):
        return len([r for r in self.rows.get(name, []) if all(str(r.get(k)) == str(v) for k, v in filters.items())])


class StubPortfolio(Portfolio):
    """In-memory stand-in that keeps the real derived-property semantics.

    Subclassing ``Portfolio`` (instead of duck-typing a writable ``total_equity``)
    is deliberate: assigning to the derived property must fail in tests the same
    way it fails against Supabase-backed portfolios.
    """

    def __init__(self, owner_id, pid, cash=10000.0):
        super().__init__(owner_id)
        self.id = pid
        self.cash_balance = cash
        self.calculate_reg_t_metrics({})  # mirrors a DB row already marked at cash


def seed_session(store, session=SESSION, models=PICKS_MODEL_TRACKS):
    baskets = store.rows.setdefault("daily_stock_baskets", [])
    picks = store.rows.setdefault("daily_stock_picks", [])
    for index, model in enumerate(models):
        basket_id = f"basket-{index}"
        baskets.append({"id": basket_id, "target_date": session, "model_name": model, "status": "pending"})
        for rank, ticker in enumerate(LONG_TICKERS, start=1):
            picks.append(
                {
                    "id": f"pick-{index}-up-{rank}",
                    "basket_id": basket_id,
                    "target_date": session,
                    "model_name": model,
                    "ticker": ticker,
                    "direction": "UP",
                    "rank": rank,
                    "confidence": 70.0,
                    "status": "pending",
                }
            )
        for rank, ticker in enumerate(SHORT_TICKERS, start=1):
            picks.append(
                {
                    "id": f"pick-{index}-down-{rank}",
                    "basket_id": basket_id,
                    "target_date": session,
                    "model_name": model,
                    "ticker": ticker,
                    "direction": "DOWN",
                    "rank": rank,
                    "confidence": 70.0,
                    "status": "pending",
                }
            )
    return store


def portfolio_getter():
    created: dict[str, StubPortfolio] = {}

    async def _get(owner_id: str) -> StubPortfolio:
        if owner_id not in created:
            created[owner_id] = StubPortfolio(owner_id, f"pf-{len(created)}")
        return created[owner_id]

    return created, _get


def open_price_map(price=100.0, tickers=None):
    return {t: price for t in (tickers or LONG_TICKERS + SHORT_TICKERS)}


def stored_portfolio_getter(store, cash=10000.0):
    """Portfolio getter whose objects are mirrored into the fake `portfolios` table.

    ``execute_picks_exits`` persists equity with an ``update`` on that table, so tests
    that assert the written payload need the row to exist rather than only the object.
    """
    created: dict[str, StubPortfolio] = {}
    rows = store.rows.setdefault("portfolios", [])

    async def _get(owner_id: str) -> StubPortfolio:
        if owner_id not in created:
            portfolio = StubPortfolio(owner_id, f"pf-{len(created)}", cash)
            created[owner_id] = portfolio
            rows.append(
                {
                    "id": portfolio.id,
                    "owner_id": owner_id,
                    "cash_balance": cash,
                    "total_equity": cash,
                    "buying_power": cash,
                    "excess_liquidity": cash,
                    "sma": 0.0,
                    "realized": cash,
                }
            )
        return created[owner_id]

    return created, _get
