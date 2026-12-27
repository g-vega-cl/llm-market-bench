# Auto-Go Research Swarm (Phase 1: 18 Daily Portfolios + /swarm Lab)

## Objective
Run 18 isolated `auto-go` daily multi-stock portfolios (6 public-track mirror controls + 12 archetype-chartered exploratory books) with staggered 30-day autoresearch, weekly safety checks, an isolated shadow-trust cohort, and a public `/swarm` Lab page to discover SPY-beating prompts without touching the 32-portfolio benchmark.

## Metric
Hermetic pytest, SQL RPC tests, and Vitest prove: all 18 swarm books execute via `auto-go` (`X-Purpose: swarm-portfolio`), zero swarm rows leak into the 32-portfolio benchmark/Alpaca/broadcast/on-chain/main-trust surfaces, staggered 30-day survivor/mutate/cull + weekly safety rules work, and `/swarm` renders from `/lab` with 0 regressions in `verify.sh`.

## Prior Art (QMD)
- `wiki/concepts/auto-go-utility-llm.md`, `wiki/entities/free-llm-proxy.md` (`auto-go` failover, `X-Purpose`)
- `wiki/entities/autoresearch.md`, `wiki/concepts/multi-track-autoresearch.md` (`prompt_experiments`, Z-score)
- `wiki/entities/strategy-trust.md`, `wiki/entities/leaderboard.md` (32-portfolio cohort, Holm/BH trust)

## Invariants
- Zero swarm rows in `get_homepage_header_stats`, `get_llm_leaderboard_metrics`, `get_leaderboard_page`, `/portfolios`, Alpaca mirroring, on-chain anchoring, `trade_broadcast_outbox`, or main 32-portfolio Holm/BH trust audits.
- Swarm reads main consensus/newsletters/memories read-only and never writes to main `decisions`, `memories`, `macro_events`, `market_feeling`, or `*_predictions`.
- Mirror controls (6 slots) never cull and stay synced to their mirrored public tracks (+ 1 frozen baseline).
- Healthy exploratory prompts are never mutated mid-month; week 1 uses cadence pacing with no hard call cap.

## Simplest Acceptable Version
Add one migration (`portfolios.cohort = 'benchmark' | 'swarm'`, `swarm_slots`, `swarm_turns`, `swarm_trust_audits`, plus `cohort = 'benchmark'` filters on benchmark RPCs and broadcast trigger), add an `auto_go` tool-loop handler in `core/llm/analysis.py`, build an isolated `apps/engine/swarm/` island (roster, daily runner, staggered 30-day/weekly autoresearch, shadow trust audit) plus CLI commands, and ship `/swarm` linked from `/lab`.

## Non-goals
- Phase 2's 12 predictor/hourly-intraday swarm slots (separate follow-up spec after Phase 1 lands).
- Hard weekly `auto-go` call caps (revisit after week 1 `/llm-logs` telemetry).
- Auto-promoting `GRADUATE CANDIDATE` strategies into the Alpaca-mirrored main benchmark.
- GitHub Actions scheduled workflows (runs on local systemd timers).

## Acceptance Criteria
- WHEN `cohort = 'swarm'` portfolios trade (`skip_alpaca_mirror=True`), THE SYSTEM SHALL exclude them from `get_homepage_header_stats`, `get_llm_leaderboard_metrics`, `trade_broadcast_outbox`, `is_anchored_benchmark_owner`, Alpaca audits, and main `portfolio_trust_audits` while continuing `mtm_loop` marks.
- WHEN `main.py swarm-daily` runs after daily ingest, THE SYSTEM SHALL run all 18 `auto-go` books (`X-Purpose: swarm-portfolio`), record decisions/tool telemetry to `swarm_turns` only, and execute cash-only paper trades in each book.
- WHEN `main.py swarm-autoresearch` runs Sunday, THE SYSTEM SHALL run the weekly safety check across all 18 slots (repair/revert only if `< 2` turns, `> 40%` tool failures, or `> 8%` weekly drawdown) and run the 30-day review on the active stagger batch (freeze top ~25% positive-excess survivors, mutate middle ~50% inside each frozen charter, cull/reset bottom ~25% or 2-cycle negative-alpha books).
- WHEN `main.py swarm-trust` runs post-close, THE SYSTEM SHALL compute an isolated Holm/BH trust cohort (`swarm_trust_audits`, no Alpaca bar) flagging `60+` live days, `>= 10` trades, positive CAPM alpha, and `p_seq/q_bh <= 0.05` as `GRADUATE CANDIDATE`.
- WHEN a visitor opens `/lab` or `/swarm`, THE SYSTEM SHALL render public swarm books grouped by Mirrors vs Exploratory with archetype charter, stagger countdown, returns vs SPY, and shadow trust verdict without leaking into `/`.

## Permitted Paths
- `specs/auto-go-research-swarm/SPEC.md`, `specs/auto-go-research-swarm/RESEARCH.md`
- `db/migrations/*_auto_go_research_swarm.sql`, `db/tests/010_leaderboard_stub_schema.sql`, `db/tests/*_swarm_isolation_test.sql`, `scripts/test_leaderboard_rpc.sh`
- `apps/engine/core/llm/analysis.py`, `apps/engine/core/llm/prompt_factory.py`, `apps/engine/core/llm/analysis_pipeline/prompt_assembly.py`, `apps/engine/core/llm/handlers/auto_go.py`, `apps/engine/core/llm/handlers/test_auto_go.py`
- `apps/engine/swarm/*`, `apps/engine/cli/swarm.py`, `apps/engine/cli/parser.py`, `apps/engine/cli/router.py`, `apps/engine/core/config.py`
- `apps/engine/audit/strategy_trust.py`, `apps/engine/execution/portfolio.py`, `apps/engine/execution/mirror_alerts.py`, `apps/engine/execution/flatten.py`
- `apps/web/src/routes/lab.tsx`, `apps/web/src/routes/-lab.test.tsx`, `apps/web/src/routes/swarm.tsx`, `apps/web/src/routeTree.gen.ts`, `apps/web/src/features/swarm/*`, `apps/web/src/features/portfolios/api/fetch-portfolios.ts`, `apps/web/src/features/portfolios/api/fetch-portfolios.test.ts`, `apps/web/src/features/portfolios/api/fetch-comparison.ts`, `apps/web/src/features/portfolios/lib/config.ts`, `apps/web/src/features/portfolios/lib/config.swarm.test.ts`
- `scripts/install-fedora-agent-units.sh`, `wiki/entities/autoresearch.md`, `wiki/entities/web-app.md`, `wiki/concepts/state-machines.md`, `wiki/entities/triage-inbox.md`

## Forbidden Red-Line Paths
- `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `.github/workflows/*`, `apps/engine/agent_pre_tool_gate.py`, `.pi/extensions/finish-gate.ts`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest swarm/ core/llm/ audit/ cli/test_cli.py -q`
- `./scripts/test_leaderboard_rpc.sh`
- `cd apps/web && pnpm test src/features/swarm src/routes/-lab.test.tsx src/features/portfolios -q && pnpm --filter web typecheck && pnpm build:web`
- `./.agents/skills/verify/scripts/verify.sh`
