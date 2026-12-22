# Archive DB probe for a single trade

Read-only. All of it runs as a throwaway `.scratch/<name>.py` from `apps/engine`, which is where the engine's config resolves.

## Credentials

Do not read or print the env file. `apps/engine/core/config.py` loads the dotenv at import, so a probe started from `apps/engine` gets `ARCHIVE_DB_URL` and `ARCHIVE_DB_SERVICE_ROLE_KEY` (self-hosted PostgREST, `https://benchify-archive-db.clvg.uk`) as already-resolved constants:

```bash
cd apps/engine && ./.venv/bin/python3 ../../.scratch/trade_probe.py
```

```python
import sys
sys.path.insert(0, ".")          # required when the script lives outside apps/engine
import core.config as cfg        # dotenv is loaded at import
```

If a constant is not re-exported there, use the client the engine itself builds (`get_db_client()` / the `core.supabase` module) instead of reaching for the file. Running the same file from the repo root dies with `ModuleNotFoundError: core`.

**From a worktree**, `apps/engine/.env` is gitignored and absent, so the same script run with the worktree as cwd resolves no keys (`alpaca auth failed: unauthorized`, empty `ARCHIVE_DB_*`); the secret-protection gate refuses creating or symlinking a `.env` there, and copying the file would duplicate secrets. Run the worktree copy under the main checkout's engine cwd instead:

```bash
cd /path/to/main/apps/engine && ./.venv/bin/python3 ../../.worktrees/<slug>/apps/engine/scripts/trade_watch.py
```

The main `.env` resolves through `core.config` while the script under test is the branch's file. Same trick for any host script (`trade_watch.py`, `market_open_check.py`) whose live output you need before `/ship`.

## Query helper

```python
def q(table, params):
    u = f"{base}/rest/v1/{table}?" + urllib.parse.urlencode(params)
    r = urllib.request.Request(u, headers={
        'apikey': key, 'Authorization': f"Bearer {key}", 'Accept': 'application/json'})
    return json.load(urllib.request.urlopen(r, timeout=60))
```

PostgREST filters: `{'portfolio_id': 'eq.<uuid>', 'ticker': 'eq.XLB', 'order': 'executed_at.desc', 'limit': '10'}`. A range needs the `and=(…)` form: `{'created_at': 'gte.A', 'and': '(created_at.lte.B)'}`.

## What each table answers

| table | answers | notes |
|---|---|---|
| `trade_broadcasts` | what the user saw | one row **per channel**; dedupe on `trade_id` |
| `trades` | what executed | `signal`, `quantity`, `price`, `total_cost`, `realized_pnl`, `alpaca_status`, `alpaca_note`; `reasoning_trace` usually null |
| `llm_reasoning_logs` | what the model decided | `response.decisions[]`; no portfolio column; huge blobs |
| `portfolios` | the book | `cash_balance`, `buying_power`, `total_equity` |
| `position_pnl` | marks at request time | `quantity`, `current_price`, `average_cost_basis` |

`trades` has no `status` column — a `select` naming an invented column returns 400, not an empty list.

## The decision payload

Each entry in `response.decisions[]`:

```
{'signal': 'BUY', 'ticker': 'XLB', 'quantity': None,      # usually null
 'allocation_percentage': 100,                            # the real sizing input
 'confidence': 66, 'buy_tool_called': True,
 'metadata': {'execution_trace': {'tools_called': [
     {'tool': 'calculate_buy_quantity', 'args': {'ticker': 'XLB', 'percentage': 100}, 'ticker': 'XLB'}, ...]}}}
```

`tools_called` records args only. The value the tool **returned** appears only in the model's `reasoning` string ("calculate_buy_quantity returned 20 shares") — read it there and label it as the model's transcription.

## Three-number diff checklist

1. `tool args.percentage` → recompute the promised quantity (`int(held × pct/100)` for SELL).
2. Model's `reasoning` → the number it claims the tool returned.
3. `trades.quantity` → the fill.

