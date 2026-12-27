---
tags: [audit, statistics, trust, cusum, spy, leaderboard]
category: entity
---

# Strategy Trust & Decay Engine

The post-close statistical trust engine (`apps/engine/audit/strategy_trust.py`, CLI `python main.py audit-trust`) evaluates every live LLM and systematic portfolio against `SPY` using forward-only live returns, detects regime decay via CUSUM, checks external Alpaca receipt parity, and materializes one verdict row per portfolio in `portfolio_trust_audits` plus daily point-in-time `trust_rank` snapshots in `portfolio_trust_audit_history` (clamped to the latest `SPY` trading session `<= target_date`, with `--backfill-days N` for historical backfills).

## Statistical Pipeline

Scheduled daily inside the workflow's independent `trust-audit` job (`.github/workflows/post-analysis.yml`, split from the LLM `post-analysis` job so its timeout cannot cancel the audit), `run_strategy_trust_audit` reads `portfolio_performance` (`total_equity`), `price_history` (`SPY` closes), `trades`, `order_attestations` (`kind = 'trade'`, `status = 'FILLED'` since `ATTESTATION_INCEPTION = 2026-12-14`), and `system_audits` (`portfolio_auditor.py`). Zero-trade dummy rows and archived portfolios (`ARCHIVED_PORTFOLIO_OWNER_IDS`) are excluded from the cohort; archived `portfolio_trust_audits` rows stay frozen for auditing and their derived `portfolio_trust_audit_history` rows are purged (`20261215120000_purge_archived_trust_history.sql`) and deleted before each backfill upsert. `alpaca_match_pct` covers only that since-window; `alpaca_all_time_match_pct` (migration `20261215202000_trust_all_time_match.sql`) is the receipt share over every trade in the return's population, and every UI surface labels both windows.

For each portfolio with overlapping dates against `SPY`, active daily returns are $d_t = r_{p,t} - r_{\text{SPY},t}$. The two 24/7 BTC live books (`live-btc-trader`, `live-btc-jev`; any portfolio trading a `/USD` pair) are instead scored by `compute_continuous_active_returns` on the SPY session grid: the first equity mark is the base against the latest SPY close on/before its date, and each later SPY session uses the book's latest mark at/before that close, so weekend and holiday P&L counts in the next session's active return.

- **Annualized IR & sample power**: $\text{IR} = (\bar{d} / s_d)\sqrt{252}$ and estimated trading days needed for 80% power at $\alpha = 0.05$ ($T_{\text{needed}} = \lceil 252 \cdot (2.486 / \text{IR})^2 \rceil$ when $\text{IR} > 0.05$).
- **CAPM & Newey-West HAC**: OLS $r_p = \alpha + \beta r_{\text{SPY}} + \varepsilon$ with Newey-West HAC standard errors (`p_hac`), plus a 2,000-draw moving-block bootstrap (`p_boot`).
- **Peeking-safe sequential test (`p_seq`)**: Mixture SPRT (`MSPRT_TAU = 1 / sqrt(252)`) using an expanding prior volatility scale so inspecting the leaderboard daily caps false positives under $\alpha$.
- **Cohort multiple-testing (`q_bh`, `p_holm`)**: Benjamini-Hochberg FDR and Holm-Bonferroni corrections computed across the entire traded cohort.
- **CUSUM decay (`detect_cusum_decay`)**: Measures cumulative active-return drawdown $D_t = (M_t - S_t) / (\hat{\sigma}_d \sqrt{\max(20, t - t_{\text{peak}})})$. Flags `is_decaying = true` when prior peak excess return $\ge 1.0\%$, $D_t \ge 2.0$, and `rolling_60d_excess_pct < 0.0`.
- **Up/down regime split & drawdown**: Reports `up_day_excess_bps`, `down_day_excess_bps`, and unmasked `max_drawdown_pct`.

## Promotion Verdict State Machine

Thresholds live as named module constants in `apps/engine/audit/strategy_trust.py` (`MIN_LIVE_DAYS_FOR_VERDICT = 60`, `MIN_LIVE_TRADES_FOR_VERDICT = 10`, `PROMOTE_P_THRESHOLD = 0.05`, `MIN_ALPACA_MATCH_PCT = 95.0`, `STALE_TRADE_DAYS = 30`, `DECAY_CUSUM_Z = 2.0`):

1. **`DECAYING`**: `is_decaying` is true.
2. **`COLLECTING DATA`**: `live_days < 60` or `total_trades < 10`.
3. **`PROMOTED`**: Not stale (`last_trade_at` within 30 calendar days), `excess_return_pct > 0`, `capm_alpha_annualized > 0`, `p_seq < 0.05`, `q_bh < 0.05`, `alpaca_match_pct >= 95.0` (the since-2026-12-14 receipt window), and `auditor_passed = true`.
4. **`NO EDGE`**: Sufficient sample size, not decaying, but does not clear the promotion bars.

## Related

- [[entities/leaderboard]]
- [[concepts/portfolio-vs-spy-significance]]
- [[concepts/external-order-attestation]]
- [[entities/portfolio-auditor]]
- [[entities/database]]
