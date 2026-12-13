#!/usr/bin/env python3
"""Standalone zero-dependency verifier for Benchify's Base + Bitcoin OpenTimestamps ledger.

Run directly with Python 3.10+ stdlib only (no pip install required):
    python3 verify_ledger.py \
        --manifest daily/2026/2026-12-14.json \
        --ots daily/2026/2026-12-14.json.ots \
        --base-tx 0x... \
        --anchor-address 0x... \
        --rpc https://mainnet.base.org
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

OTS_HEADER_MAGIC = b"\x00OpenTimestamps\x00\x00Proof\x00\xbf\x89\xe2\xe8\x84\xe8\x92\x94"
OP_SHA1, OP_RIPEMD160, OP_SHA256 = 0x02, 0x03, 0x08
OP_APPEND, OP_PREPEND, OP_REVERSE, OP_HEXLIFY = 0xF0, 0xF1, 0xF2, 0xF3
TAG_ATTESTATION, TAG_FORK = 0x00, 0xFF
ATTESTATION_PENDING = bytes.fromhex("83dfe30d2ef90c8e")
ATTESTATION_BITCOIN = bytes.fromhex("0588960d73d71901")


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _sha256_item(obj: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(obj).encode("utf-8")).hexdigest()


def _merkle_root(hex_hashes: list[str]) -> str:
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


def verify_manifest_integrity(manifest: dict[str, Any]) -> str:
    """Recompute trades, attestations, performance, and header Merkle roots from manifest JSON."""
    trades = sorted(
        manifest.get("trades") or [],
        key=lambda r: (str(r.get("executed_at") or ""), str(r.get("content_key") or "")),
    )
    atts = sorted(manifest.get("attestations") or [], key=lambda r: str(r.get("client_order_id") or ""))
    perf = sorted(
        manifest.get("performance") or [],
        key=lambda r: (str(r.get("portfolio_id") or ""), str(r.get("date") or "")),
    )

    trades_root = _merkle_root([_sha256_item(t) for t in trades])
    att_root = _merkle_root([_sha256_item(a) for a in atts])
    perf_root = _merkle_root([_sha256_item(p) for p in perf])

    header = {
        "v": manifest.get("v", 1),
        "seal_kind": manifest["seal_kind"],
        "session_date": manifest["session_date"],
        "prev_seal_root": manifest.get("prev_seal_root"),
        "trades_root": trades_root,
        "attestations_root": att_root,
        "performance_root": perf_root,
        "counts": {
            "trades": len(trades),
            "attestations": len(atts),
            "performance": len(perf),
        },
    }
    computed = _sha256_item(header)
    claimed = str(manifest.get("merkle_root") or "")
    if computed != claimed:
        raise ValueError(f"Merkle root mismatch: manifest claims {claimed}, recomputed {computed}")
    return computed


def _decode_varuint(buf: bytes, offset: int) -> tuple[int, int]:
    val, shift = 0, 0
    while offset < len(buf):
        b = buf[offset]
        offset += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, offset
        shift += 7
    raise ValueError("Truncated varuint in .ots file")


def _decode_bytes(buf: bytes, offset: int) -> tuple[bytes, int]:
    length, offset = _decode_varuint(buf, offset)
    end = offset + length
    if end > len(buf):
        raise ValueError("Truncated bytes in .ots file")
    return buf[offset:end], end


def _walk_ots(buf: bytes, offset: int, msg: bytes, btc_out: list[tuple[int, bytes]], pending_out: list[str]) -> int:
    while offset < len(buf):
        tag = buf[offset]
        if tag == TAG_FORK:
            offset = _walk_ots(buf, offset + 1, msg, btc_out, pending_out)
            continue
        if tag == TAG_ATTESTATION:
            offset += 1
            magic = buf[offset : offset + 8]
            offset += 8
            payload, offset = _decode_bytes(buf, offset)
            if magic == ATTESTATION_BITCOIN:
                height, _ = _decode_varuint(payload, 0)
                btc_out.append((height, msg))
            elif magic == ATTESTATION_PENDING:
                url_bytes, _ = _decode_bytes(payload, 0)
                pending_out.append(url_bytes.decode("utf-8"))
            return offset
        offset += 1
        if tag == OP_SHA256:
            msg = hashlib.sha256(msg).digest()
        elif tag == OP_SHA1:
            msg = hashlib.sha1(msg).digest()  # noqa: S324 - OpenTimestamps op
        elif tag == OP_RIPEMD160:
            msg = hashlib.new("ripemd160", msg).digest()
        elif tag == OP_APPEND:
            arg, offset = _decode_bytes(buf, offset)
            msg = msg + arg
        elif tag == OP_PREPEND:
            arg, offset = _decode_bytes(buf, offset)
            msg = arg + msg
        elif tag == OP_REVERSE:
            msg = msg[::-1]
        elif tag == OP_HEXLIFY:
            msg = msg.hex().encode("ascii")
        else:
            raise ValueError(f"Unsupported .ots opcode: 0x{tag:02x}")
    raise ValueError("Unexpected EOF in .ots file")


def verify_ots_bytes(expected_digest_hex: str, ots_bytes: bytes) -> dict[str, Any]:
    """Verify .ots digest match and return Bitcoin block height + merkle root (or pending calendars)."""
    if not ots_bytes.startswith(OTS_HEADER_MAGIC):
        raise ValueError("Invalid .ots magic header")
    offset = len(OTS_HEADER_MAGIC)
    version, offset = _decode_varuint(ots_bytes, offset)
    if version != 1 or ots_bytes[offset] != OP_SHA256:
        raise ValueError("Unsupported .ots version or hash type")
    offset += 1
    digest = ots_bytes[offset : offset + 32]
    if digest.hex() != expected_digest_hex.lower():
        raise ValueError(f"OTS digest mismatch: expected {expected_digest_hex.lower()}, got {digest.hex()}")
    btc: list[tuple[int, bytes]] = []
    pending: list[str] = []
    _walk_ots(ots_bytes, offset + 32, digest, btc, pending)
    if btc:
        height, root_le = min(btc, key=lambda pair: pair[0])
        return {"confirmed": True, "btc_block_height": height, "btc_merkle_root": root_le[::-1].hex()}
    return {"confirmed": False, "btc_block_height": None, "btc_merkle_root": None, "pending_calendars": pending}


def verify_nonce_chain(batches: list[dict[str, Any]]) -> None:
    """Assert gapless EVM nonce sequence and unbroken prev_batch_root hash chain."""
    ordered = sorted(batches, key=lambda b: int(b["nonce"]))
    for idx, batch in enumerate(ordered):
        if idx == 0:
            continue
        prev = ordered[idx - 1]
        if int(batch["nonce"]) != int(prev["nonce"]) + 1:
            raise ValueError(f"Nonce gap detected between {prev['nonce']} and {batch['nonce']}")
        if batch.get("prev_batch_root") != prev.get("batch_root"):
            raise ValueError(
                f"Chain break at nonce {batch['nonce']}: prev_batch_root {batch.get('prev_batch_root')} != {prev.get('batch_root')}"
            )


_HTTP_USER_AGENT = "Benchify-Ledger-Verifier/1.0"


def _default_rpc_call(rpc_url: str) -> Callable[[str, list[Any]], Any]:
    def _call(method: str, params: list[Any]) -> Any:
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode("utf-8")
        req = urllib.request.Request(
            rpc_url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": _HTTP_USER_AGENT},
        )  # noqa: S310
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("error"):
            raise RuntimeError(f"RPC error: {data['error']}")
        return data.get("result")

    return _call


def _default_btc_merkle_fetcher(height: int) -> str:
    hash_req = urllib.request.Request(
        f"https://blockstream.info/api/block-height/{height}",
        headers={"User-Agent": _HTTP_USER_AGENT},
    )  # noqa: S310
    with urllib.request.urlopen(hash_req, timeout=20) as r1:  # noqa: S310
        block_hash = r1.read().decode("utf-8").strip()
    header_req = urllib.request.Request(
        f"https://blockstream.info/api/block/{block_hash}",
        headers={"User-Agent": _HTTP_USER_AGENT},
    )  # noqa: S310
    with urllib.request.urlopen(header_req, timeout=20) as r2:  # noqa: S310
        block = json.loads(r2.read().decode("utf-8"))
    return str(block["merkle_root"])


def verify_session_bundle(
    *,
    manifest_path: Path,
    ots_path: Path | None = None,
    base_tx_hash: str | None = None,
    anchor_address: str | None = None,
    rpc_url: str = "https://mainnet.base.org",
    rpc_call: Callable[[str, list[Any]], Any] | None = None,
    btc_merkle_fetcher: Callable[[int], str] | None = None,
) -> dict[str, Any]:
    """Run end-to-end verification of a Benchify session manifest against Base and Bitcoin OTS."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    computed_root = verify_manifest_integrity(manifest)
    report: dict[str, Any] = {
        "ok": True,
        "session_date": manifest["session_date"],
        "merkle_root": computed_root,
        "base_nonce": None,
        "btc_block_height": None,
    }

    if base_tx_hash:
        call = rpc_call or _default_rpc_call(rpc_url)
        tx = call("eth_getTransactionByHash", [base_tx_hash])
        if not tx:
            raise ValueError(f"Base transaction not found: {base_tx_hash}")
        tx_from = str(tx.get("from") or "").lower()
        tx_to = str(tx.get("to") or "").lower()
        if tx_from != tx_to:
            raise ValueError(f"Expected 0-value self-transfer, got from={tx_from} to={tx_to}")
        if anchor_address and tx_from != anchor_address.lower():
            raise ValueError(f"Anchor address mismatch: expected {anchor_address.lower()}, got {tx_from}")
        raw_input = str(tx.get("input") or "")
        decoded = json.loads(bytes.fromhex(raw_input[2:] if raw_input.startswith("0x") else raw_input).decode("utf-8"))
        if decoded.get("root") != computed_root:
            raise ValueError(f"Base tx root {decoded.get('root')} != manifest merkle_root {computed_root}")
        if decoded.get("prev") != manifest.get("prev_seal_root"):
            raise ValueError("Base tx prev root does not match manifest prev_seal_root")
        report["base_nonce"] = int(tx["nonce"], 16)

    if ots_path is not None:
        if not ots_path.is_file():
            raise FileNotFoundError(f"OTS proof file not found: {ots_path}")
        ots_info = verify_ots_bytes(computed_root, ots_path.read_bytes())
        report["ots_confirmed"] = ots_info["confirmed"]
        report["btc_block_height"] = ots_info["btc_block_height"]
        if btc_merkle_fetcher is not None:
            if not ots_info["confirmed"]:
                raise ValueError("OTS proof is pending Bitcoin confirmation; cannot verify against Bitcoin header")
            chain_root = btc_merkle_fetcher(int(ots_info["btc_block_height"]))
            if chain_root.lower() != str(ots_info["btc_merkle_root"]).lower():
                raise ValueError(
                    f"Bitcoin block {ots_info['btc_block_height']} merkle root mismatch: "
                    f"chain={chain_root} ots={ots_info['btc_merkle_root']}"
                )
    elif btc_merkle_fetcher is not None:
        raise ValueError("--check-btc requires --ots <proof_file>")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Benchify Base + Bitcoin OTS trade ledger proofs.")
    parser.add_argument("--manifest", type=Path, help="Path to session or genesis JSON manifest")
    parser.add_argument("--ots", type=Path, help="Path to matching .ots OpenTimestamps proof")
    parser.add_argument("--base-tx", help="Base transaction hash carrying the seal calldata")
    parser.add_argument("--anchor-address", help="Expected Benchify Base EOA wallet address")
    parser.add_argument("--rpc", default="https://mainnet.base.org", help="Base JSON-RPC URL")
    parser.add_argument(
        "--check-btc", action="store_true", help="Cross-check confirmed OTS merkle root against Blockstream API"
    )
    parser.add_argument("--batches", type=Path, help="Optional JSON list of Base batches to verify gapless nonce chain")
    args = parser.parse_args()

    try:
        if args.batches:
            batches = json.loads(args.batches.read_text(encoding="utf-8"))
            verify_nonce_chain(batches)
            print(f"OK: verified gapless Base nonce chain ({len(batches)} batches)")
        if args.manifest:
            report = verify_session_bundle(
                manifest_path=args.manifest,
                ots_path=args.ots,
                base_tx_hash=args.base_tx,
                anchor_address=args.anchor_address,
                rpc_url=args.rpc,
                btc_merkle_fetcher=_default_btc_merkle_fetcher if args.check_btc else None,
            )
            print(json.dumps(report, indent=2))
        return 0
    except Exception as exc:
        print(f"VERIFICATION FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
