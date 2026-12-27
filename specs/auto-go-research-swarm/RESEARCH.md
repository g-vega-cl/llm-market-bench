# Auto-Go Research Swarm — Phase 1 Roster, Leak Audit, and Phase 2 Roadmap

## 1. Phase 1 Roster (18 Daily Multi-Stock `auto-go` Portfolios)

All swarm portfolios use `owner_id` prefix `swarm-` and `portfolios.cohort = 'swarm'` with `skip_alpaca_mirror = True`.

### A. Mirror Controls (6 slots — never culled, synced to public tracks)

| Slot `owner_id` | Mirrors Public Book | Active Track / Source | Stagger Batch |
| :--- | :--- | :--- | :--- |
| `swarm-mirror-gpt-luna` | `gpt-luna` | `track_openai` | Synced (no cull) |
| `swarm-mirror-claude-haiku` | `claude-haiku` | `track_claude` | Synced (no cull) |
| `swarm-mirror-deepseek-flash` | `deepseek-flash` | `track_claude` | Synced (no cull) |
| `swarm-mirror-gemini-flash-lite` | `gemini-flash-lite` | `track_default` | Synced (no cull) |
| `swarm-mirror-minimax-flash` | `minimax-flash` | `track_default` | Synced (no cull) |
| `swarm-mirror-baseline` | Frozen baseline | Hardcoded `CORE_ANALYSIS_SYSTEM_PROMPT` | Frozen (no cull) |

### B. Exploratory Archetypes (12 slots — 3 per Sunday stagger batch)

Each slot carries a frozen 1-sentence mandate charter that monthly autoresearch must preserve while evolving strategy rules, tool subsets, and modular prompt blocks (`apps/engine/autoresearch/prompt_blocks.py`).

| Batch | Slot `owner_id` | Archetype | Frozen Mandate Charter |
| :--- | :--- | :--- | :--- |
| 0 (Wk 1) | `swarm-exp-momentum` | Momentum Trend | Ride confirmed multi-week relative strength leaders and let winners run while cutting broken trends fast. |
| 0 (Wk 1) | `swarm-exp-mean-reversion` | Oversold Mean Reversion | Buy statistically oversold quality equities after non-structural pullbacks and exit into reversion rallies. |
| 0 (Wk 1) | `swarm-exp-pead-drift` | PEAD / Earnings Drift | Capture post-earnings continuation driven by high-SUE beats, clean accruals, and upward guidance revisions. |
| 1 (Wk 2) | `swarm-exp-macro-etf` | Macro / Rates ETF Rotation | Allocate primarily via liquid index, sector, rate, and commodity ETFs aligned with yield-curve and macro regimes. |
| 1 (Wk 2) | `swarm-exp-options-vol` | Options Vol / Skew | Anchor entries and exits on options implied-move cones, IV-vs-RV richness, and put/call skew dislocations. |
| 1 (Wk 2) | `swarm-exp-smart-money` | Insider / Congress / Whale Flow | Follow corroborated Form 4 insider clusters, 13F/13D whale filings, and STOCK Act disclosures. |
| 2 (Wk 3) | `swarm-exp-concentrated` | High-Conviction Concentrated | Hold only 2 to 3 highest-conviction asymmetric ideas at a time and stay in cash when conviction is low. |
| 2 (Wk 3) | `swarm-exp-quality-lowvol` | Low-Vol Quality Compounders | Favor durable free-cash-flow compounders with clean balance sheets and low drawdown sensitivity. |
| 2 (Wk 3) | `swarm-exp-uncrowded` | Contrarian Secondary Effects | Hunt second-order, under-the-radar beneficiaries of macro/policy shifts while avoiding crowded consensus trades. |
| 3 (Wk 4) | `swarm-exp-catalyst-swing` | Catalyst-Expiry Swing | Trade event-driven catalysts with strict 48h to 5d time stops, rotating immediately out of stagnant positions. |
| 3 (Wk 4) | `swarm-exp-sector-pairs` | Sector-Relative Rotation | Concentrate on leading GICS sectors backed by breadth/correlation strength and exit lagging sectors swiftly. |
| 3 (Wk 4) | `swarm-exp-defensive-cash` | Drawdown-First Defensive | Prioritize capital preservation, high cash buffers in hostile regimes, and asymmetric risk-reward entries. |

