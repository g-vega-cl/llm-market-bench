"""Hermetic tests for daily_seal: pagination, strict cohort filter, shared nonce chain, and OTS fault isolation."""

from __future__ import annotations

import base64
from datetime import UTC, datetime
from typing import Any

import pytest

from anchoring.base_client import AnchorReceipt, PreparedTx
from anchoring.canonical import decode_batch_calldata
from anchoring.daily_seal import seal_session, upgrade_pending_seals
from anchoring.ots_client import (
    ATTESTATION_BITCOIN,
    ATTESTATION_PENDING,
    OP_APPEND,
    OP_SHA256,
    _parse_ots_header,
    build_ots_file,
    encode_varuint,
)
from scripts.verify_ledger import verify_nonce_chain


class _FakeResp:
    def __init__(self, data: Any) -> None:
        self.data = data


class _FakeTable:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self._op = "select"
        self._payload: Any = None
        self._filters: list[tuple[str, str, Any]] = []
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._range: tuple[int, int] | None = None

    def select(self, *_args: Any, **_kwargs: Any) -> _FakeTable:
        return self

    def insert(self, payload: dict[str, Any]) -> _FakeTable:
        self._op = "insert"
        self._payload = payload
        return self

    def upsert(self, payload: dict[str, Any], **_kwargs: Any) -> _FakeTable:
        self._op = "upsert"
        self._payload = payload
        return self

    def update(self, payload: dict[str, Any]) -> _FakeTable:
        self._op = "update"
        self._payload = payload
        return self

    def eq(self, col: str, val: Any) -> _FakeTable:
        self._filters.append(("eq", col, val))
        return self

    def gte(self, col: str, val: Any) -> _FakeTable:
        self._filters.append(("gte", col, val))
        return self

    def lt(self, col: str, val: Any) -> _FakeTable:
        self._filters.append(("lt", col, val))
        return self

    def order(self, col: str, desc: bool = False) -> _FakeTable:
        self._order = (col, desc)
        return self

    def range(self, start: int, end: int) -> _FakeTable:
        self._range = (start, end)
        return self

    def limit(self, n: int) -> _FakeTable:
        self._limit = n
        return self

    def _matches(self, r: dict[str, Any]) -> bool:
        for op, col, val in self._filters:
            rv = r.get(col)
            if op == "eq" and rv != val:
                return False
            if op == "gte" and str(rv or "") < str(val):
                return False
            if op == "lt" and str(rv or "") >= str(val):
                return False
        return True

    def execute(self) -> _FakeResp:
        if self._op == "select":
            matched = [r for r in self._rows if self._matches(r)]
            if self._order:
                col, desc = self._order
                matched.sort(key=lambda r: (r.get(col) is None, r.get(col)), reverse=desc)
            if self._range is not None:
                start, end = self._range
                matched = matched[start : end + 1]
            if self._limit is not None:
                matched = matched[: self._limit]
            return _FakeResp(matched)
        if self._op == "insert":
            rec = dict(self._payload)
            rec.setdefault("id", f"row-{len(self._rows) + 1}")
            self._rows.append(rec)
            return _FakeResp([rec])
        if self._op == "upsert":
            rec = dict(self._payload)
            rec.setdefault("id", f"seal-{len(self._rows) + 1}")
            for i, existing in enumerate(self._rows):
                if existing.get("session_date") == rec.get("session_date"):
                    self._rows[i] = rec
                    return _FakeResp([rec])
            self._rows.append(rec)
            return _FakeResp([rec])
        if self._op == "update":
            out = []
            for r in self._rows:
                if self._matches(r):
                    r.update(self._payload)
                    out.append(r)
            return _FakeResp(out)
        raise AssertionError(self._op)


