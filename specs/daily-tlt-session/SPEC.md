# SPEC — daily-tlt-session

## Objective

`sys-daily-tlt-close-*` gets the same treatment `sys-daily-spy-*` got: one entry at
**09:31** at a fresh quote, one exit at **15:50** (close−10) at a fresh quote, written
once into trades + `portfolio_positions` + cash. No pre-market MOO, no post-hoc rebuild
of the day.

## Evidence from the 2026-12-02..04 book

| symptom | evidence |
|---|---|
| Entry priced off a pre-market quote | `SHORT 123 @ 80.36` stamped `2026-12-02T14:30:00Z` while TLT's RTH open that day was **79.75** (`fetch_regular_trading_hours_ohlc`). The 0.61 gap is the settlement gain in my repair. |
| The morning row never survives a good day | Covers on 11-30 / 12-01 carry six decimals (`81.50629799999999`) — that is `compute_daily_trade_execution` applying 2 bps to OHLC. `execute_system_daily_bond_close_trade` **deletes every trade for the session** and re-inserts both legs at 16:00 ET. |
| When that 16:00 run misses, the leg strands | 12-02 and 12-03 have entries with no cover and no cash effect; I settled four TLT legs by hand on 2026-12-04. |
| Entry moves no money | `execute_daily_bond_moo_entries` inserts a trade and nothing else: no `portfolio_positions` row, no cash debit. Intraday the portfolio shows a position it never paid for. |
| Cash is overwritten whole | the batch path sets `cash_balance = max(0.0, cash - prev_pnl)` on rerun and `max(0.0, cash + pnl)` after, clamping losses to zero and discarding any other movement. |

Today's book repeats the shape: two open `BUY` legs from 12-04 09:30 (`123` and `125` @
`80.02`) that nothing except the 16:00 batch will close.

## Locked decisions

1. **One lane implementation, two configurations.** SPY and TLT diverged precisely
   because they were separate code paths; the lane becomes a table (ticker, owner
   prefix, entry offset, exit offset, allowlist) and the daemon iterates it.
2. **TLT exits at close−10 (15:50)**, matching its documented MOC 3:50 and the SPY
   `-close-` family. Exit is a live quote, not the official close.
3. **TLT stays `NO_MIRROR`.** No insert-time receipt, no OPG, no EXPIRED state. The row is still attested later as a 1-share venue receipt: that is the house policy for every unmapped lane (`drain_unattested_trades`), and both legs must carry a status so a round trip stays balanced — a NULL exit row is picked up by the Alpaca NULL-repair pass instead.
4. **The batch path stops writing the ledger.** `execute_system_daily_bond_close_trade`
   either goes away or keeps only scoring; `execute_daily_bond_close_exits` and
   `execute_daily_bond_moo_entries` are retired, and `daily-predictor.yml` loses the
   `--ticker TLT --action entry` step (red-line, needs `ALLOW_REDLINE_EDIT=1`).
5. **The lane owns its session.** Any other writer that would touch a session the lane
   already stamped must refuse, keyed on `leg_trade_id` — defence in depth, because the
   caller of the 16:00 batch is not in this repo (not a workflow, not a MiniPC
   crontab/systemd timer, not `apps/cron-dispatcher`) and must not be a prerequisite
   for correctness.

## Slices

### A. Lane table — `apps/engine/execution/daily_session_orders.py`
Hoist the SPY constants into a `LANES` tuple of frozen configs: `spy` (ticker SPY,
prefix `sys-daily-spy-`, intraday exit 15:57) and `tlt` (ticker TLT, prefix
`sys-daily-tlt-close-`, exit 15:50). Entry stays close−independent at 09:31 for both.
`execute_daily_session_entry` / `_exit` take a lane, and the daemon calls each lane.

### B. Entry
`get_quote(ticker, force_refresh=True)`; write the trade with `leg_trade_id`, debit
`cash_balance`, insert the `portfolio_positions` row for BUY (SHORT writes the trade
only, `NO_MIRROR`, as the SPY lane does); sizing `int(cash // price)`.

### C. Exit
15:50 for TLT from a fresh quote; credit cash before clearing the position; stamp
`realized_pnl` on the entry row; deterministic `SELL`/`COVER` id.

