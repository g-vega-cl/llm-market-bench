"""Hermetic tests for standalone verify_ledger.py and export_ledger_branch.py."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from anchoring.canonical import (
    build_seal_calldata_payload,
    build_session_manifest,
    encode_batch_calldata,
)
from anchoring.ots_client import (
    ATTESTATION_BITCOIN,
    ATTESTATION_PENDING,
    OP_APPEND,
    OP_SHA256,
    build_ots_file,
    encode_varuint,
)
from scripts.export_ledger_branch import export_seals_to_dir, push_seals_to_branch
from scripts.verify_ledger import (
    verify_manifest_integrity,
    verify_nonce_chain,
    verify_ots_bytes,
    verify_session_bundle,
)


def _confirmed_ots(digest_hex: str, height: int = 875_000) -> tuple[bytes, str]:
    salt = b"\x09\x08\x07"
    digest_bytes = bytes.fromhex(digest_hex)
    expected_root_le = hashlib.sha256(digest_bytes + salt).digest()
    payload = encode_varuint(height)
    frag = (
        bytes([OP_APPEND])
        + encode_varuint(len(salt))
        + salt
        + bytes([OP_SHA256])
        + b"\x00"
        + ATTESTATION_BITCOIN
        + encode_varuint(len(payload))
        + payload
    )
    return build_ots_file(digest_hex, [frag]), expected_root_le[::-1].hex()


def test_verify_session_bundle_passes_and_catches_tampering(tmp_path: Path):
    manifest = build_session_manifest(
        session_date="2026-12-14",
        seal_kind="daily",
        prev_seal_root="a" * 64,
        trades=[
            {
                "content_key": "1" * 64,
                "portfolio_id": "p-1",
                "ticker": "SPY",
                "signal": "BUY",
                "quantity": 10.0,
                "price": 500.25,
                "executed_at": "2026-12-14T14:31:00Z",
            }
        ],
        attestations=[{"client_order_id": "cid-1", "status": "FILLED"}],
        performance=[{"portfolio_id": "p-1", "date": "2026-12-14", "total_equity": 10100.0}],
    )
    ots_bytes, expected_btc_merkle = _confirmed_ots(manifest["merkle_root"], 875_000)
    calldata = encode_batch_calldata(
        build_seal_calldata_payload(
            session_date="2026-12-14",
            seal_kind="daily",
            prev_seal_root="a" * 64,
            seal_merkle_root=manifest["merkle_root"],
            trade_count=1,
            attestation_count=1,
            portfolio_count=1,
        )
    )
    anchor_addr = "0x" + "44" * 20

    def fake_rpc(_method: str, _params: list[Any]) -> dict[str, Any]:
        return {
            "from": anchor_addr,
            "to": anchor_addr,
            "nonce": hex(5),
            "input": "0x" + calldata.hex(),
        }

    def fake_btc_root(height: int) -> str:
        assert height == 875_000
        return expected_btc_merkle

    manifest_file = tmp_path / "2026-12-14.json"
    ots_file = tmp_path / "2026-12-14.json.ots"
    manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
    ots_file.write_bytes(ots_bytes)

    report = verify_session_bundle(
        manifest_path=manifest_file,
        ots_path=ots_file,
        base_tx_hash="0x" + "ab" * 32,
        anchor_address=anchor_addr,
        rpc_call=fake_rpc,
        btc_merkle_fetcher=fake_btc_root,
    )
    assert report["ok"] is True
    assert report["btc_block_height"] == 875_000
    assert report["base_nonce"] == 5

    # Tamper trade price -> must fail!
    tampered = json.loads(json.dumps(manifest))
    tampered["trades"][0]["price"] = 499.0
    with pytest.raises(ValueError, match="Merkle root mismatch"):
        verify_manifest_integrity(tampered)

    # Wrong OTS digest -> must fail!
    with pytest.raises(ValueError, match="digest mismatch"):
        verify_ots_bytes("0" * 64, ots_bytes)

    # Missing --ots file MUST fail closed, never skip!
    with pytest.raises(FileNotFoundError, match="OTS proof file not found"):
        verify_session_bundle(
            manifest_path=manifest_file,
            ots_path=tmp_path / "does-not-exist.ots",
        )

    # Pending OTS with --check-btc MUST fail closed!
    cal_url = b"https://cal.example.org"
    pending_payload = encode_varuint(len(cal_url)) + cal_url
    pending_frag = (
        bytes([OP_APPEND])
        + encode_varuint(1)
        + b"\x01"
        + bytes([OP_SHA256])
        + b"\x00"
        + ATTESTATION_PENDING
        + encode_varuint(len(pending_payload))
        + pending_payload
    )
    pending_ots_file = tmp_path / "pending.ots"
    pending_ots_file.write_bytes(build_ots_file(manifest["merkle_root"], [pending_frag]))
    with pytest.raises(ValueError, match="pending Bitcoin confirmation"):
        verify_session_bundle(
            manifest_path=manifest_file,
            ots_path=pending_ots_file,
            btc_merkle_fetcher=fake_btc_root,
        )


def test_verify_nonce_chain_detects_gap_and_prev_root_break():
    good = [
        {"nonce": 0, "prev_batch_root": None, "batch_root": "a" * 64},
        {"nonce": 1, "prev_batch_root": "a" * 64, "batch_root": "b" * 64},
        {"nonce": 2, "prev_batch_root": "b" * 64, "batch_root": "c" * 64},
    ]
    verify_nonce_chain(good)

    gapped = [good[0], {**good[2], "prev_batch_root": "a" * 64}]
    with pytest.raises(ValueError, match="Nonce gap"):
        verify_nonce_chain(gapped)

    broken_prev = [good[0], {**good[1], "prev_batch_root": "z" * 64}]
    with pytest.raises(ValueError, match="Chain break"):
        verify_nonce_chain(broken_prev)


def test_export_seals_to_dir_writes_genesis_daily_readme_and_verifier(tmp_path: Path):
    ots_raw, _ = _confirmed_ots("a" * 64, 875_000)
    seals = [
        {
            "session_date": "genesis",
            "seal_kind": "genesis",
            "merkle_root": "a" * 64,
            "base_tx_hash": "0x" + "11" * 32,
            "anchor_address": "0x" + "44" * 20,
            "ots_status": "CONFIRMED",
            "ots_proof_b64": base64.b64encode(ots_raw).decode("ascii"),
            "btc_block_height": 875_000,
            "manifest_json": {"session_date": "genesis", "merkle_root": "a" * 64},
        },
        {
            "session_date": "2026-12-14",
            "seal_kind": "daily",
            "merkle_root": "b" * 64,
            "base_tx_hash": "0x" + "22" * 32,
            "anchor_address": "0x" + "44" * 20,
            "ots_status": "PENDING_BTC",
            "ots_proof_b64": base64.b64encode(ots_raw).decode("ascii"),
            "manifest_json": {"session_date": "2026-12-14", "merkle_root": "b" * 64},
        },
    ]
    written = export_seals_to_dir(seals, tmp_path)
    assert (tmp_path / "README.md").is_file()
    assert (tmp_path / "verify_ledger.py").is_file()
    assert (tmp_path / "genesis.json").is_file()
    assert (tmp_path / "genesis.json.ots").is_file()
    assert (tmp_path / "daily" / "2026" / "2026-12-14.json").is_file()
    assert (tmp_path / "daily" / "2026" / "2026-12-14.json.ots").is_file()
    assert len(written) >= 6


def test_push_seals_to_branch_creates_and_updates_orphan_ledger_branch(tmp_path: Path, monkeypatch):
    import os
    import subprocess

    import scripts.export_ledger_branch as mod

    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    clean_env.update(
        {
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        }
    )
    for var in list(os.environ):
        if var.startswith("GIT_"):
            monkeypatch.delenv(var, raising=False)
    for k, v in clean_env.items():
        if k.startswith("GIT_"):
            monkeypatch.setenv(k, v)

    origin = tmp_path / "origin.git"
    work = tmp_path / "work"
    subprocess.run(["git", "init", "--bare", str(origin)], check=True, capture_output=True, env=clean_env)
    subprocess.run(["git", "clone", str(origin), str(work)], check=True, capture_output=True, env=clean_env)
    (work / "README.md").write_text("main\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "add", "README.md"], check=True, env=clean_env)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "init"], check=True, capture_output=True, env=clean_env)
    subprocess.run(
        ["git", "-C", str(work), "push", "origin", "HEAD:main"], check=True, capture_output=True, env=clean_env
    )

    monkeypatch.setattr(mod, "REPO_ROOT", work)
    ots_raw, _ = _confirmed_ots("a" * 64, 875_000)
    seals = [
        {
            "session_date": "genesis",
            "seal_kind": "genesis",
            "merkle_root": "a" * 64,
            "base_tx_hash": "0x" + "11" * 32,
            "anchor_address": "0x" + "44" * 20,
            "ots_status": "CONFIRMED",
            "ots_proof_b64": base64.b64encode(ots_raw).decode("ascii"),
            "btc_block_height": 875_000,
            "manifest_json": {"session_date": "genesis", "merkle_root": "a" * 64},
        }
    ]
    sha1 = push_seals_to_branch(seals, remote="origin", branch="ledger")
    assert sha1 is not None

    # Second run with identical seals is a no-op.
    assert push_seals_to_branch(seals, remote="origin", branch="ledger") is None

    # Verify main history was untouched and ledger branch contains genesis.json.
    files = subprocess.run(
        ["git", "--git-dir", str(origin), "ls-tree", "--name-only", "ledger"],
        check=True,
        text=True,
        capture_output=True,
        env=clean_env,
    ).stdout.splitlines()
    assert "genesis.json" in files
    assert "verify_ledger.py" in files


def test_default_rpc_call_sends_explicit_user_agent(monkeypatch):
    import io
    import urllib.request

    from scripts.verify_ledger import _default_rpc_call

    captured_headers: dict[str, str] = {}

    def fake_urlopen(req, timeout=20):  # noqa: ARG001
        captured_headers.update({k.lower(): v for k, v in req.header_items()})
        return io.BytesIO(b'{"jsonrpc":"2.0","id":1,"result":{"nonce":"0x0"}}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    res = _default_rpc_call("https://mainnet.base.org")("eth_getTransactionByHash", ["0x00"])
    assert res == {"nonce": "0x0"}
    assert captured_headers.get("user-agent", "").startswith("Benchify-Ledger-Verifier")