class _FakeDB:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "portfolios": [
                {"id": "p-1", "owner_id": "gpt-luna"},
                {"id": "p-2", "owner_id": "user-bot-999"},
            ],
            "trades": [
                {
                    "id": "t-1",
                    "portfolio_id": "p-1",
                    "ticker": "SPY",
                    "signal": "BUY",
                    "quantity": 10,
                    "price": 500.0,
                    "realized_pnl": None,
                    "executed_at": "2026-12-14T14:31:00+00:00",
                    "reasoning": "Breakout",
                    "alpaca_order_id": "ord-1",
                    "alpaca_status": "FILLED",
                },
                {
                    "id": "t-2",
                    "portfolio_id": "p-1",
                    "ticker": "SPY",
                    "signal": "SELL",
                    "quantity": 10,
                    "price": 502.0,
                    "realized_pnl": 20.0,
                    "executed_at": "2026-12-14T20:57:00+00:00",
                    "reasoning": "Close",
                    "alpaca_order_id": "ord-2",
                    "alpaca_status": "FILLED",
                },
                {
                    "id": "t-user",
                    "portfolio_id": "p-2",
                    "ticker": "NVDA",
                    "signal": "BUY",
                    "quantity": 1,
                    "price": 140.0,
                    "realized_pnl": None,
                    "executed_at": "2026-12-14T14:32:00+00:00",
                    "reasoning": "User bot",
                },
            ],
            "order_attestations": [
                {
                    "client_order_id": "gpt-6-luna__SPY__BUY__t-1",
                    "trade_id": "t-1",
                    "kind": "trade",
                    "order_id": "ord-1",
                    "symbol": "SPY",
                    "side": "buy",
                    "status": "FILLED",
                    "filled_price": 500.01,
                    "submitted_at": "2026-12-14T14:31:01+00:00",
                },
                {
                    # User-bot recipe receipt with trade_id=None MUST be excluded!
                    "client_order_id": "recipe-user-bot__NVDA__BUY__slot1",
                    "trade_id": None,
                    "kind": "trade",
                    "order_id": "ord-user",
                    "symbol": "NVDA",
                    "side": "buy",
                    "status": "FILLED",
                    "filled_price": 140.0,
                    "submitted_at": "2026-12-14T14:32:01+00:00",
                },
                {
                    "client_order_id": "flatten__SPY__20261214__A__1",
                    "trade_id": None,
                    "kind": "flatten",
                    "order_id": "ord-flat",
                    "symbol": "SPY",
                    "side": "sell",
                    "status": "FILLED",
                    "filled_price": 502.0,
                    "submitted_at": "2026-12-14T20:58:00+00:00",
                },
            ],
            "portfolio_performance": [
                {
                    "portfolio_id": "p-1",
                    "date": "2026-12-14",
                    "total_equity": 10250.0,
                    "cash_balance": 5250.0,
                }
            ],
            "ledger_anchor_batches": [
                {
                    "id": "batch-1",
                    "nonce": 1,
                    "payload_kind": "batch",
                    "status": "confirmed",
                    "prev_batch_root": None,
                    "batch_root": "e" * 64,
                }
            ],
            "daily_ledger_seals": [
                {
                    "id": "seal-genesis",
                    "session_date": "genesis",
                    "seal_kind": "genesis",
                    "merkle_root": "f" * 64,
                    "sealed_at": "2026-12-13T21:00:00+00:00",
                    "ots_status": "CONFIRMED",
                }
            ],
        }

    def table(self, name: str) -> _FakeTable:
        return _FakeTable(self.tables.setdefault(name, []))


class _FakeBase:
    address = "0x" + "33" * 20
    chain_id = 8453

    def __init__(self, start_nonce: int = 2) -> None:
        self.sent: list[bytes] = []
        self._nonce = start_nonce

    async def prepare_calldata(self, calldata: bytes, *, nonce: int | None = None) -> PreparedTx:
        self.sent.append(calldata)
        n = nonce if nonce is not None else self._nonce
        self._nonce = n + 1
        return PreparedTx(
            tx_hash=f"0x{n:064x}",
            nonce=n,
            raw_hex="0x" + calldata.hex(),
            anchor_address=self.address,
            chain_id=self.chain_id,
        )

    async def broadcast_raw(self, raw_hex: str) -> str:
        return f"0x{self._nonce - 1:064x}"

    async def wait_for_confirmed_receipt(self, tx_hash: str, *, nonce: int) -> AnchorReceipt:
        return AnchorReceipt(
            tx_hash=tx_hash,
            nonce=nonce,
            block_number=901_000,
            block_timestamp=datetime(2026, 12, 14, 21, 15, 0, tzinfo=UTC),
            anchor_address=self.address,
        )


