# Equity mark forensics

When a dashboard return looks impossible — a weekly sector strategy reading +34% in 7 days, a −27%
intraday cliff with no exit rows, a portfolio that is down 4% lifetime while its 7-day chip glows —
the first question is not "what moved" but "which row is wrong".

## The tell: `realized` is cash plus cost basis

`RegTMetrics.realized` is `cash_balance + Σ(quantity × average_cost_basis)` over the **long** book
(shorts excluded). It moves only when cash converts into basis or basis leaves on a close.

- If `realized` drops by exactly one lot's cost basis on a session with **no exit rows**, the position
  row was overwritten, not a loss booked. Recompute `cash + Σ(qty × basis)` from the stored row and
  from the previous session; the difference names the missing lot to the cent.
- A −25% one-day mark on sector ETFs, inside a week whose exits realize +1%, is never a drawdown.
  Do that sum before reading a single price.
- `equity = realized + unrealized`, so an equity drop with a matching `realized` drop is bookkeeping,
  not market movement.

## Which windows a corrupted row poisons

`comparison-timeframes.computeTimeframeSlice` cuts at `endDate − N days` and takes the **first row
inside the window** as the anchor. So a corruption in the middle of a window changes the path but not
any chip; only a window that *starts* on the bad row is distorted. A 7-day chip (window = the last
five sessions) anchored on the bad row reads +34.8% while 30d / 90d / all are still right. Check the
anchor row first, then say which windows are affected and which are not.

## Blast radius

The cause is usually one lane re-entering on top of a cycle that never closed, but it hits only the
lanes that still had cash to deploy — a lane whose cash was ~0 sizes every leg to zero shares and
skips, leaving its rows untouched. Sweep every `sys-*` sibling's performance series for a one-day
cliff before reporting, rather than assuming the first one you found is the only one.

## Reconstructing the true curve

`portfolio_positions` is a snapshot with no history, so rebuild the book from the ledger:

1. Replay `trades` as of each session — `BUY`/`SHORT` open a lot, `SELL`/`COVER` close the oldest
   matching `(ticker, side)` — stopping at that session's ET day.
2. Mark each leg at that session's **opening print** (IEX daily bars are the tape `MarketDataManager`
   reads; the marks loop writes at 09:33–09:44 ET, so the open is the closest non-invented number).
3. `equity = cash + Σ long qty×open + Σ short (basis − open)×qty`, with `cash` taken from the stored
   row — cash was never corrupted, it is what the entry actually debited.
4. `realized = cash + Σ long qty×basis` for the same session.

**Gate the method on an uncorrupted control session** immediately before the damage: the rebuild must
land within ~0.1% of the stored equity, or abort. That gate is what separates a repair from a
fiction, and it is worth quoting the error in the report ("control rebuilds 0.06% away").

**Cross-check the result** against `stored + lost_qty × open`. Agreement within 1% means you found
the lost lot; a larger gap means you are also rewriting marks the marks loop really took, so stop and
re-derive instead of writing.

A close-based rebuild lands within ~1% of an open-based one on a quiet week; either is defensible,
but name the basis you used in the script header and the report rather than letting a reader guess.

## The repair script shape

- `--apply` off by default; print `session / stored / rebuilt / delta / basis / legs` so every line is
  checkable against a portfolio you expected.
- Refuse (raise) on a missing bar — never interpolate, never default to the stored value.
- Two gates before any write: the control session within tolerance, and every repaired session
  inside a band around the uncorrupted rows **bracketing** the window (the control row and the first
  row after `--to`, ±10%). The control gate only grades a *different* session, so one bad bar on the
  date being repaired sails through it — the band is what aborts. Where the lost lot's ticker and
  quantity are known, the cheaper independent estimate is `stored + lost_qty × open`; use whichever
  input the script actually has, and say which, rather than promising a gate the inputs cannot feed.
- Write only `total_equity` and `realized`. `cash_balance` / `buying_power` / `sma` are not part of
  this corruption.
- Commit it under `apps/engine/scripts/` with the sessions and the prices actually applied listed in
  its header — a repair run from gitignored scratch leaves the repo with no record of a live write.
- Re-run safety: derived from stored cash plus replayed trades, so a second `--apply` is idempotent;
  keep the control session **outside** the `--from..--to` span or the gate grades its own output.
- After applying, re-read the rows and recompute the chip the web will render, plus the max
  day-over-day move across the repaired series — that is the evidence the curve is sane again.

## Running the probe from a worktree

A worktree carries no `apps/engine/.env` (gitignored) and `core.config` resolves the dotenv path from
its own module location, so a repair script run from a worktree dies with "Supabase configuration
missing". Load the **main checkout's** `.env` into `os.environ` in a `.scratch/` wrapper and
`runpy.run_path` the real script — do not copy secrets into the worktree, and do not run the repair
against the main checkout's source just to get the env loaded.

When invoking pytest or a probe from a tool that runs its own interpreter (a code-execution kernel),
pass `env -u PYTHONPATH`: the tool's site-packages otherwise leak a different `pydantic` into the
engine venv and collection fails with `cannot import name 'ArgsKwargs'`.
