# Live Trader Trade Ledger

## Objective
Add a paginated all-time trade ledger with realized P&L and stored rationale directly under the Intraday Thought Trace in the `/live-trader` console as a table, following the selected SPY/BTC asset.

## Metric
- `cd apps/web && pnpm exec vitest run src/features/home/api/fetch-live-trader-ledger.test.ts src/features/home/components/LiveTraderLedger.test.tsx src/features/home/components/LiveAgentConsole.test.tsx src/features/home/pages/HomePage.test.tsx src/routes/-live-trader.test.tsx` passes.
- `./.agents/skills/verify/scripts/verify.sh --web` passes.
- `/qa` frames at 1280x900 and 360x800 show the approved static layout with no horizontal page overflow.

## Invariants
- No DB migrations, writes, or schema changes; existing chart, console, tape stream, markers, and portfolio block stay unchanged.
- Existing `?asset=spy|btc` behavior stays; page lives in URL search (`page`, 10 rows per page) and asset changes reset to page 1.
- Realized P&L comes only from stored `trades.realized_pnl` / `realized_pnl_pct`; entries show `—`, never invented values.
- Ledger query failures render an unavailable message inside the ledger card instead of throwing the route.
- Rationale is the stored `trades.reasoning` text, shown as a two-line inline preview; the full stored text remains in the DOM. Every ledger row has the same fixed height (`h-16`).
- BTC ledger includes both `live-btc-trader` (`auto-go`) and `live-btc-jev` (`Jev`); SPY includes `live-spy-trader` (`auto-go`).

## Simplest Acceptable Version
A server-side Supabase page query keyed by asset/page (owners -> portfolios -> trades with count), rendered by one presentational `LiveTraderLedger` table with DS `Table`/`Badge`/`Button` primitives inside the console's `afterThoughtTrace` slot (`embedded` mode uses a flat `bg-stone` slot so no `Card` nests inside the console `Card`; the table extends border-to-border inside the slot with no side padding and scrolls horizontally when the console column is narrower than the table; rows use a fixed `h-16` height and a two-line rationale clamp); route loader deps fetch the selected page.

## Non-goals
- No manual trade edits, export, search/filter controls, recomputed FIFO P&L, or new API endpoints/migrations.
- No Agent column on the SPY ledger; the Agent column appears only when BTC includes two agents.

## Acceptance Criteria
- WHEN `/live-trader?asset=spy`, THE SYSTEM SHALL show 10 newest SPY trades per page as a table directly under the Intraday Thought Trace with Executed, Side, Quantity, Price, Realized P&L, two-line Rationale preview and `Showing 1–10 of 93 trades` on page 1, with no horizontal page overflow at 1280x900 or 360x800.
- WHEN `/live-trader?asset=btc`, THE SYSTEM SHALL include both BTC owners' trades newest first with an Agent column and `BTC/USD · auto-go + Jev` metadata.
- WHEN a trade is a BUY, THE SYSTEM SHALL render `—` in Realized P&L; WHEN a SELL has P&L, THE SYSTEM SHALL render signed `$` and `%` values.
- WHEN page changes, THE SYSTEM SHALL update `page` in the URL and fetch that page; Page controls disable at first/last page.
- WHEN a trade rationale exists, THE SYSTEM SHALL render its stored text in a fixed-height row with a two-line inline preview, keeping the full text in the DOM; every ledger row SHALL be the same height.
- WHEN the ledger lookup errors, THE SYSTEM SHALL show `Trade ledger is unavailable right now.` and keep the dashboard rendering.

## Permitted Paths
- `apps/web/src/features/home/api/fetch-live-trader-ledger.ts`
- `apps/web/src/features/home/api/fetch-live-trader-ledger.test.ts`
- `apps/web/src/features/home/api/ledger-page.ts`
- `apps/web/src/features/home/components/LiveTraderLedger.tsx`
- `apps/web/src/features/home/components/LiveTraderLedger.test.tsx`
- `apps/web/src/features/home/components/LiveAgentConsole.tsx`
- `apps/web/src/features/home/components/LiveAgentConsole.test.tsx`
- `apps/web/src/features/home/pages/HomePage.tsx`
- `apps/web/src/features/home/pages/HomePage.test.tsx`
- `apps/web/src/routes/live-trader.tsx`
- `apps/web/src/routes/-live-trader.test.tsx`
- `wiki/entities/live-agent-trader.md`
- `wiki/entities/triage-inbox.md`
- `specs/live-trader-ledger/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `.github/workflows/*`, `apps/engine/autoresearch/evaluator.py`

## Verification Commands
- `cd apps/web && pnpm exec vitest run src/features/home/api/fetch-live-trader-ledger.test.ts src/features/home/components/LiveTraderLedger.test.tsx src/features/home/components/LiveAgentConsole.test.tsx src/features/home/pages/HomePage.test.tsx src/routes/-live-trader.test.tsx`
- `cd apps/web && pnpm run typecheck && pnpm run build`
- `./.agents/skills/verify/scripts/verify.sh --web`
