---
tags: [entity, web, dashboard, frontend]
category: entity
---

# Web App

TanStack Start SSR dashboard in `apps/web` providing the trust-ranked Audited Strategies front door, portfolio ledgers, trade audit trails, live `SPY` tape streaming, and LLM cognitive telemetry. Styled with `@llm-market-bench/ui-design-system` (Matcha & Cedar Voxel design system).

## Primary topbar routes

The global navigation bar in `apps/web/src/routes/__root.tsx` exposes strictly 2 top-level destinations plus the auth button:

- **B** (`/`): The **Audited Strategies** leaderboard (`LeaderboardPage`), serving as the public front door (`apps/web/src/routes/index.tsx`). Leads with `HomepageHeaderBar` (static `vs SPY` metric-rows table: Best/Avg/Median excess over `1D/7D/30D/90D/All` for the 32-book active non-archived traded cohort (same as the cohort dot plot)), the 2-sided SPY Arena (`ArenaChartPanel` + `ArenaReceiptsTape`, 180D settled-first playback against `SPY`), and `PortfolioTrustAuditsTable` across `All`, `LLMs`, and `System` cohorts (`user_bot` excluded), with `SceneStage variant="footer"` (`CedarRidgeBackdrop`, `SceneHudControls`, server-resolved `resolveAtmospherePhase(new Date(), 'market-et')`) anchored at the bottom. `/leaderboard`, `/portfolios`, and `/today` redirect to `/` (`apps/web/src/routes/portfolios/index.tsx` uses a 301 redirect). See [[concepts/homepage-live-arena]].
- **Lab** (`/lab`): Conical flask icon (`h-9 w-9`, `aria-label="Lab"`). Three-block experimental directory indexing Research & Prediction Engines, Cognition & Market Telemetry, and Audits, Benchmarks & Retired Archives (`/retired-agents`).

The right cluster (`ml-auto shrink-0`) holds only the square Login/Logout button (`h-9 w-9`). Consumer bot-builder routes (`/build`, `/recipes*`, `/recipes-demo`, `/how-to-start`, `/personality*`, `/prompts/$recipeId`) were removed in December 2026 (`specs/strip-bot-builder/SPEC.md`) and return 404.

## Key routes

