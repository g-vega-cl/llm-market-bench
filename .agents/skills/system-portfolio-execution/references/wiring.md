# Benchify portfolio wiring map

Concrete locations for a `sys-*` strategy. Read the current file before editing; this is a map, not the source of truth.

## Tables (verified by `select=*&limit=1`)

- `portfolios`: `id, owner_id, cash_balance, total_equity, buying_power, excess_liquidity, maintenance_margin, last_updated_at, sma, realized` — **no `created_at`**.
- `portfolio_positions`: `id, portfolio_id, ticker, quantity, average_cost_basis, last_updated_at`; constraint `quantity >= 0`.
- `trades`: `id, portfolio_id, ticker, signal, quantity, price, total_cost, executed_at, decision_id, realized_pnl, realized_pnl_pct, reasoning, alpaca_order_id, alpaca_status, alpaca_submitted_at, alpaca_filled_at, reasoning_trace`.
- `portfolio_performance`: `id, portfolio_id, date, total_equity, cash_balance, buying_power, sma, created_at, initial_margin_req, maintenance_margin_req, available_funds, excess_liquidity, realized`.

`trades.decision_id` is a plain nullable UUID (no FK) — safe to stamp with an upstream signal id.

## Call chain

```text
MiniPC daemon (trading/runner.py)
  run_systematic_hooks_loop(300s, lock)
    guard: _is_hooks_window()  == 570..965 minutes ET
    -> scripts/update_prices.run_systematic_strategy_hooks(now_et)
         per-strategy time gates + idempotent execute_*() calls
  run_market_data_loop(900s, same lock)
    guard: _is_price_refresh_window() == 570..965 minutes ET
    -> refresh_portfolio_marks() -> _collect_portfolios_and_tickers()
```

Scheduled ingestion (stock picker, newsletters, SPY/TLT predictions) is dispatched by the Cloudflare cron dispatcher as `workflow_dispatch`, not by GitHub's own schedule; only Sunday autoresearch runs on a native cron.

## Timing / DST

- ET session 09:30–16:00; the daemon session guard stops at 16:00 while the price-refresh window reaches 16:05. A close-print exit therefore needs the hooks window widened, not a new job.
- Compute trade timestamps as `datetime(y, m, d, hh, mm, tzinfo=ZoneInfo("America/New_York")).astimezone(UTC)`. Legacy slices hardcode `T13:30:00Z` (open) and `T20:00:00Z` (close); those are EDT values and drift an hour in EST. Match your own convention for both writing and the idempotency lookup.

## Sizing / cash math

```text
equity            = portfolio.cash_balance at entry (flat overnight)
long_budget       = 0.5 * equity      short_budget = 0.5 * equity
per_leg           = budget / legs
entry_long        = open * (1 + bps/1e4)     entry_short = open * (1 - bps/1e4)
shares            = int(per_leg // entry_price)   # 0 -> skip leg, log
exit_long         = close * (1 - bps/1e4)    exit_short  = close * (1 + bps/1e4)
pnl_long          = (exit - entry) * shares  pnl_short   = (entry - exit) * shares
cash_at_exit      = (equity - long_cost) + long_proceeds + pnl_short
```

## Web touchpoints

- `apps/web/src/features/portfolios/lib/config.ts` — `isSystemPortfolio` (any `sys-`), `isActiveOwnerId`, archived ids from `packages/config/models.json`.
- The PortfoliosPage component — `SYSTEM_PORTFOLIO_SUBTITLES` record plus prefix fallbacks (`getSystemPortfolioSubtitle`).
- `apps/web/src/features/portfolios/components/StrategyExplainer.tsx` — `STRATEGY_CONFIGS` entry or a prefix branch in `StrategyExplainer()`; both have tests.

## Rolling out a daemon code change (MiniPC)

