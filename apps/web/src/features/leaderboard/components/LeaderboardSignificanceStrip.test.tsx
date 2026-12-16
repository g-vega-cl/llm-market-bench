import type { PortfolioTrustAudit } from '@llm-market-bench/database';
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { LeaderboardSignificanceStrip } from './LeaderboardSignificanceStrip';

const audit = {
    portfolio_id: 'p-test',
    as_of_date: '2026-12-12',
    computed_at: '2026-12-12T05:10:20Z',
    verdict: 'COLLECTING DATA',
    verdict_reason: '',
    live_days: 42,
    days_needed: 163,
    total_trades: 10,
    last_trade_at: null,
    portfolio_return_pct: 13.5535,
    spy_return_pct: 0,
    excess_return_pct: 13.5535,
    max_drawdown_pct: 0,
    info_ratio: 3.097,
    capm_alpha_annualized: 25.4298,
    capm_beta: -0.0022,
    p_hac: 0.054796,
    p_boot: 0.1,
    p_seq: 0.796112,
    q_bh: 0.584226,
    p_holm: 0.9,
    cohort_size: 43,
    is_decaying: false,
    cusum_z: 0,
    rolling_60d_excess_pct: 0,
    up_day_excess_bps: 0,
    down_day_excess_bps: 0,
    alpaca_match_pct: 95,
    alpaca_all_time_match_pct: 95,
    auditor_passed: true,
    auditor_checked_at: null,
} satisfies PortfolioTrustAudit;

describe('LeaderboardSignificanceStrip', () => {
    it('states the promotion count and the strongest candidate evidence', () => {
        render(<LeaderboardSignificanceStrip audits={{ 'p-test': audit }} />);

        const strip = screen.getByTestId('significance-summary');
        expect(strip.textContent).toContain('0 of 1 pass the promotion bar');
        expect(strip.textContent).toContain(
            'Best of 1: +13.6% vs SPY · β 0.00 · p-seq 0.796 · q-BH 0.584 · 42/163 sessions',
        );
    });

    it('renders nothing while no audit rows exist', () => {
        const { container } = render(<LeaderboardSignificanceStrip audits={{}} />);

        expect(screen.queryByTestId('significance-summary')).toBeNull();
        expect(container.firstChild).toBeNull();
    });
});
