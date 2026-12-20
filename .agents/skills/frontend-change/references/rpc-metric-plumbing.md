# Adding a metric the UI must explain (leaderboard Up Days)

Worked example: turning the leaderboard's bare "Consistency" percentage into
"Up Days — `9/10 · 78.6%`" because the number was a Laplace-smoothed up-day
rate, not a stability or pass-rate. Same shape applies to any RPC column that
arrives without its own explanation.

## 1. The value the UI needs must exist in the payload

A smoothed rate can't be reverse-engineered into its counts (two unknowns, one
equation). If the UI is to show `9/10`, the RPC has to return 9 and 10.

Files touched (all four, in this order):

1. `supabase/migrations/<ts>_..._columns.sql` — `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`
   for materialised tables **plus** the one-time backfill.
2. `supabase/migrations/<ts>_..._rpc.sql` — a new file that DROPs and re-CREATEs the
   function with the extra `RETURNS TABLE` columns and the extra SELECT fields.
   Do **not** put the backfill in this file: `apps/engine/tests/test_conviction_migration.py`
   asserts `jsonb_array_elements` never appears in the migration holding the
   request-path RPC (zero JSONB unpacking on reads).
3. retired public_stats materialiser row dict
   (`build_bot_leaderboard_window_rows`) so the counts are written on refresh.
4. `packages/database/index.ts` + the formatter/component.

## 2. Render both parts

- `formatUpDays(up, active, score)` → `"9/10 · 78.6%"`, falling back to the bare
  percentage when counts are missing (schema not deployed yet) — that fallback is
  what keeps the page working across a migration/web deploy skew.
- Rename the column to the plain-language thing (`Up Days`), not the scoring key.
- The design system bans tooltips, so the definition goes in an in-flow legend
  line under the page subtitle, including the weight difference (20% of an LLM's
  score vs 30% of a System/User Bot's) — same column, two formulas is itself a
  source of the confusion.

## 3. Verify against a real server, not a mock

```bash
# primary's PostgREST proxy, so migrated-but-undeployed schema is what renders
cd apps/web && ARCHIVE_DB_URL=http://127.0.0.1:3001 VITE_ARCHIVE_DB_URL=http://127.0.0.1:3001 pnpm dev --port 3010
curl -s http://127.0.0.1:3010/leaderboard | python3 -  # strip tags from <tr> cells
```

Check the numbers add up: `(up + 2) * 100 / (active + 4)` must equal the cell's
percentage. Also validate the SQL against the local primary in one transaction
first (`{ echo 'BEGIN;'; cat migration.sql; echo 'ROLLBACK;'; } | docker exec -i \
  market-bench-archive-db psql -U postgres -d market_bench_archive -v ON_ERROR_STOP=1`),
and confirm the backfill against the raw curve — beware comparing equity as
**text** (`'9820.16' > '10015.27'` is true lexicographically; cast `::NUMERIC`).

## 4. Traps hit on the way

- `vitest --reporter=basic` was removed in vitest 4 — it fails as a custom-reporter
  load error. Drop the flag.
- A guard test written as `"signal = 'short'" in sql` can pass off a *comment* in the
  migration header. Assert the real predicate: `upper(t.signal) = 'short'`.
- The browser tool refuses `127.0.0.1`, and bare `chromium-browser --headless
  --screenshot` on an animated scene route never exits (infinite animation keeps the
  compositor busy; `--virtual-time-budget` doesn't help). Use
  the settled screenshot helper for pixels, or parse SSR HTML for text.
- **Deploy-order drift:** if the materialiser's upsert does not list the new columns,
  the production runner keeps refreshing `consistency_score` while leaving the
  backfilled counts stale. Ship the migration and the engine restart together, or the
  page shows a fraction that no longer matches its percentage.
