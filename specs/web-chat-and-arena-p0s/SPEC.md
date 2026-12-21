# Web Chat, Arena, Reasoning Leaks, and Public Data P0/P1 Fixes

## Objective
Fix all verified P0 and high-priority P1 bugs across `/chat`, `/`, `/portfolios/$portfolioId`, `/retired-agents`, and `/how-it-works` from the 2026-12-20 audit.

## Simplest Acceptable Version
Validate `sendChatMessageFn` payloads (role allowlist `user`/`assistant`, length cap), fix `search_memories_and_theses` column names + error checks, add `daily_stock_picks` default ordering, add DB tool timeouts and safe `pruneChatTurns`, fix `fetchTickerReasoningMap` cross-portfolio leak, project `trades.reasoning` in Arena receipts, align `"Arena bar"` filter with `isArenaEligible`, classify `lin-renko-agent-deepseek-flash` consistently, remove `/` SSR 16-benchmark over-fetch + `O(S^2)` `swapSessionIndices`, bound `while (true)` pagers, fix `fetchTrades` joins and `.select('*')` CoT egress, fix `/how-it-works` stale copy/leaks, fix `ChatInterface` validation/keys/labels, and guard `HumanFriendlyResponse` clipboard + `use-chart-frame-size` SSR warning + `ArenaChartPanel` CLS + `TradesTable` status casing.

## Non-goals
- Dead-code deletions (`LeaderboardCards`, `PortfolioComparisonChart`, etc.), `tailwind-merge` in `cn()`, `contrast-audit.test.tsx`, and token/a11y polish live in `specs/web-dead-code-and-design-polish/SPEC.md` (executed right after in the same worktree).
- Do not touch `apps/engine/`, `apps/free_llm_proxy/`, `wiki/`, or `.agents/`.

## Acceptance Criteria
- WHEN `sendChatMessageFn` receives `role: 'system'`, `role: 'tool'`, or oversized arrays, THE SYSTEM SHALL reject the payload before calling the LLM proxy.
- WHEN `search_memories_and_theses` or `query_database_table('daily_stock_picks')` runs, THE SYSTEM SHALL query real schema columns, surface DB errors instead of returning empty arrays, and order `daily_stock_picks` by `target_date`.
- WHEN `fetchPositions` builds reasoning for open positions or `fetchArenaTradeReceipts` builds Arena tape entries, THE SYSTEM SHALL never leak another portfolio's decision and SHALL display `trades.reasoning` when present.
- WHEN `/` renders, THE SYSTEM SHALL show identical `"Arena bar"` counts across header, banner, and trust table, fetch only `SPY` benchmark history (plus bounded pagers), and compute `swapSessionIndices` in linear time.
- WHEN `/retired-agents`, `/how-it-works`, `/chat`, `/portfolios/$portfolioId`, or `/reasoning` render, THE SYSTEM SHALL classify `lin-renko-agent-deepseek-flash` consistently, remove retired claims/raw wiki/LaTeX/SHA leaks, enforce strict `localStorage` message validation, and avoid unguarded clipboard/SSR warnings.

## Permitted Paths
- `specs/web-chat-and-arena-p0s/SPEC.md`
- `apps/web/src/features/{chat,leaderboard,portfolios,reasoning}/**`
- `apps/web/src/routes/{index.tsx,retired-agents.tsx,how-it-works.tsx}`
- `apps/web/src/config/how-it-works.json`
- `apps/web/src/test/**`

## Forbidden Red-Line Paths
- `db/migrations/*`, `.github/workflows/*`, `apps/engine/*`, `wiki/*`

## Verification Commands
- `cd apps/web && npx vitest run <targeted_tests>`
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
