# Intraday P&L Reconstruction

Use when asked for per-portfolio "intraday" / "today's" P&L across the book, to audit a table
someone else produced, or to answer "did the books open at the open and close at the close".

## Pick the baseline first

Two metrics share the word "intraday":

- **Since open** (gap-excluded): `equity_now - equity_at_open`. Needs today's open for every
  pre-open holding, or a persisted open-equity snapshot. Not derivable from
  `portfolio_performance` alone.
- **Today's move** (prior close → now): `equity_now - prior_session_close_equity`. Always
  available for every active portfolio: the prior-day and today rows of
  `portfolio_performance`, or `portfolios.total_equity` vs the prior row. The site's "Daily
  Move" tile is this one (last two rows).

State which one you are producing. "From the market open to the market close" is **since
open**; give the prior-close day move only as contrast. A book long overnight and sold at the
open can show a small since-open gain and a much larger daily gain because the gap sits in the
second metric only.

## Universe

- The live universe is `portfolio_leaderboard`; `portfolios` also holds retired books. Check
  the view's row count and owner list (it is the 32-row active set on a normal day).
- Archived/superseded owners (`ARCHIVED_PORTFOLIO_OWNER_IDS` in `packages/config/models.json`,
  plus leaderboard-excluded superseded books) are frozen: zero positions/trades, equity ==
  cash, last `portfolio_performance` row months old, never marked. Exclude them from "N
  portfolios" counts; if a table includes them, their 0.00 is a frozen book, not a return.
- Report coverage over the active universe, not over all `portfolios` rows.

## Pre-open positions

`portfolio_positions` is long-only; shorts live in `trades` (`SHORT`/`COVER`; open = the SHORT
row whose `realized_pnl IS NULL`, same rule as `mtm_loop._open_short_rows`).

- **pre-open long qty per (portfolio, ticker) = `coalesce(current qty, 0) − today's BUY qty +
  today's SELL qty`, evaluated over the UNION of current `portfolio_positions` keys and today's
  trade keys.** Starting from `portfolio_positions` alone silently drops every ticker the book
  sold out of today (no row remains, `sells_today > 0`) and understates the open mark by that
  position's value — thousands on a ~$10k book when the whole book was sold at the open.

  ```sql
  with cur as (select portfolio_id, ticker, quantity from portfolio_positions),
  today as (select portfolio_id, ticker,
      sum(case when signal='BUY'  then quantity else 0 end) buys,
      sum(case when signal='SELL' then quantity else 0 end) sells
    from trades
    where executed_at >= :day_start and executed_at < :day_end
    group by 1,2),
  keys as (select portfolio_id, ticker from cur
           union select portfolio_id, ticker from today)
  select k.portfolio_id, k.ticker,
         (coalesce(c.quantity,0) - coalesce(t.buys,0) + coalesce(t.sells,0))::int as pre_qty
  from keys k
  left join cur c on c.portfolio_id = k.portfolio_id and c.ticker = k.ticker
  left join today t on t.portfolio_id = k.portfolio_id and t.ticker = k.ticker
  where coalesce(c.quantity,0) - coalesce(t.buys,0) + coalesce(t.sells,0) <> 0;
  ```

- pre-open short qty(t) = net `SHORT` − `COVER` **strictly before today**. Do not subtract
  today's `SHORT` (that is a new leg, not a reduction of the opening one), and add back a
  pre-open short that was COVERed today.
- **Short entry price: use the open short lots only** — `signal='SHORT' AND realized_pnl IS
  NULL`, weighted `sum(total_cost)/sum(quantity)` — never `max(price)` across the ticker's
  SHORT history. A lane that re-shorts a ticker month after month has covered lots at stale
  prices; the max picks the stale lot and swings the open mark by dollars per share (one
  82-share book was ~$340 off). A net test (`sum(SHORT) − sum(COVER)`) finds which tickers
  are short; the open rows give the right entry.
- "current − buys + sells" alone is not a general pre-open book: it drops short legs. It only
  looks right when no clean book carries a pre-open short.

## Since-open baseline (long + short)

```
open_equity = prior_close_cash
            + Σ_long  qty × today_open
            + Σ_short qty × (entry_price − today_open)
```

- `prior_close_cash` is `portfolio_performance.cash_balance` for the prior session (a closing
  snapshot; holding a position consumes no cash).
