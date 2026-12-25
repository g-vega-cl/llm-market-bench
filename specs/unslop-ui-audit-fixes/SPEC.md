# Unslop UI Audit Fixes

## Objective
Close the verified design-system audit gaps (#1, #2/#4, #6, #8/#9, #10) in `packages/ui-design-system` and `apps/web` without breaking `PRODUCT.md` receipts or existing tests.

## Metric
- `pnpm biome check` exits 0 on touched files
- `pnpm --filter web typecheck` exits 0
- `cd apps/web && pnpm test --maxWorkers=4` exits 0 with `design-variant-budget.test.tsx`, `design-standardization.test.tsx`, `contrast-audit.test.tsx`, and `page-surface-conventions.test.tsx` green
- `legacyLeftAccentFiles` allowlist shrinks by 5 files (`Auth.tsx`, `ChatInterface.tsx`, `PromoteMemoryPanel.tsx`, `DailyScoreDisplay.tsx`, `DailyPredictionsBacktestPage.tsx`)

## Invariants
- Keep all `PRODUCT.md` trading receipts, caveats, and exact numeric evidence intact.
- Keep `Badge` only for exceptions/alerts/directional signals (`Crashed`, `PROMOTED`, `DECAYING`, `BUY`/`SELL`); keep routine states as plain text.
- Preserve 3-tier typography budget (`text-lg font-bold`, `text-sm font-bold`, `text-xs font-normal`), `rounded-none`, and parent-owns-spacing (`gap-*`).
- Do not touch `ChatInterface.tsx` `INITIAL_GREETING` (migration-only constant that strips legacy history).

## Simplest Acceptable Version
Add `Skeleton` `variant="row"` and pass row fallbacks on 3 list pages; swap routine badges for plain text on 4 core views; add keyboard + chevron on `PortfolioTrustAuditsTable` rows and shorten headers; delete 3 echo hints and 2 CLI leaks; drop left-border stripes in 5 files and shrink the allowlist.

## Non-goals
- Rewriting `HomePage.tsx` table or `MemoryCard.tsx` (19 badges) in this pass
- Migrating unrelated legacy `sm:`/`md:`/`lg:` breakpoints or `shadow-xl` classes
- Changing backend APIs, routes, or database migrations

## Acceptance Criteria
- WHEN `Skeleton` renders with `variant="row"`, THE SYSTEM SHALL render a single list-row geometry placeholder (`aria-hidden="true"`, `rounded-none`, `motion-reduce:animate-none`).
- WHEN `AuditsPage`, `ReasoningPage`, or `MemoriesPage` is pending, THE SYSTEM SHALL show vertical `row` skeletons instead of the default 3-column card grid.
- WHEN `profile.tsx`, `TraderPromptPage.tsx`, `ExperimentList.tsx`, or `PortfolioTrustAuditsTable.tsx` renders routine states, THE SYSTEM SHALL render plain text and reserve `Badge` for exceptions/verdicts.
- WHEN `PortfolioTrustAuditsTable` row receives click or Enter/Space, THE SYSTEM SHALL navigate and display a trailing `>` indicator.
- WHEN `PredictionsTable` or `DailyPredictionsBacktestPage` is empty, THE SYSTEM SHALL omit raw `python main.py` CLI commands.
- WHEN `design-variant-budget.test.tsx` runs, THE SYSTEM SHALL pass with the reduced `legacyLeftAccentFiles` allowlist.

## Permitted Paths
- `packages/ui-design-system/src/primitives/Skeleton.tsx`
- `apps/web/src/features/audits/pages/AuditsPage.tsx`
- `apps/web/src/features/reasoning/pages/ReasoningPage.tsx`
- `apps/web/src/features/memories/pages/MemoriesPage.tsx`
- `apps/web/src/features/memories/components/MemoriesList.tsx`
- `apps/web/src/routes/_authed/profile.tsx`
- `apps/web/src/features/prompts/pages/TraderPromptPage.tsx`
- `apps/web/src/features/autoresearch/components/ExperimentList.tsx`
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.tsx`
- `apps/web/src/features/daily-predictions/components/PredictionsTable.tsx`
- `apps/web/src/features/daily-predictions/pages/DailyPredictionsBacktestPage.tsx`
- `apps/web/src/features/daily-predictions/components/MarketContextViewer.tsx`
- `apps/web/src/features/concepts/pages/ConceptsPage.tsx`
- `apps/web/src/features/home/pages/BarometerAuditPage.tsx`
- `apps/web/src/shared/auth/components/Auth.tsx`
- `apps/web/src/features/chat/ChatInterface.tsx`
- `apps/web/src/features/chat/PromoteMemoryPanel.tsx`
- `apps/web/src/features/autoresearch/components/DailyScoreDisplay.tsx`
- `apps/web/src/test/design-standardization.test.tsx`
- `apps/web/src/test/design-variant-budget.test.tsx`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/*`, `.github/workflows/*`

## Verification Commands
- `cd .worktrees/unslop-ui-audit-fixes && pnpm biome check <touched files>`
- `cd .worktrees/unslop-ui-audit-fixes && pnpm --filter web typecheck`
- `cd .worktrees/unslop-ui-audit-fixes/apps/web && pnpm test --maxWorkers=4`