### D. Retire
Delete `execute_daily_bond_moo_entries`, `execute_daily_bond_close_exits`, and the
trade-writing branch of `execute_system_daily_bond_close_trade`; update
`tasks/evaluate_daily_predictions.py` so the TLT branch scores without executing; drop
the workflow step; remove the `target_date` dispatch that only the bond lane used.

### E. Cutover
Today's two open TLT `BUY` legs (123 and 125 @ 80.02) are closed by whichever writer
runs first. If the lane deploys before 15:50 it closes them itself; if after, the batch
may have already rewritten them and any residue is settled with
`specs/daily-spy-session/repair_settle_stranded_shorts.py --lane tlt --session <day>
--price <close>`.

### F. Tests
Extend `test_daily_session_orders.py` with TLT entry/exit/sizing/allowlist/no-mirror
cases, a both-lanes-in-one-tick case, and a test that the retired batch functions are
gone; delete `test_daily_bond_trading.py` cases for the retired paths and keep a test
that `evaluate_daily_predictions` writes no TLT trades; extend
`specs/daily-spy-session/verify_close.py` to take `--lane` (or check both prefixes).

### G. Docs
`wiki/concepts/system-portfolios.md` TLT row, `wiki/concepts/state-machines.md`
timeline, `wiki/concepts/daily-spy-live-trading.md` gains a TLT paragraph, and this
spec's status.

## Failure containment

- The 16:00 batch cannot rewrite a lane session even if an unknown caller fires it.
- A missed 15:50 exit leaves the leg to the next 09:31, which settles stale legs before
  entering (already implemented and tested).
- A missed entry leaves the day flat — visible as "no entries" in the 16:10 check,
  which now covers TLT.

## Permitted paths

`apps/engine/execution/daily_session_orders.py`, `apps/engine/execution/daily_bond_trading.py`,
`apps/engine/execution/daily_trading.py`, `apps/engine/tasks/evaluate_daily_predictions.py`,
`apps/engine/cli/trading.py`, `apps/engine/cli/parser.py`, `apps/engine/trading/runner.py`,
`apps/engine/execution/test_daily_session_orders.py`, `apps/engine/execution/test_daily_session_recovery.py`,
`apps/engine/tests/test_daily_bond_trading.py`, `apps/engine/tests/test_evaluate_daily_predictions.py`,
`apps/engine/tests/test_workflow_schedule.py`, `.github/workflows/daily-predictor.yml` (red-line),
`specs/daily-spy-session/verify_close.py`, `wiki/concepts/*.md`.

## Verification

`pytest -n 4` (engine), `ruff check` + `ruff format --check`, `wiki_lint.py`,
`verify.sh --engine` with `ALLOW_REDLINE_EDIT=1`, `deploy_secondary.sh` then an edge
probe inside the container (`import execution.daily_session_orders`, log line shows both
lanes), then `verify_close.py` for both tickers at 16:10.

## Out of scope

Broker mirroring for TLT; the `sys-picks-*` / `sys-sector-*` null-`realized_pnl`
convention; backfilling `portfolio_performance` history; the `p_executed_at` migration.

## Implementation status (2026-12-04)

Shipped as one commit: `TLT_LANE` in `execution/daily_session_orders.py` (one executor, two
configurations), the daemon iterating `LANES` with a merged per-tick verdict,
`daily_bond_trading.py` deleted along with its tests, the evaluation path scoring TLT
without writing trades, and the workflow's `--ticker TLT --action entry` step removed.

Two deviations from the slices as written:

- `merge_session_outcomes` lives in the lane module, not the runner: the runner reached 813
  LOC after the change and the hard ceiling is 800. It now sits at 799, which is worth
  knowing before adding anything else there.
- `verify_close.py` gained a second lane rather than a `--lane` flag, so one run checks
  both instruments and the 16:10 cron needed no prompt change.

Cutover: the 12-04 TLT entries were written by the retired MOO path (09:30, no cash debit,
no position). If the 16:00 batch ran they were rewritten with both legs; if not, they are
settled at the day's close with
`specs/daily-spy-session/repair_settle_stranded_shorts.py --lane tlt --session 2026-12-04
--price <close>`. The lane's first full cycle is 2026-12-07 09:31.
