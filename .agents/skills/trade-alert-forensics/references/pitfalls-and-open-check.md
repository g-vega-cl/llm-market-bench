# Trade Alert Forensics: Pitfalls & Market-Open Check

Deep triage commands and recurring traps moved out of `.agents/skills/trade-alert-forensics/SKILL.md`.

## Market-Open Check failure (`market_open_check.py` / `trade_watch.py`)

Read the `·` facts lines first (executed, queued/sent, worst latency, coverage, relay): healthy delivery points to an ingestion lane rather than the trade path.

1. **Read `~/.hermes/cache/scratch/trade_watch_state.json` before running `trade_watch.py` by hand**: a manual run overwrites `checked_at`, stealing the alert window `[checked_at, alert time]` and hiding the fault.
2. **Inspect MiniPC trader logs by LAN IP** (avoids non-interactive Tailscale prompts):
   `ssh cv-minipc@192.168.88.7 "docker logs -t market-bench-live-spy-trader 2>&1 | grep -n '<Class>'"`
   Then `sed -n '<first>,<last>p'` for the traceback and `grep 'Monid lane:'` for per-cycle lines (container stamps are UTC; alert is ET).
3. **`exceptions=N`** counts distinct `(second, class: message)` pairs, not raw tracebacks.
4. **Prove transience first**: normal yield before and after the hit means a gateway flake. For Monid `$0` lanes, run read-only `monid inspect -p tinyfish -e /free/fetch` and `monid discover -q '<topic>' --tags free --json` (see `references/monid-lane-triage.md`).

## Recurring pitfalls

- **Residual venue shares on close check**: flatten deliberately keeps one 1-share receipt per open long leg in a non-shortable ticker (`execution/flatten.py::keep_targets`). `trade_watch.py` nets `receipt_keep_shares` before calling `flatten_alert`; compare venue shares against `keep_targets` before blaming flatten.
- **`42210000` (`cannot be sold short`) on `SELL`**: inspect both Alpaca accounts and prior `flatten` rows back to entry to separate routing bugs from prior close flatten.
- **Postgres `23514`**: `portfolio_positions` enforces `quantity >= 0` (check `docker logs market-bench-archive-db`).
- **Broadcast drops & zombies**: `enqueue_trade_broadcasts()` drops rows `<= now() - interval '2 minutes'`; `pending` rows with non-null `send_started_at` are unclaimable zombies.
- **Expected `NO_MIRROR`**: `skip_alpaca_mirror=True` (e.g., `apps/engine/tasks/lin_renko_task.py`) is intentional.
- **Off-hours PEAD**: `apps/engine/scripts/update_earnings_alpha.py` can run late; check `gh run list -w update-earnings-alpha.yml`.
