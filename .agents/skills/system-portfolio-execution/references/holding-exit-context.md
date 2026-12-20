# Holding-exit context: age, peak/trough, and the bars behind them

Exit rules for sys-* portfolios are only as correct as the context the task feeds them.
`evaluate_holding_exit` takes `holding_days`, `peak_price`, `trough_price` as inputs; the
task — not the evaluator — is where these go wrong.

## Holding age

- Count **US trading sessions**, not calendar days and not a constant.
  `execution/pead_drift.py::trading_days_between(opened, today)` walks
  `trading.market_calendar.is_us_trading_day`; the entry day is 0.
- Derive a long's open date by replaying the portfolio's `trades` (ordered by
  `executed_at`) and taking the last flat→positive transition; a sell that returns the
  position to zero clears it. Do not use the earliest BUY or `created_at`.
- An open short uses its own `executed_at`.
- Never hard-code `holding_days=1` in the task loop: the horizon can then never fire
  while the unit tests (which call the evaluator directly) stay green.

## Peak / trough

- Long stop = drawdown from the post-entry **high**; short stop = bounce from the
  post-entry **low**. Entry price is the initial extreme, never the only reference.
- Read daily bars from `price_history` with `fetched_at` strictly after the open date
  (a bar dated the entry day is pre-entry action).
- `price_history` gets a scheduled refresh only for `BENCHMARK_TICKERS` + `MACRO_TICKERS`
  (`scripts/update_prices.py::fetch_benchmark_history`, driven by the daemon's history
  lane with `force_refresh=True` on a 30-min cadence). Held equities are covered only
  when some other analysis happens to have fetched them.
- Fix in the task, not the benchmark sync: before evaluating exits, call
  `MarketDataManager.get_history(ticker, days=<calendar days since open + buffer>)` for
  each held ticker. It answers from the local `price_history` when the newest bar is
  ≤ 4 days old (`execution/market_transforms.py::validate_date_coverage`) and fetches
  from the provider otherwise, so repeated morning runs cost one local read per holding.
  Adding holdings to `fetch_benchmark_history` instead multiplies provider calls by every
  ticker × every 30-min tick.
- `MarketDataManager.get_history` also requires `len(rows) >= 0.7 * days` and
  `distinct_dates >= ceil(days / 2)` (`execution/market_transforms.py::validate_date_coverage`),
  while a calendar-day window yields ~0.69 trading bars per day. A `days = age + 5`
  request lands at that threshold and can miss on every run, calling the provider each
  time; ask for a wider calendar window (2× the age is plenty) and let the 4-day
  staleness rule be the real freshness gate.
- An un-refreshed ticker silently degrades to `peak == entry`; nothing errors. Inject
  `price_history` rows in tests AND assert the refresh helper asks for each held ticker.

## Resumable session entries (sys-picks-*)

- Legs are written one row at a time; a crash leaves a partial session. The rerun
  compares planned legs with the book's rows for the session (date prefix, not the exact
  stamp) and writes only the missing ones.
- **Heal and size only open legs**: `realized_pnl IS NULL`. A closed leg's BUY row still
  exists in the session window (with `realized_pnl` set) and must keep the session
  "already entered" (a closed session is never reopened), but it must not be upserted
  back into `portfolio_positions` and its `total_cost` must not be added to the rebuilt
  pre-entry equity — the matching SELL proceeds are already in `ledger_cash`.
- Run the heal after the blocked / prior-open gates, so a refused lane never mutates
  positions.
- **A closed session short-circuits before the missing-leg check.** When the book wrote
  rows for the session and none of them is open (`existing` non-empty, `open_entries`
  empty), return "already entered for this session" immediately. Comparing
  `existing_keys` against the planned legs is not enough: a leg the original run could
  not price (unpriced ticker, sub-one-share) is absent from both sides, so a rerun
  treats it as "still missing" and opens a fresh BUY + position on a closed book,
  debiting cash a second time.
- `execute_picks_entries_impl` sits at the Ruff `C901` ceiling (15). A new guard there
  trips the limit (16) even though the test suite passes; extract pure helpers
  (`_classify_session_legs`, `_entry_refusal`) instead of thinning the guard, then run
  `ruff check <file>` before committing.
- Why the filter matters beyond tidiness: a backdated entry run for a closed session
  would otherwise recreate phantom longs and double-count cash, leaving the portfolio
  reporting positions the ledger says are flat.

## Hermetic-test traps (FakeSupabase)

- `FakeSupabase.eq("portfolio_id", ...)` filters rows by field equality: seeded `trades`
  rows must carry `portfolio_id` or the helper sees zero rows.
- For a MagicMock db, `res.data` is a MagicMock, not a list: guard
  `rows = res.data if isinstance(res.data, list) else []` so fallbacks stay quiet in
  existing tests.
- Patch the refresh helper (`tasks.<task>._refresh_<x>_history`) or
  `execution.market_data.MarketDataManager` whenever a task test passes holdings;
  otherwise `get_history` reaches for the DB/provider.

## Reviewer checklist (what green unit tests miss)

- **Where does each input come from in production, and what writes it on a schedule?**
  Tests seed `price_history` / `trades` directly, so they prove the evaluator reads
  correctly and nothing about coverage. Trace the writer (daemon sync list, cache fill)
  before accepting a data-derived peak or age as fixed.
- **A rule the code can never reach is a bug even when the evaluator's own tests pass**
  (a constant `holding_days=1`, a stamp that makes a window unreachable).
- **Resume/heal: apply the open-vs-closed filter everywhere the set is used**, not only
  in the query. A closed-row leak in a heal upsert is invisible until a rerun after the
  close, which no existing test performs — add that rerun (enter → exit → enter) test.
- **"All planned legs exist" is not "the session is closed".** A rerun guard built on
  set equality is defeated by any leg that was legitimately skipped (no price, below one
  share). Add a rerun test for a closed session that originally skipped a leg, not only
  for a fully written one.
- **Any new network read in a task needs an injectable seam** whose default is patched
  in every existing task test (e.g. patch `tasks.<task>._refresh_<x>_history` or the
  `MarketDataManager` class), or a previously hermetic test starts hitting a provider.
