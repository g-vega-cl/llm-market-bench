# Auto-Go Research Swarm (Phase 2: 5m Live Traders, 10 Predictors & /swarm Prompt Inspector)

## Objective
Expand the Auto-Go Research Swarm from 18 to 30 isolated `cohort='swarm'` slots by adding 2 live 5-minute intraday traders (1 SPY regular-hours, 1 BTC 24/7) and 10 predictor slots (4 daily SPY, 2 daily TLT, 2 daily 3-up/3-down pickers, 2 weekly sector pairs) with isolated paper books and full prompt/autoresearch inspection on `/swarm`.

## Metric
Hermetic pytest, Postgres 16 SQL contract tests (`./scripts/test_leaderboard_rpc.sh`), Vitest, Biome, TypeScript, Vite build, 360px/1280px visual QA, and independent cold reviewer pass with 0 `BLOCKING` findings and 0 leakage into benchmark/Alpaca/broadcast/on-chain/`/autoresearch` surfaces.

## Prior Art (QMD)
- `wiki/entities/live-agent-trader.md` (`live_trader_bars`, 5m SPY/BTC `auto-go` loop, `intraday_portfolio.py`)
- `wiki/concepts/system-portfolios.md` (open-to-close SPY/TLT/picks/sector execution, virtual `SHORT`/`COVER`)
- `wiki/entities/autoresearch.md`, `specs/auto-go-research-swarm/SPEC.md` (Phase 1 cohort/prompt isolation)

## Invariants
- All 30 slots use `cohort='swarm'`, `skip_alpaca_mirror=True`, and `reasoning_source='swarm'`.
- Zero writes to `market_feeling`, `daily_predictions`, `daily_stock_baskets`, `sector_predictions`, `decisions`, `memories`, `trade_broadcast_outbox`, or benchmark `prompt_experiments` (`CORE_ANALYSIS_SYSTEM_PROMPT`).
- Public `live-spy-trader` and `live-btc-trader` daemons and 32-portfolio benchmark RPCs stay untouched.
- Weekly safety checks never revert brand-new slots younger than 7 days (`elapsed_days < 7`).

## Simplest Acceptable Version
Add one isolated table (`public.swarm_predictions`), extend `apps/engine/swarm/` with the 12 Phase 2 slots, a 5-min `swarm-live` runner (reading `live_trader_bars` first), a `swarm-predict` / open-entry / close-settlement pipeline, 30-slot lane-aware autoresearch, local Fedora systemd units, and lane tabs plus prompt/score/prediction panels on `/swarm`.

## Non-goals
- Auto-promoting `GRADUATE CANDIDATE` swarm slots to the 32-portfolio Alpaca benchmark.
- Hard weekly `auto-go` call caps or modifying Red-Line evaluator/ratchet files.
- GitHub Actions schedules (Phase 2 runs via local Fedora systemd user units).

## Acceptance Criteria
- WHEN `db/migrations/20261228120000_auto_go_swarm_phase2.sql` is applied, THE SYSTEM SHALL create `public.swarm_predictions` with RLS, public `SELECT` grants, and valid lane/direction/status checks with zero benchmark RPC leakage.
- WHEN `main.py swarm-live` runs (`--once` or `--loop` at 300s), THE SYSTEM SHALL execute `swarm-live-spy-vwap` during regular market hours and `swarm-live-btc-momentum` 24/7 via `auto-go`, reading `live_trader_bars` first and writing only to `cohort='swarm'` portfolios and `swarm_turns`.
- WHEN `main.py swarm-predict`, `swarm-predict-entry`, and `swarm-predict-exit` run, THE SYSTEM SHALL generate isolated `auto-go` calls for all 10 predictor slots in `swarm_predictions`, enter open cash/virtual-short paper trades with zero Alpaca mirror, and settle close P&L, hit flags, and Brier scores.
- WHEN `main.py swarm-autoresearch` runs, THE SYSTEM SHALL manage all 30 slots under lane-scoped `SWARM_*` prompt names and skip weekly safety reverts on slots younger than 7 days.
- WHEN a visitor opens `/swarm`, THE SYSTEM SHALL provide URL-synced lane tabs (`All`, `Daily Portfolios`, `Live 5m`, `Predictors`) and an inline inspector showing full active prompt text, `prompt_experiments` mutation lineage/Z-scores, and predictor accuracy/Brier rows.

## Permitted Paths
- `specs/auto-go-research-swarm-p2/*`
- `db/migrations/20261228120000_auto_go_swarm_phase2.sql`, `db/tests/016_swarm_isolation_test.sql`, `scripts/test_leaderboard_rpc.sh`
- `apps/engine/swarm/*`, `apps/engine/cli/swarm.py`, `apps/engine/cli/parser.py`, `apps/engine/cli/router.py`, `apps/engine/cli/test_cli.py`
- `apps/engine/trading/intraday_portfolio.py`, `apps/engine/trading/intraday_portfolio_legs.py`, `apps/engine/trading/test_intraday_portfolio.py`
- `apps/engine/execution/attestation.py`, `apps/engine/execution/receipt_book.py`
- `apps/web/src/routes/swarm.tsx`, `apps/web/src/features/swarm/*`
- `scripts/install-fedora-agent-units.sh`, `wiki/entities/autoresearch.md`, `wiki/entities/web-app.md`, `wiki/entities/live-agent-trader.md`

## Forbidden Red-Line Paths
- `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `.github/workflows/*`, `apps/engine/agent_pre_tool_gate.py`, `.pi/extensions/finish-gate.ts`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest swarm/ trading/test_intraday_portfolio.py cli/test_cli.py -q`
- `./scripts/test_leaderboard_rpc.sh`
- `cd apps/web && pnpm exec vitest run src/features/swarm && pnpm run typecheck && pnpm run build`
- `ALLOW_REDLINE_EDIT=1 ./.agents/skills/verify/scripts/verify.sh`
