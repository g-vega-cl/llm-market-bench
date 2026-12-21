---
tags: [execution, auditability, trades]
category: concept
---

# Trade Reasoning

`trades.reasoning` is a write-once, human-readable rationale snapshot written when a trade commits (`db/migrations/20261219140000_trade_reasoning_snapshot.sql`). It is isolated from operational crash-recovery markers (`trades.ledger_note`) and model chain-of-thought logs (`trades.reasoning_trace`) so on-chain `reasoning_sha256` hashes and public audit views remain stable.

## Columns & Provenance Enum

Migration `db/migrations/20261219140000_trade_reasoning_snapshot.sql` adds two columns to `public.trades`:

- **`trades.reasoning_source` (`TEXT`, CHECK-constrained)** — Disambiguates the origin of `trades.reasoning` and the meaning of `trades.decision_id` (`decision` maps to `decisions.id`, `stock_pick` maps to `daily_stock_baskets.id`). Valid non-null values in `trades_reasoning_source_check`:
  1. `decision`
  2. `stock_pick`
  3. `daily_prediction`
  4. `sector_prediction`
  5. `live_intraday`
  6. `mechanical`
  7. `system_op`
- **`trades.ledger_note` (`TEXT`)** — Holds operational bookkeeping and crash-recovery markers (`session-entry:cash:<balance>`, `session-exit:credited`, `session-exit:pending*`, indexed by `idx_trades_pending_ledger_note`), keeping bookkeeping out of `trades.reasoning` and out of hashed on-chain rationale digests.

## Write Paths & Broadcast Simplification

- `execute_portfolio_trade` (12 arguments), `open_daily_session_leg` (11 arguments), `close_daily_session_leg` (15 arguments), and `execute_sector_rebalance` all accept optional `p_reasoning` / `p_reasoning_source` parameters (default `NULL` for caller compatibility).
- `execute_trade(..., reason: str | None = None)` passes the rationale into `trades.reasoning` alongside `ticker`, `quantity`, `price`, and `signal`.
- `enqueue_trade_broadcasts` prefers `NEW.reasoning` whenever `reasoning_source` is stamped, falling back to legacy joins only for pre-cutoff `NULL` rows.

## Unanchored-Only Backfill

The migration backfill updates **only unanchored rows**. Trades already referenced by `ledger_anchor_items` or covered by `daily_ledger_seals` for anchored owners are never mutated, preserving committed on-chain `reasoning_sha256` hashes (see [[entities/onchain-ledger]]).

## Related

- [[concepts/auditability]] — full traceability of data, metrics, and trades
- [[concepts/execution]] — pre-market validation, Reg T checks, trade settlement
- [[entities/onchain-ledger]] — Base calldata digests and Bitcoin OpenTimestamps seals
- [[entities/database]] — `trades` schema and RPC signatures
