# Implementation report — repair-shorts-and-trust (2026-12-15)

## What exists

- `db/migrations/20261215200000_restore_daily_session_long_only.sql` — restores the pre-
  `20261215180000` long-only `open_daily_session_leg` body (SHORT legs have no position row).
- `db/migrations/20261215201000_portfolio_positions_nonnegative.sql` — deletes the 8 negative
  position rows, re-adds `quantity_not_negative`, documents the long-only invariant.
- `db/migrations/20261215202000_trust_all_time_match.sql` — adds
  `portfolio_trust_audits.alpaca_all_time_match_pct`.
- `db/migrations/20261215203000_reject_versioned_model_owner.sql` — BEFORE INSERT/UPDATE trigger
  rejecting versioned model owner ids (`gpt-6-luna`, `sys-picks-gpt-6-luna`,
  `sys-daily-spy-MiniMax-M3.1-Flash`, …); the map is pinned to `models.json`.
- `apps/engine/execution/mtm_loop.py` — quotes and values open `SHORT` trades for active
  portfolios; long-only `portfolio_positions` stay the long source.
- `apps/engine/execution/system_shorts.py` — `supports_system_shorts` is true for every owner;
  the prefix gate no longer hides shorts from `update_prices` / `pipeline/stages`.
- `apps/engine/audit/portfolio_auditor.py`, `audit/max_pain_auditor.py` — weekly-sector and Max
  Pain checks union open SHORT trades with `portfolio_positions`.
- `apps/engine/audit/strategy_trust.py` — writes `alpaca_all_time_match_pct` alongside the
  since-12/14 `alpaca_match_pct`; promotion reason names the window.
- `apps/web/src/features/leaderboard/**` — cards, trust table, receipts strip and Arena caveats
  label "since Dec 14" and show all-time coverage; database types carry the new field.
- `specs/repair-shorts-and-trust/repair_20261215_forked_books.py` — the dry-run/apply repair
  (moves gpt entries, closes at the 2026-12-15 official close, merges daily-SPY duplicates,
  removes the orphan 74ae perf row).

## Executed

- Migrations applied to the primary DB with `psql -v ON_ERROR_STOP=1`; all four committed.
  The guard rejects `insert into portfolios ... 'sys-picks-gpt-6-luna'` with the expected error.
- Repair dry-run: `gpt pnl +76.78 eq -> 10043.60`, daily-SPY `10165.51` / `10140.41`, one
  orphan row, `0` negative positions. `--apply`: `gpt exits=6`, `session_eq=10043.60`; both
  duplicates removed.
- `main.py audit-trust` re-ran: 32 rows upserted for 2026-12-15.
- Post-conditions (SQL): `sys-picks-gpt-luna` 120 trades, 0 open legs, 0 positions,
  eq/cash/perf 10043.60; both repaired daily-SPY slots 34 trades, eq 10165.51 / 10140.41;
  orphan `portfolio_performance` rows 0; negative `portfolio_positions` 0.
  Trust rows after repair: minimax 120 trades, window match 95.83%, all-time 48.33%;
  gpt-luna 120 trades, 66.67% / 43.33%.
- MiniPC replica: same counts (orphans 0, negatives 0, no versioned forks); new column,
  trigger and check constraint present.
- Tests: engine full `3422 passed`; web full `1185 passed`; `pnpm biome check` clean;
  `pnpm build:web` ok; `ruff check`/`format --check` clean; `verify.sh` all checks passed;
  `wiki_lint.py` clean (328 pages).

## Accepted trade-offs / not done

- The six repaired gpt exits are ledger settlements at the official close after the venue
  closed: rows are `NO_MIRROR`, no Alpaca order or receipt was invented. Existing fills are
  untouched. The repair stamp is 20:57:00Z.
- `alpaca_match_pct` remains the since-12/14 window used by the 95% verdict/Arena gate; the
  all-time share is stored and shown, but the gate was not switched to all-time.
- LLM-agent SHORT/COVER stays deferred (`execute_portfolio_trade` accepts BUY/SELL only).
- Pre-existing drift not repaired: both daily-SPY MiniMax slots carry four 11/19–12/02 BUY
  entries with `realized_pnl IS NULL` even though matching SELL rows exist.
- Main checkout still has the superseded staged negative-short edits
  (`picks_legs.py`, its test, `20261215180000`, `20261215190000`); they were not touched.
- No commit and no public deploy made; PostgREST replica schema reload is still needed before
  the new web build can select `alpaca_all_time_match_pct` on the public site.
