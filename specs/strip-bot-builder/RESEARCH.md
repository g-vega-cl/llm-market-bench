# Research notes: Phase 1 (strip bot builder and refocus `/`)

Verified codebase inventory gathered 2026-12-11 before worktree execution.

## 1. Engine coupling points into `apps/engine/recipes/`

Grep across `apps/engine/` (excluding `recipes/`) found five external references that must be cleaned up when `apps/engine/recipes/` is deleted:

1. `apps/engine/core/llm/handlers/base.py:355-366`: `pit_mode` / `as_of_utc` branch imports `from recipes.pit_tools import execute_pit_tool`. No other engine module passes `pit_mode` or `as_of_utc`. Delete the branch cleanly.
2. `apps/engine/scripts/reconcile_ledger_oracle.py` and `apps/engine/scripts/publish_ledger_receipts.py`: Reconcile `live_recipes` and `backtest_jobs` alongside `prediction_rows`. Strip the recipe and backtest inputs so both scripts reconcile only live prediction rows (and update `test_reconcile_ledger_oracle.py` and `test_publish_ledger_receipts.py`).
3. `apps/engine/tests/test_portfolio_invariants_pbt.py`: Property-based tests targeting `recipes.backtest_accounting` and `recipes.portfolio_engine`. Delete with `recipes/`.
4. `apps/engine/tests/test_desk_feed.py`: Tests `recipes.public_stats`. Delete with `recipes/`.
5. `apps/engine/tests/test_receipt_routing.py:276,390,461`: Three tests reference `recipes.alpaca_mirror` and `recipes.receipt_flatten`. Remove only those three recipe-specific tests; keep the core broker, drain, and flatten routing tests intact.

## 2. Config and MiniPC infrastructure

- Delete recipe-only config files in `packages/config/`: `starter-recipes.json`, `recipe-compile.json`, `recipe-naming.json`, `news-excerpt-cases.json`. Keep `models.json`, `tools.json`, and `prompt-catalog.json`.
- Remove the `recipe-worker` service (`market-bench-recipe-worker`, `python3 -m recipes.runner --loop`, lines 138-160) from `docker/archive/docker-compose.secondary.yml`. Verify `deploy_secondary.sh` and `promote_to_primary.sh` have no leftover container checks for `market-bench-recipe-worker`.
- Keep `trade-broadcast` (`notifications.relay`) and `web-app` untouched.

## 3. Database migration (non-destructive)

- Keep `strategy_recipes`, token ledger, and recipe backtest tables in place during Phase 1 so rollback is zero-risk and historical audit backups stay consistent.
- Add one migration updating `get_llm_leaderboard_metrics` and `get_leaderboard_page` (building on `20261210120000_leaderboard_active_first_rank.sql`) to exclude `entity_type = 'user_bot'` rows. Set `user_bot_count = 0` (or drop `user_bot` from the allowed categories so `all_count = llm_count + system_count`).
- Update `packages/database/` TypeScript types for `LeaderboardEntityType` (`'llm' | 'system'`) and `LeaderboardCategoryCounts` as needed, plus `db/tests/011_leaderboard_sort_test.sql`.

## 4. Web routes, navigation, and auth

- **Delete routes and feature directories**:
  - `apps/web/src/routes/build.tsx` (+ `-build.test.tsx`)
  - `apps/web/src/routes/recipes/**`
  - `apps/web/src/routes/recipes-demo.tsx` (+ `-recipes-demo.test.tsx`)
  - `apps/web/src/routes/how-to-start.tsx` (+ `how-to-start.test.tsx`)
  - `apps/web/src/routes/personality.tsx` and `apps/web/src/routes/personality/**`
  - `apps/web/src/features/recipes/**`
  - `apps/web/src/features/personality/**`
  - `apps/web/src/features/home/pages/HomeCtaPage.tsx` (+ test)
  - `apps/web/src/routes/prompts/$recipeId.tsx`
- **Prompts library cleanup**:
  - In `apps/web/src/features/prompts/`, remove `top` published user bots, starter `templates`, `bots` list, and `PromptDetailPage`. Keep `PROMPT_CATALOG` (`/prompts/system/$slug`) and `traders` (`/prompts/trader/$track`), updating copy in `PromptsIndexPage.tsx` to drop "fork it into your own bot."
- **Audits feature cleanup**:
  - In `apps/web/src/features/audits/api/fetch-ledger-receipts.ts` and tests, narrow `LedgerReceiptSource` or stop advertising `live_recipe_paper` / `recipe_backtest` as active datasets.
- **Root layout and navigation (`apps/web/src/routes/__root.tsx`)**:
  - Remove `ensureWeeklyTokensFn` import, `syncWeeklyTokens`, and its `useEffect` / `focus` listener. Delete `-__root-token-sync.test.tsx`.
  - Remove the `/recipes` icon from `navItems` (leaving `/` Home and `/lab` Lab, plus auth link).
  - Update global `<head>` SEO title and description from "build and backtest trading bots" to Benchify's audited live trading strategies identity.
  - Clean `apps/web/src/features/legal/SiteFooter.tsx` (remove "Starter recipes" link), `apps/web/src/routes/lab.tsx` (remove "My Bots", "Investing Style Diagnostic", "Recipe Sample Backtest"), and `apps/web/public/sitemap.xml` (remove `/recipes`, `/build`, `/personality`, `/how-to-start`, `/leaderboard` if redirected).
- **`/chat` login gate**:
  - Restore `beforeLoad` in `apps/web/src/routes/chat.tsx` redirecting unauthenticated users to `/login` with `buildAuthRedirectSearch(location.pathname, location.searchStr)` (matching `_authed.tsx`).
  - Update `-chat-guard.test.tsx` to assert the redirect.
  - Verify `sendChatMessageFn`, `distillChatMemoryFn`, `saveChatMemoryFn`, and `fetchMyChatMemoriesFn` in `apps/web/src/features/chat/chat-server.ts` all require a valid authenticated user from `getAuthServerClient().auth.getUser()` and fail closed when unauthenticated.
  - Keep Google OAuth `/login` working for any signed-in user (owner and friends). Keep `/llm-logs` owner-only. Remove `/signup` if redundant with Google-only `/login` (or redirect `/signup` to `/login`).
- **New front door (`/`)**:
  - `apps/web/src/routes/index.tsx` loads the audited strategies board and comparison payload (previously in `apps/web/src/routes/leaderboard/index.tsx`), rendering `LeaderboardPage` with only `All`, `LLMs`, and `System` cohorts and updated title/copy framed around live audited strategies vs. SPY.
  - `apps/web/src/routes/leaderboard/index.tsx` issues a 301 redirect to `/` (matching the pattern used when `/portfolios` was redirected in `specs/unified-leaderboard/SPEC.md`).
- **Docs**:
  - Update `PRODUCT.md` item 4 and action route guardrails to remove `/build`, `/personality`, "Start building", and starter recipes, replacing them with the live audited strategy mirror workflow.
