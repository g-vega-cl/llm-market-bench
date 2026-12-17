> **Status: SUPERSEDED** — historical contract; see newer specs and `wiki/` for current behavior.

# Homepage Live Top-5 Trustworthy Arena

## Objective
Replace the stacked homepage (`/`) with a Matcha & Cedar Voxel two-sided quant arena pairing a 90-day live Top-5 Trustworthy excess-return race vs `SPY` against a playhead-synced Trade Receipts tape, above a dense Portfolio Trust Audits table covering all 43 portfolios.

## Simplest Acceptable Version
1. Add `public.portfolio_trust_audit_history` and extend `apps/engine/audit/strategy_trust.py` to record daily point-in-time trust ranks (matching `20261212003000_leaderboard_sort_trust.sql`) plus a `--backfill-days 90` CLI mode with zero lookahead.
2. Fetch 90D trust history, active excess-return curves vs `SPY`, and trimmed trade receipts (only for portfolios entering the 90D Top-5 union, with `decisions` excerpt and `ledger_anchor_items.tx_hash`) in `apps/web/src/routes/index.tsx`.
3. Render Block 1: accurate 1-line title/subtitle (live Alpaca paper execution + Base & Bitcoin OTS anchoring), inline cohort statistical gate bar (`0/43 PROMOTED · Leader p_seq · live/needed`), 1-line Trustworthy note, left 90D excess-return vs `SPY` chart (flat `0%` baseline, dynamic Top-5 enter/exit animations, ~3.5s one-shot intro replay settling on latest, instant final frame on SSR/`prefers-reduced-motion`, click/drag scrubbing, `Replay`, `1x/2x/5x`), and right Trade Receipts tape (`Playhead | Latest`, scoped to active Top 5 at or before playhead date, click-to-filter by model, real Alpaca status/ID, BaseScan `tx` link, `/portfolios/$portfolioId` link).
4. Render Block 2: high-density Voxel `Table` of all 43 portfolios (`Live/Needed` power bar, `Excess vs SPY`, `p_seq`, `q_bh`, `Alpaca Match`, `Verdict Gate`), audit-gate + `All/LLMs/System` filters, `Trustworthy | Excess Return` sort, row navigation to `/portfolios/$portfolioId`, no manual `Plot` button.
5. Render Block 3: existing subtle `CedarRidgeBackdrop` footer `SceneStage` with Base/BTC seal status, `/audits`, `/how-it-works`, and `SceneHudControls`.

## Non-goals
- No re-theme away from Matcha & Cedar Voxel, no `__root.tsx` nav edits, no non-`SPY` benchmarks in the hero arena, no Return-mode toggle in the hero, no client-side statistical compute, and no banned UI patterns (floating tooltips, popovers, modals, accordions, raw `<button>`, viewport layout breakpoints).

## Acceptance Criteria
- WHEN `run_strategy_trust_audit` or `--backfill-days 90` runs, THE SYSTEM SHALL upsert strictly point-in-time daily rows (`<= session_date`) into `portfolio_trust_audit_history` ranked identically to `get_leaderboard_page(p_sort_by='trust')`.
- WHEN `/` renders with history data, THE SYSTEM SHALL show the cohort statistical gate bar above the fold, draw the active Top-5 Trustworthy excess-return curves vs a flat `0.00%` `SPY` line, and animate incoming/outgoing models when Top-5 membership changes across sessions.
- WHEN `/` hydrates without `prefers-reduced-motion`, THE SYSTEM SHALL play a single ~3.5s sweep from Session 1 to latest and settle on latest; SSR and reduced-motion SHALL render the final session immediately with `CLS <= 0.1`.
- WHEN the playhead moves in `Playhead` mode, THE SYSTEM SHALL display latest fills at or before that date for the active Top-5 models (never blank on quiet days, zero lookahead), each with AI reasoning, fill price, ET time, real Alpaca receipt, BaseScan `tx` link when anchored, and `/portfolios/$portfolioId` link; `Latest` pins to newest fills.
- WHEN a user filters or sorts the Portfolio Trust Audits table and clicks a row, THE SYSTEM SHALL open `/portfolios/$portfolioId`; if `portfolio_trust_audit_history` is empty, `/` SHALL degrade gracefully to current `portfolio_trust_audits` top 5.
- WHEN `design-variant-budget`, `page-surface-conventions`, `contrast-audit`, `no-native-tooltips`, and `/qa` (360px + 1280px) run, THE SYSTEM SHALL pass with zero regressions.

## Permitted Paths
- `specs/homepage-live-arena/SPEC.md`
- `db/migrations/20261214170000_portfolio_trust_audit_history.sql`
- `apps/engine/audit/strategy_trust.py`, `apps/engine/audit/test_strategy_trust.py`, `apps/engine/cli/audit.py`, `apps/engine/cli/test_cli.py`
- `packages/database/index.ts`
- `apps/web/src/routes/index.tsx`
- `apps/web/src/features/leaderboard/**`

## Verification & Deploy
- Engine: `cd apps/engine && ./.venv/bin/python3 -m pytest audit/test_strategy_trust.py cli/test_cli.py` and `ruff check`/`ruff format --check`
- Web: `pnpm biome check && pnpm --filter web typecheck && pnpm build:web && cd apps/web && pnpm test --maxWorkers=4` plus `/qa` screenshots at `360x800` and `1280x900`
- On `/ship`: apply migration, run 90D backfill, run `./docker/archive/deploy_secondary.sh cv-minipc@minipc` + `200 OK` PostgREST probe.
