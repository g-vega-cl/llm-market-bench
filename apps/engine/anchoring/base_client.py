"""Base (Chain ID 8453) zero-contract EOA anchor client over httpx JSON-RPC."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from eth_account import Account

from core.config import logger

BASE_CHAIN_ID = 8453
DEFAULT_BASE_RPC = "https://mainnet.base.org"
MAX_CALLDATA_BYTES = 100_000


@dataclass(frozen=True)
class PreparedTx:
    """Signed Base self-transfer persisted BEFORE broadcast so retries never mint duplicate nonces."""

    tx_hash: str
    nonce: int
    raw_hex: str
    anchor_address: str
    chain_id: int = BASE_CHAIN_ID


@dataclass(frozen=True)
class AnchorReceipt:
    tx_hash: str
    nonce: int
    block_number: int
    block_timestamp: datetime
    anchor_address: str
    chain_id: int = BASE_CHAIN_ID


class BaseRpcError(RuntimeError):
    """Raised when both primary and fallback Base JSON-RPC endpoints fail."""


class BaseAnchorClient:
    """Signs and broadcasts 0-value EOA self-transfers carrying UTF-8 JSON calldata on Base."""

    def __init__(
        self,
        *,
        private_key: str,
        rpc_url: str,
        fallback_rpc_url: str | None = DEFAULT_BASE_RPC,
        chain_id: int = BASE_CHAIN_ID,
        http_client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 15.0,
        poll_interval_seconds: float = 1.5,
        confirm_timeout_seconds: float = 60.0,
    ) -> None:
        self._account = Account.from_key(private_key)
        self.address: str = self._account.address
        self.chain_id = chain_id
        urls = [u.strip() for u in (rpc_url, fallback_rpc_url) if u and u.strip()]
        if not urls:
            raise ValueError("At least one Base RPC URL is required")
        self._rpc_urls: tuple[str, ...] = tuple(dict.fromkeys(urls))
        self._http = http_client
        self._timeout = timeout_seconds
        self._poll_interval = poll_interval_seconds
        self._confirm_timeout = confirm_timeout_seconds
        self._req_id = 0

    async def _rpc(self, method: str, params: list[Any]) -> Any:
        self._req_id += 1
        payload = {"jsonrpc": "2.0", "id": self._req_id, "method": method, "params": params}
        errors: list[str] = []

        async def _call(client: httpx.AsyncClient) -> Any:
            for url in self._rpc_urls:
                try:
                    resp = await client.post(url, json=payload, timeout=self._timeout)
                    resp.raise_for_status()
                    data = resp.json()
                    if "error" in data and data["error"] is not None:
                        raise BaseRpcError(f"{method} error on {url}: {data['error']}")
                    return data.get("result")
                except Exception as exc:
                    errors.append(f"{url}: {exc}")
                    logger.warning("[BaseAnchor] RPC %s failed on %s: %s", method, url, exc)
            raise BaseRpcError(f"All Base RPC endpoints failed for {method}: {'; '.join(errors)}")

        if self._http is not None:
            return await _call(self._http)
        async with httpx.AsyncClient() as owned:
            return await _call(owned)

    async def get_next_nonce(self) -> int:
        res = await self._rpc("eth_getTransactionCount", [self.address, "pending"])
        return int(res, 16)

    async def get_balance_eth(self) -> float:
        res = await self._rpc("eth_getBalance", [self.address, "latest"])
        return int(res, 16) / 1e18

    async def get_tx_by_hash(self, tx_hash: str) -> dict[str, Any] | None:
        return await self._rpc("eth_getTransactionByHash", [tx_hash])

    async def _fee_params(self) -> tuple[int, int]:
        gas_price_hex = await self._rpc("eth_gasPrice", [])
        gas_price = int(gas_price_hex, 16)
        try:
            tip_hex = await self._rpc("eth_maxPriorityFeePerGas", [])
            priority_fee = max(int(tip_hex, 16), 100_000)
        except BaseRpcError:
            priority_fee = max(gas_price // 10, 100_000)
        max_fee = max(gas_price * 2, priority_fee * 2)
        return max_fee, priority_fee

    async def prepare_calldata(self, calldata: bytes, *, nonce: int | None = None) -> PreparedTx:
        """Sign a 0-value self-transfer and precompute its deterministic tx_hash before broadcast."""
        if not calldata or len(calldata) > MAX_CALLDATA_BYTES:
            raise ValueError(f"Calldata length {len(calldata)} out of bounds (1..{MAX_CALLDATA_BYTES})")

        tx_nonce = nonce if nonce is not None else await self.get_next_nonce()
        data_hex = "0x" + calldata.hex()
        max_fee, priority_fee = await self._fee_params()
        est_hex = await self._rpc(
            "eth_estimateGas",
            [{"from": self.address, "to": self.address, "value": "0x0", "data": data_hex}],
        )
        gas_limit = int(int(est_hex, 16) * 1.2) + 5_000

        tx = {
            "type": 2,
            "chainId": self.chain_id,
            "nonce": tx_nonce,
            "to": self.address,
            "value": 0,
            "data": calldata,
            "gas": gas_limit,
            "maxFeePerGas": max_fee,
            "maxPriorityFeePerGas": priority_fee,
        }
        signed = self._account.sign_transaction(tx)
        tx_hash = "0x" + signed.hash.hex().removeprefix("0x")
        raw_hex = "0x" + signed.raw_transaction.hex().removeprefix("0x")
        return PreparedTx(
            tx_hash=tx_hash,
            nonce=tx_nonce,
            raw_hex=raw_hex,
            anchor_address=self.address,
            chain_id=self.chain_id,
        )

    async def broadcast_raw(self, raw_hex: str) -> str:
        """Broadcast an already-signed raw transaction; tolerates 'already known' idempotently."""
        return str(await self._rpc("eth_sendRawTransaction", [raw_hex]))

    async def get_confirmed_receipt(self, tx_hash: str, *, nonce: int) -> AnchorReceipt | None:
        """Non-blocking receipt check for reconciling an in-flight 'broadcasting' batch."""
        receipt = await self._rpc("eth_getTransactionReceipt", [tx_hash])
        if receipt is None:
            return None
        if int(receipt.get("status", "0x0"), 16) != 1:
            raise BaseRpcError(f"Base anchor tx {tx_hash} reverted: {receipt}")
        block_num_hex = receipt["blockNumber"]
        block_num = int(block_num_hex, 16)
        block = await self._rpc("eth_getBlockByNumber", [block_num_hex, False])
        block_ts = datetime.fromtimestamp(int(block["timestamp"], 16), tz=UTC)
        return AnchorReceipt(
            tx_hash=str(receipt.get("transactionHash") or tx_hash),
            nonce=nonce,
            block_number=block_num,
            block_timestamp=block_ts,
            anchor_address=self.address,
            chain_id=self.chain_id,
        )

    async def wait_for_confirmed_receipt(self, tx_hash: str, *, nonce: int) -> AnchorReceipt:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._confirm_timeout
        while True:
            confirmed = await self.get_confirmed_receipt(tx_hash, nonce=nonce)
            if confirmed is not None:
                return confirmed
            if loop.time() >= deadline:
                raise TimeoutError(f"Timed out waiting for Base tx receipt {tx_hash}")
            await asyncio.sleep(self._poll_interval)

    async def send_calldata(self, calldata: bytes, *, nonce: int | None = None) -> AnchorReceipt:
        """Sign, broadcast, and await confirmation for one 0-value self-transfer."""
        prepared = await self.prepare_calldata(calldata, nonce=nonce)
        tx_hash = await self.broadcast_raw(prepared.raw_hex)
        return await self.wait_for_confirmed_receipt(tx_hash, nonce=prepared.nonce)
