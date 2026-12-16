import type { PortfolioTrustAudit } from '@llm-market-bench/database';
import { describe, expect, it } from 'vitest';
import { formatSignificanceLines, summarizeSignificance } from './significance-summary';

const makeAudit = (over: Partial<PortfolioTrustAudit> = {}): PortfolioTrustAudit => ({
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
    ...over,
});

function mustSignificance(
    audits: Parameters<typeof summarizeSignificance>[0],
): NonNullable<ReturnType<typeof summarizeSignificance>> {
    const summary = summarizeSignificance(audits);
    if (!summary) throw new Error('expected a significance summary');
    return summary;
}

describe('summarizeSignificance', () => {
    it('renders the current audit snapshot copy', () => {
        const summary = summarizeSignificance({ 'p-test': makeAudit() });

        expect(summary).not.toBeNull();
        expect(formatSignificanceLines(mustSignificance({ 'p-test': makeAudit() }))).toEqual({
            count: '0 of 1 pass the promotion bar',
            best: 'Best of 1: +13.6% vs SPY · β 0.00 · p-seq 0.796 · q-BH 0.584 · 42/163 sessions',
        });
    });

    it('counts verified promotions and picks the lowest peek-safe p', () => {
        const summary = mustSignificance({
            a: makeAudit({ portfolio_id: 'a', p_seq: 0.8, excess_return_pct: 20 }),
            b: makeAudit({ portfolio_id: 'b', p_seq: 0.2, excess_return_pct: 4 }),
            c: makeAudit({ portfolio_id: 'c', verdict: 'PROMOTED', p_seq: 0.01 }),
        });

        expect(summary.promotedCount).toBe(1);
        expect(summary.auditedCount).toBe(3);
        expect(formatSignificanceLines(summary).count).toBe('1 of 3 pass the promotion bar');
        expect(summary.best.pSeq).toBe(0.01);
        expect(formatSignificanceLines(summary).best).toContain('Best of 3: +13.6%');
    });

    it('breaks p_seq ties by excess, then live days, then id', () => {
        const byExcess = mustSignificance({
            a: makeAudit({ portfolio_id: 'a', p_seq: 0.5, excess_return_pct: 2 }),
            b: makeAudit({ portfolio_id: 'b', p_seq: 0.5, excess_return_pct: 5 }),
        });
        expect(byExcess.best.excessReturnPct).toBe(5);

        const byDays = mustSignificance({
            a: makeAudit({ portfolio_id: 'a', p_seq: 0.5, excess_return_pct: 5, live_days: 20 }),
            b: makeAudit({ portfolio_id: 'b', p_seq: 0.5, excess_return_pct: 5, live_days: 40 }),
        });
        expect(byDays.best.liveDays).toBe(40);

        const byId = mustSignificance({
            a: makeAudit({
                portfolio_id: 'a',
                p_seq: 0.5,
                excess_return_pct: 5,
                live_days: 40,
                capm_beta: 0.1,
            }),
            B: makeAudit({
                portfolio_id: 'B',
                p_seq: 0.5,
                excess_return_pct: 5,
                live_days: 40,
                capm_beta: 0.2,
            }),
        });
        // Code-unit order: 'B' (66) sorts before 'a' (97), independent of locale.
        expect(byId.best.beta).toBe(0.2);
    });

    it('omits the target when no horizon is projected', () => {
        const summary = mustSignificance({ p: makeAudit({ days_needed: null }) });
        expect(formatSignificanceLines(summary).best).toBe(
            'Best of 1: +13.6% vs SPY · β 0.00 · p-seq 0.796 · q-BH 0.584 · 42 sessions',
        );
    });

    it('formats negative excess, signs zero, and normalises negative zero beta', () => {
        const summary = mustSignificance({
            p: makeAudit({
                excess_return_pct: -2.44,
                capm_beta: -0.004,
                p_seq: 0,
                q_bh: 1,
                days_needed: 0,
            }),
        });
        expect(summary.best.daysNeeded).toBeNull();
        expect(formatSignificanceLines(summary).best).toBe(
            'Best of 1: -2.4% vs SPY · β 0.00 · p-seq 0.000 · q-BH 1.000 · 42 sessions',
        );

        const zero = mustSignificance({ p: makeAudit({ excess_return_pct: 0 }) });
        expect(formatSignificanceLines(zero).best.startsWith('Best of 1: +0.0% vs SPY')).toBe(true);
    });

    it('excludes non-finite cached rows and renders nothing when none survive', () => {
        const partial = {
            ...makeAudit({ portfolio_id: 'bad' }),
            p_seq: Number.NaN,
        } as PortfolioTrustAudit;
        const good = makeAudit({ portfolio_id: 'good', p_seq: 0.4 });
        const summary = summarizeSignificance({ bad: partial, good });

        expect(summary?.auditedCount).toBe(2);
        expect(summary?.best.pSeq).toBe(0.4);

        expect(summarizeSignificance({})).toBeNull();
        expect(summarizeSignificance({ bad: partial })).toBeNull();

        const withMissing = summarizeSignificance({
            missing: undefined,
            good,
        } as unknown as Parameters<typeof summarizeSignificance>[0]);
        expect(withMissing?.auditedCount).toBe(1);
        expect(withMissing?.best.pSeq).toBe(0.4);
    });
});
