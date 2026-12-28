# Treg free-tier X catalyst lane

## Objective
Add a fifth intraday news lane that searches X posts through treg's routed `treg.x.search.posts:free` job on the 1800s synthesis loop, spending $0, and persists only Jev-vetted `MARKET_MOVING` items.

## Metric
`cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_treg_ingest.py -q` passes; 3 queries/cycle = 144 of 200 free daily calls; any missing/non-zero cost signal raises and halts lane `treg`.

## Invariants
- Only job id `treg.x.search.posts:free` (`TREG_FREE_JOBS`); every call sends `X-Treg-Route-Max-Cost: 0`.
- A 2xx without `x-treg-cost-micro: 0` or `_treg.charged_micro == 0` raises `TregCostViolation`, writes `halted_at` for lane `treg`, stores nothing.
- Lane runs iff `TREG_TOKEN` is set; no token -> no HTTP call and no health entry.
- Persist only via `persist_intraday_news(..., only_choices=("MARKET_MOVING",))`; source prefix `Treg X (@`.
- Health key `news_treg`; a treg failure never marks `news` healthy and never stops synthesis.
- No migration: reuse lane-keyed `monid_lane_state` for the halt row; no new tables.

## Simplest Acceptable Version
One module `apps/engine/ingest/treg_news.py`: 3 fixed queries, up to 4 non-reply/non-repost posts per query inside a 12h window, URL dedupe in-cycle, persist, one counter log line. Called after `run_monid_stage` in `news_synthesis.py`; `TREG_TOKEN` in `core/config.py` and `.env.example`; whole stage wrapped in a timeout.

## Non-goals
- No paid treg calls, top-up automation, new tables/migrations, or other treg jobs (YouTube/Trends/Reddit).
- No dead-lane zero-yield breaker in v1 (health entry + spend halt only).
- No change to the Jev rubric/prompts or other lanes.

## Acceptance Criteria
- WHEN a call targets a job outside `TREG_FREE_JOBS`, THE SYSTEM SHALL raise `TregEndpointNotAllowed` before any HTTP request.
- WHEN a 2xx response has a missing/non-zero `x-treg-cost-micro` or `_treg.charged_micro`, THE SYSTEM SHALL raise `TregCostViolation`, write `halted_at` for lane `treg`, and store no rows.
- WHEN lane `treg` has `halted_at`, THE SYSTEM SHALL return `halted=1` without HTTP.
- WHEN `TREG_TOKEN` is empty, THE SYSTEM SHALL make no HTTP call and record no health entry.
- WHEN a post is a reply/repost, missing text/url, non-X host, or created outside (now-12h, now+5m), THE SYSTEM SHALL drop it before persist.
- WHEN valid posts survive, THE SYSTEM SHALL persist with `only_choices=("MARKET_MOVING",)` and a `Treg X (@...` source.
- WHEN one query fails with `TregLaneError` (non-cost), THE SYSTEM SHALL increment `failed_queries`, continue the rest, and set `provider_down` when all queries fail.
- WHEN `run_treg_stage` fails, THE SYSTEM SHALL record `record_loop_error("news_treg", <Type>, interval)` and never `record_loop_ok`.

## Permitted Paths
- apps/engine/ingest/treg_news.py
- apps/engine/core/config.py
- apps/engine/trading/news_synthesis.py
- apps/engine/tests/test_treg_ingest.py
- apps/engine/tests/test_engine_guards_part2.py
- apps/engine/.env.example
- specs/treg-lane/SPEC.md

## Forbidden Red-Line Paths
- db/migrations/*, supabase/migrations/*, apps/engine/autoresearch/evaluator.py, .github/workflows/*

## Verification Commands
- cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_treg_ingest.py tests/test_engine_guards_part2.py -q
- cd apps/engine && ./.venv/bin/ruff check ingest/treg_news.py tests/test_treg_ingest.py
