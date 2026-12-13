---
tags: [anchoring, base, bitcoin, opentimestamps, auditability, operations]
category: entity
---

# On-chain trade ledger

Benchify anchors public benchmark cohort trades (active LLM models, `live-spy-trader`, and `sys-*` portfolios) to two public ledgers:

1. **Base (Chain ID 8453) live commits**: A single-signer loop in `apps/engine/anchoring/anchor_loop.py` (started inside `apps/engine/trading/runner.py`) drains `ledger_anchor_outbox` every 20 seconds and sends `0`-value self-transfers from `0x3542C9D8A0516D809Caa4C1CdCf2dcD6c96623C7` carrying readable UTF-8 JSON calldata. The EVM `nonce` forms a gapless sequence across both live `batch` commits and daily `seal` commits.
2. **Bitcoin via OpenTimestamps (`.ots`)**: Post-close (`16:15 ET` weekdays) `apps/engine/anchoring/daily_seal.py` hashes the settled trades, `order_attestations`, and `portfolio_performance` chained to `prev_seal_root`, anchors the root on Base, stamps it into Bitcoin calendars, and upgrades `PENDING_BTC` proofs to `CONFIRMED` once mined.

## Syncing the orphan `ledger` branch

GitHub Actions stays read-only with zero write workflows. To publish new daily manifests and confirmed `.ots` proofs to the orphan `ledger` branch without touching `main`, run `/sync-ledger` or execute from the main checkout:

```bash
./apps/engine/.venv/bin/python3 apps/engine/scripts/export_ledger_branch.py --push
```

## Independent verification

Anyone can verify a session manifest against Base RPC and Bitcoin without Benchify servers using the zero-dependency script:

```bash
python3 apps/engine/scripts/verify_ledger.py \
  --manifest daily/2026/2026-12-14.json \
  --ots daily/2026/2026-12-14.json.ots \
  --base-tx <BASE_TX_HASH> \
  --anchor-address 0x3542C9D8A0516D809Caa4C1CdCf2dcD6c96623C7 \
  --check-btc
```

## Related

- [[entities/database]]
- [[entities/engine]]
- [[entities/web-app]]
- [[entities/strategy-trust]]
