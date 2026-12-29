# Homepage Hide Live Trades By Default

## Objective
Keep the homepage Trade Receipts tape focused on LLM/system books by hiding live-trader fills by default behind a toggle button, and fetch live fills separately so they cannot exhaust the shared trade query cap.

## Metric
- Targeted vitest suites for config, arena-timeline, fetch-arena-data, ArenaReceiptsTape, and LeaderboardPage pass.
- `pnpm --filter web typecheck` and `pnpm build:web` pass.

## Invariants
- Chart curves, standings, playhead/latest modes, Top-5 scope, side filters, and bottom ledger links stay unchanged.
- `ArenaPayload` and `ArenaTradeReceipt` payload shapes stay unchanged; no DB migration.
- Selecting a live-trader portfolio on the chart still shows that portfolio's fills.
- Prior art: `wiki/concepts/homepage-live-arena.md`, `wiki/entities/leaderboard.md`, `wiki/entities/live-agent-trader.md`.

## Simplest Acceptable Version
1. Add `isLiveTraderOwner()` for `LIVE_TRADER_OWNER_ID`, `LIVE_BTC_TRADER_OWNER_ID`, `LIVE_BTC_JEV_OWNER_ID`.
2. Split homepage trade fetching into non-live (1200-row cap) and live (400-row cap) queries, merged into `payload.trades`.
3. Default `buildArenaFrame` to exclude live-trader trades before the 12-row slice; include them when `showLiveTrades` is true or a live portfolio is selected.
4. Add a Show live trades / Hide live trades button in the Trade Receipts header; state starts hidden.

## Non-goals
- Backfilling the full 180-day live-trader fill history.
- Hiding live books from the chart, standings, or Trust Audits table.
- Persisting the toggle in URL search params.

## Acceptance Criteria
- WHEN the homepage loads, THE SYSTEM SHALL show only non-live fills in Trade Receipts by default.
- WHEN the user clicks `Show live trades`, THE SYSTEM SHALL reveal recent live fills and relabel the button `Hide live trades`.
- WHEN a trade query contains live and non-live portfolios, THE SYSTEM SHALL query them separately with independent limits and merge the rows.
- WHEN a live-trader portfolio is selected, THE SYSTEM SHALL show its fills regardless of the toggle and omit the toggle button.
- WHEN non-live fills exist in older sessions, THE SYSTEM SHALL keep them available in playhead replay even if live fills exceed the live query cap.

## Permitted Paths
- `specs/homepage-hide-live-trades/SPEC.md`
- `apps/web/src/features/portfolios/lib/config.ts`, `config.test.ts`
- `apps/web/src/features/leaderboard/api/fetch-arena-data.ts`, `fetch-arena-data.test.ts`
- `apps/web/src/features/leaderboard/lib/arena-timeline.ts`, `arena-timeline.test.ts`
- `apps/web/src/features/leaderboard/components/ArenaReceiptsTape.tsx`, `ArenaReceiptsTape.test.tsx`
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx`, `LeaderboardPage.test.tsx`
- `wiki/concepts/homepage-live-arena.md`, `wiki/entities/leaderboard.md`

## Verification Commands
- `cd apps/web && npx vitest run src/features/portfolios/lib/config.test.ts src/features/leaderboard/lib/arena-timeline.test.ts src/features/leaderboard/api/fetch-arena-data.test.ts src/features/leaderboard/components/ArenaReceiptsTape.test.tsx src/features/leaderboard/pages/LeaderboardPage.test.tsx`
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `./scripts/worktree-new.sh` hooks: run `./.husky/pre-commit` when committing.
