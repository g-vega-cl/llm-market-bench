"""The receipt book's claim: one order per trade, and the row exists before the order.

Hermetic: fake Supabase records every write in order, fake venue client records every
order request. No network, no sleeps, no credentials.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import pytest as _pytest

from execution import attestation as att


@_pytest.fixture(autouse=True)
def _session_open(monkeypatch):
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "session_open_utc_iso", lambda *a, **k: "2026-12-11T14:30:00+00:00")
    monkeypatch.setattr("execution.alpaca_broker._ACCOUNT_NUMBERS", {})


class ClaimSB:
    """A receipt book that answers reads and records claims in event order.

    ``receipt_status`` seeds rows another caller already wrote: keyed by client_order_id, the
    value is what that row says. A fresh claim (``ignore_duplicates``) on an existing cid
    returns no rows, and a retry claim (conditional UPDATE) only matches while the row still
    says ERROR — exactly the two locks the primary database provides.
    """

    def __init__(
        self,
        events: list[str],
        held: set[str] | None = None,
        read_rows: list[dict] | None = None,
        reads: dict[str, list[dict]] | None = None,
        receipt_status: dict[str, str] | None = None,
        raise_on: set[str] | None = None,
    ):
        self.events = events
        self.receipt_status: dict[str, str] = dict(receipt_status or {})
        for cid in held or ():
            self.receipt_status.setdefault(cid, "FILLED")
        self.read_rows = read_rows or []
        self.reads = reads or {}
        self.raise_on = set(raise_on or ())
        self.upserts: list[dict] = []

    def table(self, name: str):
        return _ClaimQuery(self, name)

    def rows_for(self, name: str) -> list[dict]:
        return list(self.reads.get(name, self.read_rows))


class _ClaimQuery:
    def __init__(self, sb: ClaimSB, name: str):
        self.sb = sb
        self.name = name
        self._mode = "select"
        self._row: dict | None = None
        self._filters: list[tuple[str, str]] = []

    # reads ---------------------------------------------------------------
    def select(self, *_a, **_k):
        self._mode = "select"
        return self

    def eq(self, column=None, value=None, *_a, **_k):
        self._filters.append((str(column), str(value)))
        return self

    def in_(self, *_a, **_k):
        return self

    def gte(self, *_a, **_k):
        return self

    def lte(self, *_a, **_k):
        return self

    def is_(self, *_a, **_k):
        return self

    def like(self, *_a, **_k):
        return self

    def order(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    # writes --------------------------------------------------------------
    def upsert(self, row, *, on_conflict=None, ignore_duplicates=False, **_k):
        self._mode = "upsert"
        self._row = row
        self._ignore_duplicates = ignore_duplicates
        return self

    def update(self, payload):
        self._mode = "update"
        self._row = payload
        return self

    def execute(self):
        if self._mode == "select":
            if self.name in self.sb.raise_on:
                raise RuntimeError(f"{self.name} read failed")
            return SimpleNamespace(data=self.sb.rows_for(self.name))
        if self.name != "order_attestations":
            # Trade evidence (trades.alpaca_*) is a different table: record nothing about it.
            return SimpleNamespace(data=None)
        if self._mode == "upsert":
            self.sb.events.append("claim" if self._row.get("status") == "SUBMITTING" else "write")
            self.sb.upserts.append(self._row)
            cid = str(self._row.get("client_order_id") or "")
            if self._ignore_duplicates and cid in self.sb.receipt_status:
                return SimpleNamespace(data=[])
            self.sb.receipt_status[cid] = str(self._row.get("status") or "")
            return SimpleNamespace(data=[self._row])
        if self._mode == "update":
            self.sb.events.append("claim")
            cid = str(self._row.get("client_order_id") or "")
            wanted = dict(self._filters).get("status")
            if wanted is not None and self.sb.receipt_status.get(cid) != wanted:
                return SimpleNamespace(data=[])
            self.sb.receipt_status[cid] = str(self._row.get("status") or "")
            self.sb.upserts.append(self._row)
            return SimpleNamespace(data=[self._row])
        return SimpleNamespace(data=None)


class VictimClient:
    def __init__(self, sb: ClaimSB, events: list[str], raises: Exception | None = None):
        self.sb = sb
        self.events = events
        self.requests: list = []
        self._raises = raises

    def submit_order(self, request):
        self.events.append("submit")
        if self._raises is not None:
            raise self._raises
        self.requests.append(request)
        return SimpleNamespace(id=f"order-{len(self.requests)}")

    def get_all_positions(self):
        return []


@pytest.mark.asyncio
async def test_the_receipt_row_is_claimed_before_the_order_is_sent():
    """A lane that dies between submit and its row write must leave the row behind."""
    events: list[str] = []
    sb = ClaimSB(events)
    client = VictimClient(sb, events)

    await att.attest_trade(
        lane="sys-max-pain",
        ticker="QQQ",
        signal="BUY",
        trade_id="trade-1",
        broker=SimpleNamespace(client=client, clients={"primary": client}),
        sb=sb,
    )

    assert events[:2] == ["claim", "submit"]
    assert events[-1] == "write"
    claim_row = sb.upserts[0]
    assert claim_row["status"] == "SUBMITTING"
    assert claim_row["order_id"] is None
    assert claim_row["client_order_id"] == "sys-max-pain__QQQ__BUY__trade-1"
    assert sb.upserts[-1]["status"] == "SUBMITTED"


@pytest.mark.asyncio
async def test_a_lost_claim_sends_nothing():
    """The guard read can miss a row written a moment earlier; the claim cannot."""
    events: list[str] = []
    sb = ClaimSB(events, held={"sys-max-pain__QQQ__BUY__trade-1"})
    client = VictimClient(sb, events)

    result = await att.attest_trade(
        lane="sys-max-pain",
        ticker="QQQ",
        signal="BUY",
        trade_id="trade-1",
        broker=SimpleNamespace(client=client, clients={"primary": client}),
        sb=sb,
    )

    assert client.requests == []
    assert "submit" not in events
    assert result["skipped"] == "already_claimed"


@pytest.mark.asyncio
async def test_a_second_caller_with_the_other_spelling_cannot_double_fire():
    """The sweep used the portfolio uuid, the lane its owner_id: one trade, two orders.

    Both now resolve to the lane's own name, so the second caller loses the claim.
    """
    events: list[str] = []
    sb = ClaimSB(events)
    first = VictimClient(sb, events)
    second = VictimClient(sb, events)

    await att.attest_trade(
        lane="sys-max-pain",
        ticker="QQQ",
        signal="BUY",
        trade_id="trade-2",
        broker=SimpleNamespace(client=first, clients={"primary": first}),
        sb=sb,
    )
    loser = await att.attest_trade(
        lane="sys-max-pain",
        ticker="QQQ",
        signal="BUY",
        trade_id="trade-2",
        broker=SimpleNamespace(client=second, clients={"primary": second}),
        sb=sb,
    )

    assert events.count("submit") == 1
    assert second.requests == []
    assert loser["skipped"] in {"already_attested", "already_claimed"}


@pytest.mark.asyncio
async def test_an_unreadable_guard_read_never_reaches_the_claim(monkeypatch):
    """Fail closed: a receipt we cannot read is not a receipt that does not exist."""
    events: list[str] = []
    sb = ClaimSB(events)
    client = VictimClient(sb, events)
    monkeypatch.setattr(att, "existing_receipt", lambda *a, **k: {"client_order_id": None, "status": "UNKNOWN"})

    result = await att.attest_trade(
        lane="lane",
        ticker="SPY",
        signal="BUY",
        trade_id="trade-3",
        broker=SimpleNamespace(client=client, clients={"primary": client}),
        sb=sb,
    )

    assert client.requests == []
    assert result["skipped"] == "receipt_unreadable"


# --- the sweep must speak the lane's own name -----------------------------------


def _after_close() -> datetime:
    """16:30 UTC on a session day: past the 60 s grace, still inside the session gate."""
    return datetime(2026, 12, 11, 16, 30, tzinfo=UTC)


class _SweepTrade(ClaimSB):
    """Serves one unmirrored leg plus that portfolio's owner_id."""

    def __init__(self, events: list[str], *, owner: str | None = "sys-max-pain", raise_on: set[str] | None = None):
        super().__init__(
            events,
            reads={
                "portfolios": [{"owner_id": owner}] if owner else [],
            },
            raise_on=raise_on,
        )
        self.reads["trades"] = [
            {
                "id": "2d755a65-0a0e-497c-b90e-bc96affef946",
                "portfolio_id": "d282af37-5184-4aee-bf07-1ab63e0daeeb",
                "ticker": "QQQ",
                "signal": "BUY",
                "alpaca_status": "NO_MIRROR",
                "executed_at": "2026-12-11T15:54:55+00:00",
            }
        ]


