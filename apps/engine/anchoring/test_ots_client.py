"""Hermetic tests for pure-Python OpenTimestamps .ots stamping, upgrading, and verification."""

from __future__ import annotations

import hashlib

import httpx
import pytest

from anchoring.ots_client import (
    ATTESTATION_BITCOIN,
    ATTESTATION_PENDING,
    OP_APPEND,
    OP_SHA256,
    OTS_HEADER_MAGIC,
    OpenTimestampsClient,
    build_ots_file,
    encode_varuint,
    verify_ots_proof,
)


def _calendar_pending_fragment(url: str, salt: bytes) -> bytes:
    """Build a realistic calendar fragment: append(salt) -> sha256 -> PendingAttestation(url)."""
    url_bytes = url.encode("utf-8")
    payload = encode_varuint(len(url_bytes)) + url_bytes
    return (
        bytes([OP_APPEND])
        + encode_varuint(len(salt))
        + salt
        + bytes([OP_SHA256])
        + b"\x00"
        + ATTESTATION_PENDING
        + encode_varuint(len(payload))
        + payload
    )


def _calendar_bitcoin_upgrade_fragment(block_height: int, extra_salt: bytes) -> bytes:
    """Upgrade continuation from pending commitment -> append(extra) -> sha256 -> BitcoinAttestation(height)."""
    payload = encode_varuint(block_height)
    return (
        bytes([OP_APPEND])
        + encode_varuint(len(extra_salt))
        + extra_salt
        + bytes([OP_SHA256])
        + b"\x00"
        + ATTESTATION_BITCOIN
        + encode_varuint(len(payload))
        + payload
    )


@pytest.mark.asyncio
async def test_stamp_and_upgrade_to_bitcoin_attestation_and_verify():
    digest_bytes = hashlib.sha256(b"benchify-session-2026-12-14").digest()
    digest_hex = digest_bytes.hex()
    cal_url = "https://cal.example.org"
    salt1 = b"\x01\x02\x03\x04"
    salt2 = b"\xaa\xbb\xcc\xdd"
    pending_commitment = hashlib.sha256(digest_bytes + salt1).digest()
    expected_btc_merkle_root = hashlib.sha256(pending_commitment + salt2).digest()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and str(request.url) == f"{cal_url}/digest":
            assert request.content == digest_bytes
            return httpx.Response(200, content=_calendar_pending_fragment(cal_url, salt1))
        if request.method == "GET" and str(request.url) == f"{cal_url}/timestamp/{pending_commitment.hex()}":
            return httpx.Response(200, content=_calendar_bitcoin_upgrade_fragment(875000, salt2))
        raise AssertionError(f"Unexpected OTS request: {request.method} {request.url}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        ots = OpenTimestampsClient(calendar_urls=(cal_url,), http_client=http)
        pending_ots = await ots.stamp(digest_hex)
        assert pending_ots.startswith(OTS_HEADER_MAGIC)

        pending_info = verify_ots_proof(digest_hex, pending_ots)
        assert pending_info.confirmed is False
        assert pending_info.pending_calendars == [cal_url]

        upgraded_ots, block_height = await ots.upgrade(pending_ots)
        assert block_height == 875000

        verified = verify_ots_proof(digest_hex, upgraded_ots)
        assert verified.confirmed is True
        assert verified.btc_block_height == 875000
        # Bitcoin block header merkle roots are stored little-endian vs display big-endian; we expose raw hex too.
        assert verified.btc_merkle_root_hex == expected_btc_merkle_root[::-1].hex()

        # Tampering with digest fails verification cleanly.
        wrong_digest = hashlib.sha256(b"tampered").hexdigest()
        with pytest.raises(ValueError, match="digest mismatch"):
            verify_ots_proof(wrong_digest, upgraded_ots)


def test_build_ots_file_rejects_bad_digest():
    with pytest.raises(ValueError):
        build_ots_file("not-hex", [b""])
