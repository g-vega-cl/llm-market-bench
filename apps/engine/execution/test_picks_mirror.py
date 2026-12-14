"""Picks lane long entries are attested with the same 1-share market receipt as shorts."""

from __future__ import annotations

import pytest

from execution import picks_mirror


@pytest.mark.asyncio
async def test_long_entry_attests_a_buy_receipt(monkeypatch):
    calls: list[dict] = []

    async def fake_attest(**kwargs):
        calls.append(kwargs)
        return {"status": "SUBMITTED"}

    monkeypatch.setattr("execution.attestation.attest_trade", fake_attest)
    legs = [
        {"ticker": "GOOGL", "side": "LONG", "quantity": 6, "entry_price": 266.15, "trade_id": "t1"},
        {"ticker": "TSLA", "side": "SHORT", "quantity": 4, "entry_price": 356.9, "trade_id": "t2"},
    ]

    await picks_mirror._mirror_long_legs_to_alpaca(legs, "sys-picks-x")

    assert calls == [
        {
            "lane": "sys-picks-x",
            "ticker": "GOOGL",
            "signal": "BUY",
            "trade_id": "t1",
            "sb": None,
        }
    ], "only the LONG leg is attested here, and as a BUY"
