---
name: trade-alert-forensics
description: Use when a trade alert looks wrong, or for window/open/close audits tracing decisions to broker fills.
---

# Trade Alert Forensics

Read-only diagnosis for single trade alerts, N-day window audits, market-open/close check failures, and opening audits. Prove the mechanism with evidence, propose the fix and regression test, and stop for explicit approval before editing code.

For a whole loop that stopped trading use `autoresearch-loop-audit`; for `sys-*` mechanics use `system-portfolio-execution`.

## Core Rules

1. **Alert text is not evidence**: `trade_broadcasts.reason` is LLM prose truncated to 140 chars by `apps/engine/notifications/message.py`. Treat it as a model claim, never a system verdict.
2. **Diff three quantities**: sizing tool output, decision JSON (`quantity`, `allocation_percentage`), and executed fill. Compute notional, % of equity, and cap dollars/shares in code — never by hand.
3. **BUY and SELL size differently**: SELL uses `int(held * percentage / 100)`. BUY prefers `calculate_buy_quantity` tool output (`tool_quantity`), falling back to `allocation_percentage * buying_power / price` in `apps/engine/pipeline/decision_processor.py`, then clamps via `_cap_buy_quantity` (`MAX_POSITION_WEIGHT_PCT`, default 22%). Zero/null `quantity` falls back to 1 share unless rejected by `REJECTED_POSITION_CAP`.
4. **Tool results live in decision metadata / reasoning**: `metadata.execution_trace.tools_called` stores name + args only; check `tool_quantity` / `filled_quantity` parity fields and `SIZING DIVERGENCE` logs.
5. **Broker receipts are 1-share witnesses**: Do not compare `trades.quantity` to broker `filled_qty`. Verify order existence, `status == filled`, matching side (`BUY`/`COVER` -> buy, `SELL`/`SHORT` -> sell), and encoded `<agent>__<TICKER>__<SIGNAL>__<trade_id>` client order IDs. Duplicate filled receipts = extra share at venue.
6. **Check `alpaca_filled_at` and sync lag**: Equal `alpaca_filled_at` confirms a live mirror. `SUBMITTED` rows often mean `llm-bench-sync-alpaca.timer` lagged or hit `TimeoutStartSec=300` — probe the venue order first, then check `systemctl --user status llm-bench-sync-alpaca.service`.
7. **Classify honestly**: `NO_MIRROR`, `REJECTED`, and `EXPIRED` mean "not filled", not backfill. `BACKFILLED` status, `audit_flag`/`audit_note`, or delayed broadcasts prove backfill.
8. **Decision status is a bucket**: Read `decisions.metadata.reason` before blaming Alpaca margin (`REJECTED_MARGIN` also covers local compliance/min-ticket rejections).
9. **Never `select=*` on `llm_reasoning_logs`**: Rows have no `portfolio_id` and contain huge blobs; filter by `created_at` window + `model_name` and project specific columns.
10. **Load credentials via `core.config`**, never by shelling `.env`.

## Workflows

### Single Trade Alert
1. Pin ticker, side, qty, price, ET timestamp, and `portfolio_id`.
2. Pull `trade_broadcasts`, `trades` (enough history to rebuild held shares), and `llm_reasoning_logs` (±2 min, projected columns) per `references/archive-db-probe.md`.
3. Inspect the decision payload, `calculate_*` args, and `apps/engine/pipeline/decision_processor.py` / `apps/engine/tools/portfolio.py`.
4. Report: verdict (`bug` / `not a bug` / `cleanup of earlier bug`), the three quantities, one-line mechanism, proposed fix + test. Stop for approval.

### Window Audit (N days)
1. Pull `trades` (large `limit`, e.g. 2000), `trade_broadcasts` (`kind='trade'` only — exclude `mirror_alert` digests), and `order_attestations`.
2. Fetch both Alpaca accounts' orders once and join on `alpaca_order_id` in Python.
3. Classify broker-first per day and per lane (`FILLED`, `NO_MIRROR`, `REJECTED`, `CANCELED`/`EXPIRED`).
4. Bucket never-filled receipts by ET time-of-day (morning races vs close window). Check `kind='flatten'` rows by `client_order_id` date (not `submitted_at`, which re-stamps overnight DAY orders at 04:01 ET) and verify both accounts' live positions match the receipt-share keep set — zero except one share per open long leg in a non-shortable ticker (`execution/flatten.py::keep_targets`), which the close pass deliberately retains.
5. Check `apps/engine/scripts/picks_close_check.py` and trader `Flatten .* skipped` logs before blaming timing.

