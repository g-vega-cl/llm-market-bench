# Research notes: Phase 2 (live SPY significance, promotion verdict, and decay engine)

Design and statistical reference for `apps/engine/audit/strategy_trust.py` and `portfolio_trust_audits`. Builds directly on the one-off audit documented in `wiki/concepts/portfolio-vs-spy-significance.md`.

## 1. Input data (live only, zero backtests)

- `portfolio_performance`: daily `total_equity` per `portfolio_id` for all LLM and System portfolios (excluding retired test/dummy books with 0 trades ever, while retaining retired books that traded in the cohort so survivorship bias does not corrupt multiple-testing correction).
- `price_history`: daily SPY closes on overlapping trading dates.
- `trades` and `order_attestations`: live fill count, last trade timestamp, and percentage of live trades linked 1:1 to a `FILLED` external Alpaca paper order (`kind = 'trade'`).
- `system_audits`: latest `portfolio_auditor.py` reconciliation pass status per portfolio.

## 2. Core statistical metrics per portfolio

Let $r_{p,t} = E_{p,t}/E_{p,t-1} - 1$ be the portfolio's live daily return on overlapping trading day $t \in \{1,\dots,T\}$, and $r_{\text{SPY},t}$ be SPY's daily close-to-close return.

1. **Daily active return**:
   $$d_t = r_{p,t} - r_{\text{SPY},t}$$
   Cumulative overlapping returns: $R_p = \prod (1 + r_{p,t}) - 1$, $R_{\text{SPY}} = \prod (1 + r_{\text{SPY},t}) - 1$, excess return $R_p - R_{\text{SPY}}$.

2. **Annualized Information Ratio and power estimate**:
   $$\text{IR} = \frac{\bar{d}}{s_d}\sqrt{252}$$
   Estimated live trading days needed at the observed positive IR to reach one-sided $\alpha = 0.05$ with 80% power ($z_{0.95} + z_{0.80} \approx 2.486$):
   $$T_{\text{needed}} = \left\lceil 252 \cdot \left(\frac{2.486}{\text{IR}}\right)^2 \right\rceil$$
   When $\text{IR} \le 0$, store `NULL` for `days_needed`.

3. **CAPM alpha and beta with Newey-West (HAC) standard errors**:
   OLS regression $r_{p,t} = \alpha + \beta r_{\text{SPY},t} + \varepsilon_t$ (or excess over daily risk-free rate from FRED/constant if available; document clearly). Compute Newey-West lag $L = \lfloor 4 (T/100)^{2/9} \rfloor$ HAC standard errors for both $\bar{d}$ and $\alpha$, producing one-sided $p_{\text{hac}}$ for $H_1: \bar{d} > 0$ and $p_{\alpha}$ for $H_1: \alpha > 0$.

4. **Moving-block bootstrap p-value**:
   Resample contiguous blocks of length $b = \max(5, \min(10, \lfloor T^{1/3} \rfloor))$ from centered active returns $d_t - \bar{d}$ across $B = 2000$ draws (deterministic fixed seed per date/portfolio for reproducible tests) to obtain $p_{\text{boot}}$.

5. **Always-valid sequential p-value (safe under daily peeking)**:
   Standard fixed-horizon p-values inflate false positives when checked daily. Compute a normal-mixture e-process (mSPRT) on standardized daily active returns $z_t = d_t / \hat{\sigma}_d$ (using an expanding or robust scale estimate $\hat{\sigma}_d$ computed up to $t-1$ to avoid lookahead):
   $$E_T = \frac{1}{\sqrt{1 + \tau^2 T}} \exp\left(\frac{\tau^2 \left(\sum_{t=1}^T z_t\right)^2}{2 (1 + \tau^2 T)}\right) \quad \text{when } \sum z_t > 0, \text{ else } 1$$
   with prior variance $\tau^2$ calibrated to a realistic target daily edge (for example annualized $\text{IR}_0 = 1.0 \implies \tau \approx 1/\sqrt{252}$). The always-valid p-value is:
   $$p_{\text{seq}} = \min\left(1,\; \frac{1}{\max_{1 \le k \le T} E_k}\right)$$
   By Ville's inequality, $P(\exists T: p_{\text{seq}} \le \alpha) \le \alpha$ even when inspected every trading day.

6. **Cohort multiple-testing correction**:
   Compute Benjamini-Hochberg ($q_{\text{bh}}$) and Holm-Bonferroni ($p_{\text{holm}}$) across all portfolios in the active cohort plus retired portfolios that ever traded (`total_trades > 0`), preventing survivorship bias.

