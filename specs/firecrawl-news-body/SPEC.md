# Firecrawl Article-Body Enrichment for 30-Minute News Synthesis

## Objective

Give the 30-minute news synthesis loop the body of the freshest breaking-news
articles (via the self-hosted Firecrawl) so the 2-3 sentence market brief is
grounded in "why/what numbers", not just wire headlines.

## Simplest Acceptable Version

`trading/news_synthesis.py` selects `url` and `summary` alongside the headline,
fetches up to 3 scraped article excerpts through a new fail-soft
`ingest/firecrawl_bodies.py` helper (short-TTL in-memory cache), and renders each
bullet as `- [source] headline — detail`: scraped excerpt first, stored wire
summary as fallback. No-op when `FIRECRAWL_BASE_URL` is unset.

## Non-goals

- No changes to the 5-minute trader loop, the halt guard, or primary-source scrapes.
- No new database columns, migrations, or raw-article persistence changes.
- No change to Jev screening, dedupe, the 30-minute cadence, or the LLM prompt contract.
- No cloud Firecrawl / Alexandria calls.

## Acceptance Criteria

- WHEN Firecrawl is configured and recent MARKET_MOVING rows carry URLs, THE SYSTEM SHALL scrape up to 3 of them and append a sanitized excerpt to the matching prompt bullet.
- WHEN a row has no scraped excerpt but has a stored summary, THE SYSTEM SHALL use the sanitized summary as the bullet detail.
- WHEN Firecrawl is unset or a scrape fails/times out, THE SYSTEM SHALL still produce the synthesis with bullets lacking detail (never raise).
- WHEN the same URL is enriched again within the cache TTL, THE SYSTEM SHALL reuse the cached excerpt without another scrape.

## Permitted Paths

- `specs/firecrawl-news-body/SPEC.md`
- `apps/engine/ingest/firecrawl_bodies.py`
- `apps/engine/ingest/firecrawl_client.py` (only an optional `timeout_s` argument on `firecrawl_scrape`)
- `apps/engine/trading/news_synthesis.py`
- `apps/engine/tests/test_firecrawl_bodies.py`
- `apps/engine/trading/test_news_synthesis.py`
- `wiki/entities/intraday-news.md`

## Forbidden Red-Line Paths

- `db/migrations/*`, `apps/engine/autoresearch/evaluator.py`, `.github/workflows/*`

## Verification Commands

- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 trading/test_news_synthesis.py tests/test_firecrawl_bodies.py`
- `./.agents/skills/verify/scripts/verify.sh --engine`
