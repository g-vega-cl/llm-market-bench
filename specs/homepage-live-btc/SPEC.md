# Homepage 24/7 BTC Live Books

## Objective
Include the two live 24/7 BTC portfolios on `/` (cohort dot plot, Portfolio Trust Audits table, 180D arena): `live-btc-trader` (auto-go) and `live-btc-jev` (Jev). Score them against SPY on the SPY session grid by using each book's latest equity mark at/before each SPY close, so weekend/holiday P&L counts from inception.

## Metric
Hermetic engine + web unit suites pass; after the next SPY-session trust audit `/` has 34 books with both BTC books showing live sessions, excess vs SPY and trades; typecheck, biome, build green.

## Invariants
- Non-continuous portfolios keep byte-identical `compute_active_returns` / `buildExcessReturnSeries` behavior.
- Header window anchor rule (`get_homepage_header_stats`), archived cohort, and trading code are unchanged.
- Existing 32 book rows/curves keep their numbers; only the two BTC books are added.

## Not doing
- `auto-go` research swarm books, a separate BTC benchmark section, `/live-trader` changes.

## Slices
1. Engine: flag portfolios whose trades include a `/USD` ticker as continuous (`_load_trust_inputs`); add `compute_continuous_active_returns` (first mark base, latest SPY close on/before it, latest mark at/before each later SPY close); use it in `_evaluate_single_raw` when flagged.
2. Web: `isContinuousBookOwner` reads `LIVE_BTC_*` ids from `packages/config/models.json`; `buildExcessReturnSeries(..., continuous)` aligns marks to SPY sessions identically; `buildFallbackArenaPayload` passes the flag.
3. Web labels: `getModelDisplayInfo` names them `Live BTC Auto-Go` / `Live BTC Jev` as System books.

## Permitted Paths
- `specs/homepage-live-btc/SPEC.md`
- `apps/engine/audit/strategy_trust.py`, `apps/engine/audit/test_strategy_trust.py`, `apps/engine/audit/test_strategy_trust_continuous.py`
- `apps/web/src/features/leaderboard/lib/arena-timeline.ts`, `apps/web/src/features/leaderboard/lib/arena-timeline.test.ts`
- `apps/web/src/features/leaderboard/api/fetch-arena-data.ts`
- `apps/web/src/features/portfolios/lib/config.ts`
- `apps/web/src/features/leaderboard/lib/model-helper.ts`, `apps/web/src/features/leaderboard/lib/model-helper.test.ts`

## Failing Tests First
- `test_compute_continuous_active_returns_counts_weekend_pnl_against_next_spy_session`
- `test_build_cohort_as_of_flags_usd_ticker_portfolio_as_continuous`
- `buildExcessReturnSeries` continuous-mode test in `arena-timeline.test.ts`
- `getModelDisplayInfo` BTC labels test in `model-helper.test.ts`

## Verification
- `cd apps/engine && ./.venv/bin/python3 -m pytest audit/test_strategy_trust.py -q`
- `cd apps/web && pnpm biome check <files> && pnpm run typecheck && npx vitest run <files>`
- `./.agents/skills/verify/scripts/verify.sh`
