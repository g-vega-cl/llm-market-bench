# Live Trader Reorg

## Goal
Restructure `/live-trader` around the desk mockup hierarchy while keeping the house design system, and move the S&P 500 benchmark strip to the homepage `/` below the `vs SPY` header.

## Metric
- `/live-trader` no longer renders the audience queue, Active Agent Portfolios block, or S&P benchmark strip.
- `/live-trader` renders one desk header, a 2-column chart + right rail (Active Agent Stance over Intraday Thought Trace), and a full-width Trade Ledger below.
- Homepage `/` renders `S&P 500 Benchmark` Today/Week directly below `HomepageHeaderBar`.

## Invariants
- SPY stays the default asset; `?asset=btc` still selects BTC/USD; ledger pagination stays in the URL.
- Both auto-go and Jev remain; auto-go tab is always shown, Jev tab appears on BTC/USD when `jevStance` exists; Thought Trace follows the selected tab.
- Existing chart behavior is unchanged: candles, trade markers, open-position dotted lines/legend, marker click/keyboard selection, scroll/follow-latest.
- No DB migrations, RPC changes, engine changes, or queue backend/table deletions.
- Existing `/chat` route and `ChatInterface` stay intact.
- Design tokens/typography only; no raw `<button>`, nested `Card`, floating tooltips, HTML/SVG `title`, or emojis.

## Scope
- `apps/web/src/features/home/pages/HomePage.tsx`: remove `PortfoliosBlock`, `SPInlineRow`, `PortfolioRow`, portfolios/benchmark props/data; keep console + full-width ledger; update page copy/header.
- `apps/web/src/features/home/components/LiveAgentConsole.tsx`: desk header with price strip (latest close, ET time, newest-bar O/H/L/C, change vs prior bar omitted for a single bar), chart card left, tabbed Active Agent Stance + Thought Trace right rail, full-width footer; remove queue UI/state/polling/imports and `afterThoughtTrace`.
- New `ActiveAgentStance`/thought trace sections in the console; reuse `ConsolePortfolioStrip` and `ConfidenceBar`; show action, conviction, equity, cash %, position, exposure cap, sentiment/model metadata; Jev probabilities when present.
- Delete `ConsoleQueueCard.tsx` and its test; keep `fetch-agent-queue.ts` and backend untouched.
- `apps/web/src/routes/live-trader.tsx`: drop portfolio/benchmark fetching and benchmark helpers, update SEO copy; keep route search and ledger fetch.
- Move `mergeLatestBenchmarkQuote` / `calculateBenchmarkMoves` to `features/portfolios/lib/benchmark-moves.ts`; add `SpBenchmarkStrip` under `features/leaderboard/components/`, render it below `HomepageHeaderBar` in `LeaderboardPage.tsx`.
- `apps/web/src/routes/index.tsx`: fetch latest SPY quote alongside existing homepage data and pass benchmark moves to `LeaderboardPage`.

## Not doing
- No per-agent ledger filter, no Portfolio tab, no sticky right rail, no queue replacement UI, no changes to `/chat`, no migrations, no retroactive data updates.

## Acceptance
- Live-trader DOM has no `Audience Interactive Queue`, `Active Agent Portfolios`, or `S&P 500 Benchmark`.
- BTC shows auto-go/Jev stance tabs and switching updates stance + thought trace; SPY shows auto-go only.
- Price header shows newest bar OHLC and change only when a prior bar exists.
- Ledger renders below the console at full width and forwards page changes.
- Homepage shows `S&P 500 Benchmark` Today/Week below `HomepageHeaderBar`; route loader test covers quote/pass-through.
- Targeted vitest suites, biome, typecheck, and `verify.sh --web` pass.

## Verification
1. `pnpm vitest run` for HomePage, LiveAgentConsole, LiveTraderLedger, ConsolePortfolioStrip, benchmark-moves, LeaderboardPage, HomepageHeaderBar, `-live-trader.test.tsx`, `-index.test.tsx`.
2. `pnpm biome check` on changed files; `pnpm --filter web typecheck`.
3. QA screenshots at 360x800 and 1280x900 for `/live-trader`, `/live-trader?asset=btc`, and `/`.
4. `./.agents/skills/verify/scripts/verify.sh --web`.

## Open Questions
- None.
