---
name: trade-alert-forensics
description: Diagnose wrong trade alerts, window/open/close audits, and broker fill mismatches. Invoke with /trade-alert-forensics.
disable-model-invocation: true
---

# Trade Alert Forensics

Read-only diagnosis for single trade alerts, N-day window audits, market-open/close check failures, and opening audits. Prove the mechanism with evidence, propose the fix + regression test, and stop before editing code. (For stalled loops use `autoresearch-loop-audit`; for `sys-*` lanes use `system-portfolio-execution`.)

## Core rules

1. **Alert text is a claim, not evidence**: `trade_broadcasts.reason` is LLM prose truncated to 140 chars (`apps/engine/notifications/message.py`).
2. **Diff three quantities in code**: sizing tool output (`tool_quantity` / `filled_quantity` / `SIZING DIVERGENCE` logs), decision JSON (`quantity`, `allocation_percentage`), and executed fill. Compute notional, equity %, and caps in code.
3. **BUY vs SELL sizing**: SELL uses `int(held * percentage / 100)`. BUY prefers `tool_quantity`, falls back to `allocation_percentage * buying_power / price` (`apps/engine/pipeline/decision_processor.py`), then clamps via `_cap_buy_quantity` (`MAX_POSITION_WEIGHT_PCT`, 22%).
4. **Broker receipts are 1-share witnesses**: never compare `trades.quantity` to broker `filled_qty`. Check order existence, `status == filled`, side (`BUY`/`COVER` -> buy, `SELL`/`SHORT` -> sell), and `<agent>__<TICKER>__<SIGNAL>__<trade_id>` client order IDs.
5. **Sync lag & honest labels**: `SUBMITTED` rows often mean `llm-bench-sync-alpaca.timer` lagged (probe venue order, then `systemctl --user status llm-bench-sync-alpaca.service`). `NO_MIRROR`/`REJECTED`/`EXPIRED` mean not filled; `BACKFILLED` or `audit_flag` proves backfill. Read `decisions.metadata.reason` before blaming Alpaca margin.
6. **DB hygiene**: never `select=*` on `llm_reasoning_logs` (filter by `created_at` + `model_name`, project columns). Load credentials via `core.config`, never by shelling `.env`.

## Workflows

- **Single trade alert**: Pin ticker/side/qty/price/ET time/`portfolio_id`; pull `trade_broadcasts`, `trades`, and projected `llm_reasoning_logs` (`references/archive-db-probe.md`); report verdict (`bug`/`not a bug`/`cleanup`), three quantities, mechanism, and proposed fix + test.
- **Window audit (N days)**: Pull `trades`, `trade_broadcasts` (`kind='trade'`), `order_attestations`, and both Alpaca accounts' orders; classify broker-first per day/lane; check `kind='flatten'` by `client_order_id` date against `execution/flatten.py::keep_targets` and `apps/engine/scripts/picks_close_check.py`.
- **Opening audit**: Compare active books (`portfolios` minus `ARCHIVED_PORTFOLIO_OWNER_IDS`) via `references/opening-audit.md`; separate extraction errors from deliberate HOLDs.
- **Market-open check failure**: Read `~/.hermes/cache/scratch/trade_watch_state.json` BEFORE running `trade_watch.py`, inspect MiniPC `market-bench-live-spy-trader` logs, and prove transience (`references/pitfalls-and-open-check.md`).

## References

- `references/pitfalls-and-open-check.md`: Market-open check log commands and recurring pitfalls.
- `references/archive-db-probe.md`, `references/opening-audit.md`, `references/monid-lane-triage.md`.
