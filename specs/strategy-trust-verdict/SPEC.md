# Phase 2: Live SPY significance, promotion verdict, and decay engine

## Objective

Evaluate every live LLM and System portfolio against SPY using forward-only live data, detect when an edge decays, verify Alpaca receipt coverage, and render a plain "Trustworthy enough to mirror?" verdict directly on `/`.

## Simplest acceptable version

Add one post-close Python module (`apps/engine/audit/strategy_trust.py`) that computes statistical significance, CUSUM decay, and receipt health from `portfolio_performance`, `trades`, `order_attestations`, and SPY `price_history`, then upserts one materialized row per portfolio into `portfolio_trust_audits`. Run it and `audit/portfolio_auditor.py` daily via `.github/workflows/post-analysis.yml`, and display the summary banner and per-row verdict in-flow on `/`.

## Non-goals

- No offline backtesting, simulated fills, or walk-forward replay.
- No circuit breakers or automatic trading halts; paper portfolios fail openly while the owner acts manually in a broker.
- No statistical calculation in the browser (`concepts/zero-frontend-compute`).
- No new GitHub Actions workflow files (piggyback on `post-analysis.yml`) and no changes to autoresearch loops.

## Acceptance criteria

- WHEN the daily post-close job runs, THE SYSTEM SHALL compute per portfolio from live data only: overlapping cumulative return vs. SPY, live trading days, last trade date, annualized IR, estimated trading days needed at current IR, CAPM alpha and beta with Newey-West HAC standard errors, moving-block bootstrap p-value, always-valid sequential p-value (mixture SPRT / e-value), cohort-wide Benjamini-Hochberg and Holm adjusted p-values (including retired cohort portfolios), CUSUM drift flag, SPY up-day vs. down-day excess return split, Alpaca 1:1 receipt match %, actual unmasked max drawdown, and latest `portfolio_auditor` pass flag.
- WHEN `strategy_trust.py` assigns a verdict, THE SYSTEM SHALL classify every portfolio deterministically as `PROMOTED`, `DECAYING`, `COLLECTING DATA`, or `NO EDGE`.
- WHEN `/` renders, THE SYSTEM SHALL open with the exact count `"X of N live strategies currently pass the mirror bar"` (showing `0` when none pass) and render each portfolio's verdict, return vs. SPY, alpha/beta, always-valid and adjusted p-values, live days vs. days needed, Alpaca receipt match %, and max drawdown in-flow inside `.voxel-trough` slots.
- WHEN `.github/workflows/post-analysis.yml` runs on a US trading day, THE SYSTEM SHALL also run `audit/portfolio_auditor.py` and persist its health flag per portfolio, logging failures loudly rather than swallowing them.
- WHEN synthetic statistical tests run, THE SYSTEM SHALL keep the false-positive rate under pure noise <= 5% under daily peeking, detect a planted positive-IR edge, and flip status to `DECAYING` after a simulated regime break.

## Permitted paths

- Engine: `apps/engine/audit/{strategy_trust.py,test_strategy_trust.py,portfolio_auditor.py}`, `apps/engine/cli/**`, `apps/engine/main.py`
- Workflow: `.github/workflows/post-analysis.yml`
- Database: one new migration in `db/migrations/` creating `portfolio_trust_audits` (with RLS and PostgREST grants) and extending the leaderboard read RPC or adding a dedicated read query, plus `packages/database/**`
- Web: `apps/web/src/routes/index.tsx`, `apps/web/src/features/leaderboard/**`, `apps/web/src/features/portfolios/pages/PortfolioDetailPage.tsx` (optional detail panel)
- Docs: `wiki/**`, `specs/strategy-trust-verdict/**`

## Forbidden red-line paths

- `apps/engine/execution/**`, `apps/engine/autoresearch/**`, `apps/engine/local_autoresearch/**`, `apps/engine/marketing/**`
- `packages/ui-design-system/**`, new `.github/workflows/*.yml` files

## Verification commands

- `cd apps/engine && ./.venv/bin/python3 -m pytest audit/test_strategy_trust.py -q`
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc`
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `cd apps/web && pnpm test --maxWorkers=4 --coverage`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`

## Rollback

Revert the branch. `/` tolerates an empty or absent `portfolio_trust_audits` payload cleanly, and the new table can be dropped without affecting any trading ledger.
