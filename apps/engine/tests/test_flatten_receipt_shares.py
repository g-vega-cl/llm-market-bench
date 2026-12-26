"""The close flatten keeps one receipt share per open non-shortable long leg.

2026-12-18: sys-sector-naive-momentum's XBI SELL receipt was routed to the primary
(shortable=false) and refused 42210000 "cannot be sold short": the flatten had sold
the entry's receipt share on 12-14, so the account was flat days later. The flatten
must leave one share per open leg in a non-shortable ticker, and buy a missing share,
so the exit's 1-share sell lands on an account that holds it.

Hermetic: fake clients and a fake receipt book, no network, no sleeps.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from execution import attestation as att
from execution import flatten as fl
from execution.alpaca_broker import AlpacaBroker
from tests.test_receipt_routing import FakeClient, FakeSB, _at, _broker, _cids, _sides

pytestmark = pytest.mark.asyncio

PORTFOLIO = "p-deepseek"


class _BrokenAssetClient(FakeClient):
    """A venue whose asset read fails: shortability is unknown, not 'shortable'."""

    def get_asset(self, symbol):
        raise RuntimeError("asset read failed")


class _CountingAssetClient(FakeClient):
    """Counts get_asset calls so the shortability cache is observable."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.asset_calls = 0

    def get_asset(self, symbol):
        self.asset_calls += 1
        return super().get_asset(symbol)


class _NotFound(Exception):
    status_code = 404


class _InactiveAssetClient(FakeClient):
    """A delisted/halted asset: the venue rejects every order for it (QRVO, 2026-12-18)."""

    def get_asset(self, symbol):
        return SimpleNamespace(symbol=symbol, shortable=False, status="inactive", tradable=False)


class _ClassShareClient(FakeClient):
    """The ledger's BRK-B is a 404 at the venue; only the dotted class-share symbol resolves."""

    def get_asset(self, symbol):
        if symbol == "BRK-B":
            raise _NotFound("asset not found for BRK-B")
        return SimpleNamespace(symbol=symbol, shortable=True)


def _sb(positions=None, portfolios=None, **kwargs) -> FakeSB:
    return FakeSB(
        portfolios=portfolios or [{"id": PORTFOLIO, "owner_id": "deepseek-flash"}],
        portfolio_positions=positions or [],
        **kwargs,
    )


def _leg(ticker: str, quantity: int = 7, portfolio_id: str = PORTFOLIO) -> dict:
    return {"portfolio_id": portfolio_id, "ticker": ticker, "quantity": quantity}


@pytest.fixture(autouse=True)
def _fresh_accounts(monkeypatch):
    monkeypatch.setattr("execution.alpaca_broker._ACCOUNT_NUMBERS", {})


async def test_flatten_keeps_one_share_for_an_open_non_shortable_long():
    primary = FakeClient(account="PA3PRIMARY", positions=[("XBI", 1)], shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = _sb([_leg("XBI")])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))

    assert results == []
    assert primary.requests == []


async def test_flatten_sells_excess_shares_above_the_open_leg_count():
    primary = FakeClient(account="PA3PRIMARY", positions=[("XBI", 2)], shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = _sb([_leg("XBI")])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))

    assert [(r["ticker"], r["qty"]) for r in results] == [("XBI", 1)]
    assert _sides(primary) == {"sell"}


async def test_flatten_tops_up_a_missing_share_for_an_open_non_shortable_long():
    primary = FakeClient(account="PA3PRIMARY", shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = _sb([_leg("QRVO", 6)])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))

    assert [(r["ticker"], r["qty"]) for r in results] == [("QRVO", 1)]
    assert _sides(primary) == {"buy"}


