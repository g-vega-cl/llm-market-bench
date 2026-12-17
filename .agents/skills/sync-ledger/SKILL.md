---
name: sync-ledger
description: Export sealed Base + Bitcoin OpenTimestamps proofs from the archive DB and push them to the orphan `ledger` branch without touching `main`. Invoke explicitly with /sync-ledger.
disable-model-invocation: true
version: 1.1.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [ledger, base, opentimestamps, archive, git]
    related_skills: [trade-alert-forensics, ship]
---

# Sync On-Chain Ledger Branch

## When to Use

`/sync-ledger` to publish the export branch, or any "is this on chain / is it sealed yet" question about the archive's trades and portfolios — the verification steps below answer that without pushing anything.

Exports `README.md`, `verify_ledger.py`, `genesis.json[.ots]`, and `daily/YYYY/YYYY-MM-DD.json[.ots]` from `public.daily_ledger_seals` and commits any changes to the orphan `ledger` branch on `origin` (keeping `main` untouched and GitHub Actions read-only).

## Steps

1. Run from the main repo root (needs `apps/engine/.env` and `origin` push access):
   ```bash
   ./apps/engine/.venv/bin/python3 apps/engine/scripts/export_ledger_branch.py --push
   ```
2. Report the pushed `ledger` commit SHA (or `No changes to push to ledger` if already current) and quote the latest seal status from the output.
3. Do not modify `main` or any working-tree files.

## Verifying "is it on chain?"

When the question is whether today's trades/portfolios are actually anchored, do not read the export script's success as proof — read the proof tables and the chain itself. Two layers, both on **Base (chain id 8453 / `0x2105`, an Ethereum L2 — not Ethereum L1)** via zero-contract EOA self-transfers (`apps/engine/anchoring/base_client.py`):

1. `ledger_anchor_items` joined to `ledger_anchor_batches` on `tx_hash` — per-trade attestations, batches written every ~20 s by the anchor loop; `status='confirmed'` with a `block_number` is the durable state.
2. `daily_ledger_seals` — `seal_kind` `genesis` or `daily`, one Merkle root per UTC session, with `base_tx_hash` and a later Bitcoin OpenTimestamps upgrade (`btc_block_height`).

Then confirm at least one hash against a public RPC (`eth_getTransactionReceipt` on `https://mainnet.base.org`) and report `status`, `blockNumber`, and depth versus `eth_blockNumber`. A confirmed table row plus an RPC `status: 0x1` is the answer; either one alone is not.

Timing rule worth stating to the user: the daily seal is written by the anchor loop **after 16:15 ET**, and that loop is a task inside `trading/runner.py` (the live-trader container), not a service of its own — a session whose trades precede the seal appears as confirmed batch items hours before any daily seal exists, which is normal, not a gap.

Probe shapes, table/column notes and the seal-timing code path are in `references/onchain-verification.md`.
