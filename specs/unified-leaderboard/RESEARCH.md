# Unified Leaderboard — research & mock audit (2026-12-10)

Inputs: `unified_agent_leaderboard_portfolios.html` (53.5 KB) and its `_mobile`
sibling (38.8 KB) from the designer; live `/leaderboard` + `/portfolios` HTML;
`get_llm_leaderboard_metrics` called read-only against the primary.

## Live measurements (30-day window)

| quantity | value |
| --- | --- |
| rows | 41 — `llm` 5, `system` 25, `user_bot` 11 |
| zero-trade rows | 7 (all user bots, equity exactly 10000.00, `composite_score` 0.00) |
| top by composite | `sys-max-pain` 64.54 — 3.56%, win 73.68, P&L 358.59 |
| top by return | `sys-future-forces` 4.03% — win 50.0, **realized P&L 0.00** |
| top by P&L | `sys-sector-mean-reversion` 540.24 — 2.64% |
| disagreement case | `sys-sector-uncorr-7d` — P&L +369.47, return −0.18% |
| SSR HTML | `/leaderboard` 65 KB, `/portfolios` 261 KB (chart payload) |

Three rankings, three different winners — return earns open-position marks,
P&L only closed trades. That is why both columns belong in the row.

## Why the composite score is retired

`db/migrations/20261127120100_leaderboard_up_days_rpc.sql`:

- `:381-390` `trading_performance_score = 0.7·clamp((return+15)/30·100, 0..100) + 0.3·effective_win_rate`
  — the return term saturates: +16% and +40% score identically.
- `:129-133` `conviction_score` is the model's own mean confidence, tanh-normalised.
- `:420-432` LLM `composite = 0.5·trading + 0.3·conviction + 0.2·consistency`; system/user bot `= 0.7·trading + 0.3·consistency`.
- `:189` `realized_pnl` and win rate are windowed on `t.executed_at >= start_date`; return is measured from the window's start equity. All three row stats share one window.

30% of an LLM's rank is the LLM saying how sure it is — the claim class the
product exists to refute (`PRODUCT.md:5`).

## Designer mock — what is worth keeping

- One window control driving chart **and** table return.
- Row checkbox is the chart legend (≤5), colour chip inline; replaces both the 2-row compare panel and the "+ Add Agent" selector.
- Chart above standings, controls in the header.
- Rank badge + type badge; one table carrying rank and balances.

## Designer mock — measured violations

Structural (`.agents/rules/design-spec.md`):

| rule | measured |
| --- | --- |
| §5.1 rounded-none | 43 `rounded*` utilities, 0 `rounded-none`, 0 bevels |
| §5.2 palette | all 10 semantic colours differ (`#0F1412` vs `#141c18`, `#DFE4E0` vs `#f2ead3`, `#F59E0B` vs `#f0a830`, `#4EDEA3` vs `#68d391`, `#FFB4AB` vs `#e56b55`, `#8FD5FF` vs `#7ab89e`) + ~70 Material-3 light tokens |
| fonts | Archivo / Commissioner / Spline Sans Mono vs Space Grotesk / system-ui / JetBrains Mono |
| §4 tiers | 36/28/24/20/18/15/14/13/12/11 px at weights 500–700; `font-medium` present |
| §2.1 breakpoints | 9 `sm:`/`md:`/`lg:` utilities desktop; a second file for mobile |
| §2.4 px/min-h | `min-h-[1024px]`, `min-h-[884px]`, `min-w-[640px]`, `w-64`, `w-14`, `min-w-[260px]` |
| §6.2 blocks | 4 in `<main>` (header, chart, standings, methodology) |
| §6.3 stats/row | 9 columns; mobile card carries 4 |
| §6.1 topbar | 3 items + status + login; nav adds 2 more (`Portfolios lives in /lab`) |
| §5.3 contrast | muted `#A7ACA9` on `#262B29` = 6.24:1; rank-1 `#002114` on `#00A572` = 5.40:1 (AAA = 7) |
| §10 interaction | tooltips promised, no `mousemove`; `<th>` sort has no keyboard handler; tabs lack `aria-controls` |
| deps | Tailwind CDN + Google Fonts + Material Symbols over the network; 2 inline `style` |

Data/copy:

- Three population counts in one file: tabs 41/6/25/10, fixture 12 rows (7 system, 4 LLM, 1 bot), pagination "1–10 of 16" (desktop) and "1–6 of 12" (mobile).
- `live spy trader` typed `BOT`; the RPC returns `llm`.
- Methodology copy claims the score blends return + win rate + Up Days and omits the 30% conviction term — a false claim about shipped behaviour.
- `windowMultiplier {7D:0.28, 30D:0.62, ALL:1.35}` scales the 90d curve: at ALL, `+5.85%` return beside `$10,433.25` equity (implies +4.33%). Return and equity contradict in one row.
- `rank` is a fixture constant: sorting by return reorders rows but keeps `#1` on max-pain.
- "PAPER MARKET · DEC 10, 11:02 ET" is frozen markup.
- No state for the 7 zero-trade bots.
- Chart re-implements `PortfolioComparisonChart` and drops 12 of 16 benchmarks.

## Deletion inventory

- `apps/web/src/routes/portfolios/index.tsx` → redirect.
- `features/portfolios/pages/PortfoliosPage.tsx` (+ `PortfoliosPage.test.tsx`, `PortfoliosPageBenchmark.test.tsx`).
- `features/portfolios/components/PortfolioComparisonSelector.tsx` (+ test).
- `features/leaderboard/components/ModelComparison.tsx`, `LeaderboardPodium.tsx` (+ tests).
