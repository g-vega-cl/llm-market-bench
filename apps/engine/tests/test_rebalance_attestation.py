"""The atomic sector rebalance writes its legs with NO_MIRROR inside SQL and returns
them without ids, so the caller reads them back and sends one receipt per leg."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest


class _Query:
    def __init__(self, rows):
        self.rows = rows
        self.filters: list[tuple[str, str]] = []

    def select(self, *_a, **_k):
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def gte(self, column, value):
        self.filters.append((column, value))
        return self

    def execute(self):
        return SimpleNamespace(data=self.rows)


class _Client:
    def __init__(self, rows):
        self.query = _Query(rows)

    def table(self, name):
        assert name == "trades"
        return self.query


@pytest.mark.asyncio
async def test_every_unattested_leg_gets_its_own_receipt():
    from execution.system_portfolios import _attest_rebalance_legs

    rows = [
        {"id": "t-long", "ticker": "XLU", "signal": "BUY"},
        {"id": "t-short", "ticker": "XLE", "signal": "SHORT"},
    ]
    client = _Client(rows)

    with patch("execution.attestation.attest_trade", new_callable=AsyncMock) as attest:
        attest.return_value = {"status": "SUBMITTED"}
        attested = await _attest_rebalance_legs(
            client, lane="sys-sector-ls-consensus", portfolio_id="pf-1", week_start_date="2026-12-01"
        )

    assert attested == 2
    calls = {c.kwargs["ticker"]: c.kwargs for c in attest.await_args_list}
    assert calls["XLU"]["trade_id"] == "t-long"
    assert calls["XLE"]["signal"] == "SHORT"
    assert calls["XLE"]["trade_id"] == "t-short"
    assert calls["XLE"]["lane"] == "sys-sector-ls-consensus"
    # Idempotent by construction: only rows still tagged NO_MIRROR are read back.
    assert ("alpaca_status", "NO_MIRROR") in client.query.filters
    assert ("portfolio_id", "pf-1") in client.query.filters


@pytest.mark.asyncio
async def test_a_read_back_failure_is_reported_and_never_raises():
    from execution.system_portfolios import _attest_rebalance_legs

    class _Boom:
        def table(self, _name):
            raise RuntimeError("postgrest down")

    attested = await _attest_rebalance_legs(_Boom(), lane="lane", portfolio_id="pf-1", week_start_date="2026-12-01")
    assert attested == 0
