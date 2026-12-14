# Split Hotspot Modules and Resolve Triage Items

## Objective
Split five `>600` LOC engine/web hotspot modules into cohesive `<400` LOC vertical modules and fix the three `triage-inbox.md:83-85` bugs plus two non-blocking Round 1 items.

## Simplest Acceptable Version
Extract cohesive domain submodules for `runner.py`, `live_intraday_agent.py`, `sector_trading.py`, `stock_picks_trading.py`, and `fetch-portfolios.ts` while keeping the original file paths as backward-compatible facades/re-exports; fix `wiki_lint_llm.py` CLI default, `chat-tools.ts` (`market_feeling` schema columns, error handling, `filter_column`/`order_by` validation, prompt `/leaderboard` alignment), `PositionsTable.tsx` side-aware `tickerToTradeMap`, and `PortfolioDetailPage.tsx` analytics hook deps.

## Non-goals
- No behavioral changes to live trading logic or schedules.
- No edits to Red-Line `apps/engine/agent_trace_eval.py`.

## Acceptance Criteria
- WHEN checking line counts, EVERY split module and extracted helper file SHALL be `<400` LOC while preserving all existing caller imports and test monkeypatches.
- WHEN `wiki_lint_llm.py` runs without `--model`/`WIKI_LINT_MODEL`, IT SHALL default to `"deepseek/deepseek-chat"`.
- WHEN `executeMarketSentimentTool` or `executeDatabaseQueryTool` runs, IT SHALL query valid `market_feeling` columns, propagate DB errors, and reject invalid `filter_column`/`order_by` identifiers.
- WHEN simultaneous `LONG` and `SHORT` positions exist for one ticker, `PositionsTable` SHALL keep separate entry timestamps per side.

## Permitted Paths
- `specs/split-hotspots-and-triage/SPEC.md`
- `apps/engine/{trading,execution}/**`, `apps/engine/{wiki_lint_llm.py,ruff.toml,tests/test_wiki_lint_llm.py}`
- `apps/web/src/features/{portfolios,chat}/**`
- `biome.json`, `wiki/entities/triage-inbox.md`

## Forbidden Red-Line Paths
- `apps/engine/agent_trace_eval.py`, `db/migrations/*.sql`, `.github/workflows/*`

## Verification Commands
- `./.agents/skills/verify/scripts/verify.sh`
