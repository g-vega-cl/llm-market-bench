# Phase 1: Strip bot builder and refocus `/` on audited strategies

## Objective

Remove the consumer bot builder, investing style quiz, token economy, and recipe backtesting code; gate `/chat` behind Google sign-in; and make `/` the public Audited Strategies front door showing live LLM and System portfolios benchmarked against SPY.

## Simplest acceptable version

Delete `apps/engine/recipes/`, its config files, the MiniPC `recipe-worker` service, and all `/build`, `/recipes*`, `/recipes-demo`, `/how-to-start`, and `/personality*` web routes and features; exclude `user_bot` in the leaderboard SQL RPCs; restore a `beforeLoad` + server-fn session guard on `/chat`; and serve the audited strategies leaderboard on `/` with `/leaderboard` 301-redirecting to `/`.

## Non-goals

- No destructive `DROP TABLE` on legacy recipe tables in PostgreSQL.
- No changes to `apps/engine/autoresearch/`, `apps/engine/local_autoresearch/`, or `apps/engine/marketing/`.
- No statistical promotion math or CUSUM decay detection yet (Phase 2: `specs/strategy-trust-verdict/SPEC.md`).
- No circuit breakers, automated trading halts, or offline backtesting.

## Acceptance criteria

- WHEN `GET /` loads, THE SYSTEM SHALL render the Audited Strategies board (SPY comparison chart and standings for `All`, `LLMs`, and `System` cohorts only, with zero `user_bot` rows or tabs).
- WHEN `GET /leaderboard` is requested, THE SYSTEM SHALL return a 301 redirect to `/`.
- WHEN an unauthenticated user requests `/chat` or invokes `sendChatMessageFn`, `distillChatMemoryFn`, `saveChatMemoryFn`, or `fetchMyChatMemoriesFn`, THE SYSTEM SHALL redirect `/chat` to `/login` (preserving return path) and reject unauthenticated server-fn calls; ANY signed-in Google user SHALL access `/chat`.
- WHEN `GET /build`, `/recipes`, `/recipes-demo`, `/how-to-start`, `/personality`, or `/prompts/$recipeId` is requested, THE SYSTEM SHALL return 404; `/prompts`, `/prompts/system/$slug`, and `/prompts/trader/$track` SHALL render only benchmark and trader prompts.
- WHEN the engine and web suites run, THE SYSTEM SHALL contain zero imports of `recipes.*`, zero `pit_mode` tool branches in `core/llm/handlers/base.py`, zero `ensureWeeklyTokensFn` calls in `__root.tsx`, and zero `recipe-worker` entries in `docker/archive/docker-compose.secondary.yml`.
- WHEN `get_leaderboard_page` or `get_llm_leaderboard_metrics` executes, THE SYSTEM SHALL exclude `user_bot` rows from all counts, ranks, and pages.

## Permitted paths

- Engine deletions & cleanup: `apps/engine/recipes/**`, `apps/engine/core/llm/handlers/base.py`, `apps/engine/scripts/{reconcile_ledger_oracle,publish_ledger_receipts}*.py`, `apps/engine/tests/{test_portfolio_invariants_pbt,test_desk_feed,test_receipt_routing}.py`
- Config & infra: `packages/config/{starter-recipes,recipe-compile,recipe-naming,news-excerpt-cases}.json`, `docker/archive/docker-compose.secondary.yml`, `docker/archive/{deploy_secondary,promote_to_primary}.sh`
- Database: one new migration in `db/migrations/` updating `get_llm_leaderboard_metrics` and `get_leaderboard_page`, plus `packages/database/**` and `db/tests/011_leaderboard_sort_test.sql`
- Web: `apps/web/src/routes/{index,__root,chat,lab,build,how-to-start,recipes-demo,signup}.tsx`, `apps/web/src/routes/{recipes,personality,prompts,leaderboard}/**`, `apps/web/src/features/{home,leaderboard,recipes,personality,prompts,chat,legal,audits}/**`, `apps/web/public/sitemap.xml`, `apps/web/src/routeTree.gen.ts`
- Docs: `PRODUCT.md`, `wiki/**`, `specs/strip-bot-builder/**`

## Forbidden red-line paths

- `apps/engine/autoresearch/**`, `apps/engine/local_autoresearch/**`, `apps/engine/marketing/**`
- `packages/ui-design-system/**`, `.github/workflows/**`, destructive SQL table drops

## Verification commands

- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc`
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `cd apps/web && pnpm test --maxWorkers=4 --coverage`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
- On `/ship`: `./docker/archive/deploy_secondary.sh cv-minipc@minipc` + `200 OK` PostgREST probe

## Rollback

Revert the branch and redeploy. Legacy recipe tables stay intact in PostgreSQL, so no data recovery is required.