class _FakeOts:
    def __init__(self, *, fail_stamp_once: bool = False) -> None:
        self.fail_stamp_once = fail_stamp_once

    async def stamp(self, digest_hex: str) -> bytes:
        if self.fail_stamp_once:
            self.fail_stamp_once = False
            raise RuntimeError("OTS calendar down")
        url = b"https://cal.example.org"
        payload = encode_varuint(len(url)) + url
        frag = (
            bytes([OP_APPEND])
            + encode_varuint(1)
            + b"\x01"
            + bytes([OP_SHA256])
            + b"\x00"
            + ATTESTATION_PENDING
            + encode_varuint(len(payload))
            + payload
        )
        return build_ots_file(digest_hex, [frag])

    async def upgrade(self, ots_bytes: bytes) -> tuple[bytes, int | None]:
        raw_digest, _ = _parse_ots_header(ots_bytes)
        payload = encode_varuint(875_123)
        frag = (
            bytes([OP_APPEND])
            + encode_varuint(1)
            + b"\x02"
            + bytes([OP_SHA256])
            + b"\x00"
            + ATTESTATION_BITCOIN
            + encode_varuint(len(payload))
            + payload
        )
        return build_ots_file(raw_digest.hex(), [frag]), 875_123


@pytest.mark.asyncio
async def test_seal_session_paginates_filters_non_cohort_attestations_and_shares_nonce_chain():
    db = _FakeDB()
    base = _FakeBase(start_nonce=2)
    ots = _FakeOts()

    # page_size=1 forces multi-page pagination across trades, attestations, and performance.
    seal = await seal_session(db, base, ots, session_date="2026-12-14", seal_kind="daily", page_size=1)
    assert seal["prev_seal_root"] == "f" * 64
    assert seal["trade_count"] == 2  # both cohort trades paginated; user-bot excluded
    assert seal["attestation_count"] == 2  # cohort trade + flatten kept; trade_id=None recipe receipt excluded!
    assert seal["portfolio_count"] == 1
    assert seal["ots_status"] == "PENDING_BTC"
    assert base64.b64decode(seal["ots_proof_b64"]).startswith(b"\x00OpenTimestamps")

    # Seal recorded into shared ledger_anchor_batches -> continuous nonce chain with zero gap!
    seal_batch = [b for b in db.tables["ledger_anchor_batches"] if b.get("payload_kind") == "seal"][0]
    assert seal_batch["nonce"] == 2
    assert seal_batch["prev_batch_root"] == "e" * 64
    db.tables["ledger_anchor_batches"].append(
        {
            "id": "batch-3",
            "nonce": 3,
            "payload_kind": "batch",
            "status": "confirmed",
            "prev_batch_root": seal["merkle_root"],
            "batch_root": "9" * 64,
        }
    )
    verify_nonce_chain(db.tables["ledger_anchor_batches"])

    decoded_calldata = decode_batch_calldata(base.sent[0])
    assert decoded_calldata["t"] == "seal"
    assert decoded_calldata["prev"] == "f" * 64
    assert decoded_calldata["root"] == seal["merkle_root"]

    upgraded = await upgrade_pending_seals(db, ots)
    assert upgraded == 1
    stored = [r for r in db.tables["daily_ledger_seals"] if r["session_date"] == "2026-12-14"][0]
    assert stored["ots_status"] == "CONFIRMED"
    assert stored["btc_block_height"] == 875_123


