"""Pure-Python OpenTimestamps (.ots) client: stamp, upgrade, and verify over httpx + hashlib."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import httpx

from core.config import logger

OTS_HEADER_MAGIC = b"\x00OpenTimestamps\x00\x00Proof\x00\xbf\x89\xe2\xe8\x84\xe8\x92\x94"
OTS_VERSION = 1
OP_SHA1 = 0x02
OP_RIPEMD160 = 0x03
OP_SHA256 = 0x08
OP_APPEND = 0xF0
OP_PREPEND = 0xF1
OP_REVERSE = 0xF2
OP_HEXLIFY = 0xF3
TAG_ATTESTATION = 0x00
TAG_FORK = 0xFF
ATTESTATION_PENDING = bytes.fromhex("83dfe30d2ef90c8e")
ATTESTATION_BITCOIN = bytes.fromhex("0588960d73d71901")

DEFAULT_OTS_CALENDARS = (
    "https://a.pool.opentimestamps.org",
    "https://b.pool.opentimestamps.org",
    "https://alice.btc.calendar.opentimestamps.org",
)


def encode_varuint(value: int) -> bytes:
    if value < 0:
        raise ValueError("varuint must be non-negative")
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def decode_varuint(buf: bytes, offset: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while offset < len(buf):
        byte = buf[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return value, offset
        shift += 7
    raise ValueError("Truncated varuint in .ots proof")


def _encode_bytes(data: bytes) -> bytes:
    return encode_varuint(len(data)) + data


def _decode_bytes(buf: bytes, offset: int) -> tuple[bytes, int]:
    length, offset = decode_varuint(buf, offset)
    end = offset + length
    if end > len(buf):
        raise ValueError("Truncated byte slice in .ots proof")
    return buf[offset:end], end


def build_ots_file(digest_hex: str, fragments: list[bytes]) -> bytes:
    """Wrap one or more calendar response fragments into a standard .ots binary file."""
    try:
        digest = bytes.fromhex(digest_hex)
    except ValueError as exc:
        raise ValueError(f"Invalid SHA-256 hex digest: {digest_hex}") from exc
    if len(digest) != 32:
        raise ValueError(f"Expected 32-byte SHA-256 digest, got {len(digest)} bytes")
    valid = [frag for frag in fragments if frag]
    if not valid:
        raise ValueError("At least one OpenTimestamps fragment is required")

    body = bytearray(OTS_HEADER_MAGIC)
    body.extend(encode_varuint(OTS_VERSION))
    body.append(OP_SHA256)
    body.extend(digest)
    for idx, frag in enumerate(valid):
        if idx < len(valid) - 1:
            body.append(TAG_FORK)
        body.extend(frag)
    return bytes(body)


@dataclass
class OtsVerificationResult:
    digest_hex: str
    confirmed: bool
    btc_block_height: int | None = None
    btc_merkle_root_hex: str | None = None
    pending_calendars: list[str] = field(default_factory=list)


def _apply_op(op: int, msg: bytes, arg: bytes | None = None) -> bytes:
    if op == OP_SHA256:
        return hashlib.sha256(msg).digest()
    if op == OP_SHA1:
        return hashlib.sha1(msg).digest()  # noqa: S324 - OpenTimestamps protocol op
    if op == OP_RIPEMD160:
        return hashlib.new("ripemd160", msg).digest()
    if op == OP_APPEND and arg is not None:
        return msg + arg
    if op == OP_PREPEND and arg is not None:
        return arg + msg
    if op == OP_REVERSE:
        return msg[::-1]
    if op == OP_HEXLIFY:
        return msg.hex().encode("ascii")
    raise ValueError(f"Unsupported .ots operation opcode: 0x{op:02x}")


def _walk_branch(
    buf: bytes,
    offset: int,
    msg: bytes,
    out_pending: list[tuple[str, bytes, int, int]],
    out_btc: list[tuple[int, bytes]],
) -> int:
    while offset < len(buf):
        tag = buf[offset]
        if tag == TAG_FORK:
            offset = _walk_branch(buf, offset + 1, msg, out_pending, out_btc)
            continue
        if tag == TAG_ATTESTATION:
            start = offset
            offset += 1
            if offset + 8 > len(buf):
                raise ValueError("Truncated attestation magic in .ots proof")
            magic = buf[offset : offset + 8]
            offset += 8
            payload, offset = _decode_bytes(buf, offset)
            if magic == ATTESTATION_PENDING:
                url_bytes, _ = _decode_bytes(payload, 0)
                out_pending.append((url_bytes.decode("utf-8"), msg, start, offset))
            elif magic == ATTESTATION_BITCOIN:
                height, _ = decode_varuint(payload, 0)
                out_btc.append((height, msg))
            return offset

        offset += 1
        if tag in {OP_APPEND, OP_PREPEND}:
            arg, offset = _decode_bytes(buf, offset)
            msg = _apply_op(tag, msg, arg)
        else:
            msg = _apply_op(tag, msg)
    raise ValueError("Unexpected EOF while parsing .ots branch")


def _parse_ots_header(ots_bytes: bytes) -> tuple[bytes, int]:
    if not ots_bytes.startswith(OTS_HEADER_MAGIC):
        raise ValueError("Invalid .ots magic header")
    offset = len(OTS_HEADER_MAGIC)
    version, offset = decode_varuint(ots_bytes, offset)
    if version != OTS_VERSION:
        raise ValueError(f"Unsupported .ots version: {version}")
    if offset >= len(ots_bytes) or ots_bytes[offset] != OP_SHA256:
        raise ValueError("Only SHA-256 .ots proofs are supported")
    offset += 1
    if offset + 32 > len(ots_bytes):
        raise ValueError("Truncated digest in .ots header")
    return ots_bytes[offset : offset + 32], offset + 32


def verify_ots_proof(digest_hex: str, ots_bytes: bytes) -> OtsVerificationResult:
    """Walk the .ots proof graph, confirm digest matches, and extract pending/Bitcoin attestations."""
    header_digest, body_offset = _parse_ots_header(ots_bytes)
    if header_digest.hex() != digest_hex.lower():
        raise ValueError(f"OTS proof digest mismatch: expected {digest_hex.lower()}, got {header_digest.hex()}")

    pending: list[tuple[str, bytes, int, int]] = []
    btc: list[tuple[int, bytes]] = []
    _walk_branch(ots_bytes, body_offset, header_digest, pending, btc)

    if btc:
        height, root_le = min(btc, key=lambda pair: pair[0])
        return OtsVerificationResult(
            digest_hex=header_digest.hex(),
            confirmed=True,
            btc_block_height=height,
            btc_merkle_root_hex=root_le[::-1].hex(),
            pending_calendars=[url for url, *_ in pending],
        )
    return OtsVerificationResult(
        digest_hex=header_digest.hex(),
        confirmed=False,
        pending_calendars=[url for url, *_ in pending],
    )


class OpenTimestampsClient:
    """Async OpenTimestamps calendar client using httpx."""

    def __init__(
        self,
        *,
        calendar_urls: tuple[str, ...] = DEFAULT_OTS_CALENDARS,
        http_client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._calendars = calendar_urls
        self._http = http_client
        self._timeout = timeout_seconds

    async def stamp(self, digest_hex: str) -> bytes:
        """Submit a 32-byte SHA-256 hex digest to calendars and return a pending .ots file."""
        digest = bytes.fromhex(digest_hex)
        if len(digest) != 32:
            raise ValueError("digest_hex must decode to 32 bytes")
        headers = {
            "Accept": "application/vnd.opentimestamps.v1",
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "Benchify-Ledger/1.0",
        }
        fragments: list[bytes] = []

        async def _submit(client: httpx.AsyncClient) -> None:
            for base in self._calendars:
                url = base.rstrip("/") + "/digest"
                try:
                    resp = await client.post(url, content=digest, headers=headers, timeout=self._timeout)
                    if resp.status_code == 200 and resp.content:
                        fragments.append(resp.content)
                except Exception as exc:
                    logger.warning("[OTS] Calendar stamp failed on %s: %s", url, exc)

        if self._http is not None:
            await _submit(self._http)
        else:
            async with httpx.AsyncClient() as owned:
                await _submit(owned)

        if not fragments:
            raise RuntimeError("All OpenTimestamps calendar servers failed during stamp()")
        return build_ots_file(digest_hex, fragments)

    async def upgrade(self, ots_bytes: bytes) -> tuple[bytes, int | None]:
        """Attempt to upgrade pending attestations to confirmed Bitcoin attestations."""
        header_digest, body_offset = _parse_ots_header(ots_bytes)
        pending: list[tuple[str, bytes, int, int]] = []
        btc: list[tuple[int, bytes]] = []
        _walk_branch(ots_bytes, body_offset, header_digest, pending, btc)
        if btc:
            return ots_bytes, min(btc, key=lambda pair: pair[0])[0]

        headers = {"Accept": "application/vnd.opentimestamps.v1", "User-Agent": "Benchify-Ledger/1.0"}
        replacements: list[tuple[int, int, bytes]] = []

        async def _fetch(client: httpx.AsyncClient) -> None:
            for cal_url, commitment, start, end in pending:
                url = f"{cal_url.rstrip('/')}/timestamp/{commitment.hex()}"
                try:
                    resp = await client.get(url, headers=headers, timeout=self._timeout)
                    if resp.status_code == 200 and resp.content:
                        replacements.append((start, end, resp.content))
                except Exception as exc:
                    logger.warning("[OTS] Upgrade lookup failed on %s: %s", url, exc)

        if self._http is not None:
            await _fetch(self._http)
        else:
            async with httpx.AsyncClient() as owned:
                await _fetch(owned)

        if not replacements:
            return ots_bytes, None

        # Splice from right to left so byte offsets stay valid.
        mutated = bytearray(ots_bytes)
        for start, end, fragment in sorted(replacements, key=lambda r: r[0], reverse=True):
            mutated[start:end] = fragment
        upgraded = bytes(mutated)
        result = verify_ots_proof(header_digest.hex(), upgraded)
        return upgraded, result.btc_block_height
