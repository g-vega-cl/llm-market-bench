"""Hermetic tests for BaseAnchorClient signing, fallback RPC, and receipt confirmation."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest
from eth_account import Account

from anchoring.base_client import BASE_CHAIN_ID, BaseAnchorClient

# Deterministic test-only private key (never used on mainnet).
TEST_PRIVKEY = "0x" + "11" * 32
TEST_ADDRESS = Account.from_key(TEST_PRIVKEY).address


@pytest.mark.asyncio
async def test_send_calldata_signs_self_transfer_and_fails_over_to_fallback_rpc():
    calls: list[tuple[str, str]] = []
    block_ts = int(datetime(2026, 12, 14, 14, 31, 15, tzinfo=UTC).timestamp())
    captured_raw_tx: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        method = body["method"]
        calls.append((str(request.url), method))

        # Primary RPC fails on sendRawTransaction to test automatic fallback.
        if "primary.rpc" in str(request.url) and method == "eth_sendRawTransaction":
            return httpx.Response(503, json={"error": {"message": "upstream unavailable"}})

        if method == "eth_getTransactionCount":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": hex(7)})
        if method == "eth_gasPrice":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": hex(10_000_000)})
        if method == "eth_maxPriorityFeePerGas":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": hex(1_000_000)})
        if method == "eth_estimateGas":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": hex(25_000)})
        if method == "eth_sendRawTransaction":
            captured_raw_tx.append(body["params"][0])
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": "0x" + "ab" * 32})
        if method == "eth_getTransactionReceipt":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {
                        "transactionHash": "0x" + "ab" * 32,
                        "blockNumber": hex(123456),
                        "status": "0x1",
                    },
                },
            )
        if method == "eth_getBlockByNumber":
            return httpx.Response(
                200,
                json={"jsonrpc": "2.0", "id": body["id"], "result": {"timestamp": hex(block_ts)}},
            )
        raise AssertionError(f"Unexpected RPC call: {method}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = BaseAnchorClient(
            private_key=TEST_PRIVKEY,
            rpc_url="https://primary.rpc",
            fallback_rpc_url="https://fallback.rpc",
            http_client=http,
            poll_interval_seconds=0.0,
        )
        assert client.address == TEST_ADDRESS
        assert client.chain_id == BASE_CHAIN_ID

        receipt = await client.send_calldata(b'{"v":1,"t":"batch","items":[]}')
        assert receipt.tx_hash == "0x" + "ab" * 32
        assert receipt.nonce == 7
        assert receipt.block_number == 123456
        assert receipt.block_timestamp == datetime.fromtimestamp(block_ts, tz=UTC)
        assert any(url == "https://fallback.rpc" and m == "eth_sendRawTransaction" for url, m in calls)
        assert len(captured_raw_tx) == 1
        assert Account.recover_transaction(captured_raw_tx[0]) == TEST_ADDRESS


@pytest.mark.asyncio
async def test_get_balance_eth_reads_wei_correctly():
    wei = int(0.0125 * 10**18)

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        assert body["method"] == "eth_getBalance"
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": hex(wei)})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = BaseAnchorClient(
            private_key=TEST_PRIVKEY,
            rpc_url="https://primary.rpc",
            http_client=http,
        )
        bal = await client.get_balance_eth()
        assert abs(bal - 0.0125) < 1e-12
