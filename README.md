# Benchify On-Chain Trade Ledger

Immutable proof archive for Benchify's public benchmark cohort (active LLM and `sys-*` portfolios).

- **Dedicated Base Anchor Address (Chain ID 8453):** `0x3542C9D8A0516D809Caa4C1CdCf2dcD6c96623C7` ([Basescan](https://basescan.org/address/0x3542C9D8A0516D809Caa4C1CdCf2dcD6c96623C7))
- **Live commits:** 0-value EOA self-transfers with readable UTF-8 JSON calldata and gapless EVM nonces.
- **Daily seals:** Chained SHA-256 Merkle roots anchored on Base and stamped into Bitcoin via OpenTimestamps.

## Independent verification (zero dependencies)

```bash
python3 verify_ledger.py \
  --manifest daily/2026/2026-12-14.json \
  --ots daily/2026/2026-12-14.json.ots \
  --base-tx <BASE_TX_HASH> \
  --anchor-address 0x3542C9D8A0516D809Caa4C1CdCf2dcD6c96623C7 \
  --check-btc
```

## Latest seals

| Session | Merkle root | Base tx | Bitcoin OTS |
| :--- | :--- | :--- | :--- |
| `genesis` | `183ec62da5cc3907...` | [`0x3284fa1d91...`](https://basescan.org/tx/0x3284fa1d91b7d6cf19d2fdbcf6c760f9c9d7abaef80bcc70b5eb31f545c6274c) | `PENDING_BTC` |
