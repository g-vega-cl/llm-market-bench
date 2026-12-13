# SPEC: On-chain Trade Ledger (Base Live + Bitcoin OTS Daily Seal)

## Objective
Anchor every public benchmark trade (active LLM + `sys-*` cohort) live onto Base via a dedicated zero-contract EOA wallet (`0`-value self-transfers with canonical UTF-8 JSON calldata, EVM nonce as unskippable sequence), seal each settled session's full state (`prev_day_root` + trades + `order_attestations` + `portfolio_performance`) into Bitcoin via OpenTimestamps, archive daily manifests + `.ots` proofs to the orphan `ledger` branch of `g-vega-cl/llm-market-bench`, and surface verifiable proofs in-flow on `/`, `TradesTable`, and `/audits`.

## Core Contract
- **DB (`db/migrations/20261214000000_onchain_ledger_anchors.sql`)**:
  - `public.ledger_anchor_outbox` (`service_role` only): trigger-populated on `public.trades` (`INSERT`/`DELETE`/economic-field `UPDATE`) for active LLM + `sys-*` portfolios, exception-guarded so anchoring never aborts a trade, no hard FK on `trades.id`, deduped by economic content key (`portfolio_id, ticker, signal, executed_at, quantity, price, realized_pnl`) so idempotent sector rebalances do not double-commit. Emits `kind IN ('trade','void','amend')`.
  - `public.ledger_anchor_batches` (`anon`/`authenticated` `SELECT`, `service_role` ALL): `nonce`, `tx_hash`, `block_number`, `block_timestamp`, `chain_id` (`8453`), `anchor_address`, `batch_root`, `payload_json`, `item_count`, `anchored_at`.
  - `public.ledger_anchor_items` (`anon`/`authenticated` `SELECT`, `service_role` ALL): links each `content_key` / `trade_id` to `batch_id`, `kind`, `item_hash`, `reasoning_sha256`, `executed_at`, `block_timestamp`, `anchor_lag_seconds`, `is_delayed` (`anchor_lag_seconds > 60`).
  - `public.daily_ledger_seals` (`anon`/`authenticated` `SELECT`, `service_role` ALL): `session_date` (or `genesis`), `prev_seal_root`, `merkle_root`, `base_tx_hash`, `ots_status` (`PENDING_BTC`|`CONFIRMED`), `ots_proof_b64`, `btc_block_height`, `btc_block_time`, `manifest_json`, `github_commit_sha`.
- **Engine (`apps/engine/anchoring/`)**:
  - `canonical.py`: deterministic JSON canonicalization, `content_key`, `reasoning_sha256`, Merkle root, `genesis_snapshot` builder.
  - `base_client.py`: `eth-account` transaction signer + `httpx` JSON-RPC client (primary + fallback RPC), nonce management, balance probe.
  - `ots_client.py`: pure-Python OpenTimestamps calendar submit + upgrade + `.ots` serializer over `httpx` + `hashlib`.
  - `anchor_loop.py`: 15-30s MiniPC daemon loop (wired into `trading/runner.py`) draining `ledger_anchor_outbox` indefinitely (never drops delayed items), updating `ledger_anchor_batches`/`items`, alerting Telegram when lag > 2m or ETH balance < threshold.
  - `daily_seal.py` + `scripts/export_ledger_branch.py`: post-close chained seal (Base tx + OTS submit), periodic OTS upgrade pass to `CONFIRMED`, manual `--push` sync to orphan `ledger` branch (`README.md`, `verify_ledger.py`, `genesis.json[.ots]`, `daily/YYYY/YYYY-MM-DD.json[.ots]`).
  - `scripts/verify_ledger.py`: zero-server standalone verifier checking Base RPC calldata + nonce continuity + Bitcoin OTS proof against local/GitHub/PostgREST manifests.
- **Web (`apps/web/`, in-flow `.voxel-trough`, zero tooltips/modals/accordions)**:
  - `/` `LeaderboardReceiptsStrip.tsx`: inline Base/BTC seal chip beside Alpaca match chip.
  - `TradesTable.tsx`: Basescan tx link + lag badge (`+18s` / `DELAYED +4m`) on anchored rows; tx hash, nonce, block time, and daily BTC seal inside the existing detail trough.
  - `/audits` `AuditsPage.tsx`: fold On-Chain Ledger panel (public Base address, daily BTC seals, `.ots`/JSON download links, GitHub `ledger` branch link, `verify_ledger.py` command) within the 3-block page budget.

## Acceptance Criteria
- **AC1** WHEN a public benchmark trade inserts, THE SYSTEM SHALL enqueue once per economic content key without blocking the trade, and batch-commit readable UTF-8 JSON calldata to Base within 30s (or retry indefinitely and mark `is_delayed=true` if `block_timestamp - executed_at > 60s`).
- **AC2** WHEN an anchored trade is legitimately voided or amended, THE SYSTEM SHALL append a signed `void`/`amend` Base record referencing the original hash; idempotent sector-rebalance delete+reinsert with identical economic fields SHALL emit zero duplicate commits.
- **AC3** WHEN a trading session closes, THE SYSTEM SHALL publish one `daily_ledger_seals` row chained to `prev_seal_root`, submit to Base + OpenTimestamps, upgrade to `CONFIRMED` once Bitcoin mines the block, and push the manifest + `.ots` to the orphan `ledger` branch.
- **AC4** WHEN `verify_ledger.py` runs against Base RPC and a session manifest + `.ots` file, THE SYSTEM SHALL independently verify nonce continuity, calldata hashes, and Bitcoin proof with exit code `0` (and non-zero on any tampered or omitted row).
- **AC5** WHEN `/`, portfolio `TradesTable`, and `/audits` render at 360px and desktop, THE SYSTEM SHALL display on-chain proof strictly in-flow with `.voxel-trough` slots, zero tooltips/modals/accordions, and clean `biome`/`tsc`/`build:web`.

## Permitted & Red-Line Paths
- **Permitted**: `specs/onchain-trade-ledger/*`; `db/migrations/20261214000000_onchain_ledger_anchors.sql`; `apps/engine/requirements.txt` (`eth-account` only); `apps/engine/anchoring/**`; `apps/engine/scripts/{export_ledger_branch,verify_ledger,genesis_anchor}.py`; `apps/engine/trading/runner.py`; `apps/engine/execution/picks_void.py`; `apps/web/src/features/{leaderboard,portfolios,audits}/**`; `apps/web/src/routes/{index,audits/index}.tsx`; `packages/database/index.ts`.
- **Red-Line**: Applied migrations; `apps/engine/autoresearch/**`; `packages/config/*`; Solidity/contract toolchains; existing trade execution logic outside outbox/void hooks.

## Verification & Deploy
- Engine: `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 anchoring/ scripts/test_verify_ledger.py tests/test_migration_grants.py` + `ruff check` + `ruff format --check`
- Web: `pnpm biome check && pnpm --filter web typecheck && pnpm build:web && cd apps/web && pnpm test --maxWorkers=4`
- Full gate: `./.agents/skills/verify/scripts/verify.sh`
- Deploy (after merge + wallet funded): apply migration, set `BASE_ANCHOR_PRIVATE_KEY` + `BASE_RPC_URL` + `BASE_RPC_FALLBACK_URL` in MiniPC `.env`, `./docker/archive/deploy_secondary.sh cv-minipc@minipc`, run `genesis_anchor.py` once, probe PostgREST `200 OK` on `/rest/v1/daily_ledger_seals?limit=1`.
