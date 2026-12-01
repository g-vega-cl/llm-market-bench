# SPEC: research ingest (last30days → intraday_market_news)

## Objective

Run the `last30days` skill four times per session day, distil its brief into claims, and store
claims, the brief, and the raw source material ("receipts") in the archive DB so every engine
LLM — trader prompt, 30-minute synthesis, Q&A — reads one corpus.

## Acceptance criteria

- WHEN a research payload is stored, THE SYSTEM SHALL write one `RESEARCH_BRIEF` row, one
  `RESEARCH_CLAIM` row per surviving claim, and one `research_runs` row per run.
- WHEN a claim's normalised text matches a stored claim, or its Jaccard similarity to a stored
  claim headline is >= 0.6 within 7 days, THE SYSTEM SHALL suppress it and count it.
- WHEN every supporting URL of a new claim is already a subset of a stored claim's supporting
  URLs, THE SYSTEM SHALL suppress it (same evidence, new wording).
- WHEN raw source text is stored, THE SYSTEM SHALL append a version keyed by
  `(source_id_hash, content_hash)` so an edited thread lands a new row instead of overwriting.
- WHEN the trader prompt is built, THE SYSTEM SHALL include at most 3 `RESEARCH_CLAIM` rows
  younger than 24 h under a `COMMUNITY SIGNAL (unverified opinion, not fact)` header, cached
  for 5 minutes, and SHALL omit the section when there are none.
- WHEN a research run produces no claims, THE SYSTEM SHALL still write the brief and the run row
  with `status = 'empty'`.

## Permitted paths

- `supabase/migrations/20261130200000_research_ingest.sql`
- `apps/engine/analysis/research_ingest.py` (+ `test_research_ingest.py`)
- `apps/engine/analysis/intraday_news.py` (reader)
- `apps/engine/trading/live_intraday_agent.py` (+ test)
- `apps/engine/scripts/ingest_research.py`
- `wiki/entities/intraday-news.md`, `wiki/entities/live-agent-trader.md`

## Forbidden

- Production writes or backfills; deploys before `/ship`.
- Mutating `intraday_market_news` columns destructively (only additive `metadata`).

## Verification

- `cd apps/engine && ./.venv/bin/python3 -m pytest -q analysis/test_research_ingest.py trading/test_live_intraday_agent.py`
- `./.agents/skills/verify/scripts/verify.sh --engine`