async def test_flatten_still_clears_a_shortable_ticker_with_an_open_leg():
    primary = FakeClient(account="PA3PRIMARY", positions=[("XLC", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = _sb([_leg("XLC")])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))

    assert [(r["ticker"], r["qty"]) for r in results] == [("XLC", 1)]
    assert _sides(primary) == {"sell"}, "a shortable ticker needs no receipt share on the primary"


async def test_flatten_ignores_an_archived_portfolios_open_leg():
    primary = FakeClient(account="PA3PRIMARY", positions=[("XBI", 1)], shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = _sb(
        [_leg("XBI", portfolio_id="p-archived")],
        portfolios=[{"id": "p-archived", "owner_id": "sys-daily-spy-MiniMax-M3"}],
    )

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))

    assert [(r["ticker"], r["qty"]) for r in results] == [("XBI", 1)]
    assert _sides(primary) == {"sell"}


async def test_flatten_aborts_when_open_long_legs_cannot_be_read():
    primary = FakeClient(account="PA3PRIMARY", positions=[("XBI", 1)], shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = _sb([_leg("XBI")], fail_tables={"portfolio_positions"})

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))

    assert results == []
    assert primary.requests == [], "a keep set we cannot read must not fall back to selling"


async def test_kept_share_lets_the_non_shortable_exit_receipt_fill(monkeypatch):
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "session_open_utc_iso", lambda *a, **k: "2026-12-07T14:30:00+00:00")
    primary = FakeClient(account="PA3PRIMARY", positions=[("XBI", 1)], shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = _sb([_leg("XBI")])

    kept = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))
    assert kept == []
    assert primary.requests == []

    result = await att.attest_trade(
        lane="sys-sector-naive-momentum",
        ticker="XBI",
        signal="SELL",
        trade_id="t-xbi",
        broker=broker,
        sb=sb,
    )

    assert result["status"] == "SUBMITTED"
    assert result["venue_account"] == "PA3PRIMARY"
    assert len(primary.requests) == 1
    assert _sides(primary) == {"sell"}


async def test_top_up_receipt_shares_dry_run_then_apply():
    primary = FakeClient(account="PA3PRIMARY", shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = _sb([_leg("XBI")])

    plan = await fl.top_up_receipt_shares(broker=broker, sb=sb, apply=False, now_utc=_at("16:10:00"))

    assert [(r["ticker"], r["qty"]) for r in plan] == [("XBI", 1)]
    assert primary.requests == [], "dry run submits nothing"

    plan = await fl.top_up_receipt_shares(broker=broker, sb=sb, apply=True, now_utc=_at("16:10:00"))

    assert [(r["ticker"], r["qty"]) for r in plan] == [("XBI", 1)]
    assert _sides(primary) == {"buy"}
    assert sb.rows("flatten"), "the repair writes the same flatten receipt as the close pass"


async def test_flatten_keeps_the_share_when_shortability_cannot_be_read():
    primary = _BrokenAssetClient(account="PA3PRIMARY", positions=[("XBI", 1)], shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = _sb([_leg("XBI")])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))

    assert results == []
    assert primary.requests == [], "an unknown asset read must keep the share, not sell it"


async def test_flatten_keeps_one_share_per_open_leg_across_portfolios():
    primary = FakeClient(account="PA3PRIMARY", positions=[("XBI", 1)], shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = _sb(
        [_leg("XBI", portfolio_id="p-one"), _leg("XBI", portfolio_id="p-two")],
        portfolios=[
            {"id": "p-one", "owner_id": "deepseek-flash"},
            {"id": "p-two", "owner_id": "sys-smid-quality-compounder"},
        ],
    )

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))

    assert [(r["ticker"], r["qty"]) for r in results] == [("XBI", 1)]
    assert _sides(primary) == {"buy"}, "two open legs need two shares; the venue holds one"


async def test_shortability_reads_are_cached_across_flatten_passes():
    primary = _CountingAssetClient(account="PA3PRIMARY", positions=[("XBI", 1)], shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = _sb([_leg("XBI")])

    await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))
    await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:05"))

    assert primary.asset_calls == 1, "the receipt loop re-enters every 5 s; the asset read is cached"


