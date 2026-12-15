"""Red-Green-Refactor tests for anchoring canonicalization, Merkle trees, and migration parity."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from anchoring.canonical import (
    build_batch_payload,
    build_session_manifest,
    canonical_json,
    compute_content_key,
    compute_item_hash,
    decode_batch_calldata,
    encode_batch_calldata,
    is_anchored_owner,
    merkle_root,
    reasoning_sha256,
)
from core.config import ARCHIVED_PORTFOLIO_OWNER_IDS

MIGRATION = Path(__file__).resolve().parents[3] / "db" / "migrations" / "20261214000000_onchain_ledger_anchors.sql"


def _latest_anchor_owner_migration() -> Path:
    candidates = sorted(
        p for p in MIGRATION.parent.glob("*.sql") if "anchor_archived_owner_ids_begin" in p.read_text(encoding="utf-8")
    )
    assert candidates
    return candidates[-1]


def test_migration_archived_list_matches_config_and_no_fk():
    body = MIGRATION.read_text(encoding="utf-8")
    start = body.index("anchor_archived_owner_ids_begin")
    end = body.index("anchor_archived_owner_ids_end")
    inlined = set(re.findall(r"'([^']+)'", body[start:end]))
    assert inlined == set(ARCHIVED_PORTFOLIO_OWNER_IDS)

    outbox_def = body[body.index("CREATE TABLE IF NOT EXISTS public.ledger_anchor_outbox") :]
    outbox_def = outbox_def[: outbox_def.index(");")]
    assert "REFERENCES" not in outbox_def
    assert "FOREIGN KEY" not in outbox_def
    assert "EXCEPTION WHEN OTHERS THEN" in body
    assert "rtrim(trim(to_char(" in body
    assert "sha256(" in body and "convert_to(" in body
    assert "trg_enqueue_ledger_anchor_amend" in body
    assert "UPDATE public.ledger_anchor_items" in body
    assert "payload_kind" in body and "'seal'" in body


def test_content_key_is_deterministic_and_ignores_trade_uuid():
    row_a = {
        "id": "11111111-1111-1111-1111-111111111111",
        "portfolio_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "ticker": "spy",
        "signal": "buy",
        "quantity": 10,
        "price": 500.25,
        "realized_pnl": None,
        "executed_at": "2026-12-14T14:31:00+00:00",
    }
    row_b = {**row_a, "id": "22222222-2222-2222-2222-222222222222", "ticker": "SPY", "signal": "BUY"}
    assert compute_content_key(row_a) == compute_content_key(row_b)

    row_c = {**row_a, "price": 500.26}
    assert compute_content_key(row_a) != compute_content_key(row_c)


def test_canonical_json_rejects_nan_and_sorts_keys():
    assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    with pytest.raises(ValueError):
        canonical_json({"x": float("nan")})


def test_merkle_root_changes_on_tampering_or_reordering():
    h1 = compute_item_hash({"k": "1"})
    h2 = compute_item_hash({"k": "2"})
    h3 = compute_item_hash({"k": "3"})
    r123 = merkle_root([h1, h2, h3])
    assert len(r123) == 64
    assert merkle_root([h1, h2]) != r123
    assert merkle_root([h2, h1, h3]) != r123
    assert merkle_root([]) == "0" * 64


def test_batch_calldata_roundtrip_and_root_verification():
    items = [
        {
            "kind": "trade",
            "portfolio_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "owner_id": "gpt-6-luna",
            "ticker": "SPY",
            "signal": "BUY",
            "quantity": 10,
            "price": 500.25,
            "realized_pnl": None,
            "executed_at": "2026-12-14T14:31:00Z",
            "reasoning_sha256": reasoning_sha256("Momentum breakout"),
        }
    ]
    payload = build_batch_payload(items=items, prev_batch_root=None)
    raw = encode_batch_calldata(payload)
    decoded = decode_batch_calldata(raw)
    assert decoded["v"] == 1
    assert decoded["t"] == "batch"
    assert decoded["root"] == payload["root"]
    assert decoded["items"][0]["ticker"] == "SPY"
    assert decoded["items"][0]["reasoning_sha256"] == reasoning_sha256("Momentum breakout")


def test_session_manifest_chains_previous_root():
    m1 = build_session_manifest(
        session_date="2026-12-14",
        seal_kind="daily",
        prev_seal_root="a" * 64,
        trades=[{"content_key": "1" * 64, "ticker": "SPY", "signal": "BUY", "quantity": 1, "price": 500.0}],
        attestations=[{"client_order_id": "cid-1", "order_id": "ord-1", "status": "FILLED"}],
        performance=[{"portfolio_id": "p-1", "total_equity": 10100.0, "cash_balance": 5000.0}],
    )
    m2 = build_session_manifest(
        session_date="2026-12-14",
        seal_kind="daily",
        prev_seal_root="b" * 64,
        trades=[{"content_key": "1" * 64, "ticker": "SPY", "signal": "BUY", "quantity": 1, "price": 500.0}],
        attestations=[{"client_order_id": "cid-1", "order_id": "ord-1", "status": "FILLED"}],
        performance=[{"portfolio_id": "p-1", "total_equity": 10100.0, "cash_balance": 5000.0}],
    )
    assert m1["merkle_root"] != m2["merkle_root"]
    assert m1["prev_seal_root"] == "a" * 64


def test_is_anchored_owner_matches_public_cohort():
    assert is_anchored_owner("gpt-luna") is True
    assert is_anchored_owner("claude-haiku") is True
    assert is_anchored_owner("gemini-flash-lite") is True
    assert is_anchored_owner("minimax-flash") is True
    assert is_anchored_owner("sys-daily-spy-gpt-luna") is True
    assert is_anchored_owner("live-spy-trader") is True
    assert is_anchored_owner("gpt-6-luna") is False
    assert is_anchored_owner("test_model") is False
    assert is_anchored_owner("user-bot-12345") is False
    for archived in ARCHIVED_PORTFOLIO_OWNER_IDS:
        assert is_anchored_owner(archived) is False


def test_latest_is_anchored_benchmark_owner_accepts_slot_ids():
    body = _latest_anchor_owner_migration().read_text(encoding="utf-8")
    fn_start = body.index("CREATE OR REPLACE FUNCTION public.is_anchored_benchmark_owner")
    fn_end = body.index("REVOKE ALL ON FUNCTION public.is_anchored_benchmark_owner")
    fn = body[fn_start:fn_end]
    for slot in ("gpt-luna", "claude-haiku", "gemini-flash-lite", "deepseek-flash", "minimax-flash"):
        assert f"'{slot}'" in fn, slot
    for versioned in ("gpt-6-luna", "claude-haiku-5-5", "gemini-3.5-flash-lite", "MiniMax-M3.1-Flash"):
        assert f"'{versioned}'" not in fn, versioned
    start = fn.index("anchor_archived_owner_ids_begin")
    end = fn.index("anchor_archived_owner_ids_end")
    assert set(re.findall(r"'([^']+)'", fn[start:end])) == set(ARCHIVED_PORTFOLIO_OWNER_IDS)
