"""Hermetic tests for the deterministic daily-recap CLI command."""

from __future__ import annotations

import argparse
import json
from typing import Any

from cli.parser import build_parser
from cli.recap import (
    COMMAND_DAILY_RECAP,
    attach_trade_reasoning,
    build_daily_recap,
    compute_portfolio_returns,
    format_daily_recap_text,
    handle_daily_recap,
    summarize_receipt_coverage,
    summarize_spy_benchmark,
)
from cli.router import DISPATCH_MAP


class _FakeQuery:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = list(rows)
        self._filters: list[Any] = []
        self._order_col: str | None = None
        self._order_desc = False
        self._limit: int | None = None

    def select(self, *_args: Any, **_kwargs: Any) -> _FakeQuery:
        return self

    def eq(self, col: str, val: Any) -> _FakeQuery:
        self._filters.append(lambda r: r.get(col) == val)
        return self

    def in_(self, col: str, vals: list[Any]) -> _FakeQuery:
        allowed = set(vals)
        self._filters.append(lambda r: r.get(col) in allowed)
        return self

    def gte(self, col: str, val: Any) -> _FakeQuery:
        self._filters.append(lambda r: str(r.get(col) or "") >= str(val))
        return self

    def lte(self, col: str, val: Any) -> _FakeQuery:
        self._filters.append(lambda r: str(r.get(col) or "") <= str(val))
        return self

    def order(self, col: str, desc: bool = False) -> _FakeQuery:
        self._order_col = col
        self._order_desc = desc
        return self

    def limit(self, n: int) -> _FakeQuery:
        self._limit = n
        return self

    def execute(self) -> argparse.Namespace:
        rows = [r for r in self._rows if all(f(r) for f in self._filters)]
        if self._order_col is not None:
            col = self._order_col
            rows.sort(key=lambda r: str(r.get(col) or ""), reverse=self._order_desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        return argparse.Namespace(data=rows)


class _FakeClient:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self._tables = tables

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self._tables.get(name, []))


def _sample_tables() -> dict[str, list[dict[str, Any]]]:
    return {
        "portfolios": [
            {"id": "p-active-1", "owner_id": "model-a", "total_equity": 10200.0, "cash_balance": 2000.0},
            {"id": "p-active-2", "owner_id": "model-b", "total_equity": 9950.0, "cash_balance": 5000.0},
            {"id": "p-archived", "owner_id": "retired-model", "total_equity": 10000.0, "cash_balance": 10000.0},
        ],
        "portfolio_performance": [
            {
                "portfolio_id": "p-active-1",
                "date": "2026-12-18",
                "open_equity": 10000.0,
                "total_equity": 10200.0,
                "cash_balance": 2000.0,
            },
            {
                "portfolio_id": "p-active-2",
                "date": "2026-12-18",
                "open_equity": None,
                "total_equity": 9950.0,
                "cash_balance": 5000.0,
            },
            {
                "portfolio_id": "p-archived",
                "date": "2026-12-18",
                "open_equity": 10000.0,
                "total_equity": 10000.0,
                "cash_balance": 10000.0,
            },
        ],
        "trades": [
            {
                "id": "t-1",
                "portfolio_id": "p-active-1",
                "ticker": "NVDA",
                "signal": "BUY",
                "quantity": 2,
                "price": 135.0,
                "executed_at": "2026-12-18T14:35:00+00:00",
                "alpaca_status": "FILLED",
                "alpaca_order_id": "ord-1",
                "reasoning": "Strong datacenter demand catalyst.",
                "reasoning_source": "decision",
            },
            {
                "id": "t-2",
                "portfolio_id": "p-active-2",
                "ticker": "SPY",
                "signal": "SELL",
                "quantity": 1,
                "price": 590.0,
                "executed_at": "2026-12-18T20:57:00+00:00",
                "alpaca_status": "SUBMITTED",
                "alpaca_order_id": None,
                "reasoning": "End-of-day exit rule.",
                "reasoning_source": "stock_pick",
            },
        ],
        "order_attestations": [
            {
                "trade_id": "t-1",
                "status": "FILLED",
                "kind": "trade",
                "venue_account": "primary",
                "filled_at": "2026-12-18T14:35:03+00:00",
            },
        ],
        "price_history": [
            {
                "ticker": "SPY",
                "open": 588.0,
                "close": 593.88,
                "price": 593.88,
                "fetched_at": "2026-12-18T21:00:00+00:00",
            },
        ],
    }