- **Live Trader** (`/live-trader`): Hosts `HomePage` (`LiveAgentConsole`), streaming the 1-minute SPY/BTC candlestick tape via SSE (`/api/tape/stream`), live trade markers, a tabbed auto-go/Jev stance card with thought trace, and a full-width trade ledger; the former active agent portfolios block, S&P benchmark strip, and audience queue card were removed and the benchmark strip moved to the homepage (`[[entities/live-agent-trader]]`).
- **Audits** (`/audits`): Displays pre-materialized `daily_predictions` IC / Rank-IC reconciliation receipts from `ledger_reconciliation_receipts` (`[[concepts/zero-frontend-compute]]`), strictly computed offline by `apps/engine/scripts/publish_ledger_receipts.py`.
- **Portfolio Detail Pages** (`/portfolios/$portfolioId` and `/renko`): Real-time portfolio equity charts, cash, open long and `[SHORT]` positions, and trade/reasoning audit trails in Eastern Time (`ET`). On `/portfolios/$portfolioId`, model-driven portfolios show their latest `portfolio_model_epochs` row in the header subtitle — raw `model_id`, optional `provider_revision`, and start date (`since YYYY-MM-DD`; closed epochs show a start → end range).
- **Retired Agents** (`/retired-agents`): Archive listing frozen portfolios (`!p.is_active` via `ARCHIVED_PORTFOLIO_OWNER_IDS`).
- **Prompt Library** (`/prompts`, `/prompts/system/$slug`, `/prompts/trader/$track`): Public prompt catalog displaying benchmark system prompts (`packages/config/prompt-catalog.json`) and live AI trader tracks with 30-day returns (`[[entities/prompt-library]]`).
- **Autoresearch Arena** (`/autoresearch`, `/autoresearch-backtest`): Prompt evolution history, Risk-Adjusted Z-Score audit, and cognitive block selection (`[[entities/autoresearch-arena]]`, `[[concepts/risk-adjusted-z-score]]`).
- **Auto-Go Research Swarm** (`/swarm`): Public Lab view linked from `/lab` displaying all 30 isolated `cohort = 'swarm'` shadow books across URL-synced lane (`All`, `Daily Portfolios`, `Live 5m`, `Predictors`) and role (`All`, `Exploratory`, `Mirrors`) filters, with an inline inspector showing frozen mandate charters, full active prompt text and `prompt_experiments` lineage/Z-scores, predictor hit rates and Brier scores (`swarm_predictions`), recent `swarm_turns`, and isolated shadow Holm/BH trust verdicts (`apps/web/src/routes/swarm.tsx`, `apps/web/src/features/swarm/`).
- **Daily & Sector Predictions** (`/daily-predictions`, `/daily-predictions-backtest`, `/ai-predictions`): `SPY`/`TLT` directional forecasts, daily stock picks, and sector predictions (`[[entities/daily-market-predictor]]`, `[[entities/sector-predictor-arena]]`).
- **Companies, Memories, Concepts, Newsletters, Barometer** (`/companies`, `/companies/$ticker`, `/memories`, `/concepts`, `/cause-and-effect`, `/generated-newsletters`, `/market-overview`, `/barometer-audit`): Read-only research dossiers, memory chains, and market telemetry.
- **Investment Chat Gateway** (`/chat`): Gated behind Google OAuth (`beforeLoad` redirects unauthenticated visitors to `/login` with return path; server functions in `apps/web/src/features/chat/chat-server.ts` fail closed without an authenticated Supabase user). Renders client-only terminal frame inside `ClientOnly` boundary to prevent SSR hydration mismatch (`#418`).

## Private routes

- **LLM Proxy Logs** (`/llm-logs`): Owner-only viewer for the free LLM proxy audit trail (`isAllowedLlmLogsEmail` allowlist checked in component and server function, `robots: noindex, nofollow`).

## Architecture & deployment

- Built with `@tanstack/react-start` and `@tanstack/react-router` SSR, TanStack Query v5 (`isQuerySettled` gating), Tailwind CSS v4, and `@llm-market-bench/ui-design-system`.
- **Production is self-hosted Docker, not Netlify**: `docker/archive/deploy_web.sh` builds `docker/archive/Dockerfile.web` and deploys `web-app` + `web-proxy` to both the primary workstation and the MiniPC behind Cloudflare Anycast Tunnel (`[[entities/self-hosted-web-deployment]]`). `apps/web/netlify.toml` remains only for the `@netlify/vite-plugin-tanstack-start` dev plugin.
- **Idle chunk warmup & recovery**: `useIdleRouteWarmup()` pre-loads route chunks without running loaders, and `DefaultCatchBoundary` handles chunk skew (`[[concepts/chunk-reload-recovery]]`).
- **PostHog stealth proxy**: Routes analytics through same-origin `/p/*` with memory-only persistence (no browser cookies/localStorage).
- **Auth / DB client separation**: Auth clients (`apps/web/src/lib/auth.ts`, `auth-client.ts`) connect strictly to Supabase Cloud for Google OAuth; DB clients (`apps/web/src/lib/db.ts`) connect strictly to self-hosted `archive-db` PostgREST (`[[concepts/auth-db-client-separation]]`).

## Related

- [[entities/leaderboard]]
- [[entities/strategy-trust]]
- [[entities/live-agent-trader]]
- [[entities/self-hosted-web-deployment]]
- [[entities/design-system]]
- [[concepts/living-scene-backdrops]]
- [[concepts/auth-db-client-separation]]
- [[concepts/chunk-reload-recovery]]
- [[concepts/core-web-vitals]]
- [[concepts/zero-frontend-compute]]