### Opening Audit
Audit active books (`portfolios` minus `ARCHIVED_PORTFOLIO_OWNER_IDS`) against expected session actions using `references/opening-audit.md`. Separate zero-decision extraction failures (`Failed to parse extraction`) from deliberate HOLDs.

### Market-Open Check Failure
`MARKET OPEN CHECK FAILED` is `apps/engine/scripts/market_open_check.py` wrapping `apps/engine/scripts/trade_watch.py`. Read the `·` facts lines first (trades executed, queued/sent, worst latency, coverage, relay): healthy delivery means the red clause is an ingestion lane, not the trade path.

1. **Read `~/.hermes/cache/scratch/trade_watch_state.json` before running `trade_watch.py` by hand.** A successful run rewrites `checked_at` to now, so a manual run first steals the window from the next scheduled check and reports `exceptions=0` for the very fault the alert named. The alert's scan window is `[that checked_at, alert time]`.
2. `worker exceptions=N: <Class>: <message>` is `scan_worker_log` over `docker logs market-bench-live-spy-trader` on the **MiniPC**, not a DB table. Reach it by LAN IP (non-interactive `@minipc` can hit a Tailscale auth prompt): `ssh cv-minipc@192.168.88.7 "docker logs -t market-bench-live-spy-trader 2>&1 | grep -n '<Class>'"`, then `sed -n '<first>,<last>p'` on the same log for the full traceback and the lane's own summary lines (`grep 'Monid lane:'`). Container stamps are UTC; the alert is ET.
3. **`N` is distinct `(second, class: message)` pairs, not tracebacks.** Three batch failures inside two seconds report as `exceptions=2`.
4. **Prove transience before proposing a fix.** A log-scanning check flags a blip after it healed: read the lane's own per-cycle lines before and after the hit — normal yield either side means a gateway flake, not a code fault. For the Monid `$0` lanes confirm the contract from the vendor catalog with `monid inspect -p tinyfish -e /free/fetch` and `monid discover -q '<topic>' --tags free --json` (read-only catalog calls, no spend): a provider `404 Endpoint '/free/fetch' not found` while `inspect` still lists the endpoint healthy at `$0` is transient; a missing catalog entry is a real API change. Counters, ledger and quota impact: `references/monid-lane-triage.md`.

## Recurring Pitfalls

- A close check reporting "N flatten row(s) for today's session but M position(s) still open at the venue" is a false positive when the residual position is a **receipt share**: the flatten keeps one 1-share receipt per open long leg in a non-shortable ticker (`execution/flatten.py::keep_targets`), so a non-zero venue position is the designed end state. `apps/engine/scripts/trade_watch.py` nets that keep set (`receipt_keep_shares` to `residual_positions`: primary only, shorts never covered, unreadable keep set gives `?`) before calling `flatten_alert`, so a surviving alert means venue shares **exceeded** the keep set or the keep set was unreadable — not that the flatten missed. Compare per-symbol venue shares to `keep_targets` before blaming the flatten; held == target means delta 0 and the pass logs neither a submit nor a skip line for that ticker.
- `42210000` (`cannot be sold short`) on `SELL` exits: check both venue accounts and prior `flatten` rows back to the entry trade — distinguish wrong routing from a prior close flatten zeroing the share.
- `portfolio_positions` enforces `quantity >= 0`; negative upsert attempts trigger Postgres `23514` errors visible in `docker logs market-bench-archive-db`.
- `enqueue_trade_broadcasts()` drops rows stamped `<= now() - interval '2 minutes'`.
- `pending` broadcasts with non-null `send_started_at` are unclaimable zombies.
- `skip_alpaca_mirror=True` (e.g., `apps/engine/tasks/lin_renko_task.py`) produces intentional `NO_MIRROR` rows.
- `apps/engine/scripts/update_earnings_alpha.py` invokes PEAD off-hours when cron runs late; check `gh run list -w update-earnings-alpha.yml`.

## References

- `references/archive-db-probe.md` — PostgREST probe patterns, table/column traps, and status interpretation.
- `references/opening-audit.md` — per-lane expected-action table, picks SQL, and open-audit checklist.
- `references/monid-lane-triage.md` — Monid `$0` lane failures: what each error escapes to, reading the per-cycle counters, ledger retry/quota semantics, and the log commands.
