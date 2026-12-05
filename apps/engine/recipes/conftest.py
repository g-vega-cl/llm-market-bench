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