- `entry_price` for a pre-open short is the price on its open `SHORT` trade; weight multiple
  lots.
- Include pre-open positions only. Today's buys/sells/shorts/fills are already reflected in
  `portfolios.total_equity`; do not add them again.
- A short opened today contributes 0 at entry; its P&L appears in `equity_now - open_equity`.
- A book that is flat at both the open and the close (daily SPY/TLT, picks, max-pain) has
  `open_equity` = prior close cash and `close − open` equal to the day's realized P&L — a
  cheap identity to spot-check the reconstruction.

Cross-check against `prior_close_equity + Σ_long qty × (open − prior_close) + Σ_short qty ×
(prior_close − open)`. On a good pull the two agree to a few hundredths of a percent per book
(≤0.02%); they are not bit-identical because `portfolio_performance` marks and the daily-bar
source come from different quote snapshots. A gap above ~0.2% is a bug: a missing pre-open
leg, a wrong short entry price, or a quantity built off current positions instead of the union
above. Report the cash route; the tiny mismatch is not a data defect.

## Where today's opens come from

- `price_history` has **no `date` column** (keyed `ticker, fetched_at`) and is often empty for
  today — do not query it by date. `historical_eod_bars` typically has no today row before the
  EOD sync. Neither is a usable intraday open source.
- Read the configured provider directly, read-only: `MarketDataManager().provider.get_history(ticker, days=10)`
  returns a `list[dict]` sorted newest-first with keys `price` (close), `open`, `high`, `low`,
  `volume`, `fetched_at` (`YYYY-MM-DD`). Run it under `apps/engine/.venv/bin/python3` with
  `sys.path` prefixed by `apps/engine` and `load_dotenv('apps/engine/.env')` first. Do **not**
  call `MarketDataManager.get_history()` — it `save_history`s into `price_history`, which is a
  DB write. Pull `days=10` to clear a weekend, concurrency ~4, and collect pre-open long +
  open short + today's traded tickers in one pass; a missing ticker leaves that book without an
  open mark.
- A ticker can have no bar at all (no trade, unusual symbol): fall back to
  `market_data_cache.price` (its quote had `open_price == price`) and name the ticker as held
  flat in the caveats.
- **"Official open" has three definitions and they disagree by basis.** `daily_predictions.open_price`
  / `daily_stock_picks.open_price` are the engine's hourly-bar RTH resolver (the grader's
  basis); the provider daily bar's `open`; a live 09:31 quote. They differ by tenths of a
  percent (JPM 290.73 vs 290.01 on the same session). Pick one basis — the provider daily bar
  for reconstruction — state it, and never blend. Daily-lane entries are live 09:31 quotes
  (~7 bps under a rising open); picks ledger entries are the live quote's `open_price` ×
  (1 ± 5 bps), so a picks entry will not equal `daily_stock_picks.open_price` to the cent.
  That is a basis difference, not a pricing defect.

## Answering "did they open at the open / close at the close"

Four checks, each one query, in this order. Report stamps in ET with
`to_char(executed_at at time zone 'America/New_York','HH24:MI:SS')` — `executed_at` is UTC;
never apply a fixed offset.

1. **Trades by owner and signal.** Group today's `trades` by `portfolios.owner_id, signal`
   with `min/max(executed_at)`. Compare with the lane's documented edges: daily SPY 09:31 →
   15:57 (close−3m); `sys-daily-spy-close-*` / `sys-daily-tlt-close-*` 09:31 → 15:50
   (close−10m); picks entry window 09:31–10:00, exit window 15:57–16:00; max-pain enters
   ~09:32, exit deadline 15:50 (fires on the first 5-min hook tick after it); sector books
   Monday 09:35 → Friday 16:05. Weekly/monthly books (sector benchmarks, frontier-tech,
   future-forces, smid-compounder, sentiment-fader) and quiet agent books legitimately have
   no trades on a random day — list them, do not call them misses.
2. **Stamp vs venue clock.** `executed_at` is the ledger stamp; `alpaca_submitted_at` /
   `alpaca_filled_at` are when the one-share receipt reached the venue. A round stamp can be
   a literal while the run happened later: picks entries read 09:30:00 while receipts went
   out 09:33–09:50 on a build that predated the live-stamp fix. Read the delay from the venue
   columns. A `REJECTED` long-exit receipt with `42210000 asset "X" cannot be sold short` is a
   shared-account short sale on a one-share receipt — receipt-side only, ledger clean. The
   receipt is an attestation (typically 1 share), not the book fill.