`docker/archive/deploy_secondary.sh <ssh-target>` (default `cv-minipc@minipc`) is the full sync: it rsyncs the engine, proxy and configs, then rebuilds every service and restarts `archive-postgrest`. For a strategy slice that only ships daemon code that is heavier than needed — the PostgREST restart blips the site's read replica for no reason.

Narrow path (code-only change, no migration):

0. Confirm the service ships baked code rather than a mount: `docker inspect market-bench-live-spy-trader --format '{{range .Mounts}}{{.Source}}->{{.Destination}}{{end}}'` printing nothing means the source lives in the image, so a green CI run and a `git push` change nothing on the daemon until the rebuild below. The cheapest deploy proof afterwards is reading the file inside the container — `docker exec market-bench-live-spy-trader grep -n '<token>' /app/apps/engine/execution/<slice>.py` — 0 matches for the line the fix deleted, 1 for the guard it added.
1. Connect with `ssh -o BatchMode=yes -o ConnectTimeout=10 cv-minipc@minipc`. Tailscale SSH may answer `# Tailscale SSH requires an additional check` with a login URL — the agent cannot complete that browser step, so surface the URL and ask the user to approve, then retry once. Without `BatchMode=yes` plus a `timeout`, the connection sits open waiting instead of printing the URL, which looks like a network hang. The deploy user is `cv-minipc@minipc`; the bare host or your local username is denied by tailnet policy.
2. Sync only the engine, mirroring the script's excludes: `rsync -az --delete --exclude '__pycache__' --exclude '*.pyc' --exclude '.venv' --exclude 'market' --exclude '.pytest_cache' --exclude 'tests' apps/engine/ cv-minipc@minipc:'~/llm-market-bench/apps/engine/'`. **`--delete` plus a linked worktree wipes the remote credentials:** `apps/engine/.env` is gitignored, so a worktree has none to send and rsync removes the copy on the MiniPC — the rebuilt container then starts with no Supabase/Alpaca keys and fails at the first DB call. Add `--exclude '.env'` unless the env file itself is the change, and confirm afterwards (`ls -l ~/llm-market-bench/apps/engine/.env` keeps its original timestamp and size). The full `deploy_secondary.sh` has the same hazard when run from a worktree; the `.env` is only overwritten when you deploy from the primary checkout.
3. Rebuild one service: `cd ~/llm-market-bench/docker/archive && docker compose -f docker-compose.secondary.yml up -d --build live-spy-trader`. The compose service is `live-spy-trader`; the container is `market-bench-live-spy-trader`.
4. Verify inside the image, not just on the host: `Dockerfile.trader` sets `WORKDIR /app/apps/engine`, so the code is at `/app/apps/engine/...`, not `/app/...`. Check `ls -l /app/apps/engine/execution/<slice>.py`, import it (`cd /app/apps/engine && python3 -c "import execution.<slice>"`), import the hook (`from scripts.update_prices import _run_<x>_hook`), and read `docker logs --since 3m market-bench-live-spy-trader | grep -iE 'hooks loop|market data loop|error|traceback'` for a clean start.
5. Leave `archive-postgrest`, nginx, the DB replica and the LLM proxy alone unless config or schema changed.

## Settling a disputed Max Pain strike

A 0DTE strike used to be unpersisted, so a claim like "max pain was 724 for four sessions" could not be checked against a table. It is now stored: `max_pain_snapshots` holds one row per ticker per tick (strike, spot, discount, the guard that fired, the Jev verdict) and `max_pain_chains` holds the OI-by-strike map the strike was derived from. For any session with rows, query those first and re-derive the strike from `oi_by_strike` rather than arguing from prose. For older sessions, two things settle it.

1. Recompute today's value and quote its shape with it:

```python
from execution.providers.alpaca_max_pain import get_verified_max_pain
await get_verified_max_pain("SPY", min_dte=0)   # no cache on this path
# max_pain, expiration, n_strikes, n_contracts, open_interest_date, source
```