def test_compute_portfolio_returns_uses_open_equity_and_excludes_archived():
    """Active books compute open-vs-now return; missing open_equity emits explicit note; archived excluded."""
    tables = _sample_tables()
    rows, excluded, notes = compute_portfolio_returns(
        tables["portfolios"],
        tables["portfolio_performance"],
        archived_owner_ids=frozenset({"retired-model"}),
    )
    assert excluded == 1
    assert [r["owner_id"] for r in rows] == ["model-a", "model-b"]
    assert rows[0]["return_pct"] == 2.0
    assert rows[0]["return_basis"] == "open_equity"
    assert rows[1]["return_pct"] is None
    assert rows[1]["return_basis"] == "missing_open_equity"
    assert any("model-b" in n and "open_equity" in n for n in notes)


def test_receipt_coverage_spy_and_reasoning_helpers():
    """Receipt coverage counts verified FILLED vs missing; SPY reports open/close/current; reasoning is preserved."""
    tables = _sample_tables()
    coverage = summarize_receipt_coverage(tables["trades"], tables["order_attestations"])
    assert coverage["total_trades"] == 2
    assert coverage["verified_filled_count"] == 1
    assert coverage["no_receipt_count"] == 1
    assert coverage["coverage_pct"] == 50.0

    spy = summarize_spy_benchmark(tables["price_history"], "2026-12-18")
    assert spy["open"] == 588.0
    assert spy["close"] == 593.88
    assert spy["current"] == 593.88
    assert spy["open_to_close_pct"] == 1.0

    enriched = attach_trade_reasoning(tables["trades"], {"p-active-1": "model-a", "p-active-2": "model-b"})
    assert enriched[0]["reasoning"] == "Strong datacenter demand catalyst."
    assert enriched[0]["reasoning_source"] == "decision"
    assert enriched[1]["owner_id"] == "model-b"


def test_build_daily_recap_and_cli_dispatch(monkeypatch, capsys):
    """daily-recap is registered in parser/router and emits clean --json and text output."""
    parser = build_parser()
    args = parser.parse_args([COMMAND_DAILY_RECAP, "--target-date", "2026-12-18", "--json"])
    assert args.command == COMMAND_DAILY_RECAP
    assert COMMAND_DAILY_RECAP in DISPATCH_MAP

    client = _FakeClient(_sample_tables())
    report = build_daily_recap(
        "2026-12-18",
        client=client,
        archived_owner_ids=frozenset({"retired-model"}),
    )
    assert report["date"] == "2026-12-18"
    assert report["archived_excluded_count"] == 1
    assert report["spy"]["open_to_close_pct"] == 1.0
    assert report["receipt_coverage"]["verified_filled_count"] == 1
    assert len(report["trades"]) == 2
    assert report["trades"][0]["reasoning"] == "Strong datacenter demand catalyst."

    text = format_daily_recap_text(report)
    assert "2026-12-18" in text
    assert "model-a" in text
    assert "1/2" in text
    assert "Strong datacenter demand catalyst." in text

    monkeypatch.setattr("cli.recap.build_daily_recap", lambda target_date=None: report)
    handle_daily_recap(args)
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["date"] == "2026-12-18"
    assert parsed["portfolio_summary"]["with_open_equity"] == 1
    assert parsed["portfolio_summary"]["missing_open_equity"] == 1

    handle_daily_recap(argparse.Namespace(target_date="2026-12-18", json=False))
    assert "Daily Recap 2026-12-18" in capsys.readouterr().out


def test_build_daily_recap_empty_session():
    """Empty session returns explicit notes and null benchmark/coverage percentage."""
    report = build_daily_recap("2026-12-20", client=_FakeClient({}), archived_owner_ids=frozenset())
    assert report["portfolios"] == []
    assert report["trades"] == []
    assert report["receipt_coverage"]["coverage_pct"] is None
    assert report["spy"]["open"] is None
    assert any("SPY" in n for n in report["notes"])
