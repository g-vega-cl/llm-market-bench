# SPEC — intraday ingest fixes (news + price loop)

## Objective

Restore the intraday agent's real-time news coverage and bound its 5-minute turn so a slow
wire or LLM chain cannot stretch a turn to 20 minutes. Audit on 2026-11-30 found:
Alpaca Benzinga returned zero rows for 14 days (queried with `symbols="SPY"`, which matches
nothing), macro-calendar releases were inconsistently classified by Jev at the 70-confidence
cutoff, and two turns that day took 620 s and 1 244 s.

## Acceptance criteria

1. WHEN an Alpaca news request filtered to a symbol returns zero articles THE SYSTEM SHALL
   retry once without the symbol filter and return those articles.
2. WHEN a persisted news item is an FMP Macro Calendar release carrying a released actual
   THE SYSTEM SHALL store it as `MARKET_MOVING` with confidence 100 without calling the LLM
   evaluator.
3. WHEN the news stage of a turn exceeds its timeout THE SYSTEM SHALL log a warning, continue
   with no news for that turn, and still persist the turn.
4. WHEN the trader LLM call exceeds its timeout THE SYSTEM SHALL fall back to the neutral
   HOLD decision and still persist the turn.
5. WHEN a turn completes THE SYSTEM SHALL stamp per-stage durations in milliseconds onto
   `trades_summary.stage_timings_ms` and the returned step result.

## Permitted paths

- `apps/engine/analysis/intraday_news_aggregator.py`
- `apps/engine/analysis/test_intraday_news_aggregator.py`
- `apps/engine/trading/intraday_news_store.py`
- `apps/engine/trading/test_intraday_news_store.py`
- `apps/engine/trading/live_intraday_agent.py`
- `apps/engine/trading/test_live_intraday_agent.py`
- `specs/ingest-fixes/SPEC.md`

## Forbidden red-line paths

- `supabase/migrations/*.sql` (tape-snapshot table deferred — needs schema decision)
- `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`
- `.github/workflows/*`

## Verification commands

```sh
cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 analysis/test_intraday_news_aggregator.py trading/test_intraday_news_store.py trading/test_live_intraday_agent.py
./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/
./.agents/skills/verify/scripts/verify.sh --engine
```
