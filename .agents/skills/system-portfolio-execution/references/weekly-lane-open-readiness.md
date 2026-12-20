# Proving a Weekly Lane Will Trade at the Next Open

Use before promising that a weekly system-portfolio lane (sector rotation, themed rebalance,
any "enter Monday, exit Friday" book) will open positions at the open, and again when the
open has passed and the books are still flat.

## The workflow that matches the name is usually not the executor

The scheduled `*-trade.yml` in this repo is commonly a decoy: each of its runs is green, so
its history reads healthy, but every fire is queued hours late by GitHub and its own ET-hour
guard (`9 <= hour <= 10`) therefore resolves the action to `status` and skips the trade
entirely. A clean run history on that workflow proves nothing about positions.

Find the executor instead:

```bash
# what the workflow actually calls
grep -n 'main.py\|python' .github/workflows/<name>.yml
# who calls the function that opens positions
grep -rn 'run_sector_trade\|execute_.*_entry' apps/engine --include=*.py | grep -v tests
```

The sector lane's real entry is `pipeline/runner.py::_run_scheduled_trading_hooks`, invoked
inside the ingest pipeline after decision processing when `weekday == 0 and hour < 11` ET —
and ingest is dispatched by the Cloudflare Worker at 9:35 ET via `workflow_dispatch`, which
queues immediately. The Friday exit is the mirror hook (`weekday == 4 and hour >= 15`), first
reached by the worker's 15:30 ET ingest dispatch.

Symptoms that confirm the decoy reading: `sector-trade.yml` run history sitting at 05:11 ET
Saturday, 22:07 ET Monday, 20:56 ET Friday; `trades` rows stamped Monday 13:30Z (the legacy
nominal-open literal, EDT-only) and Friday ~20:30Z evenings for the exits.

## Read the guard, not the cron

An entry hook keyed on weekday + hour executes on whichever dispatched run first lands inside
the window; a later run the same morning re-enters nothing because the already-entered check
is per `(session_day, owner, signal)`. So the question is "will any run dispatch inside the
window", not "does the cron minute match the open".

The worker's cron set is UTC while the dispatch branches are written in ET, so a given UTC
cron maps to a different ET hour either side of the DST switch — compute the ET hour from the
scheduled timestamp rather than assuming the comment in `wrangler.jsonc`.

## Dry-run the resolver before the open

```python
# .scratch/dry_run_sector_entry.py — run with the engine venv, ARCHIVE_DB_URL to the local proxy
result = await run_sector_trade(action="entry", dry_run=True)
```

Print a compact summary (status, consensus legs, per-mechanical sectors, horizon statuses)
rather than the whole payload. A healthy dry run returns `status: success` with sized legs;
`partial` means at least one owner was blocked (usually stranded legs), and the CLI exits
non-zero so the scheduled hook reports the same.

Confirm in the same pass, always against the primary DB:

- latest `sector_predictions` cycle exists for today (predictions newest date <= today)
- `correlation_runs` has a run dated today, otherwise the mechanical lanes resolve from stale
  correlations and re-enter last week's pairs
- the short-horizon lanes are flat — their Friday exits booked `SELL`/`COVER` rows

## What a correct dry run looks like

- `consensus`: aggregated from the latest prediction cycle, `BUY` on net-positive sectors and
  `SHORT` on net-negative, 50/50 cash split across legs
- `mechanical`: four pairs from `correlation_data`, one per benchmark owner
- `horizons`: `skipped — Active positions exist` for 30d/90d while their cycle is live. That
  skip is correct: those books hold across weeks and roll only when the horizon expires.

A leg missing from a lane you expected is usually a missing price, not a missing vote —
compare the vote tally (`resolve_sector_predictions`) against the legs before blaming the
aggregation.

## Watch the open rather than trusting the schedule

Poll the `trades` table for today's `executed_at` and the expected dispatch's run status; exit
clean when legs appear, alert when the run completes without them (so the manual entry still
happens during the session), and alert when no run was dispatched inside the window at all.
The fallback is `main.py sector-trade --action entry` against the primary DB, which bypasses
the schedule but not the trading-day or already-entered guards.
