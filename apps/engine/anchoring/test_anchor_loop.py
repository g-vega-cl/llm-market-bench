"""Hermetic tests for anchor_loop: batching, write-before-broadcast reconciliation, lag alerts, and void hook."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from anchoring.anchor_loop import drain_outbox_once
from anchoring.base_client import AnchorReceipt, PreparedTx
from anchoring.canonical import compute_content_key, decode_batch_calldata
from anchoring.void_hook import enqueue_void_anchors


class _FakeResponse:
    def __init__(self, data: Any) -> None:
        self.data = data


class _FakeQuery:
    def __init__(self, db: _FakeSB, table: str) -> None:
        self._db = db
        self._table = table
        self._op = "select"
        self._payload: Any = None
        self._filters: list[tuple[str, str, Any]] = []
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None

    def select(self, *_args: Any, **_kwargs: Any) -> _FakeQuery:
        self._op = "select"
        return self

    def insert(self, payload: Any) -> _FakeQuery:
        self._op = "insert"
        self._payload = payload
        return self

    def upsert(self, payload: Any, **_kwargs: Any) -> _FakeQuery:
        self._op = "upsert"
        self._payload = payload
        return self

    def update(self, payload: dict[str, Any]) -> _FakeQuery:
        self._op = "update"
        self._payload = payload
        return self

    def eq(self, col: str, val: Any) -> _FakeQuery:
        self._filters.append(("eq", col, val))
        return self

    def in_(self, col: str, vals: list[Any]) -> _FakeQuery:
        self._filters.append(("in", col, set(vals)))
        return self

    def order(self, col: str, desc: bool = False) -> _FakeQuery:
        self._order = (col, desc)
        return self

    def limit(self, n: int) -> _FakeQuery:
        self._limit = n
        return self

    def _matches(self, row: dict[str, Any]) -> bool:
        for op, col, val in self._filters:
            if op == "eq" and row.get(col) != val:
                return False
            if op == "in" and row.get(col) not in val:
                return False
        return True

    def execute(self) -> _FakeResponse:
        rows = self._db.tables.setdefault(self._table, [])
        if self._op == "select":
            matched = [r for r in rows if self._matches(r)]
            if self._order:
                col, desc = self._order
                matched.sort(key=lambda r: (r.get(col) is None, r.get(col)), reverse=desc)
            if self._limit is not None:
                matched = matched[: self._limit]
            return _FakeResponse(matched)
        if self._op in {"insert", "upsert"}:
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for idx, item in enumerate(items):
                rec = dict(item)
                rec.setdefault("id", f"{self._table}-{len(rows) + idx + 1}")
                rows.append(rec)
                inserted.append(rec)
            return _FakeResponse(inserted)
        if self._op == "update":
            updated = []
            for row in rows:
                if self._matches(row):
                    row.update(self._payload)
                    updated.append(row)
            return _FakeResponse(updated)
        raise AssertionError(f"Unsupported op {self._op}")


class _FakeSB:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "ledger_anchor_outbox": [],
            "ledger_anchor_batches": [],
            "ledger_anchor_items": [],
        }

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self, name)

    def rpc(self, name: str, params: dict[str, Any]) -> Any:
        assert name == "claim_ledger_anchor_outbox"
        limit = int(params.get("p_limit", 50))
        pending = [r for r in self.tables["ledger_anchor_outbox"] if r["status"] == "pending"][:limit]
        for row in pending:
            row["status"] = "anchoring"
            row["attempts"] = row.get("attempts", 0) + 1
        return type("_Rpc", (), {"execute": lambda _self: _FakeResponse(pending)})()


class _FakeBaseClient:
    def __init__(
        self,
        *,
        block_ts: datetime,
        fail_prepare: bool = False,
        fail_confirm_once: bool = False,
        balance_eth: float = 0.01,
    ) -> None:
        self.address = "0x" + "22" * 20
        self.chain_id = 8453
        self.block_ts = block_ts
        self.fail_prepare = fail_prepare
        self.fail_confirm_once = fail_confirm_once
        self.balance_eth = balance_eth
        self.sent_calldata: list[bytes] = []
        self.prepare_calls = 0
        self.broadcast_calls = 0
        self._next_nonce = 1

    async def prepare_calldata(self, calldata: bytes, *, nonce: int | None = None) -> PreparedTx:
        if self.fail_prepare:
            raise RuntimeError("RPC 503")
        self.prepare_calls += 1
        self.sent_calldata.append(calldata)
        assigned = nonce if nonce is not None else self._next_nonce
        self._next_nonce = assigned + 1
        return PreparedTx(
            tx_hash=f"0x{assigned:064x}",
            nonce=assigned,
            raw_hex="0x" + calldata.hex(),
            anchor_address=self.address,
            chain_id=self.chain_id,
        )

    async def broadcast_raw(self, raw_hex: str) -> str:
        self.broadcast_calls += 1
        return f"0x{self._next_nonce - 1:064x}"

    async def get_confirmed_receipt(self, tx_hash: str, *, nonce: int) -> AnchorReceipt | None:
        return AnchorReceipt(
            tx_hash=tx_hash,
            nonce=nonce,
            block_number=900_001,
            block_timestamp=self.block_ts,
            anchor_address=self.address,
        )

    async def wait_for_confirmed_receipt(self, tx_hash: str, *, nonce: int) -> AnchorReceipt:
        if self.fail_confirm_once:
            self.fail_confirm_once = False
            raise TimeoutError("receipt poll timeout")
        return AnchorReceipt(
            tx_hash=tx_hash,
            nonce=nonce,
            block_number=900_001,
            block_timestamp=self.block_ts,
            anchor_address=self.address,
        )

    async def get_balance_eth(self) -> float:
        return self.balance_eth


def _sample_outbox_row(executed_at: datetime) -> dict[str, Any]:
    row = {
        "id": "outbox-1",
        "trade_id": "trade-1",
        "portfolio_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "owner_id": "gpt-6-luna",
        "kind": "trade",
        "ticker": "SPY",
        "signal": "BUY",
        "quantity": 10,
        "price": 500.5,
        "realized_pnl": None,
        "executed_at": executed_at.isoformat(),
        "reasoning_sha256": "a" * 64,
        "status": "pending",
        "attempts": 0,
    }
    row["content_key"] = compute_content_key(row)
    return row


@pytest.mark.asyncio
async def test_drain_outbox_anchors_live_and_marks_delayed_when_lag_gt_60s():
    sb = _FakeSB()
    t0 = datetime(2026, 12, 14, 14, 31, 0, tzinfo=UTC)
    sb.tables["ledger_anchor_outbox"].append(_sample_outbox_row(t0))

    base = _FakeBaseClient(block_ts=t0 + timedelta(seconds=135), balance_eth=0.0005)
    alerts: list[str] = []

    result = await drain_outbox_once(sb, base, alert_fn=alerts.append, low_eth_threshold=0.002)
    assert result["anchored"] == 1
    assert len(sb.tables["ledger_anchor_batches"]) == 1
    assert sb.tables["ledger_anchor_batches"][0]["status"] == "confirmed"
    assert len(sb.tables["ledger_anchor_items"]) == 1

    item = sb.tables["ledger_anchor_items"][0]
    assert item["anchor_lag_seconds"] == 135
    assert item["is_delayed"] is True
    assert sb.tables["ledger_anchor_outbox"][0]["status"] == "anchored"

    decoded = decode_batch_calldata(base.sent_calldata[0])
    assert decoded["items"][0]["ticker"] == "SPY"
    assert decoded["items"][0]["price"] == 500.5
    assert len(alerts) == 2


@pytest.mark.asyncio
async def test_drain_outbox_retries_indefinitely_on_pre_broadcast_rpc_error():
    sb = _FakeSB()
    t0 = datetime(2026, 12, 14, 14, 31, 0, tzinfo=UTC)
    sb.tables["ledger_anchor_outbox"].append(_sample_outbox_row(t0))
    base = _FakeBaseClient(block_ts=t0 + timedelta(seconds=10), fail_prepare=True)

    result = await drain_outbox_once(sb, base)
    assert result["anchored"] == 0
    assert result["error"] is not None
    assert sb.tables["ledger_anchor_outbox"][0]["status"] == "pending"
    assert "RPC 503" in str(sb.tables["ledger_anchor_outbox"][0]["last_error"])


@pytest.mark.asyncio
async def test_write_before_broadcast_reconciles_inflight_tx_without_duplicate_nonce():
    sb = _FakeSB()
    t0 = datetime(2026, 12, 14, 14, 31, 0, tzinfo=UTC)
    sb.tables["ledger_anchor_outbox"].append(_sample_outbox_row(t0))
    base = _FakeBaseClient(block_ts=t0 + timedelta(seconds=12), fail_confirm_once=True)

    # First tick broadcasts nonce=1, persists 'broadcasting' intent, then times out polling receipt.
    first = await drain_outbox_once(sb, base)
    assert first["anchored"] == 0
    assert sb.tables["ledger_anchor_batches"][0]["status"] == "broadcasting"
    assert sb.tables["ledger_anchor_batches"][0]["nonce"] == 1
    assert sb.tables["ledger_anchor_outbox"][0]["status"] == "anchoring"

    # Second tick reconciles the exact same nonce=1 without preparing or broadcasting a second tx.
    second = await drain_outbox_once(sb, base)
    assert second["reconciled"] == 1
    assert base.prepare_calls == 1
    assert base.broadcast_calls == 1
    assert len(sb.tables["ledger_anchor_batches"]) == 1
    assert sb.tables["ledger_anchor_batches"][0]["status"] == "confirmed"
    assert sb.tables["ledger_anchor_outbox"][0]["status"] == "anchored"


def test_enqueue_void_anchors_writes_explicit_void_outbox_row():
    sb = _FakeSB()
    legs = [
        {
            "id": "trade-void-1",
            "ticker": "AAPL",
            "signal": "BUY",
            "quantity": 5,
            "price": 210.0,
            "executed_at": "2026-11-26T14:35:00+00:00",
        }
    ]
    count = enqueue_void_anchors(
        sb,
        owner_id="sys-picks-gpt-6-luna",
        portfolio_id="bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        legs=legs,
        reason="Holiday phantom leg voided",
    )
    assert count == 1
    row = sb.tables["ledger_anchor_outbox"][0]
    assert row["kind"] == "void"
    assert row["ref_content_key"] == row["content_key"]
    assert row["reason"] == "Holiday phantom leg voided"
