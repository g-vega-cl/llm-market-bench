# SPEC: Firecrawl + Agent-Reach News & Market Ingestion

## Objective

Add self-hosted Firecrawl (`docker/firecrawl/`) and local `agent-reach` CLI ingestion to enrich `intraday_market_news` and `intraday_news_raw`, and upgrade `web_search` in `apps/engine/tools/news_memories.py` without touching MiniPC containers or `trading/runner.py`.

## Decisions

- **D1 — Firecrawl stack on workstation only**: `docker/firecrawl/docker-compose.yml` runs `api`, `playwright-service`, `redis`, `rabbitmq`, `nuq-postgres`, and `searxng` (`json` enabled), bound to `${FIRECRAWL_BIND_ADDRESS:-127.0.0.1}:3002`.
- **D2 — `FIRECRAWL_BASE_URL` env var**: Added to `core/config.py` and `.env.example`. When unset, `web_search` and `firecrawl_news` fall back or no-op cleanly.
- **D3 — `web_search` upgrade**: `execute_web_search_tool` tries `firecrawl_search` first when `FIRECRAWL_BASE_URL` is set, falling back to DuckDuckGo HTML and FMP.
- **D4 — Firecrawl news lane**: `ingest/firecrawl_news.py` (`--once`, `--dry-run`) searches macro/market queries, filters URLs via `ingest/monid_url_shape.py`, enforces 24h age floor and 2,000-char summary cap, tags `source="Firecrawl (<host>)"`, and persists via `persist_intraday_news(..., only_choices=("MARKET_MOVING",))`.
- **D5 — Agent-Reach lane**: `ingest/agent_reach_ingest.py` (`--once`, `--dry-run`) invokes `agent-reach` via subprocess for zero-cookie channels (YouTube transcripts, public web/Xueqiu), normalizes the JSON envelope, and persists via `analysis/research_ingest.py::ingest_research_payload`.

## Acceptance Criteria

- **AC1**: `execute_web_search_tool` uses Firecrawl `/v2/search` when `FIRECRAWL_BASE_URL` is set and falls back to DuckDuckGo HTML on empty/error.
- **AC2**: `firecrawl_news` filters junk URLs via `url_junk_reason`, drops stale/future items, caps `summary` at 2,000 chars, and persists `MARKET_MOVING` only.
- **AC3**: `agent_reach_ingest` handles missing binary or `ok=false` fail-softly, records `source_status`, and writes valid `RESEARCH_CLAIM` + `intraday_news_raw` payloads via `ingest_research_payload`.

## Permitted Paths

- `specs/firecrawl-agent-reach/SPEC.md`
- `docker/firecrawl/**`
- `apps/engine/core/config.py`, `apps/engine/.env.example`
- `apps/engine/tools/news_memories.py`
- `apps/engine/ingest/firecrawl_client.py`, `apps/engine/ingest/firecrawl_news.py`, `apps/engine/ingest/agent_reach_ingest.py`
- `apps/engine/tests/test_firecrawl_ingest.py`, `apps/engine/tests/test_agent_reach_ingest.py`
- `wiki/entities/intraday-news.md`
