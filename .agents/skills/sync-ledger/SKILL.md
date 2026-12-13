---
name: sync-ledger
description: Export sealed Base + Bitcoin OpenTimestamps proofs from the archive DB and push them to the orphan `ledger` branch without touching `main`. Invoke explicitly with /sync-ledger.
disable-model-invocation: true
---

# Sync On-Chain Ledger Branch

Exports `README.md`, `verify_ledger.py`, `genesis.json[.ots]`, and `daily/YYYY/YYYY-MM-DD.json[.ots]` from `public.daily_ledger_seals` and commits any changes to the orphan `ledger` branch on `origin` (keeping `main` untouched and GitHub Actions read-only).

## Steps

1. Run from the main repo root (needs `apps/engine/.env` and `origin` push access):
   ```bash
   ./apps/engine/.venv/bin/python3 apps/engine/scripts/export_ledger_branch.py --push
   ```
2. Report the pushed `ledger` commit SHA (or `No changes to push to ledger` if already current) and quote the latest seal status from the output.
3. Do not modify `main` or any working-tree files.
