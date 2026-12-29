# Auto Tape Mode From Chart Playhead

## Goal
Remove the Trade Receipts `Playhead | Latest` segmented control. The tape follows the chart: when the chart is on the last session (button says `Replay 180D`), the tape shows newest/live fills; on any earlier, scrubbed, or mid-replay session it shows playhead fills for that session date.

## Done when
- ArenaReceiptsTape no longer accepts a mode or mode-change callback and renders no `Trade receipts mode` tablist or `Playhead`/`Latest` tabs.
- LeaderboardPage derives tape mode from chart position: `latest` when `sessionIndex` is the last session, otherwise `playhead`.
- LeaderboardPage tests verify initial last session shows newest fills, scrub-back shows the earlier session's fills, scrubbing forward to the last session restores newest fills with the button back to `Replay 180D`, and a post-session fill is included only through the derived latest mode.
- Quiet last sessions keep `Latest Top 5 fills up to date` rather than claiming an exact-session fill.
- Targeted tests, typecheck, biome, build, and `verify.sh --web` pass; Chromium QA at 360/1024/1280 shows the filter row with only the side filter and no orphan control.

## Invariants
- `buildArenaFrame` still accepts an explicit mode and keeps its default exclusion for live-trader fills.
- Live-trader fill hiding, `Live portfolios ›` footer link, chart playback, swap dwells, and side filter are unchanged.
- Subtitle reads `Session N · date` only when visible fills are on that exact session date; otherwise it reads `Latest Top 5 fills up to <date>`, using a newer visible fill date when it postdates the session; no `Pinned to newest Top 5 fills` wording.

## Not doing
- No changes to chart playback timing, scrubber math, or backend payloads.
- No new URL state or persistence.

## Permitted Paths
- `specs/auto-tape-mode/SPEC.md`
- `specs/homepage-hide-live-trades/SPEC.md`
- `specs/homepage-awe-audit/SPEC.md`
- `apps/web/src/features/leaderboard/lib/arena-timeline.ts`, `arena-timeline.test.ts`
- `apps/web/src/features/leaderboard/components/ArenaReceiptsTape.tsx`
- `apps/web/src/features/leaderboard/components/ArenaReceiptsTape.test.tsx`
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx`
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.test.tsx`
- `wiki/entities/leaderboard.md`
- `wiki/entities/triage-inbox.md`

## Verification Commands
- `cd apps/web && npx vitest run --maxWorkers=4 src/features/leaderboard/components/ArenaReceiptsTape.test.tsx src/features/leaderboard/pages/LeaderboardPage.test.tsx`
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `./.agents/skills/verify/scripts/verify.sh --web`