@pytest.mark.asyncio
async def test_the_sweep_attests_under_the_lanes_own_name(monkeypatch):
    """The lane builds `<owner_id>__<TICKER>__…`; a uuid spelling cannot collide with it."""
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-11T05:00:00+00:00")
    events: list[str] = []
    sb = _SweepTrade(events)
    seen: dict = {}

    async def recorder(**kwargs):
        seen.update(kwargs)
        return {"status": "SUBMITTED", "order_id": "order-1"}

    monkeypatch.setattr(att, "attest_trade", recorder)

    await att.drain_unattested_trades(sb=sb, broker=SimpleNamespace(client=None), now_utc=_after_close())

    assert seen["lane"] == "sys-max-pain"


@pytest.mark.asyncio
async def test_the_sweep_leaves_a_leg_alone_when_its_owner_cannot_be_read(monkeypatch):
    """Attesting under the uuid is the spelling the lane never uses, so it cannot be blocked."""
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-11T05:00:00+00:00")
    events: list[str] = []
    sb = _SweepTrade(events, owner=None)
    seen: dict = {}

    async def recorder(**kwargs):
        seen.update(kwargs)
        return {"status": "SUBMITTED", "order_id": "order-1"}

    monkeypatch.setattr(att, "attest_trade", recorder)

    await att.drain_unattested_trades(sb=sb, broker=SimpleNamespace(client=None), now_utc=_after_close())

    assert seen == {}


