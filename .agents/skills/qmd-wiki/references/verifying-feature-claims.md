# Verifying a documented feature is actually live

Wiki pages are written from the design. A page can describe a dashboard tab, CLI command and scheduled step that all exist as source files while the feature produces nothing. Before you tell the user where to find something, prove the three layers.

## 1. UI — is the data fetch actually wired?

- Locate the fetch function, then grep for its **importers**. Defined-but-unimported `fetchX()` means the component renders its empty state permanently.
  ```sh
  grep -rn "fetchX" apps/web/src
  ```
- Read the route loader: does it fetch the data and pass the prop through? A page signature like `initialBaskets = []` feeding `useState(initialBaskets)` is an always-empty tab regardless of database contents.
- Check `validateSearch` in the route file before quoting a deep link. A query param it does not list (e.g. only `TLT` accepted, `PICKS` not) silently falls back to the default view, so give the click path instead of a URL.

## 2. DB — is the schema actually applied?

Self-hosted archive stack: Postgres container `market-bench-archive-db`, database name is **`market_bench_archive`** (not `postgres` — querying `-d postgres` returns "relation does not exist" and misleads you).

```sh
# does the table exist at all
docker exec market-bench-archive-db psql -U postgres -d market_bench_archive -tAc "select table_name from information_schema.tables where table_schema='public' and table_name ilike '%keyword%' order by 1;"

# primary (f) or replica (t)
docker exec market-bench-archive-db psql -U postgres -d market_bench_archive -tAc "select pg_is_in_recovery();"
```

- **Read `apps/web/src/lib/db.ts` before probing.** `getDbAdminClient()` talks to `ARCHIVE_DB_URL`, not `SUPABASE_AUTH_URL`. Probing the auth project for a domain table returns `PGRST205 ... Could not find the table ... in the schema cache`, which reads exactly like a missing migration and sends you hunting for an SQL fix that is not needed. Load the env with `set -a; . apps/web/.env; set +a`, then query `$ARCHIVE_DB_URL/rest/v1/<table>?select=*&limit=5` with the archive service-role key in the `apikey` and `Authorization` headers — reference the variable, never echo it.

- A migration file sitting in `supabase/migrations/` proves nothing. There is **no `supabase_migrations.schema_migrations`** table in this stack, so `information_schema.tables` (or a table-specific probe) is the only proof of application.
- Probe codes: `200` = table exposed and readable; `404` = absent from the schema cache / never applied.

## 3. Producer — would any rows exist?

- Confirm the scheduled workflow step exists **and** its target table exists. An unapplied migration makes the CI step a silent failure visible only in run logs.
- A CLI command being routable proves the handler exists, not that a run succeeded: `<eng>/bin/python3 apps/engine/main.py <command>` plus a table check on the resulting rows.
- After applying any migration, the edge replica needs its PostgREST schema cache reloaded (see the deploy mandate in AGENTS.md) or public reads keep returning `PGRST205`.
- **Follow the reader's predicate to the writer, not just to the table.** A feature can be permanently empty with a healthy producer: the route filters `is_public = true` (or `user_id`, or `status`), while the seeder writes template rows that never accumulate the child rows because users run their own clones. Both sides are populated; their sets never intersect, so the empty state is the shipped design, not a data gap. Name the exact shipped-only set and the code that would have to change.
- **Before flipping a boolean column to publish or unpublish a row, grep every write path that touches that column.** Save/update handlers commonly carry the flag in the update payload with a `false` default, so the next UI save silently reverts your manual `UPDATE` — the publish looks like it decayed on its own. Prefer a dedicated pointer table over reusing a mutable row flag, and check the flag-preservation behaviour before offering the one-row unblock as durable.

## 4. Cadence and limits — is the number in the copy the code's number?

UI copy and wiki pages are both **derived** artefacts. A wiki page that quotes a component's string inherits that string's staleness, so the page and the component can agree perfectly and both be wrong. Never state how often something runs, or how many of something a user gets, on the strength of either.

