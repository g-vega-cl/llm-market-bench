# Archived-Portfolio Leak — Measurement Notes (2026-12-14)

Read-only probes run from the main checkout against the live archive DB
(`ARCHIVE_DB_URL` + service role) and `https://benchify.dev/`. Scratch probe:
`.scratch/archived_leak_numbers.py` (gitignored).

## Population
- `portfolios`: 43 rows. 11 owners in `ARCHIVED_PORTFOLIO_OWNER_IDS` (models.json:35-47);
  32 active = 5 LLM (`claude-haiku-5-5`, `gpt-6-luna`, `gemini-3.5-flash-lite`, `deepseek-flash`,
  `MiniMax-M3.1-Flash`) + 25 `sys-*` + `live-spy-trader` + `lin-renko-agent-deepseek-flash`.
- `portfolio_trust_audits`: 43 rows, all `computed_at = 2026-12-14T21:53:43.26662+00:00`.
- `portfolio_trust_audit_history`: 1,773 rows across 80 sessions (2026-08-21 → 2026-12-14);
  582 rows belong to the 11 archived portfolio ids.

## History top-5 contamination
Sessions with ≥1 archived book in top 5: **61 / 80**.

| archived owner | sessions in top 5 |
|---|---|
| sys-daily-spy-close-MiniMax-M3 | 61 |
| sys-daily-spy-MiniMax-M3 | 53 |
| sys-daily-spy-deepseek-v4-flash | 45 |
| sys-daily-spy-close-deepseek-v4-flash | 25 |

2026-08-21 has only 4 rows total, all archived: `sys-daily-spy-deepseek-v4-flash` (1),
`sys-daily-spy-MiniMax-M3` (2), `sys-daily-spy-close-deepseek-v4-flash` (3),
`sys-daily-spy-close-MiniMax-M3` (4); earliest active performance is 2026-08-24, so the filtered
backfill drops that session (79 sessions / 1,191 rows expected).

## Arena eligibility (`live_days >= 60`, `total_trades >= 10`, `alpaca_match_pct >= 95`,
verdict ∉ {COLLECTING DATA, DECAYING}, `auditor_passed != false`)
9 of 43 clear the bar; 3 are archived:
`sys-daily-spy-close-deepseek-v4-flash`, `sys-daily-spy-deepseek-v4-flash`,
`sys-daily-spy-close-MiniMax-M3`. Remaining 6: `sys-sector-uncorr-7d`, `sys-sector-ls-consensus`,
`sys-sector-naive-momentum`, `sys-sector-mean-reversion`, `sys-sector-uncorr-20d`,
`sys-smid-quality-compounder`.

## Live homepage (benchify.dev, SSR + hydrated DOM)
- Trust Audits table: 43 `tbody tr`; `LLMs` tab: 15 rows = 5 `MODELS` labels + `Live Spy Trader`
  + 9 rows with 8-char UUID names (8 missing-meta archived books + `lin-renko`), e.g.
  `38f1d477 · LLM · 12 trades` (`deepseek-v4-flash`). `PortfolioTrustAuditsTable.tsx:157` passes
  `lbRow?.model_name ?? audit.portfolio_id`; the 9 UUID rows have no `lbRow`.
- Gate bar: `0/43 PROMOTED · 9/43 cleared Arena bar · Leader +16.3% · p_seq 0.787 (43/119d)`.
- Copy: `All 43 audited portfolios remain in the table below.`
- Receipts strip: `43 audited`.
- No "DeepSeek (Flash)" string exists in the live HTML; the only DeepSeek LLM row is
  `DeepSeek (flash)` (`model-helper.ts:35`).

## Archived books are frozen, not trading
All 11 archived portfolios: 0 open positions. Last trades: the three LLM books
(`deepseek-v4-flash`, `gpt-5.6-luna`, `MiniMax-M3`) — six closing fills each at
2026-12-09 17:34Z; `sys-daily-*` books 2026-11-17 19:30/20:00Z except
`sys-daily-spy-close-jev-local-autoresearched` (2026-10-26) and
`sys-daily-spy-close-jev-four-regime-champion` (2026-11-18).

## Code facts
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.tsx:139-165` enriches
  the 43 audits; `:156-163` fallback names a missing-meta row by `portfolio_id.slice(0, 8)` and
  classifies via `getModelDisplayInfo(audit.portfolio_id)` → `LLM`.
- `apps/web/src/features/leaderboard/components/ArenaChartPanel.tsx:63-108` (`summarizeSignificance`)
  and `:226` (`Object.keys(trustAudits).length`) count all 43; `:253-257` copy.
- `apps/web/src/features/leaderboard/lib/significance-summary.ts:30-73` and
  `apps/web/src/features/leaderboard/components/LeaderboardReceiptsStrip.tsx:18-36` count all
  entries handed to them.
- `apps/web/src/features/leaderboard/api/fetch-arena-data.ts:335-348,350-378,402-457` builds
  `portfolios` meta from comparison + owners of eligible ids only; `fetchTrustHistoryRows`
  (`:75-110`) filters by eligible ids.
- `apps/web/src/features/leaderboard/lib/arena-timeline.ts:102-111` `isArenaEligible` has no
  archived check (`:113-117` is `filterArenaEligibleAudits`).
- `apps/engine/audit/strategy_trust.py:511-565` `_load_trust_inputs` selects `id, owner_id` and
  only skips trade-less portfolios (`:553-554`); all 11 archived books have trades, so archived
  rows are written; `:576-593` / `:596-615` write `portfolio_trust_audits` /
  `portfolio_trust_audit_history`.
- Existing archived exclusions besides the leaderboard RPC: web `isActiveOwnerId`
  (`portfolios/lib/config.ts:87-92`; `fetch-comparison.ts:141`, `fetch-portfolios.ts:44`),
  `update_prices.py:212`, trade-broadcast migration `20261209190000:48-64`, anchor migration
  `20261214000000:240-256`.
- `/retired-agents` lists 12 rows via `!p.is_active`, including `lin-renko-agent-deepseek-flash`
  (last trade 2026-11-24T16:56:41Z) — pre-existing; it is active in the trust table.
- `apps/engine/scripts/update_prices.py:200-214` skips archived + unapproved sys-daily-spy owners.
- `apps/web/src/features/portfolios/lib/config.ts:48-92` already exposes `getArchivedOwnerIds`,
  `isArchivedPortfolio`, `isActiveOwnerId`.
