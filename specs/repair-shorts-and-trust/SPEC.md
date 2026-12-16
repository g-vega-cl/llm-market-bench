# Repair forked books, ledger shorts, and receipt truth

## Goal
Re-attribute the 2026-12-15 morning forks to their version-free slot books, keep the
`trades` ledger as the single SHORT source every valuation and auditor reads, and stop
presenting the 2026-12-14-window Alpaca match as coverage of all-time returns.
## Verified facts (live DB, 2026-12-15)
- `sys-picks-gpt-luna` dcec… = 108 trades, flat, $9,966.82. Stray `sys-picks-gpt-6-luna`
  1544… = 6 open 12/15 legs created 09:48 ET by pre-rename code.
- `sys-daily-spy-minimax-flash` (9749…) / `sys-daily-spy-close-minimax-flash` (c048…)
  missed 12/15; old-name duplicates 2593…/623d… held today's 4 trades. Orphan
  `portfolio_performance` row for deleted 74ae….
- Trust row `sys-picks-minimax-flash`: `alpaca_match_pct` 91.67% (22/24 since 12/14);
  all-time 60/120 = 50%. $604.47 of $606.23 realized P&L is pre-12/14.
- 8 negative `portfolio_positions` rows existed (gpt stray 3, sector-ls 5); `20261215180000` was applied in the DB.

## Decisions (grill 2026-12-15)
1. Merge + close the gpt stray; one book per slot. 2. Same for the two daily-SPY MiniMax books.
3. Label the receipt window and add all-time coverage. 4. No intraday metric. 5. Route A:
`trades` is the single SHORT source; every valuation/auditor reads open SHORT legs; no
negative `portfolio_positions`. 6. DB guard against versioned owner ids.
Non-goals: LLM-agent SHORT/COVER RPC, Alpaca mirror/attestation or schedule changes,
backfilling old receipts, any intraday-return column.

## Ideal end state
1. One active book per slot; no versioned model id owns a portfolio; no duplicate/orphan rows.
2. The 12/15 session and its P&L sit on the slot books; repaired `sys-picks-gpt-luna` is flat.
3. `portfolio_positions.quantity >= 0`; `mtm_loop`, `update_prices`, `pipeline/stages` and
   task marks count open SHORT trades for every active portfolio; auditors see open shorts.
4. `portfolio_trust_audits` stores windowed + all-time match; every UI surface names the window.
5. A portfolio insert with a retired model owner id is rejected by the database.

## Acceptance criteria
- WHEN `sys-picks-gpt-luna` is read, THE SYSTEM SHALL have 120 trades, no open entries, and
  `portfolio_performance` 2026-12-15 = $10,043.60.
- WHEN the daily-SPY slots are read, THE SYSTEM SHALL hold today's trades and equities
  $10,165.51 / $10,140.41; old-name duplicates and orphan 74ae… are gone.
- WHEN `portfolio_positions` is read, THE SYSTEM SHALL have no negative quantity.
- WHEN a book holds open SHORT trades, THE SYSTEM SHALL mark their P&L and fetch their quotes.
- WHEN the trust table renders, THE SYSTEM SHALL label the receipt window and show all-time
  coverage beside it.
- WHEN the weekly sector or Max Pain auditor checks a short-only book, THE SYSTEM SHALL see
  its open SHORT legs and flag it after close.
- WHEN a versioned owner id is inserted (`gpt-6-luna`, `sys-picks-gpt-6-luna`,
  `sys-daily-spy-MiniMax-M3.1-Flash`, …), THE SYSTEM SHALL raise.

## Repair prices (official 2026-12-15 close, 5 bps slip, stamp 20:57:00Z)
AVGO 356.45499, GLD 339.80, NVDA 120.26, ORCL 109.35, USO 127.46, UUP 30.255.
## Permitted paths
`specs/repair-shorts-and-trust/**`, `db/migrations/2026121520*.sql`,
`apps/engine/{execution/mtm_loop.py,execution/test_mtm_loop.py,execution/system_shorts.py,scripts/update_prices.py,pipeline/stages.py,audit/**,tests/test_portfolio_auditor.py,tests/test_versioned_owner_guard.py,tests/test_system_shorts_and_strategies.py}`,
`apps/web/src/features/leaderboard/**`, `packages/database/**`, `wiki/**`.
Forbidden: `apps/engine/execution/picks_legs.py`, Alpaca mirror/attestation, scheduler files.
## Verification
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 -q`
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `cd apps/web && pnpm test --maxWorkers=4 --run`
- `.agents/skills/verify/scripts/verify.sh`; `wiki_lint.py`
