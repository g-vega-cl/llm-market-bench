"""A long exit on a non-shortable asset routes to the account that holds the long.

2026-12-16: four `sys-picks-*` KRE SELL exits went to the sell-side account, which held
no KRE, so Alpaca refused each one `42210000 asset "KRE" cannot be sold short` — while
the primary held the shares the entry BUY receipts had bought. The same close showed the
flatten selling those shares before the exit family had finished its receipts.

Hermetic: fake clients and a fake receipt book, no network, no sleeps.
"""

from __future__ import annotations

import pytest

from execution import attestation as att
from tests.test_receipt_routing import FakeClient, FakeSB, _at, _broker, _sides

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _session_open(monkeypatch):
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "session_open_utc_iso", lambda *a, **k: "2026-12-16T14:30:00+00:00")
    # The account-number cache is process-wide; clear it so one test's venues do not
    # answer for the next one's.
    monkeypatch.setattr("execution.alpaca_broker._ACCOUNT_NUMBERS", {})


async def test_non_shortable_sell_receipt_routes_to_the_primary_long_book():
    primary = FakeClient(account="PA3PRIMARY")
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = FakeSB()

    result = await att.attest_trade(
        lane="sys-picks-deepseek-flash",
        ticker="KRE",
        signal="SELL",
        trade_id="t-kre",
        broker=broker,
        sb=sb,
    )

    assert result["status"] == "SUBMITTED"
    assert result["venue_account"] == "PA3PRIMARY"
    assert _sides(primary) == {"sell"}, "the sell closes the long on the account that holds it"
    assert secondary.requests == [], "the sell-side account cannot short KRE"
    submitted = [row for row in sb.rows("trade") if row.get("status") == "SUBMITTED"]
    assert submitted and submitted[-1]["venue_account"] == "PA3PRIMARY"


async def test_shortable_sell_receipt_stays_on_the_secondary():
    primary = FakeClient(account="PA3PRIMARY")
    secondary = FakeClient(account="PA3SECOND", shortable=True)
    broker = await _broker(primary, secondary)

    result = await att.attest_trade(
        lane="sys-picks-deepseek-flash",
        ticker="BAC",
        signal="SELL",
        trade_id="t-bac",
        broker=broker,
        sb=FakeSB(),
    )

    assert result["venue_account"] == "PA3SECOND"
    assert primary.requests == []
    assert _sides(secondary) == {"sell"}


async def test_drain_routes_a_non_shortable_sell_row_to_the_primary():
    primary = FakeClient(account="PA3PRIMARY")
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = FakeSB(
        parked=[
            {
                "client_order_id": "sys-picks-deepseek-flash__KRE__SELL__t-kre",
                "trade_id": "t-kre",
                "symbol": "KRE",
                "side": "sell",
                "ledger_signal": "SELL",
                "status": att.PENDING_OPEN,
            }
        ]
    )

    await att.drain_pending_receipts(sb=sb, broker=broker)

    assert _sides(primary) == {"sell"}
    assert secondary.requests == []
    submitted = [row for row in sb.rows("trade") if row.get("status") == "SUBMITTED"]
    assert submitted and submitted[-1]["venue_account"] == "PA3PRIMARY"


async def test_broker_choke_point_routes_a_non_shortable_sell_to_the_primary():
    primary = FakeClient(account="PA3PRIMARY")
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)

    result = await broker.submit_market_order(
        trade_id="11111111-1111-1111-1111-111111111111",
        ticker="KRE",
        quantity=28,
        signal="SELL",
        agent_id="sys-picks-deepseek-flash",
    )

    assert result["status"] == "SUBMITTED"
    assert _sides(primary) == {"sell"}
    assert secondary.requests == []


async def test_flatten_skips_a_ticker_whose_close_leg_has_no_receipt_yet():
    primary = FakeClient(account="PA3PRIMARY", positions=[("KRE", 4), ("QQQ", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = FakeSB(
        day_trades=[
            {
                "id": "t-close",
                "ticker": "KRE",
                "signal": "SELL",
                "alpaca_status": None,
                "executed_at": "2026-12-07T20:57:52+00:00",
            }
        ]
    )

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58"))

    assert [r["ticker"] for r in results] == ["QQQ"], "the exit receipt still needs the share the flatten would sell"