An `expiration` that is not today's date means an upstream resolver picked the wrong expiry; a value identical across sessions is a cache read, not a recompute (Friday's weekly backfilled from a 4-contract sample reads exactly like a 0DTE strike).

2. Infer the strike a completed round trip actually used. Entry is gated by `0.25 <= (M - entry) / entry <= 2.50` and the pin exit fires at `high >= M * (1 - 0.0005)`, so both legs imply a window that must contain M:

```text
M_low  = entry * 1.0025      # discount floor at entry
M_high = exit_px / 0.9995    # pin threshold <= sale price
```

`M_high < M_low` means the pair is inconsistent (different expiry or a stale quote on one leg). If the interval does not contain the strike being quoted, that strike belongs to another expiry — do not repeat it.

The upper bound is exact when the exit fired on the pin: a pin-achieved sale is priced at `max(current_price, target_strike)` less one basis point, so `exit_px / 0.9999` *is* the strike (643.9356 = 644.00 × 0.9999) and the interval collapses to a single value that the entry's `M_low` only has to confirm. A session-high trigger instead loosens the upper bound — compare the sale price against `M * 0.9995` before quoting the exit as evidence of the strike.

`trades.price` is valid for this because it is the engine's decision-time quote, never a fill. The only record of the admission step is the proxy's SQLite log inside the container — metadata only, and the column is `timestamp`, not `created_at`:

```sh
docker exec market-bench-live-spy-trader python -c "
import sqlite3
c = sqlite3.connect('/app/apps/free_llm_proxy/data/free_llm_proxy.db')
print(c.execute(\"select timestamp,purpose,requested_model,status_code,prompt_preview from call_logs where purpose like '%max_pain%' order by timestamp desc limit 5\").fetchall())"
```

It proves the call happened and nothing about what Jev saw or answered — one row means one admitted candidate, and a day with no row is a day the discount gate rejected before Jev was consulted.

## Settling a stranded ledger leg

One-off repair after a lane missed its close (why that happens: the daemon-ownership pitfall in
SKILL.md). The shape that does not go wrong:

1. Narrowest predicate the schema allows: `signal=eq.SHORT`, `realized_pnl=is.null`,
   `executed_at=gte.<SESSION>T00:00:00Z`, then filter `str(row["executed_at"])[:10] == SESSION` in
   Python — PostgREST has no date-bucket operator and an `lte.<next day>` bound quietly drags in
   every earlier leg that was never stamped.
2. Join each row to its `portfolios` row and **refuse anything outside the lane being repaired**
   (`owner_id` prefix *and* `row["ticker"]`). Print the refusal. A date-keyed repair otherwise
   matches the bond lane, whose prices differ by an order of magnitude and whose settlement would
   book six figures of fiction.
3. Price it off the engine's resolver for that session —
   `fetch_regular_trading_hours_ohlc(ticker, SESSION)` → close — never off today's quote: a
   two-day-old leg booked at today's price moves one session's PnL into another.
4. Abort on `abs(realized) > 0.2 * total_equity` before writing anything.
5. Dry run prints one line per portfolio — owner, qty, entry, realized, cash before → after — and you
   read it. Then `--apply` writes, per portfolio: the `COVER`/`SELL` row stamped at the session's
   exit minute with `alpaca_status=NO_MIRROR`, `realized_pnl` (+ `_pct`) back onto the entry row,
   `portfolios` cash/equity/buying_power/excess_liquidity, and the `portfolio_performance` upsert
   for that session (`on_conflict=portfolio_id,date`).
6. Post-condition is a re-run of the stranded query returning zero rows for the repaired owners, not
   the script's success line.

PostgREST filter trap: the operator is part of the **value** (`params={"executed_at":
"gte.2026-12-03T14:30:00+00:00"}`), and the name is plain `executed_at`. `gte_executed_at=…`
answers 400, and an unencoded `+00:00` offset works only because the client re-encodes it.

The same script is worth keeping in `specs/<slug>/` as the record of a live write; a `.scratch/`
copy is gitignored, so the next reader has to reconstruct what was changed by hand.

