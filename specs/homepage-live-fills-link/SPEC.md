# Homepage Live Fills Link

## Goal
Remove the Trade Receipts live-fills toggle. Live-trader fills stay hidden by default, and the card footer links to the live portfolios page at `/live-trader` (`Live portfolios ›`).

## Done when
- ArenaReceiptsTape and LeaderboardPage tests assert live fills are hidden by default, no live-trades toggle is rendered, and `Live portfolios ›` links to `/live-trader`.
- Live fills still appear when a live-trader portfolio is selected.
- Targeted tests, typecheck, biome, build, and `verify.sh --web` pass.
- Chromium QA at 360/390/780/1024/1280: zero horizontal overflow, footer links sit in the card footer, no orphan row.

## Invariants
- `ArenaPayload`, fetch caps, `buildArenaFrame` default exclusion, chart, standings, and trust table are unchanged.
- Footer links reuse existing footer link styling and the 44px coarse-pointer hit area.
- No DS Button size additions and no API, DB, or engine changes.

## Not doing
- No URL state, no inline live-fill expansion, no changes to the `/live-trader` page.

## Permitted Paths
- `specs/homepage-live-fills-link/SPEC.md`
- `specs/homepage-hide-live-trades/SPEC.md`
- `apps/web/src/features/leaderboard/components/ArenaReceiptsTape.tsx`
- `apps/web/src/features/leaderboard/components/ArenaReceiptsTape.test.tsx`
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx`
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.test.tsx`
- `wiki/concepts/homepage-live-arena.md`
- `wiki/entities/leaderboard.md`

## Verification Commands
- `cd apps/web && pnpm exec vitest run --maxWorkers=4 src/features/leaderboard/components/ArenaReceiptsTape.test.tsx src/features/leaderboard/pages/LeaderboardPage.test.tsx src/test/design-standardization.test.tsx src/test/design-variant-budget.test.tsx`
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `./.agents/skills/verify/scripts/verify.sh --web`
