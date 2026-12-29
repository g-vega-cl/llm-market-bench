---
tags: [ui, homepage, leaderboard, arena, motion, testing]
category: concept
---

# Homepage Live Arena

The homepage (`/`) renders an evidence-first live benchmark arena orchestrated by `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx`. It pairs a compact header stats bar, the compact `S&P 500 Benchmark` Today/Week strip (`apps/web/src/features/leaderboard/components/SpBenchmarkStrip.tsx`, computed by the `/` loader from cached SPY history plus the latest benchmark quote and rendered directly below the `vs SPY` header), a 180-day excess-vs-SPY comparison chart, a live trade receipts tape, and the trust audits table inside the light editorial paper layout (the former `SceneStage` and `CedarRidgeBackdrop` footer stage were retired in Phase 1 of `specs/editorial-design-system/SPEC.md`).

## 1. Cohorts Across the Arena Surfaces

The Arena chart, receipts tape, and trust table share one cohort gate defined in `apps/web/src/features/leaderboard/lib/arena-timeline.ts` (`isArenaEligible` and `filterArenaEligibleAudits`, aligned with `apps/engine/audit/strategy_trust.py`); the header metric-rows table instead covers the wider active non-archived traded cohort (no Arena gate):

- `live_days >= 60` (`ARENA_MIN_LIVE_DAYS`)
- `total_trades >= 10` (`ARENA_MIN_TRADES`)
- `alpaca_match_pct >= 95` (`ARENA_MIN_ALPACA_MATCH_PCT`)
- `auditor_passed !== false`
- `verdict` not in `['COLLECTING DATA', 'DECAYING']`

Archived portfolios are stripped via `isArchivedPortfolio` (`apps/web/src/features/portfolios/lib/config.ts`) and `fetchAllPortfolioOwners` (`apps/web/src/features/leaderboard/api/fetch-arena-data.ts`). The two 24/7 BTC live books (`live-btc-trader` shown as `Live BTC Auto-Go`, `live-btc-jev` as `Live BTC Jev`) align equity marks to SPY sessions in `buildExcessReturnSeries` when `isContinuousBookOwner` is true, matching the engine's forward-filled continuous-return methodology so weekend P&L counts. The receipts tape hides live-trader fills (`isLiveTraderOwner`, covering `live-spy-trader`, `live-btc-trader`, and `live-btc-jev`) by default behind a `Show live trades` / `Hide live trades` toggle; live fills always show when a live-trader portfolio is selected.

| Surface | Component | Role |
|---|---|---|
| Header bar | `apps/web/src/features/leaderboard/components/HomepageHeaderBar.tsx` | Static Best / Avg / Median excess-vs-SPY metric-rows table headed `vs SPY` across `1D` / `7D` / `30D` / `90D` / `All` for the active non-archived traded cohort (34 books incl. the two 24/7 BTC books; same cohort as the cohort dot plot; no Arena gate). No toggle, no refetch. |
| Arena chart | `apps/web/src/features/leaderboard/components/ArenaChartPanel.tsx` | `180D Top 5 Trustworthy vs SPY` curves ranked with `compareTrustMetrics` and gated by `filterArenaEligibleAudits`. |
| Receipts tape | `apps/web/src/features/leaderboard/components/ArenaReceiptsTape.tsx` | Verified fills aligned to playhead or latest session, with Base anchor links and Alpaca receipt badges. Hides live-trader fills by default behind a `Show live trades` / `Hide live trades` toggle (omitted when a live book is selected). |
| Trust table | `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.tsx` | Full ranked trust audit ledger with category and gate filters. Labels rows without owner metadata as `System` instead of slicing raw IDs. |

## 2. CSS-Pixel Chart Sizing (`useChartFrameSize`)

`apps/web/src/features/portfolios/lib/use-chart-frame-size.ts` measures the chart container via `ResizeObserver` and rounds dimensions to whole CSS pixels. `ArenaChartPanel` renders a height-matched `Skeleton` during SSR and first paint (`size.width <= 120`) before mounting the SVG, keeping axis text at real CSS pixel sizes instead of scaled `viewBox` user units.

## 3. Settled-First 180D Playback & 16s Replay

First load opens settled on today's live session (`finalIndex`) with zero mount `requestAnimationFrame` work, satisfying LCP and reduced-motion rules:

- `Replay 180D` (shown at the end of the timeline; `Play` mid-timeline; `Pause` while running) triggers one `requestAnimationFrame` clock (`SWEEP_DURATION_MS = 16_000`).
- Top-5 membership swaps trigger a 900ms hold (`SWAP_DWELL_MS = 900`) via `advancePlaybackStep`, highlighting `[IN]` / `[OUT]` curve transitions.
- Playback settles on the final session instead of looping back to session 1. Clicking a portfolio or scrubbing pauses playback immediately.

## 4. Motion Spec & Render Audit

- `MOTION.md` codifies the homepage motion contract: intensity 1 quiet for data, intensity 2 expressive only for the 16s Arena replay and footer `CedarRidgeBackdrop`, `transform`/`opacity`/`clip-path` only, and `prefers-reduced-motion` parity for every animation.
- `scripts/render-audit.mjs` drives system Chromium over raw CDP (zero npm deps) across `[320, 360, 390, 768, 1280]` viewports to catch layout defects jsdom misses: horizontal overflow, minimum axis label font size (`>= 10px`), and right-side plot gutter (`<= 24px`).

## Related

- [[entities/leaderboard]]
- [[entities/strategy-trust]]
- [[entities/performance-chart]]
- [[concepts/living-scene-backdrops]]
- [[concepts/core-web-vitals]]
- [[concepts/cumulative-layout-shift]]
