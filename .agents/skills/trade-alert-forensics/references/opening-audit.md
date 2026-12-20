# Opening audit — all active portfolios

Companion to the SKILL's *Opening audit* section. Read-only. Goal: one verdict per active book — opened, held, sold — justified by the strategy's inputs and the ledger, not by the trades alone.

## Scope and clock

- `portfolios` holds active and archived books; archived ids are `ARCHIVED_PORTFOLIO_OWNER_IDS` in `packages/config/models.json`. Drop them before counting.
- `executed_at` is UTC; the trigger clock is ET (`09:30 ET = 14:30Z` in winter).
- Authoritative trigger windows: the table in `wiki/concepts/systematic-strategy-hooks.md` (09:00–15:50 Max Pain entry, 09:31–10:00 picks entry, 09:35–10:35 PEAD, 09:35–15:45 sentiment fader, sector exit at close−35 min, etc.).
- Cadence and sizing sentences: `wiki/concepts/system-portfolios.md` sections §4 (intraday SPY), §4b (TLT), §10 (SPY close), §13 (picks), plus the entity pages (max-pain, pead-drift, smid-compounder, frontier-tech, future-forces).

## Family expected-action table

| family | expected in the open window | verify against |
|---|---|---|
| `claude-haiku`, `deepseek-flash`, `gemini-flash-lite`, `gpt-luna`, `minimax-flash` | one model-decision pass around 09:50 ET; action = whatever the model decides | `decisions` rows per `model_name`; slot→model id in `PORTFOLIO_MODELS`; a zero-decision model is a parse failure, not a hold |
| `live-spy-trader`, `lin-renko-agent-deepseek-flash` | whatever their own intraday loop decides; no fixed open schedule | trade row + reasoning; fill evidence |
| `sys-daily-spy-*` (intraday) | one entry at 09:31 **only** when the prediction's model is in `ALLOWED_DAILY_SPY_MODELS` and `abs(expected_return_pct) > 0` | `daily_predictions` → `resolve_daily_spy_owners` |
| `sys-daily-spy-close-*` | one entry at 09:31 for every prediction from an allowed model, including jev / zero-magnitude | same; the close owner is always in the candidate list |
| `sys-daily-tlt-close-*` | one entry at 09:31 per TLT prediction row; the TLT lane has no allowlist | `daily_predictions where ticker='TLT'` |
| `sys-picks-*` | 3 BUY + 3 SHORT legs per basket, 50% long / 50% short, ~16.67% notional per leg | `daily_stock_picks` (UP→BUY, DOWN→SHORT) vs today's `trades` per book; see the SQL below |
| `sys-max-pain` | SPY/QQQ entry between 09:00 and the 15:50 ET exit deadline when discount 0.25–2.5% and Jev ≥70%; exit on strike touch, >1% adverse stop, or the deadline | `max_pain_snapshots` for `session_date` (`phase`, `outcome`, `skip_reason`) |
| `sys-pead-drift` | 09:35–10:35 rebalance; documented exits are the 30 trading-day horizon + 5% trailing stop. Holding age = US sessions since the holding last went flat→long in `trades` (`trading_days_between`, entry day 0); peak/trough = `price_history` daily high/low strictly after that open date (entry price is the initial extreme). Any holding >30 sessions old or >5% off its post-entry extreme must exit | trade rows for the flat→long date; `price_history` for the extremes; if the task supplies a literal `holding_days: 1` or no `peak_price`, the rule cannot fire — report the gap |
| `sys-sentiment-fader` | eval during market hours; BUY when put/call volume ≥1.30; exits on ≤0.60, 1.5% stop, or 3-session horizon | flat + no trades usually = no signal; the hook logs `0 sales … 0 buys` |
| `sys-sector-*` (7 books) | weekly books entered Monday 09:35 and exit Friday close−35 min; horizon books exit Mon–Thu after close−35 min — Wednesday is a hold | open long `portfolio_positions` **and** open SHORT rows in `trades` |
| `sys-frontier-tech` | monthly rebalance on the 1st (`frontier-tech.yml` cron `0 14 1 * *`); hold otherwise | last trade date; cadence |
| `sys-smid-quality-compounder` | quarterly Feb/May/Aug/Nov 20 + monthly 1st (`smid-compounder.yml`); hold otherwise | last trade date; cadence |
| `sys-future-forces` | monthly Sunday rebalance + daily sentinel; hold otherwise; a `future_forces.status='pending_liquidation'` row must execute at the next open's 13:35/14:35 UTC run | `future_forces` statuses; `gh run list --workflow future-forces.yml` (a failing sentinel makes the hold unverified) |

`expected_return_pct == 0` is not a reason to skip the close owner: `resolve_daily_spy_owners` adds the close prefix for every allowed model and adds the intraday prefix only when `target_pct > 0`.

## SQL

### Picks expected vs actual (missing legs by ticker)

```sql
with picks as (
  select b.model_name, s.ticker, s.direction, s.rank,
         case s.direction when 'UP' then 'BUY' else 'SHORT' end as exp_signal
  from public.daily_stock_baskets b
  join public.daily_stock_picks s on s.basket_id = b.id
  where b.target_date = '<YYYY-MM-DD>'
), actual as (
  select regexp_replace(p.owner_id, '^sys-picks-', '') as track,
         t.ticker, t.signal, t.quantity
  from public.trades t join public.portfolios p on p.id = t.portfolio_id
  where p.owner_id like 'sys-picks-%'
    and t.executed_at >= '<YYYY-MM-DD>'
    and t.signal in ('BUY','SHORT')
)
select picks.model_name, picks.ticker, picks.direction, picks.rank,
       coalesce(string_agg(actual.signal || ':' || actual.quantity, ', '), 'MISSING') as actual
from picks
left join actual
  on actual.ticker = picks.ticker
 and actual.track = case picks.model_name
      when 'consensus' then 'consensus'
      when 'deepseek-flash' then 'deepseek-flash'
      when 'gpt-6-luna' then 'gpt-luna'
      when 'MiniMax-M3.1-Flash' then 'minimax-flash'
    end
group by 1,2,3,4
order by 1, 3 desc, 4;
```

