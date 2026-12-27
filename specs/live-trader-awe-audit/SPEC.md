# Live Trader Awe Audit Fixes

## Goal
Apply the quiet-intensity awe audit fixes to `/live-trader`: remove mobile ledger overflow and duplicate telemetry, strengthen stance hierarchy and portfolio grouping, clarify chart copy, and raise touch/footer readability without adding material effects or new data.

## Scope
- Web-only presentation changes in `LiveAgentConsole.tsx`, `ConsolePortfolioStrip.tsx`, `LiveTraderLedger.tsx`, `SPYCandlestickChart.tsx`, shared chrome (`__root.tsx`, `SiteFooter.tsx`, `FinancialDisclaimer.tsx`), and `SegmentedControl.tsx`.
- Ledger: replace the wide fixed-min-width table with wrapped flex rows carrying repeated field labels; keep asset scoping, pagination, and the two-line rationale preview.
- Console: remove the duplicate header telemetry trough; render HOLD at ink strength and the action value in `type-mono-lg`; keep Refresh Tape's label stable while loading; disable the streaming pulse under reduced motion; fade stance/trace data with `.tape-enter` on asset or turn change; remove footer arrows; use the serif heading and readable body size for the thought trace.
- Portfolio strip: replace dense two-column packing with an intrinsic auto-fit grid of label-over-value blocks, lowercase `25% <unit> cap`, and no `grid-flow-row-dense`.
- Chart: show `SPY 1m`/`BTC 1m` with date/time context in the HUD and rename the open-position legend to `ENTRY`.
- Touch: raise page controls, nav/footer links, and segmented controls to `pointer-coarse:min-h-11`; raise the footer disclaimer to `type-body-sm`.

## Invariants
- No API, RPC, database, migration, or engine changes.
- Every displayed number remains sourced from existing payloads.
- SPY remains the default asset; `?asset=btc`, `/chat`, `ChatInterface`, queue server functions, and the queue table stay untouched.
- Palette-only surfaces; no shadows, blur, gradients, hover lift, or viewport-breakpoint layout switches.

## Acceptance
- At 390px and 360px the page has no document-level horizontal overflow; ledger rows show date/time, side, quantity, price, realized P&L, and rationale without clipping, and pagination fits on screen.
- At 390px the asset toggle and Refresh Tape sit on one row; no `BIAS:`/`ACT:` trough remains; HOLD renders in ink and the action value uses the larger mono token.
- Portfolio metrics align consistently as label-over-value blocks without dense packing.
- The chart reads `SPY 1m`/`BTC 1m` with nearby date/time and `ENTRY` legend; coarse-pointer controls measure at least 44px; reduced motion disables pulse and fade.
- Targeted vitest, typecheck, biome, web build, `verify.sh --web`, and `wiki_lint.py` pass.
