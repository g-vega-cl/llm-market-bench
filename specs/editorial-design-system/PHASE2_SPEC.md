# Editorial Design System Overhaul (Phase 2 — Flagship Routes)

## Objective
Redesign the 4 flagship routes (`/`, `/portfolios/$portfolioId`, `/lab`, `/chat`) using Phase 1's light editorial tokens, `Instrument Serif` + `Inter` + `JetBrains Mono`, `SegmentedControl`, and `InteractiveRow`, matching the FT Alphaville + NYT + Apple references.

## Metric
- `pnpm biome check`, `pnpm --filter web typecheck`, `pnpm build:web`, and `cd apps/web && pnpm test --maxWorkers=4` all exit 0
- Zero `voxel-*`, `dark:`, `backdrop-blur`, floating tooltips, spinners, or raw `<button>` in `apps/web`
- Live `/qa` desktop (`1280x900`) and mobile (`360x800`) verification on the built preview server (zero console errors, zero horizontal overflow)

## Invariants
- Keep all live homepage mechanics: 1D/7D/30D cohort excess stats (default 30D), 180D Arena curve + playback scrubber, synced receipts tape, sortable trust audit table, and latest seal link.
- Keep `sr-only h1` and prompt composer above history/suggestions on `/chat`.
- Keep all `PRODUCT.md` receipts, coverage caveats, and exact numeric formatting intact.

## Simplest Acceptable Version
1. `/` (`HomepageHeaderBar`, `LeaderboardPage`, `PortfolioTrustAuditsTable`): NYT double-ruled broadsheet masthead (`Vol. I · Live Audit Edition` + `1D/7D/30D` `SegmentedControl` + cohort excess stats) -> 4-card lead standings ribbon (top 4 Arena-eligible books, clicking focuses curve or navigates) -> 180D Arena curve + synced receipts tape -> sortable trust audits table with `SegmentedControl` cohort filter + synchronized inline dossier & methodology band.
2. `/portfolios/$portfolioId`: Editorial dossier header (serif strategy title, tabular mono Equity / Daily Move / Cash strip, model epoch receipt), crisp white chart card, and structured positions/trades ledger.
3. `/lab`: Broadsheet directory header with Track Duel summary banner (Systematic vs Frontier LLMs link strip) + clean hairline 3-column index using `InteractiveRow`-style links.
4. `/chat`: Quiet Apple-like editorial workspace with stone composer card, clean paper status bar, and reading-width conversation flow.

## Non-goals
- Backend/API/DB changes or new computed metrics on the client
- Redesigning the ~26 secondary routes beyond Phase 1 token parity
- Pushing `dc794a31` to `origin/main` without user confirmation

## Acceptance Criteria
- WHEN `/` renders, THE SYSTEM SHALL show the double-ruled NYT masthead, 4-card lead standings ribbon, live 180D Arena curve + receipts tape, sortable trust audit ledger with `SegmentedControl` cohort tabs, and methodology footer band.
- WHEN `/portfolios/$portfolioId` renders, THE SYSTEM SHALL show the serif dossier header, tabular mono metric strip, and structured positions/trades tables.
- WHEN `/lab` renders, THE SYSTEM SHALL show the editorial directory header and 3 equal-height category cards with hairline-divided navigation rows.
- WHEN `/chat` renders, THE SYSTEM SHALL retain `sr-only h1`, render the composer above suggestions/history, and use calm editorial paper chrome.

## Permitted Paths
- `apps/web/src/features/leaderboard/**`
- `apps/web/src/features/portfolios/**`
- `apps/web/src/routes/lab.tsx`, `apps/web/src/routes/-lab.test.tsx`
- `apps/web/src/features/chat/**`
- `specs/editorial-design-system/PHASE2_SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/*`, `.github/workflows/*`, `packages/config/*`

## Verification Commands
- `cd .worktrees/editorial-design-system && pnpm biome check apps/web/src && pnpm --filter web typecheck && pnpm build:web`
- `cd .worktrees/editorial-design-system/apps/web && pnpm test --maxWorkers=4`
