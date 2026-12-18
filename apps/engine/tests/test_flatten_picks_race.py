"""The close flatten must wait for the sys-picks exit family before selling a long.

2026-12-17: the flatten pass read today's ledger at 15:57:42, sold the primary's 1 KRE
share at 15:57:44, and the picks close wrote its 24 exit legs eight seconds later
(15:57:52). The non-shortable SELL was routed to the primary as designed, found the
account flat, and the venue refused it `42210000 asset "KRE" cannot be sold short`.

Hermetic: fake clients and a fake receipt book, no network, no sleeps.
"""

from __future__ import annotations

import pytest

from execution import attestation as att
from tests.test_receipt_routing import FakeClient, FakeSB, _at, _broker

pytestmark = pytest.mark.asyncio

PICKS_PORTFOLIO = "p-minimax"


def _picks_sb(day_trades: list[dict], **kwargs) -> FakeSB:
    return FakeSB(
        portfolios=[{"id": PICKS_PORTFOLIO, "owner_id": "sys-picks-minimax-flash"}],
        day_trades=day_trades,
        **kwargs,
    )


def _open_entry(ticker: str, signal: str = "BUY", executed_at: str = "2026-12-07T14:35:05+00:00") -> dict:
    """Today's picks entry whose close has not been written (realized_pnl still NULL)."""
    return {
        "id": f"t-{ticker.lower()}-entry",
        "ticker": ticker,
        "signal": signal,
        "alpaca_status": "FILLED",
        "realized_pnl": None,
        "portfolio_id": PICKS_PORTFOLIO,
        "executed_at": executed_at,
    }


@pytest.fixture(autouse=True)
def _no_venue_cache(monkeypatch):
    # The account-number cache is process-wide; clear it so one test's venues do not
    # answer for the next one's.
    monkeypatch.setattr("execution.alpaca_broker._ACCOUNT_NUMBERS", {})


async def test_flatten_holds_a_picks_ticker_until_its_exit_legs_are_written():
    primary = FakeClient(account="PA3PRIMARY", positions=[("KRE", 1), ("QQQ", 1)])
    secondary = FakeClient(account="PA3SECOND", positions=[("KRE", -1)])
    broker = await _broker(primary, secondary)
    sb = _picks_sb([_open_entry("KRE")])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:57:44"))

    assert [r["ticker"] for r in results] == ["QQQ"], "the picks long's share belongs to the exit receipt"
    assert [str(r.symbol) for r in primary.requests] == ["QQQ"]
    assert secondary.requests == [], "the hold is ticker-wide, not just the account holding the long"


async def test_flatten_holds_a_picks_short_entry_too():
    primary = FakeClient(account="PA3PRIMARY", positions=[("KRE", 1)])
    secondary = FakeClient(account="PA3SECOND", positions=[("KBE", -1)])
    broker = await _broker(primary, secondary)
    sb = _picks_sb([_open_entry("KBE", "SHORT")])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58"))

    assert [r["ticker"] for r in results] == ["KRE"]


async def test_flatten_runs_once_the_exit_receipt_is_attested():
    primary = FakeClient(account="PA3PRIMARY", positions=[("QQQ", 1)])
    secondary = FakeClient(account="PA3SECOND", positions=[("KRE", -1)])
    broker = await _broker(primary, secondary)
    closed_entry = {**_open_entry("KRE"), "realized_pnl": 1.25}
    exit_leg = {
        "id": "t-kre-exit",
        "ticker": "KRE",
        "signal": "SELL",
        "alpaca_status": "FILLED",
        "realized_pnl": 1.25,
        "portfolio_id": PICKS_PORTFOLIO,
    }
    sb = _picks_sb([closed_entry, exit_leg])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:30"))

    assert sorted(r["ticker"] for r in results) == ["KRE", "QQQ"]
    assert [str(r.symbol) for r in secondary.requests] == ["KRE"]


async def test_flatten_does_not_hold_picks_entries_before_the_exit_hour():
    """A 13:00 ET half day has no picks exit family: the witness share must still flatten."""
    primary = FakeClient(account="PA3PRIMARY", positions=[("KRE", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = _picks_sb([_open_entry("KRE")])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("13:00"))

    assert [r["ticker"] for r in results] == ["KRE"]


async def test_flatten_skips_the_pass_when_the_picks_portfolios_cannot_be_read():
    primary = FakeClient(account="PA3PRIMARY", positions=[("KRE", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = _picks_sb([_open_entry("KRE")], fail_tables={"portfolios"})

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58"))

    assert results == [], "an unreadable picks book is not a book with nothing open"
    assert primary.requests == []


async def test_flatten_holds_a_prior_session_open_picks_entry():
    """`execute_picks_exits` closes any trading-stamped entry <= today, not only today's."""
    primary = FakeClient(account="PA3PRIMARY", positions=[("KRE", 1), ("QQQ", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    carried_over = _open_entry("KRE", executed_at="2026-12-04T14:35:05+00:00")
    sb = _picks_sb([carried_over])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:57:44"))

    assert [r["ticker"] for r in results] == ["QQQ"], "a stranded prior-session leg closes at today's exit"


async def test_flatten_ignores_picks_entries_stamped_on_a_non_trading_day():
    """A phantom leg is never closed by `execute_picks_exits`, so it is not a pending exit."""
    primary = FakeClient(account="PA3PRIMARY", positions=[("KRE", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    phantom = _open_entry("KRE", executed_at="2026-12-05T14:35:05+00:00")
    sb = _picks_sb([phantom])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:57:44"))

    assert [r["ticker"] for r in results] == ["KRE"]
