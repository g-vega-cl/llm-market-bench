# Probing a running product

For claims about what the deployed product shows ("I see two X", a wrong count, a missing row), the
repo is not the fact source. Read the deployed database and the served page; the repo only names the
files that render them.

## Read-only DB probe

Write a throwaway probe under `.scratch/<name>.py` and run it with the project venv from the repo
root.

- Load the app env with `dotenv` (`apps/engine/.env` or `apps/web/.env`); PostgREST needs
  `SUPABASE_PROJECT_URL`/`ARCHIVE_DB_URL` plus `SUPABASE_SERVICE_ROLE_KEY`/`ARCHIVE_DB_SERVICE_ROLE_KEY`
  (`apikey` + `Authorization: Bearer ...` headers).
- Public reads need no service role: the anon key (`ARCHIVE_DB_ANON_KEY` /
  `VITE_ARCHIVE_DB_ANON_KEY`) answers public PostgREST RPCs (`POST /rest/v1/rpc/<fn>` with the same
  two headers) and is enough to test what a page shows for any parameter — e.g. `get_leaderboard_page`
  at `p_time_window_days` 7 and 30. Use the service role only for tables RLS hides.
- **A window label is a definition, not an argument — confirm the anchor before quoting it.** An
  RPC's `time_window_days = 1` is not necessarily the UI's `1D`: `get_leaderboard_page(1)` anchors at
  `NOW() - 1 day` against the latest daily snapshot (previous close → now) and reads ~0.00% for most
  books, while the product's session 1D is close vs `portfolio_performance.open_equity` (SPY:
  `price_history.open → close`). The rolling `portfolio_performance.total_equity` equals current
  equity, so using it as an "open" measures a guaranteed zero. Read the definition in the wiki /
  session model first; a wrong basis becomes a confident "fact" the user has to correct.
- Read every env file in the probe and `setdefault` the keys: some archive vars exist only in
  `apps/web/.env`, not the repo-root `.env`. The Secret Protection Gate refuses a raw `.env` dump in
  the terminal, so let the script load the file and print only the host and aggregates, never keys.
- Timestamped history tables: order **descending** for current values.
  `price_history?order=fetched_at.asc&limit=500` returns the oldest rows (a benchmark price from
  years back) and reads like stale data rather than a wrong query — use `order=fetched_at.desc` or
  page until the latest timestamp.
- For a stats mock, call the page's own RPC at each window the mock invents and compute the summary
  (best / mean / median) from the returned rows; put that comparison next to the mock's printed
  figures before asking the user which ones to use.
- Page the REST result yourself (`limit=1000`, `offset`) — PostgREST caps a single response; stop
  when a page is shorter than the limit.
- If the probe imports engine modules (`from core.db import get_db_client`), insert
  `sys.path.insert(0, os.path.join(os.getcwd(), "apps/engine"))` first; running a venv on a scratch
  file puts the scratch dir on `sys.path`, not the repo root.
- Match rows on the label **and** on likely legacy spellings (`X-v4`, `X-old`, archived owner ids);
  selecting only the current id hides the second row.
- Compare three populations explicitly: all DB rows → rows the main ranking RPC returns → rows the
  page renders. The gap between the first two is the population the product intends to show;
  anything in the gap leaking into a surface is the defect.
- For a materialized/snapshot table, also read the writer: a daily history backfilled in one run
  ranks every portfolio that has trades up to that date, so entities archived later stay ranked.

## Read the served page in every state

- Fetch the default HTML (`requests.get(url)` with a browser UA) and strip `<script>`/`<style>`
  before text extraction: the SSR payload is serialized JSON and a string there is not necessarily
  rendered. Count rendered occurrences, not raw matches.
- Drive the hydrated page in a headless browser for the interactive states:
  - a text-node walker (`TreeWalker(document.body, NodeFilter.SHOW_TEXT)`) lists every visible label
    matching the term with its parent class;
  - click each category filter / tab in the section and dump the rows again (`tr.innerText`);
  - for replay/playhead widgets, sample more than the final state — an intro sweep or a historical
    window shows entries the default view never renders.
- Check the population edges, not just the first screen: a filter that lists 15 rows where the RPC
  returns 5 is the tell.

## Why two of one entity usually exists

1. **A rename left the old id behind.** The canonical id moved; the old portfolio/owner id was frozen
   and put in an archive/legacy list. The main ranking RPC excludes it, so the default list looks
   right. Treat the old row as history (deliberate), not as a bug to delete.
2. **A newer read surface never applied the exclusion.** Audit tables, materialized history tables,
   category filters and backfill jobs often rank every row that ever traded, including archived
   owners. That is the leak. Grep the predicate the main RPC uses (archive list / active allowlist)
   and check whether each newer reader calls it.
3. **A fallback mislabels the unmatched row.** A display helper passed a UUID (no join to owner_id)
   can fail the system-portfolio predicate, get classified as an LLM, and be named with the first
   eight characters of the id. Fix the join/classifier, not the label.
4. **History is a reconstruction.** A snapshot table backfilled in one run is computed from today's
   audits; an entity archived later still appears in early snapshots and in the replay legend. Decide
   whether the product wants the live roster or the true point-in-time roster before filtering it.
5. **A stale process can fork a one-day duplicate after a rename.** The rename migration moves the
   old UUID to the slot id, then an engine process still running pre-rename code get-or-creates a
   fresh book at the versioned owner id at the next session; the new exit hook looks only at the slot
   and leaves those legs open. Signature: duplicate owner id carries the version token, has a single
   `portfolio_performance` day (today), and the slot book has the full history. Do not accept
   "test/holdout book" as the explanation unless code defines one.

## What the interview round should say

State the measured identities (ids, names, which are active vs archived), the count the default view
renders, and each leaking surface with its row count. Ask ONE confirmation question that names the
candidate pairs; default to the shared root cause when several readings point to the same missing
predicate. Never tell the user they did not see what they saw because the default SSR HTML has one
occurrence.

## After the identity is confirmed

- **Check the invariant the user asserts.** "Archived shouldn't be trading" is a DB query:
  open-positions count per affected `portfolio_id` and the latest `trades.executed_at` for each.
  Report "flat, last trade <date>" or name the portfolio that is still trading — separately from
  rows that are merely still rendered.
- **Price a retroactive fix before offering it.** If the duplicate came from a rename that forked a
  new portfolio instead of continuing the old one, pull both `portfolio_performance` series around
  the fork: the old book ends at its own equity (positions may be marked to market until a later
  liquidation) and the new book restarts at initial cash with its own full trade list. Two
  overlapping curves with different baselines cannot be joined without rewriting returns — say so
  and default to applying continuity from the next bump.
- **Enumerate label matches by category before accepting "only one should be shown".** A model name
  can appear on one model portfolio, several active strategy books and archived rows; list the
  counts per category and ask which set stays.
