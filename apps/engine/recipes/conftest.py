"""Shared fixtures for the strategy-recipe test package.

Live-turn tests exercise `run_push_live`, which now mirrors fills to Alpaca. The
engine `.env` ships real paper credentials, so without this guard a unit test would
build a `TradingClient` and attempt an outbound HTTP call. Tests that assert on the
mirror pass their own fake client explicitly.
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _no_live_alpaca_broker(monkeypatch):
    from recipes import alpaca_mirror

    class _NoBroker:
        clients: dict = {}

    monkeypatch.setattr(alpaca_mirror, "AlpacaBroker", lambda *a, **k: _NoBroker())
    yield


@pytest.fixture(autouse=True)
def _session_open_by_default(monkeypatch):
    """Offline tests have no market calendar: describe a trade sent during the session."""
    try:
        from execution import attestation as _att
    except Exception:
        return
    monkeypatch.setattr(_att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(_att, "session_open_utc_iso", lambda *a, **k: "2026-12-02T14:30:00+00:00")


class _FakeReceiptBook:
    """In-memory order_attestations: every claim wins, every write is kept."""

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}

    def table(self, name: str):
        return _FakeReceiptQuery(self.rows if name == "order_attestations" else {})


class _FakeReceiptQuery:
    def __init__(self, rows: dict):
        self.rows = rows
        self.row: dict | None = None

    def select(self, *_a, **_k):
        return self

    def eq(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def upsert(self, row, **_k):
        self.row = row
        return self

    def execute(self):
        if self.row is None:
            return type("R", (), {"data": []})()
        self.rows[str(self.row.get("client_order_id"))] = dict(self.row)
        return type("R", (), {"data": [self.row]})()


@pytest.fixture(autouse=True)
def _no_live_receipt_book(monkeypatch):
    """`attest_trade` now resolves the shared archive client when a caller passes none.

    A recipe receipt is still a receipt, so it claims a row before its order — but the
    engine `.env` points at the live archive, so the unit tests get this book instead.
    """
    try:
        from execution import attestation as _att
    except Exception:
        return
    monkeypatch.setattr(_att, "get_db_client", lambda: _FakeReceiptBook())