Agreement between 2 and 3 with a null decision `quantity` means the engine's own sizing path produced the fill (BUY: `allocation_percentage × buying_power / price`); disagreement means the decision and the execution drifted apart — that is the bug to name, with the file:line of the path that recomputed it.

## Reading the reason

`sanitize_reason` drops ops markers (`session-`, `settled by repair`, `Automatic dust`, `Sector rebalance`) and truncates to 140 chars. A reason mentioning "defect", "FIX" or "not a thesis exit" is LLM prose — find the earlier trade that created the condition before believing the label.

## Window audit (N days)

Same probe, wider filter: `{'select': '*', 'executed_at': 'gte.<iso>', 'order': 'executed_at.asc', 'limit': '2000'}`. Column traps, each of which costs a round trip:

- `trades` has **no `created_at`** — "was this row inserted late?" cannot be answered from the row. Use the matching `trade_broadcasts.created_at` or `alpaca_submitted_at` instead.
- `portfolios` has **no `name`** and no `is_active`: the label is `owner_id`, a `sys-*` slug or a model name. Batch ids with `id=in.(<uuid>,…)`.
- `order_attestations` carries a null `trade_id` on flatten receipts, so its row count exceeds the trade count by design; dedupe on `client_order_id` before counting anything. Its order id column is `order_id` — there is no `alpaca_order_id` (that select is a 400).
- Enumerate columns with `select=*&limit=1` rather than trusting a select list: PostgREST answers an unknown column with 400, and the error body names the column (`"column portfolios.name does not exist"`).

Classification, per row, before any summary:

| ledger `alpaca_status` | broker evidence | verdict |
|---|---|---|
| `FILLED` | order exists, `status=filled`, side matches signal | verified |
| `NO_MIRROR` | no order, no attestation row | never sent |
| `REJECTED` | no order, `alpaca_note` holds the HTTP 403 body | refused by venue |
| `EXPIRED` | order exists, `filled_at` null | submitted, never filled |

Two shapes read like bugs and are not: a `NO_MIRROR` cluster all stamped at one identical second near 16:00 ET is the close-print lane's structural gap (its legs are written after the receipt sweep's session gate closes), and a `40310000` beside a successful opposite-side receipt in the same second is self-trade prevention, not sizing. Compare `filled_at` equality and order existence — never quantity, since every receipt is 1 share.

## Close book and broadcast outbox checks

```sql
-- Today's flatten rows: count by the session date in the cid, never submitted_at::date.
select count(*) filter (where client_order_id like 'flatten%__20261215__%') as today_by_cid
from public.order_attestations where kind = 'flatten';

-- Stuck broadcasts: any pending row with a send marker is a zombie (see the SKILL pitfall).
select id, channel, status, kind, owner_id, send_started_at, send_attempts, created_at
from public.trade_broadcasts where status in ('pending','sending');
```

The date trap: `attestation_feed.day` is `(submitted_at at time zone 'UTC')::date`, and Alpaca re-stamps an overnight-queued DAY order at 04:01 ET (09:01:25Z) on the session it fills. A post-close flatten whose orders queue overnight therefore appears under the next day's date while its `client_order_id` still names the session it was generated for. When the flatten clause reports "N rows but positions open", split the rows by cid date and check the venue's own `submitted_at` for one cid (`GET /v2/orders:by_client_order_id?client_order_id=flatten__…`) to prove which session they belong to.

Residual positions: probe both paper accounts' `/v2/positions` (the same `core.config` key pairs `scripts/trade_watch.py::_total_positions` uses), then grep the trader container for `Flatten <SYM> on <acct> skipped` to get the guard that skipped it. A symbol with no skip line and no row is either absent from the pass's positions snapshot (a position that opened mid-pass; a late trade receipt inside `[15:57:30, 16:00)` is the usual source) or a **kept receipt share**: the flatten retains one share per open long leg in a non-shortable ticker (`execution/flatten.py::keep_targets`), so `held − target == 0`, it submits nothing, and line `if delta == 0: continue` logs nothing. Decide between the two by checking the asset (`GET /v2/assets/<SYM>` → `shortable=false`), counting open long legs (`portfolio_positions.quantity > 0`, active owners only), and running the helper from `apps/engine`:

```python
from core.db import get_db_client
from execution.alpaca_broker import AlpacaBroker
from execution.flatten import keep_targets
from execution.venue_side import PRIMARY
targets = keep_targets(get_db_client(), AlpacaBroker().clients[PRIMARY])  # e.g. {'XBI': 2}
```

When every venue symbol's share count equals `targets.get(sym, 0)`, the close pass did its job: `trade_watch` nets the keep set (`receipt_keep_shares` to `residual_positions`) before its verdict, so a surviving alert means excess shares or an unreadable keep set — not a flatten miss.

## Counts, caps and receipt outcomes

- **Ask for a count explicitly.** postgrest-py fills `res.count` only when the request carried
  `Prefer: count=exact` (`select(..., count="exact")`); otherwise it is `None` even when the response
  has a `content-range`. The total is parsed from the part after `/`, so a `0-1941/*` header raises
  `ValueError` — request the count or do not read the attribute.
- **This deployment serves no max-rows cap.** `PGRST_DB_MAX_ROWS` is unset in
  `docker/archive/docker-compose.yml`, and one request with `limit=100000` returned 1 942 rows
  (`content-range: 0-1941/1942`). Any comment or docstring claiming a "~1000 row cap" is stale;
  re-measure before letting it justify an unguarded read. It also means a truncation guard is dormant
  in production — its first firing will follow a config change, so ship it log-only for a cycle.
- **Page with a tiebreak.** A cycle's legs share one `executed_at` stamp, so offset paging over that key
  alone can repeat or skip a row. `execution/picks_ledger.py::fetch_trades` is the working shape:
  `.order("executed_at").order("id").range(offset, offset+page-1)`, stop on a short page, bound the loop.
- **Receipt outcomes, measured over 888 receipts:** 859 `FILLED`, 23 `EXPIRED`, 4 `REJECTED`,
  2 `CANCELED` — and every failure sat at 04:02 ET or 09:24-09:57 ET, none at the close. In the close
  window (submitted ≥15:50 ET) 169 receipts filled at p50 1.3 s, p90 3.6 s, max 6 s, zero still open.
  So "the close lane's timing is broken" is the wrong first hypothesis whenever the failed rows are
  morning rows: pull `order_attestations` (`status,submitted_at,filled_at,kind,symbol,side`; keyed on
  `submitted_at`, no `created_at`) and bucket by the ET clock before blaming a window.

## Rejection status vs rejection cause, and venue margin

`decisions` has no CHECK on `status`. `validate_trade_compliance` failures have been stamped
`REJECTED_MARGIN` even when the trigger was the minimum-trade-value floor (BUY or non-tool SELL)
rather than a cash shortfall. Read `metadata->>reason` for the actual guardrail text, then check
whether the order ever reached Alpaca. A guardrail rejection is local: `GET
/v2/orders?symbols=<SYM>&status=all&after=<day>T00:00:00Z` returns zero rows on both accounts, and
no `trades` row exists; only the `decisions` row records the attempt.

`portfolio_performance.buying_power` (and `portfolios.buying_power`) is the portfolio's cash-only
buying power: `calculate_reg_t_metrics` sets margin requirements to 0 by design. It cannot answer
"is Alpaca out of margin". The venue's paper accounts are shared across portfolios (primary
`PA3MSJD9LU7W` at 4x, secondary `PA3ZNNWUG` at 2x) and hold far more buying power than any single
portfolio. Query `GET https://paper-api.alpaca.markets/v2/account` with `APCA-API-KEY-ID` /
`APCA-API-SECRET-KEY` headers from the engine env (load the env in code, never print the keys).
Report the two account states separately from the per-portfolio cash figure, and never describe a
local sizing or guardrail rejection as a venue rejection.