def _unverified_broker(primary, secondary):
    """A fresh-process broker whose accounts have not been resolved yet."""
    return AlpacaBroker(client=primary, secondary=secondary, sb_client=MagicMock())


async def test_top_up_verifies_accounts_and_continues_the_flatten_sequence():
    primary = FakeClient(account="PA3PRIMARY", shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = _unverified_broker(primary, secondary)
    sb = _sb(
        [_leg("XBI")],
        flatten_rows=[
            {
                "symbol": "XBI",
                "client_order_id": "flatten__XBI__20261207__A__1",
                "venue_account": "PA3PRIMARY",
            }
        ],
    )

    plan = await fl.top_up_receipt_shares(broker=broker, sb=sb, apply=True, now_utc=_at("16:10:00"))

    assert [(r["ticker"], r["qty"]) for r in plan] == [("XBI", 1)]
    assert _cids(primary) == {"flatten__XBI__20261207__A__2"}, "the day's existing flatten seq must be seen"
    rows = sb.rows("flatten")
    assert rows and rows[-1]["venue_account"] == "PA3PRIMARY", "the row is keyed by account number, not label"


async def test_class_share_ticker_resolves_through_the_dot_form():
    primary = _ClassShareClient(account="PA3PRIMARY", positions=[("BRK-B", 1)])
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = _sb([_leg("BRK-B")])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))

    assert [(r["ticker"], r["qty"]) for r in results] == [("BRK-B", 1)]
    assert _sides(primary) == {"sell"}, "BRK.B is shortable; the primary needs no receipt share"


async def test_asset_the_venue_does_not_know_is_not_kept():
    class _UnknownAssetClient(FakeClient):
        def get_asset(self, symbol):
            raise _NotFound("asset not found")

    primary = _UnknownAssetClient(account="PA3PRIMARY", positions=[("ZZZZ", 1)], shortable=False)
    secondary = FakeClient(account="PA3SECOND")
    broker = await _broker(primary, secondary)
    sb = _sb([_leg("ZZZZ")])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))

    assert [(r["ticker"], r["qty"]) for r in results] == [("ZZZZ", 1)]
    assert _sides(primary) == {"sell"}, "no keep share for a symbol the venue cannot trade"


async def test_inactive_asset_is_not_kept():
    primary = _InactiveAssetClient(account="PA3PRIMARY", positions=[("QRVO", 1)], shortable=False)
    secondary = FakeClient(account="PA3SECOND", shortable=False)
    broker = await _broker(primary, secondary)
    sb = _sb([_leg("QRVO", 6)])

    results = await att.flatten_receipts(broker=broker, sb=sb, now_utc=_at("15:58:00"))

    assert [(r["ticker"], r["qty"]) for r in results] == [("QRVO", 1)]
    assert _sides(primary) == {"sell"}, "an inactive asset cannot fill a top-up buy; do not hold a share"


async def test_nonzero_positions_skips_spot_crypto():
    positions = [
        SimpleNamespace(symbol="SPY", qty="2"),
        SimpleNamespace(symbol="BTCUSD", qty="0.04"),
        SimpleNamespace(symbol="BTC/USD", qty="0.01"),
        SimpleNamespace(symbol="BTC-USD", qty="0.01"),
        SimpleNamespace(symbol="ETHUSD", qty="0.5"),
        SimpleNamespace(symbol="SOL-USD", qty="1.5"),
        SimpleNamespace(symbol="ETHUSD", qty="0.5", asset_class="crypto"),
        SimpleNamespace(symbol="XBI", qty="1", asset_class="us_equity"),
    ]
    assert list(fl._nonzero_positions(positions)) == ["SPY", "XBI"]


async def test_keep_targets_skips_spot_crypto_positions():
    primary = FakeClient(account="PA3PRIMARY", shortable=False)
    sb = _sb([_leg("BTC/USD", 0.04), _leg("XBI", 1)])
    targets = fl.keep_targets(sb=sb, client=primary)
    assert targets == {"XBI": 1}
