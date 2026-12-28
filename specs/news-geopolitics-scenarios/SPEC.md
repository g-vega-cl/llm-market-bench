# SPEC: Newsletter digest cap + geopolitics RSS lane + weekly tail-risk pass

## Goal
1. Raise the newsletter pre-filter content cap from 3,000 to 12,000 chars (minimal alternative) so
   slow-burn stories later in the email reach the triage summary.
2. Add geopolitics feeds to the Agent-Reach RSS lane.
3. Add a Sunday-evening weekly tail-risk pass over the latest newsletters + market-moving wire;
   store results as `TAIL_RISK` memories (probability-weighted, with triggers and tickers).

## Done when
- `analysis/pre_filter.py` includes text up to char 12,000 and excludes text past 12,000;
  `summarize_newsletters` splits large batches at a 60,000-char aggregate budget.
- `DEFAULT_TARGETS` in `ingest/agent_reach_ingest.py` keeps Fed + SEC and adds 3 verified
  geopolitics feeds: BBC World, NYT World, CNBC World.
- `tasks/tail_risk_task.py` exposes `run_weekly_tail_risks()`:
  - newsletter context: last 7 days, up to 60 issues in chronological order, 12,000 chars each,
    560,000-char aggregate budget (drops oldest issues only if exceeded);
  - wire context: last 7 days of `MARKET_MOVING` `intraday_market_news`, max 80 items, capped
    headline/summary lengths;
  - asks OpenAI (`OPENAI_MODEL`) for exactly 5 risks, each with `probability_pct` 1-100,
    `horizon_days` 7-30, `market_impact`, `thesis` (<=90 words), `triggers` (2-5), `tickers` (<=6),
    all enforced by Pydantic;
  - stores each as `memories.memory_type='TAIL_RISK'` with `week_of`/probability metadata via
    `memory.store.add_memory`; skips when 5 `week_of` rows exist, otherwise replaces an incomplete
    week (deletes old partial rows after generation succeeds and verifies cleanup); `--dry-run` writes nothing.
- `main.py tail-risk` (weekday-agnostic command name `tail-risk`) is dispatchable.
- `.github/workflows/weekly-tail-risks.yml` runs Sundays 22:00 UTC with a Monday 11:00 UTC
  catch-up (same `week_of`), has a concurrency group, and supports workflow_dispatch with dry-run.
- Targeted pytest + `ruff check` + `ruff format --check` pass for touched files.

## Invariants
- Never print credentials or `.env` values.
- Use `logger.exception(...)` on unexpected errors; no silent exception swallowing.
- Keep `cli/*.py` and `main.py` under their existing LOC test ceilings.
- No DB migration: `memories.memory_type` is free text; no change to `future_forces` portfolio rows
  or rebalancing.
- Worktree only; no commit/push/deploy without approval.
- Network calls only inside runtime task, never in unit tests.

## Not doing
- No changes to the 2,500-char `newsletter_generator.py` or 200-char `market_feeling.py` caps.
- No new Firecrawl/Monid/Polygon/Alpaca ingest logic.
- No prompt-catalog rewrite; tail-risk memories surface through existing `search_past_memories` RAG.
- No web UI changes.

## Permitted paths
- apps/engine/analysis/pre_filter.py
- apps/engine/ingest/agent_reach_ingest.py
- apps/engine/tasks/tail_risk_task.py (new)
- apps/engine/memory/store.py (only if a small helper is required; prefer no change)
- apps/engine/cli/parser.py, apps/engine/cli/router.py, apps/engine/cli/trading.py
- apps/engine/core/config.py
- .github/workflows/weekly-tail-risks.yml (new)
- apps/engine/tests/test_news_geopolitics.py (new)
- apps/engine/tests/test_tail_risk_weekly.py (new)
- specs/news-geopolitics-scenarios/SPEC.md

## /ship compounding
- `wiki/entities/triage-inbox.md`: quarantine one pre-existing memory label drift observation.
