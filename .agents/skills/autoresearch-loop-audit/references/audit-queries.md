# Autoresearch audit queries

All commands run against the primary archive DB. Multi-statement files are piped in; `\echo` markers keep the output readable.

```sh
docker exec -i market-bench-archive-db psql -U postgres -d market_bench_archive < .scratch/<name>.sql
```

Do not pipe through `tail`/`head` — it hides the exit code and the useful first error. Output is auto-truncated; write to a file instead.

## 0. Schema snapshot (before writing any multi-statement file)

```sql
select table_name, column_name, data_type
from information_schema.columns
where table_name in ('portfolios','portfolio_performance','trades','portfolio_positions','decisions','daily_predictions','prompt_experiments','llm_reasoning_logs')
order by table_name, ordinal_position;
```

Names that bite: `portfolios.total_equity` / `cash_balance` (no `equity`/`cash`/`name`), `trades.signal` (no `action`), `portfolio_positions.average_cost_basis`, `daily_predictions.predicted_direction`.

## 1. Owner triage

```sql
select id, owner_id, total_equity, cash_balance, last_updated_at
from portfolios where owner_id ilike '%<slug>%' order by owner_id;

select p.owner_id, pp.date, pp.total_equity, pp.cash_balance
from portfolio_performance pp join portfolios p on p.id = pp.portfolio_id
where p.owner_id = '<owner>' order by pp.date desc limit 15;

select p.owner_id, t.ticker, t.signal, t.quantity, t.price, t.executed_at, t.alpaca_status
from trades t join portfolios p on p.id = t.portfolio_id
where p.owner_id = '<owner>' order by t.executed_at desc limit 20;

select date(created_at) d, signal, status, count(*) n, max(created_at) last_seen
from decisions where model_name = '<model>'
group by 1,2,3 order by 1 desc, 5 desc;
```

## 2. Did the agent actually run, and what did it touch?

```sql
select task_type, count(*), max(created_at)
from llm_reasoning_logs
where model_name = '<model>' and created_at > now() - interval '3 days'
group by 1 order by 2 desc;

-- tool calls inside the analysis turns (HOLD vs a sized but declined BUY)
select t.tool->>'tool' as tool, count(*)
from decisions d, jsonb_array_elements(coalesce(d.metadata->'execution_trace'->'tools_called','[]'::jsonb)) t
where d.model_name = '<model>'
group by 1 order by 2 desc;

select created_at, ticker, signal, status, left(reasoning, 400) reasoning,
       metadata->>'info' as validation
from decisions where model_name = '<model>'
order by created_at desc limit 6;
```

## 3. Experiment matrix (one row per loop track)

```sql
select prompt_name, track_id,
  count(*) filter (where status='active')    as active,
  count(*) filter (where status='baseline')  as baseline,
  count(*) filter (where status='saved')     as saved,
  count(*) filter (where status='discarded') as discarded,
  count(*) filter (where status='crashed')   as crashed,
  max(week_start) as last_week,
  max(created_at)::date as last_created,
  max((metrics->>'evaluated_at')::timestamptz)::date as last_evaluated
from prompt_experiments
where is_backtest = false
group by 1,2 order by 1,2;
```

## 4. Crash-loop signature (portfolio tracks)

```sql
select variant_tag, week_start, week_end, status, experiment_type, parent_tag,
  research_output->>'is_cold_start' as cold,
  metrics->>'score' as score,
  metrics->>'evaluated_at' as evaluated_at,
  left(coalesce(research_output->>'change_description',''), 120) as change
from prompt_experiments
where prompt_name = 'CORE_ANALYSIS_SYSTEM_PROMPT' and track_id = '<track>'
order by week_start desc limit 12;
```

`crashed` + `metrics = {}` + `cold = true` + no `evaluated_at` is the safety-check path, not an exception.

## 5. Trades per owner per week (the crash input)

```sql
select date_trunc('week', t.executed_at)::date as wk, p.owner_id, count(*) as n
from trades t join portfolios p on p.id = t.portfolio_id
where t.executed_at >= '<start-date>'
group by 1,2 order by 1 desc, 2;
```

Compare against `SAFETY_MIN_TRADES` in `apps/engine/autoresearch/runner.py` (currently 2). Zero rows for the track's owner list explains every crash.

## 6. Why a candidate loop never deployed a variant: dry-run probe

Run the real track function with `dry_run=True`; it evaluates and calls the meta-LLM but skips inserts and memory writes. One model only.

```python
"""Read-only probe of one autoresearch track (writes nothing)."""
import asyncio, logging, traceback
logging.basicConfig(level=logging.INFO)

from core.db import get_supabase_client
from tasks.stock_picker_autoresearch import _optimize_stock_track


async def main():
    try:
        await _optimize_stock_track(get_supabase_client(), "<model>", days=7, dry_run=True)
        print("PROBE_RESULT: OK")
    except Exception:
        print("PROBE_RESULT: EXCEPTION")
        traceback.print_exc()


asyncio.run(main())
```

```sh
cd apps/engine && PYTHONPATH=. ./.venv/bin/python3 ../../.scratch/probe_<loop>.py
```

GEMINI.md forbids inline `python -c`, so the scratch file is the required shape. Read the function's `dry_run` guards first — some paths still write memories.

## 7. Loop coverage check

- `prompt_experiments` distinct `prompt_name`s vs the agent prompts in `apps/engine/core/llm/*_prompts.py` and the task files (`tasks/bond_predictor.py`, `tasks/daily_predictor.py`, ...). A prompt name with no rows is an uncovered agent, not a healthy one.
- `active` rows whose `track_id` is not in `AUTORESEARCH_TRACKS` / the predictor target lists are stale legacy rows; list them separately from live tracks.
- `META_AUTORESEARCH_PROGRAM` rows should exist if the monthly gate (day 1–7) has fired; zero rows means every mutation ran on the default directives.

## 8. Rotation husks (flat books nobody owns)

One query lists every non-system owner with its activity counts; the husks are the rows with zero trades and one repeated equity value.

```sql
select p.owner_id, p.total_equity, p.last_updated_at,
  (select count(*) from trades t where t.portfolio_id = p.id)              as trades,
  (select count(*) from portfolio_positions x where x.portfolio_id = p.id) as positions,
  (select count(*) from decisions d where d.model_name = p.owner_id)       as decisions,
  (select count(*) from portfolio_performance pp where pp.portfolio_id = p.id) as marks,
  (select min(pp.date) from portfolio_performance pp where pp.portfolio_id = p.id) as first_mark,
  (select count(distinct pp.total_equity) from portfolio_performance pp where pp.portfolio_id = p.id) as eq_levels
from portfolios p
where p.owner_id not like 'sys-%'
order by trades, decisions;
```

`marks > 20`, `eq_levels = 1`, `trades = 0`, `decisions = 0`, `last_updated_at` = today ⇒ rotation husk: the owner id is not in `models.json` and nothing will ever trade it. Diff the owner list against every string value of `packages/config/models.json` plus `AUTORESEARCH_TRACKS`, `AUTORESEARCH_EXPERIMENT_OWNER_IDS` and `ARCHIVED_PORTFOLIO_OWNER_IDS` before reporting — an id in none of them is a husk, and an id in the archive list is an already-declared retirement (report it as working as intended, not as a finding).