- **Read the scheduler constant, not the prose.** `grep -rn "SLOTS\|INTERVAL\|CADENCE" apps/engine/recipes/runner.py`, then open the constant and count the tuple — a docstring saying "3x/day" can sit directly above a 14-entry half-hourly slot grid. Both slot grid and trigger window matter (`LIVE_SLOTS_ET` with a 20-minute `SLOT_WINDOW_SECONDS` window per 30-minute slot).
- **Find the real launcher.** A `.github/workflows/*.yml` cron list is not the trigger when the thing is a long-running daemon; grep the deploy config (`docker/archive/docker-compose.secondary.yml` runs `python3 -m recipes.runner --loop`) and the `--loop` / `--once` flags in `main()`. No workflow job runs recipe paper turns.
- **Date the number before repeating it.** `git log --oneline -S "<constant or phrase>" -- <file>` shows when the cadence changed; a copy string that predates that commit is stale by construction. `2faffca9`-style commits carry the old cadence in their docstrings and changelog prose, so they look authoritative and are not.
- **Do not read a concurrency cap as throughput.** `maxLiveRecipes: 3` in the legacy recipes quota API (removed) caps how many live bots run at once; it says nothing about turns per day. Copy like "3 live paper bots" is correct against that cap while "3 live paper turns/day" next to it is not.
- **Separate backtest slots from live slots.** Backtests still expand to three bars/day (`TRADING_SLOTS_ET = ((9,30),(12,30),(15,30))` in the legacy intraday bars module, removed) while live turns run the 30-minute grid plus a 5-minute Turbo lane. A "3x/day" sentence is therefore stale in a live-cadence context and accurate in a backtest one — check which noun the page is talking about before "fixing" it.
- **Report the drift as one finding with every site that repeats the number.** The same figure typically lives in a gate callout, a builder chat line, and the wiki page quoting the callout; fixing one leaves the other two to re-seed the mistake.

## 5. Coverage — are recent features documented?

When the question is "are our wiki/docs updated with the recent features?", compare the commits to the docs rather than trusting that a feature commit touched its page.

1. **Feature inventory**: `git log --date=short --pretty='%h %ad %s' -25`.
2. **Wiki/docs touch history**: `git log -25 --name-only --pretty='%h %ad %s' -- wiki/ docs/`. A feature commit whose stat contains no `wiki/` or `docs/` path is undocumented — grep the wiki for its module stem and feature noun (`grep -rli '<term>' wiki/ --include=*.md`) to confirm there is no page, then check `specs/` for the same slug.
3. **Page last-touch vs later code commits**: `git log -1 --date=short --format='%h %ad' -- wiki/entities/<page>.md`, then `git log --oneline <page-sha>..HEAD -- <code paths>`. A tuning commit after the page's last touch means the page is stale even though the original feature commit updated it. Read the current constant (`grep -n '<CONST>' <file>`) and rewrite the page to that value — do not inherit the page's number.
4. **Runtime check for deployed-but-uncommitted work**: `git status --short` in the main checkout plus `ssh cv-minipc@<host> "docker ps --format '{{.Names}} {{.Status}}'"` shows a healthy container whose module is untracked and has no page or spec. That is the biggest docs gap: it is live but invisible to `git log -- wiki/`.
5. **Closing an undocumented deployed feature**: move its files into `.worktrees/<slug>` (copy there, restore those paths in main), write `specs/<slug>/SPEC.md` + `wiki/entities/<slug>.md` + one `wiki/index.md` line, add the compose service to `wiki/entities/operator-runbook.md` if it is one, then `wiki_lint.py` + `verify.sh --engine` before committing.

## Answer shape

1. Where it is **supposed** to appear: exact route, tab label, and `path:line` of the component.
2. What the user will **actually** see today, quoted from the empty-state string.
3. Each independent break as a numbered finding, with the command/output that proved it.
4. A fix plan ending on the approval gate (the repo mandates plan-first, no execution without "go ahead").
5. When the only break is data, lead with the single-row unblock (exact `PATCH`/SQL) plus what will revert it, then offer the structural fix as option two. Do not answer a "how do I turn this on" question with a refactor-only plan.