The `track` mapping mirrors `picks_owner_id()` → `portfolio_owner_for_model()`; update both when a model slot is bumped.

### Picks net exposure per book

```sql
select p.owner_id,
       round(sum(t.total_cost) filter (where t.signal='BUY'), 2) as long_notional,
       round(sum(t.total_cost) filter (where t.signal='SHORT'), 2) as short_notional,
       round(sum(t.total_cost) filter (where t.signal='BUY')
           - sum(t.total_cost) filter (where t.signal='SHORT'), 2) as net_long
from public.trades t join public.portfolios p on p.id = t.portfolio_id
where p.owner_id like 'sys-picks-%' and t.executed_at >= '<YYYY-MM-DD>'
  and t.signal in ('BUY','SHORT')
group by 1 order by 1;
```

### Daily-lane sizing (quantity == floor(previous equity / price))

```sql
select p.owner_id, pp.total_equity as prev_eq, t.ticker, t.signal, t.quantity,
       round(t.price, 2) as px, floor(pp.total_equity / t.price) as expected_qty
from public.trades t
join public.portfolios p on p.id = t.portfolio_id
left join public.portfolio_performance pp
       on pp.portfolio_id = p.id and pp.date = '<PREV-YYYY-MM-DD>'
where p.owner_id like 'sys-daily-%' and t.executed_at >= '<YYYY-MM-DD>'
  and t.signal in ('BUY','SHORT')
order by 1;
```

### Attestation coverage for the open window

```sql
select count(*) as trades_today,
       count(*) filter (where t.alpaca_status = 'FILLED') as filled,
       count(*) filter (where a.id is null) as no_attestation,
       count(*) filter (where a.status <> 'FILLED') as att_not_filled
from public.trades t
left join public.order_attestations a on a.trade_id = t.id
where t.executed_at >= '<YYYY-MM-DD>'
  and t.executed_at <  '<YYYY-MM-DD> 15:00:00+00';
```

### Broadcasts and positions

```sql
-- Per owner: rows should exist for every trade whose executed_at is within 2 min of its insert
select p.owner_id, b.status, count(*)
from public.trade_broadcasts b join public.portfolios p on p.id = b.portfolio_id
where b.created_at >= '<YYYY-MM-DD>' group by 1,2 order by 1;

-- Positions: long-only table
select p.owner_id, pp.ticker, pp.quantity
from public.portfolio_positions pp join public.portfolios p on p.id = pp.portfolio_id
where p.owner_id like '%' order by 1,2;

-- Open SHORT legs (the only place a short lives)
select p.owner_id, t.ticker, t.quantity, t.price, t.executed_at
from public.trades t join public.portfolios p on p.id = t.portfolio_id
where p.owner_id like 'sys-sector-%' and t.signal = 'SHORT'
  and t.realized_pnl is null order by 1,2;
```

## Evidence sources

- **Rejected inserts:** `docker logs market-bench-archive-db --since … --until … | grep -E 'ERROR|DETAIL|STATEMENT'`. The `DETAIL: Failing row contains (id, portfolio_id, ticker, quantity, price, created_at)` names the book, ticker and signed quantity; the `STATEMENT` is the PostgREST upsert. PostgREST's own log typically has no entry.
- **Container rebuild:** `docker ps -a --format '{{.Names}} {{.Status}} {{.CreatedAt}}'`. If it was created after the open, the morning `docker logs` no longer exist; the DB log and `order_attestations.submitted_at` are the evidence that survives.
- **Broadcast trigger gate:** `select pg_get_functiondef('public.enqueue_trade_broadcasts'::regproc);` — it returns NULL when `NEW.executed_at <= now() - interval '2 minutes'` or `>= now() + interval '1 hour'`.
- **LLM pass:** `gh run list --limit 8 --json databaseId,name,createdAt,conclusion,event`; `gh run view <id> --log | grep -E 'Instructor extraction complete|Failed to parse extraction'`. Decisions per model: `select model_name, count(*) from decisions where created_at::date = '<YYYY-MM-DD>' group by 1`; the failure row in `llm_reasoning_logs` carries `response = {"decisions": []}`. `Failed to parse extraction` covers schema validation as well as JSON decode — follow it with `gh run view <id> --log | grep -A12 'parse strategies failed'` and read the Pydantic field errors (`decisions.0.allocation_percentage … got a number with a fractional part` is a contract gap, not truncation). More than one ingestion pass can run in a day; re-check `decisions` for a later pass before calling the miss permanent.
- **Hermes cron checks:** `~/.hermes/cron/jobs.json` maps a job name (e.g. `market-open-check`) to its id; outputs live at `~/.hermes/cron/output/<id>/<date>_<time>.md`. The 09:40 ET check prints `worker exceptions=N` and the trade-broadcast facts line; it does not by itself catch a silent partial entry.

## Report shape

Group every active owner under **opened / sold / held** — no owner left out. For each group state the rule that makes it correct, quoting the wiki sentence or `file:line`. For a failing family: expected shape → actual shape → mechanism (constraint / trigger / parse) → the evidence line → blast radius (legs missing, net exposure) → whether the fix is already deployed. Close with the questions the evidence cannot settle (e.g. whether a hardcoded field is intentional).