3. **Price basis.** Entry price vs that session's official open, exit price vs official
   close. A pre-close exit (15:50 / 15:57) sits up to a couple of tenths of a percent off the
   close print depending on the last minutes; that is the documented design (receipts must
   fill before the bell), not a defect. Report the diff, do not silently rebase.
4. **Flatness and leg completeness.** Current `portfolio_positions` rows + open `SHORT` rows
   (`realized_pnl IS NULL`) per owner: a book still holding a row has not closed. Swing lanes
   (pead-drift, sector, agents, live-spy-trader) holding overnight are not misses. For picks,
   diff the basket's expected legs (`daily_stock_picks` joined via
   `daily_stock_baskets.target_date`) against the book's BUY/SHORT rows for the date: a 6-pick
   basket showing 3 longs + 1 short is a **partial entry** — the sequential loop aborted after
   the first short and the next tick read any existing row as already entered. The
   resumable-entry fix plans every leg first and opens only the missing ones; check which
   build ran (image source is baked) before blaming the lane. Also confirm every model with
   a SPY/TLT prediction has its book: `daily_predictions` for `target_date` lists the
   expected ticker/model pairs.

## Output shape

- Headline: active-universe total open→close in dollars and percent with both equity marks,
  then up / down / flat counts, prior-close→close for contrast, and SPY (or the group's
  benchmark) over the same window for reference.
- Group subtotals: LLM model books, daily/picks/max-pain, sector, other system.
- Full table sorted by open→close %, one line per book (`owner  $  %`); attach a CSV when it is
  long.
- Execution verdicts by lane family: which entered at the open and exited at the close, which
  did not and why, any partial legs.
- Method caveats last: reconstructed opens when `open_equity` is NULL, which price source,
  whether exits are pre-bell by design.
- For a NULL `open_equity` day, check whether it is a bug before reporting it: `docker logs
  <container> | grep 'open snapshot loop'` plus the container start time vs the 09:30–09:33 ET
  capture window. A lane deployed after the close leaves that day NULL by construction; say
  so and note that the next session captures automatically.

## Gotchas

- **Today's `portfolio_performance` row is the live snapshot, not an opening snapshot.**
  `refresh_portfolio_marks` (live-spy-trader market-data loop, every 15 min) upserts the row,
  and trade RPCs update it. `created_at` is the first insert, not the last update; the value
  equals current equity after today's trades. A book that sold everything shows its post-sale
  cash in today's row — expected, not "polluted".
- **`portfolio_performance.open_equity` persists the open (nullable, write-once).** An
  `open_snapshot` lane (30s tick, open+30s..open+3min ET in `apps/engine/trading/runner.py`)
  calls `capture_open_equity` -> `refresh_portfolio_marks(capture_open=True)`; the write is
  `UPDATE ... WHERE open_equity IS NULL`, so later snapshot upserts never touch it. Use
  `current total_equity - open_equity` when non-null. Rows predating the capture, or a day the
  daemon missed the window, stay NULL: reconstruct with the formula above.
- **`price_history` does not cover every holding.** `fetch_benchmark_history` syncs only
  benchmark + macro tickers; other tickers land only when some task calls
  `MarketDataManager.get_history`, so coverage varies by hour and date. Pull the provider
  directly (see "Where today's opens come from") instead of probing `price_history`; writing
  bars into it is a DB write and needs approval.
- **Replica vs primary.** `ARCHIVE_DB_URL` (`benchify-archive-db.clvg.uk`) serves the MiniPC
  hot-standby replica; the primary is the local `market-bench-archive-db` container:
  `docker exec market-bench-archive-db psql -U postgres -d market_bench_archive`. A ticker
  count can differ while a bulk history job is landing; re-read or check both before
  diagnosing a replication gap.
- **"Held tickers" depends on definition** — current positions + open shorts is not the same
  as pre-open tickers. Report the pre-open distinct-ticker count and the missing-open subset,
  and say which you counted.
- When auditing another agent's table, reproduce the static all-cash rows exactly first (they
  pin the method), then note that moving prices make the rest differ by the time you re-run.