## 2. Public Surface Isolation & Leak Audit

Verified direct readers of `public.portfolios` and related tables that must stay isolated from `cohort = 'swarm'`:

| Surface | File / SQL Object | Isolation Mechanism |
| :--- | :--- | :--- |
| Homepage 32-portfolio stats | `get_homepage_header_stats()` (`20261226020000`) | Add `AND p.cohort = 'benchmark'` |
| Leaderboard RPC | `get_llm_leaderboard_metrics(INT)` (`20261215150000`) | Add `AND p.cohort = 'benchmark'` |
| Trade broadcasts (TG/Discord) | `enqueue_trade_broadcast()` (`20261219140000`) | Skip when `p.cohort <> 'benchmark'` |
| On-chain Base / OTS anchoring | `is_anchored_benchmark_owner()` (`20261226000000`) | Explicit allowlist already rejects `swarm-*` |
| Main Holm/BH trust cohort | `apps/engine/audit/strategy_trust.py` | Filter main cohort to `cohort = 'benchmark'` |
| Alpaca audit / mirror alerts / flatten | `alpaca_audit.py`, `mirror_alerts.py`, `flatten.py` | Skip `cohort = 'swarm'` / `swarm-*` |
| Public `/portfolios` & comparison | `fetch-portfolios.ts`, `fetch-comparison.ts` | Filter `.eq('cohort', 'benchmark')` |
| Mark-to-market equity snapshots | `apps/engine/execution/mtm_loop.py` | **Keep enabled** for swarm so daily marks populate |
| Main decisions / thoughts / predictions | `decisions`, `market_feeling`, `memories`, `*_predictions` | Swarm writes exclusively to `swarm_turns` |

## 3. DDL Migration Blueprint (Requires Explicit User Gate Before Execution)

1. `ALTER TABLE public.portfolios ADD COLUMN IF NOT EXISTS cohort TEXT NOT NULL DEFAULT 'benchmark' CHECK (cohort IN ('benchmark', 'swarm'));`
2. `CREATE INDEX IF NOT EXISTS idx_portfolios_cohort ON public.portfolios (cohort);`
3. `CREATE TABLE public.swarm_slots (...)` — slot registry, archetype, charter, stagger batch (`0..3`), lifecycle state (`active`, `frozen_survivor`, `culled`, `graduate_candidate`), epoch counter, cycle dates.
4. `CREATE TABLE public.swarm_turns (...)` — isolated per-turn log (`owner_id`, `epoch_number`, `lane`, `prompt_variant_tag`, `decisions_json`, `tool_calls_count`, `tool_failures_count`, `status`, `created_at`).
5. `CREATE TABLE public.swarm_trust_audits (...)` — isolated shadow-trust verdicts (`GRADUATE CANDIDATE` | `COLLECTING DATA` | `NO EDGE` | `DECAYING`), Holm/BH q-values, CAPM alpha, `p_seq`, `live_days`, `total_trades`.
6. Update `get_homepage_header_stats()`, `get_llm_leaderboard_metrics(INT)`, and `enqueue_trade_broadcast()` to restrict to `cohort = 'benchmark'`, with explicit `GRANT SELECT` to `anon`/`authenticated` on `swarm_slots`, `swarm_turns`, and `swarm_trust_audits` (read-only public `/swarm` Lab visibility, RLS enabled).

## 4. Phase 2 Roadmap (+12 Slots -> 30 Total)

Deferred to a follow-up spec once Phase 1 runs cleanly and week-1 `/llm-logs` telemetry is reviewed:
- 4 daily SPY predictors (macro-first, gap/technicals-first, options-flow-first, contrarian fade)
- 2 daily TLT bond predictors
- 2 daily 3-up/3-down stock pickers
- 2 weekly sector predictors
- 2 hourly (60-min) live intraday books (1 SPY, 1 BTC)
