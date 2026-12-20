# Owner-rename duplicates (stale engine forks)

A slot rename (`sys-picks-gpt-6-luna` → `sys-picks-gpt-luna`) only moves the
portfolio rows. Any engine process still running pre-rename code resolves
`picks_owner_id(model_name)` the old way and `get_or_create`s a fresh **versioned**
owner id. If the rename migration landed before the daemon redeploy, the morning
entry writes the basket to the stale-id duplicate; the afternoon exit (new code)
looks only at the slot and closes nothing, so the duplicate keeps its open legs.

## Triage before calling it a holdout/test book

1. Look for both rows: the slot (history, `portfolio_performance` many dates)
   and the versioned owner (created today, one perf date, only the current
   session's trades).
2. Compare the other renamed families — `sys-daily-spy-*` and
   `sys-daily-spy-close-*` MiniMax books fork the same way.
3. Orphans: a stray `portfolio_performance` row whose `portfolio_id` has no
   `portfolios` row (the old-code entry created and then lost a book) is the
   same incident; delete it after the move.

## Repair (dry-run first, one script, session-scoped)

- Move the stray's entry trades to the slot (`trades.portfolio_id` update); the
  `order_attestations`/`trade_id` receipts follow the row.
- Delete the stray's `portfolio_positions` rows (including negative shorts from
  a half-applied signed-position attempt) instead of moving them.
- Close moved legs with the lane's pure ledger writer (`_write_close_legs` +
  `persist_close`), not the live `execute_*` entry point: `require_session()`
  blocks after hours and the live path would try to place venue orders. Stamp
  the lane's edge, use official EOD closes, set `alpaca_status='NO_MIRROR'` on
  those exit rows — no receipt may be invented.
- Delete the duplicate's perf rows + portfolio row, and any orphan perf rows.
- For a `sys-daily-spy*` slot the carried equity is not always $10,000 (it can be a renamed
  older book, e.g. 10,037.31): add the duplicate's *day* realized P&L to the slot's own
  baseline (`slot.total_equity + sum(exit realized_pnl)`); never copy the duplicate's
  $10,000-based equity over. Assert the slot had no trades for that session before the move.
- Scope by session date and the specific duplicate owner; unrelated pre-existing unstamped
  entries (a BUY with `realized_pnl IS NULL` plus a same-session SELL) are separate drift and
  must not be swept into the fork repair.
- Do **not** just delete the stray or void it: the slot loses the session's P&L
  and its history stays missing a day.

## Prevention (the stale process is the bug)

- Deploy *every* writer (daemon loops and workflow checkouts) **before** the
  next entry window after a rename; check the MiniPC container start time
  against the entry timestamp.
- Removing negative `portfolio_positions` rows while an older deployed `mtm_loop`
  or `update_prices` loop still reads only that table makes short-only books lose
  their short mark on the next run. Ship the ledger-short valuation code and
  rebuild those containers before the next market open; verify the container's
  `mtm_loop.py` md5 matches the branch.
- Add a DB trigger rejecting versioned owner ids on `portfolios` INSERT/owner
  rename (bare model id and `sys-picks-` / `sys-daily-spy-` /
  `sys-daily-spy-close-` / `sys-daily-tlt-close-` prefixes), pinned to
  `PORTFOLIO_MODELS` by a migration-reading test. Old archived rows stay
  updateable; the trigger is on insert/rename only.

## Don't misread it

- The duplicate is **not** a holdout/test portfolio; no such concept exists in
  the lane.
- `portfolio_performance.created_at` is first-write (often 09:30). The row's
  `total_equity` is upserted later; comparing the two gives a fake `0.00%`
  intraday return. Day returns come from consecutive `date` rows.
