# Retiring and deleting a portfolio owner

Depth for `SKILL.md` rules 14–15, and for any ask of the form "these books are dead, clean them up".
The rules classify; this file is the recipe.

## Classify first, act second

| state | signature | what it is |
| --- | --- | --- |
| **live** | id is a configured `*_MODEL` value (or an allowlisted lane id) and `decisions` has rows in the last few sessions | healthy or prompt-constrained — audit the decision stream |
| **zombie** | id absent from the roster, `portfolio_positions` > 0, `last_updated_at` fresh | no lane will ever close the legs, but marks keep floating the equity — uncloseable liability |
| **husk** | id absent from the roster, 0 trades, 0 positions, 0 decisions, every mark equal to the initial balance | inert row, one new flat snapshot per session |

Roster = `packages/config/models.json` (`*_MODEL` values, `AUTORESEARCH_TRACKS`,
`AUTORESEARCH_EXPERIMENT_OWNER_IDS`). `isActiveOwnerId` (web) and `ACTIVE_OWNER_IDS` (engine) derive
from it, so an owner outside the file is inactive on every page — while
`apps/engine/scripts/update_prices.py` (`_fetch_portfolio_owners`) still marks it, because that loop filters only on the
archive array. Fresh marks are therefore not liveness.

A non-model owner (a task or pipeline hook that calls `Portfolio(owner_id=...)` with its own id) looks
identical to a zombie on the site and is genuinely live. Grep the owner id before deciding.

## Proving the book ever traded

`apps/engine/scripts/reset_state.py` (`llm_only`) deletes `decisions` by `model_name`, then `trades`,
`portfolio_positions` and `portfolio_performance` for every non-`sys-` owner, and rewrites equity to
the baseline. After it runs, a husk and a book that traded for months are indistinguishable from the
ledger.

- `llm_reasoning_logs` is the surviving record. No task type is a portfolio turn, but the `INGESTION`
  rows embed the model's own `response` payload, whose `decisions[]` carries BUY/SELL signals. Parse
  the payload (it may arrive as a JSON string) and count signals per `model_name`.
- `git log --follow -- packages/config/models.json` dates each rotation: a slug that held a provider
  slot until some commit was rotated, and its portfolio row was orphaned then.
- Check that a pre-reset backup exists before promising recovery; backup retention is usually younger
  than the database's life. If it is, say the history is gone rather than estimating what it held.

Report "no activity since the reset", never "never traded", unless the log is empty too.

## Deleting the rows

Irreversible. Only for husks, and only with a snapshot.

1. **Export first.** `portfolios` rows plus their `portfolio_performance` children to a dated JSON
   outside the repo (e.g. `~/.local/share/<app>/delete-snapshots/<kind>-<ts>.json`).
2. **Gate on zero activity.** Assert 0 `trades`, 0 `portfolio_positions`, 0 `position_pnl`, and
   `total_equity == initial` for every id; abort the whole batch on the first violation. A "husk"
   whose equity moved is somebody's live book.
3. **Delete by exact `owner_id` list**, with `Prefer: return=representation`. The response body is
   your row count; a 200 with an empty body proves nothing.
4. **Do not trust the migration's `on delete cascade`.** If the DELETE returns 200 and the child rows
   still query back, the live constraint does not exist: delete `portfolio_performance` by
   `portfolio_id` explicitly. The audit checks orphans for `trades` and `portfolio_positions` but not
   for performance, so leftover marks are counted by every later analysis and reported by nothing.
5. **Verify.** 0 rows for those owners in every table, table totals moved by exactly the snapped
   counts, and the leaderboard view count unchanged (husks are already excluded there by the
   flat-series predicate, so a change in that number means the delete hit something else).
6. **Tombstone.** Nothing stops a test fixture or a re-seeded roster from recreating the row. Keep the
   id on the archive list, or add the assert that fails when it comes back.

Deleting is not the same as archiving: an archived owner keeps every row and freezes its history; a
deleted one loses the only identity record of a book whose trade history may already be gone. Say
which one the user asked for, and do not swap one for the other mid-task.

## Conditional approvals

"If these never traded, remove them" is a premise to verify, not blanket permission. Check it against
the classification and the log evidence; when it fails for most of the set, name the subset that
qualifies and hold the rest. When the instruction still stands, the snapshot in step 1 is what lets
you execute an irreversible write on the user's word while keeping a rollback, and the report has to
say both: what was removed and where the restore file lives.