@pytest.mark.asyncio
async def test_ots_outage_persists_unstamped_seal_without_duplicate_base_tx():
    db = _FakeDB()
    base = _FakeBase(start_nonce=2)
    ots = _FakeOts(fail_stamp_once=True)

    seal = await seal_session(db, base, ots, session_date="2026-12-14", seal_kind="daily")
    assert seal["ots_status"] == "UNSTAMPED"
    assert len(base.sent) == 1

    # Upgrade pass stamps the UNSTAMPED seal to PENDING_BTC and then upgrades to CONFIRMED.
    progressed = await upgrade_pending_seals(db, ots)
    assert progressed >= 1
    stored = [r for r in db.tables["daily_ledger_seals"] if r["session_date"] == "2026-12-14"][0]
    assert stored["ots_status"] == "CONFIRMED"
    assert len(base.sent) == 1


@pytest.mark.asyncio
async def test_pending_seal_rebroadcasts_raw_tx_and_skips_unconfirmed_ots():
    db = _FakeDB()
    ots = _FakeOts()
    base = _FakeBase(start_nonce=2)

    class _FailFirstBroadcastBase(_FakeBase):
        def __init__(self) -> None:
            super().__init__(start_nonce=2)
            self.fail_once = True
            self.broadcasts: list[str] = []

        async def get_confirmed_receipt(self, tx_hash: str, *, nonce: int | None = None) -> AnchorReceipt | None:
            return None

        async def broadcast_raw(self, raw_hex: str) -> str:
            self.broadcasts.append(raw_hex)
            if self.fail_once:
                self.fail_once = False
                raise RuntimeError("503 upstream rpc timeout")
            return await super().broadcast_raw(raw_hex)

    flaky_base = _FailFirstBroadcastBase()
    with pytest.raises(RuntimeError, match="503 upstream"):
        await seal_session(db, flaky_base, ots, session_date="2026-12-14", seal_kind="daily")

    # Unconfirmed seal must NOT be stamped by upgrade_pending_seals before Base confirms.
    assert await upgrade_pending_seals(db, ots) == 0
    assert len(flaky_base.broadcasts) == 1

    # Even if late performance/attestation writes change the live table before retry,
    # resuming an in-flight Base tx must confirm the already-signed manifest instead of throwing.
    db.tables["portfolio_performance"].append(
        {"portfolio_id": "p-1", "date": "2026-12-14", "total_equity": 99999.0, "cash_balance": 99999.0}
    )

    # Retry must re-broadcast the persisted raw_tx_hex (no second nonce) and confirm batch row.
    resumed = await seal_session(db, flaky_base, ots, session_date="2026-12-14", seal_kind="daily")
    assert resumed["base_block_number"] is not None
    assert len(flaky_base.broadcasts) == 2
    assert flaky_base.broadcasts[0] == flaky_base.broadcasts[1]
    seal_batch = [b for b in db.tables["ledger_anchor_batches"] if b.get("payload_kind") == "seal"][0]
    assert seal_batch["status"] == "confirmed"
    assert seal_batch["raw_tx_hex"] is None
    assert base is not None


@pytest.mark.asyncio
async def test_unanchored_prepare_failure_draft_does_not_deadlock_retry_when_manifest_changes():
    db = _FakeDB()
    ots = _FakeOts()

    class _FailPrepareOnceBase(_FakeBase):
        def __init__(self) -> None:
            super().__init__(start_nonce=2)
            self.fail_prepare = True

        async def prepare_calldata(self, calldata: bytes) -> PreparedTx:
            if self.fail_prepare:
                self.fail_prepare = False
                raise RuntimeError("Base RPC 503 during prepare")
            return await super().prepare_calldata(calldata)

    flaky_base = _FailPrepareOnceBase()
    with pytest.raises(RuntimeError, match="503 during prepare"):
        await seal_session(db, flaky_base, ots, session_date="2026-12-14", seal_kind="daily")

    # Mutate live performance before retry so recomputed merkle root differs from unanchored draft.
    db.tables["portfolio_performance"].append(
        {"portfolio_id": "p-1", "date": "2026-12-14", "total_equity": 10500.0, "cash_balance": 5500.0}
    )

    sealed = await seal_session(db, flaky_base, ots, session_date="2026-12-14", seal_kind="daily")
    assert sealed["base_block_number"] is not None
    assert sealed["base_tx_hash"] is not None