@pytest.mark.asyncio
async def test_the_sweep_leaves_a_leg_alone_when_the_owner_read_raises(monkeypatch):
    """A PostgREST blip on the owner lookup must not turn into an unblockable uuid order."""
    monkeypatch.setattr(att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(att, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-11T05:00:00+00:00")
    events: list[str] = []
    sb = _SweepTrade(events, raise_on={"portfolios"})
    seen: dict = {}

    async def recorder(**kwargs):
        seen.update(kwargs)
        return {"status": "SUBMITTED", "order_id": "order-1"}

    monkeypatch.setattr(att, "attest_trade", recorder)

    await att.drain_unattested_trades(sb=sb, broker=SimpleNamespace(client=None), now_utc=_after_close())

    assert seen == {}


@pytest.mark.asyncio
async def test_attest_without_a_book_resolves_the_shared_one(monkeypatch):
    """`Portfolio.execute_trade` passes no sb; that is how a lane sent an order and wrote nothing."""
    events: list[str] = []
    sb = ClaimSB(events)
    client = VictimClient(sb, events)
    monkeypatch.setattr(att, "get_db_client", lambda: sb)

    await att.attest_trade(
        lane="sys-max-pain",
        ticker="QQQ",
        signal="BUY",
        trade_id="trade-4",
        broker=SimpleNamespace(client=client, clients={"primary": client}),
    )

    assert events[:2] == ["claim", "submit"]
    assert sb.receipt_status == {"sys-max-pain__QQQ__BUY__trade-4": "SUBMITTED"}


@pytest.mark.asyncio
async def test_two_callers_cannot_both_retry_one_errored_receipt(monkeypatch):
    """Both read the ERROR row; only the caller whose conditional UPDATE lands may submit."""
    events: list[str] = []
    cid = "sys-max-pain__QQQ__BUY__trade-5"
    sb = ClaimSB(
        events,
        read_rows=[{"client_order_id": cid, "status": "ERROR", "order_id": None, "attest_qty": 1}],
        receipt_status={cid: "ERROR"},
    )
    first = VictimClient(sb, events)
    second = VictimClient(sb, events)

    await att.attest_trade(
        lane="sys-max-pain",
        ticker="QQQ",
        signal="BUY",
        trade_id="trade-5",
        broker=SimpleNamespace(client=first, clients={"primary": first}),
        sb=sb,
    )
    loser = await att.attest_trade(
        lane="sys-max-pain",
        ticker="QQQ",
        signal="BUY",
        trade_id="trade-5",
        broker=SimpleNamespace(client=second, clients={"primary": second}),
        sb=sb,
    )

    assert events.count("submit") == 1
    assert second.requests == []
    assert loser["skipped"] == "already_claimed"