### Which branch: settle or void

Ask one question first — did the leg's session actually trade (`is_us_trading_day`)?

| stamped session | repair |
| :--- | :--- |
| a real session | settle at that session's own print (the recipe above) |
| a holiday/weekend the old build filled on | **void**: delete the entry rows and their long `portfolio_positions`, re-derive cash from the rows that remain, write nothing to `portfolio_performance` |

A void has no price to settle at, so closing it at the next session's print books a round trip on a
fill the ledger already records as impossible — and once the automatic settle-then-enter path runs,
it does exactly that before an operator can intervene, so the settler must skip non-trading-day
stamps rather than repair them.

Void gates, in order: refuse a US trading day; refuse when
`derived − (stored + Σ voided BUY cost)` is not ~0 (the stored balance already paid for the
phantom long, so that difference *is* the cost the void returns — any other value means another
cash mover); cap the ledger read at 1,000 rows and refuse above it. The post-condition is read from
the DB — zero legs stamped on that session, zero open legs, zero position rows, `cash == ledger` —
and it needs `total_cost` in its own `select`, or it compares against the initial balance and calls
a correct void dirty. Write `realized` from the exit rows (`Σ realized_pnl` over `SELL`/`COVER`),
not from the balance.

## Live-DB probe

`apps/engine/.env` holds `SUPABASE_PROJECT_URL` (the self-hosted PostgREST base) and
`SUPABASE_SERVICE_ROLE_KEY`. `core/config.py` binds them as
`SUPABASE_URL = os.getenv("SUPABASE_PROJECT_URL")`, so a probe that reads `env["SUPABASE_URL"]`
dies with `KeyError` even though every doc and variable in the code calls it `SUPABASE_URL` — take
the key NAMES from `.env.example` or from the line in `core/config.py` that reads them, and only
the value from `.env`. The secret gate refuses to dump `.env` (`grep` over it is blocked), which is
why the names come from the example file rather than from the real one.

Per repo rules, write the probe to `.scratch/<name>.py` and run it with
`./apps/engine/.venv/bin/python3`, rather than `-c`. Read `.env` with a small parser, then hit
`/rest/v1/<table>?select=*&limit=1` with `apikey` + `Authorization: Bearer <service key>` headers.
A 400 means an unknown column in the projection, not a missing table.

**A worktree has no `apps/engine/.env`** (gitignored), so engine code imported from
`.worktrees/<slug>` dies on `Archive DB configuration missing`. Do not copy or symlink the file —
load the primary checkout's copy explicitly before importing the worktree's engine:

```python
from dotenv import load_dotenv
load_dotenv("/abs/primary/apps/engine/.env")
sys.path.insert(0, "/abs/primary/.worktrees/<slug>/apps/engine")
from core.db import get_db_client
```

`core.config`'s own `load_dotenv` never overrides an existing variable, so the pre-loaded values win.
This is also the way to exercise a branch's repair code against the live DB before it is merged.

The same probe answers broker questions against the paper account, and the four calls belong in one
script — a ledger row only means a fill when the venue agrees:

```text
GET https://paper-api.alpaca.markets/v2/account        equity, cash, buying_power, long/short value
GET https://paper-api.alpaca.markets/v2/positions      what the venue actually holds
GET https://paper-api.alpaca.markets/v2/orders?status=all&after=<date>T00:00:00Z&limit=100
GET https://data.alpaca.markets/v2/stocks/<SYM>/bars?timeframe=1Min&start=..&end=..&feed=iex
```

Its headers are `APCA-API-KEY-ID` / `APCA-API-SECRET-KEY`, not the archive DB's `apikey` +
`Authorization` pair. `feed=sip` answers 403 (`subscription does not permit querying recent SIP
data`), so a bar probe is IEX-only — quote it as that venue's tape, not as the session's opening
auction print (price-basis rule in SKILL.md).
