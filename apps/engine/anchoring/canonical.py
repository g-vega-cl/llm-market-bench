"""Deterministic canonicalization, economic content keys, Merkle roots, and calldata codecs."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from core.config import ARCHIVED_PORTFOLIO_OWNER_IDS

ACTIVE_LLM_ANCHOR_OWNERS = frozenset(
    {
        "gpt-luna",
        "claude-haiku",
        "gemini-flash-lite",
        "deepseek-flash",
        "minimax-flash",
        "live-spy-trader",
        "live-btc-trader",
        "live-btc-jev",
    }
)
CALLDATA_VERSION = 1


def is_anchored_owner(owner_id: str | None) -> bool:
    """Return True iff owner_id belongs to the public benchmark cohort."""
    if not owner_id:
        return False
    owner = owner_id.strip()
    if not owner or owner == "test_model" or owner in ARCHIVED_PORTFOLIO_OWNER_IDS:
        return False
    lower = owner.lower()
    return owner in ACTIVE_LLM_ANCHOR_OWNERS or lower.startswith("sys-") or lower.startswith("sys_")


def canonical_json(obj: Any) -> str:
    """Serialize obj into deterministic, NaN-free compact UTF-8 JSON."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256_hex(data: bytes | str) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def reasoning_sha256(reasoning: str | None) -> str | None:
    """SHA-256 hex digest of non-empty trade reasoning text, or None."""
    if reasoning is None or not reasoning.strip():
        return None
    return sha256_hex(reasoning)


def _fmt_num(val: Any) -> str:
    if val is None:
        return "NULL"
    d = Decimal(str(val)).quantize(Decimal("0.00000001")).normalize()
    text = format(d, "f")
    return "0" if text in {"-0", ""} else text


def _fmt_utc_ts(val: Any) -> str:
    if isinstance(val, datetime):
        dt = val.astimezone(UTC) if val.tzinfo else val.replace(tzinfo=UTC)
    else:
        raw = str(val).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw).astimezone(UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def compute_content_key(row: dict[str, Any]) -> str:
    """Compute economic content key matching the Postgres trigger in 20261214000000."""
    signal = str(row.get("signal") or "").upper()
    pnl = row.get("realized_pnl") if signal in {"SELL", "COVER"} else None
    joined = "|".join(
        [
            str(row.get("portfolio_id") or ""),
            str(row.get("ticker") or "").upper(),
            signal,
            _fmt_utc_ts(row["executed_at"]),
            _fmt_num(row.get("quantity")),
            _fmt_num(row.get("price")),
            _fmt_num(pnl),
        ]
    )
    return sha256_hex(joined)


def compute_item_hash(item: dict[str, Any]) -> str:
    return sha256_hex(canonical_json(item))


def merkle_root(hex_hashes: list[str]) -> str:
    """Compute binary SHA-256 Merkle root over ordered 64-char hex leaf hashes."""
    if not hex_hashes:
        return "0" * 64
    layer = [bytes.fromhex(h) for h in hex_hashes]
    while len(layer) > 1:
        nxt: list[bytes] = []
        for idx in range(0, len(layer), 2):
            left = layer[idx]
            right = layer[idx + 1] if idx + 1 < len(layer) else left
            nxt.append(hashlib.sha256(left + right).digest())
        layer = nxt
    return layer[0].hex()


def normalize_calldata_item(row: dict[str, Any]) -> dict[str, Any]:
    """Build compact human-readable record for Base UTF-8 JSON calldata."""
    kind = str(row.get("kind") or "trade").lower()
    signal = str(row.get("signal") or "").upper()
    pnl = row.get("realized_pnl") if signal in {"SELL", "COVER"} else None
    item: dict[str, Any] = {
        "kind": kind,
        "portfolio_id": str(row["portfolio_id"]),
        "owner_id": str(row["owner_id"]),
        "ticker": str(row["ticker"]).upper(),
        "signal": signal,
        "quantity": float(row["quantity"]),
        "price": float(row["price"]),
        "realized_pnl": float(pnl) if pnl is not None else None,
        "executed_at": _fmt_utc_ts(row["executed_at"]),
        "reasoning_sha256": row.get("reasoning_sha256"),
    }
    if row.get("ref_content_key"):
        item["ref_content_key"] = str(row["ref_content_key"])
    if row.get("reason"):
        item["reason"] = str(row["reason"])[:200]
    item["content_key"] = str(row.get("content_key") or compute_content_key(item))
    return item


def build_batch_payload(
    *,
    items: list[dict[str, Any]],
    prev_batch_root: str | None,
) -> dict[str, Any]:
    normalized = [normalize_calldata_item(row) for row in items]
    leaf_hashes = [compute_item_hash(item) for item in normalized]
    root = merkle_root(leaf_hashes)
    return {
        "v": CALLDATA_VERSION,
        "t": "batch",
        "prev": prev_batch_root,
        "root": root,
        "items": normalized,
    }


def build_seal_calldata_payload(
    *,
    session_date: str,
    seal_kind: str,
    prev_seal_root: str | None,
    seal_merkle_root: str,
    trade_count: int,
    attestation_count: int,
    portfolio_count: int,
) -> dict[str, Any]:
    return {
        "v": CALLDATA_VERSION,
        "t": "seal",
        "kind": seal_kind,
        "session_date": session_date,
        "prev": prev_seal_root,
        "root": seal_merkle_root,
        "counts": {
            "trades": int(trade_count),
            "attestations": int(attestation_count),
            "portfolios": int(portfolio_count),
        },
    }


def encode_batch_calldata(payload: dict[str, Any]) -> bytes:
    return canonical_json(payload).encode("utf-8")


def decode_batch_calldata(raw: bytes | str) -> dict[str, Any]:
    if isinstance(raw, str):
        raw_bytes = bytes.fromhex(raw[2:] if raw.startswith("0x") else raw) if raw.startswith("0x") else raw.encode()
    else:
        raw_bytes = raw
    parsed = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(parsed, dict) or parsed.get("v") != CALLDATA_VERSION:
        raise ValueError("Unsupported or malformed Benchify anchor calldata")
    return parsed


def build_session_manifest(
    *,
    session_date: str,
    seal_kind: str,
    prev_seal_root: str | None,
    trades: list[dict[str, Any]],
    attestations: list[dict[str, Any]],
    performance: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build deterministic daily or genesis manifest chained to prev_seal_root."""
    sorted_trades = sorted(trades, key=lambda r: (str(r.get("executed_at") or ""), str(r.get("content_key") or "")))
    sorted_att = sorted(attestations, key=lambda r: str(r.get("client_order_id") or ""))
    sorted_perf = sorted(performance, key=lambda r: (str(r.get("portfolio_id") or ""), str(r.get("date") or "")))

    trades_root = merkle_root([compute_item_hash(t) for t in sorted_trades])
    att_root = merkle_root([compute_item_hash(a) for a in sorted_att])
    perf_root = merkle_root([compute_item_hash(p) for p in sorted_perf])

    header = {
        "v": CALLDATA_VERSION,
        "seal_kind": seal_kind,
        "session_date": session_date,
        "prev_seal_root": prev_seal_root,
        "trades_root": trades_root,
        "attestations_root": att_root,
        "performance_root": perf_root,
        "counts": {
            "trades": len(sorted_trades),
            "attestations": len(sorted_att),
            "performance": len(sorted_perf),
        },
    }
    seal_root = compute_item_hash(header)
    return {
        **header,
        "merkle_root": seal_root,
        "trades": sorted_trades,
        "attestations": sorted_att,
        "performance": sorted_perf,
    }