7. **Regime decay detector (CUSUM on $d_t$)**:
   Track cumulative active return $S_t = \sum_{i=1}^t d_i$ and its running maximum $M_t = \max_{1 \le i \le t} S_i$. Compute the standardized drawdown of active return from its peak:
   $$D_t = \frac{M_t - S_t}{\hat{\sigma}_d \sqrt{w_t}}$$
   where $w_t$ is the trading days elapsed since peak $M_t$ (floored at 20 trading days to ignore single-week noise). Flag `is_decaying = true` when a portfolio with prior positive cumulative excess return breaches $D_t \ge 2.0$ and rolling 60-day excess return is negative.
   Also compute SPY up-day mean $d_t$ vs. SPY down-day mean $d_t$ so the UI exposes whether gains only happen on bull days.

8. **Receipt integrity and actual drawdown**:
   - `max_drawdown_pct`: peak-to-trough percentage drop of `total_equity` over live history (unmasked, no circuit breaker).
   - `alpaca_match_pct`: ratio of live trades with a `FILLED` linked `order_attestations` row (`kind = 'trade'`) over total live trades since attestation rollout.
   - `last_trade_at`, `is_stale` (no trade in 30 calendar days), `auditor_passed` (latest `portfolio_auditor` check clean).

## 3. Deterministic promotion state machine

Store thresholds as named module constants in `apps/engine/audit/strategy_trust.py` (never env vars, per `concepts/env-vars-for-secrets-only`):

- `MIN_LIVE_DAYS_FOR_VERDICT = 60`
- `MIN_LIVE_TRADES_FOR_VERDICT = 10`
- `PROMOTE_P_THRESHOLD = 0.05`
- `MIN_ALPACA_MATCH_PCT = 95.0`
- `STALE_TRADE_DAYS = 30`
- `DECAY_CUSUM_Z = 2.0`

State resolution order (explicit, total, mutually exclusive):

1. `DECAYING`: previously met positive peak excess return and `is_decaying = true` (alerts owner to review/close broker positions; paper portfolio keeps trading).
2. `COLLECTING DATA`: `live_days < MIN_LIVE_DAYS_FOR_VERDICT` or `total_trades < MIN_LIVE_TRADES_FOR_VERDICT`.
3. `PROMOTED`: not stale, `excess_return_pct > 0`, `capm_alpha > 0`, `p_seq < 0.05`, `p_holm < 0.05` (or `q_bh < 0.05`, locking one choice in code and disclosing it on the page), `alpaca_match_pct >= 95.0`, and `auditor_passed = true`.
4. `NO EDGE`: all remaining portfolios with sufficient sample size.

## 4. Schema sketch (`portfolio_trust_audits`)

One row per `portfolio_id` (upserted daily after close), plus an `as_of_date` column:

- Primary key: `portfolio_id UUID REFERENCES portfolios(id)`
- Metadata: `as_of_date DATE`, `computed_at TIMESTAMPTZ`, `verdict TEXT CHECK (verdict IN ('PROMOTED', 'DECAYING', 'COLLECTING DATA', 'NO EDGE'))`, `verdict_reason TEXT`
- Returns & sample: `live_days INT`, `days_needed INT`, `total_trades INT`, `last_trade_at TIMESTAMPTZ`, `portfolio_return_pct NUMERIC`, `spy_return_pct NUMERIC`, `excess_return_pct NUMERIC`, `max_drawdown_pct NUMERIC`
- Statistical proof: `info_ratio NUMERIC`, `capm_alpha_annualized NUMERIC`, `capm_beta NUMERIC`, `p_hac NUMERIC`, `p_boot NUMERIC`, `p_seq NUMERIC`, `q_bh NUMERIC`, `p_holm NUMERIC`, `cohort_size INT`
- Regime & decay: `is_decaying BOOLEAN`, `cusum_z NUMERIC`, `rolling_60d_excess_pct NUMERIC`, `up_day_excess_bps NUMERIC`, `down_day_excess_bps NUMERIC`
- Audit health: `alpaca_match_pct NUMERIC`, `auditor_passed BOOLEAN`, `auditor_checked_at TIMESTAMPTZ`
- RLS enabled with public `SELECT` grant to `anon`/`authenticated` and write restricted to `service_role` (matching `concepts/rls-enforcement-standard` and `concepts/supabase-grant-convention`).

## 5. Front door (`/`) presentation rules

- Follow `PRODUCT.md` and `.agents/rules/design-spec.md`: zero floating tooltips, zero modals for evidence, zero pulsing fake badges.
- Top status strip above the chart: `"X of N live strategies currently pass the mirror bar"` + `as_of_date` + link to methodology (`/how-it-works`).
- Every row on `/` surfaces its verdict badge, return vs. SPY, alpha/beta, always-valid `p_seq` and cohort-adjusted `p`, live days vs. `days_needed`, Alpaca match %, and max drawdown inside recessed `.voxel-trough` slots.
- When `portfolio_trust_audits` has no row for a portfolio (for example a brand-new book before the first post-close run), render `"Pending first post-close audit"` in-flow rather than crashing or faking zeros.
