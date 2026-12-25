import type { ArenaPortfolioMeta, PortfolioTrustAudit } from '@llm-market-bench/database';
import { fireEvent, render, screen, within } from '@testing-library/react';
import type * as React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { PortfolioTrustAuditsTable } from './PortfolioTrustAuditsTable';

const mockNavigate = vi.fn();

vi.mock('@tanstack/react-router', () => ({
    useNavigate: () => mockNavigate,
    Link: ({
        children,
        to,
        params,
        className,
    }: {
        children: React.ReactNode;
        to: string;
        params?: { portfolioId?: string };
        className?: string;
    }) => (
        <a
            href={params?.portfolioId ? to.replace('$portfolioId', params.portfolioId) : to}
            className={className}
        >
            {children}
        </a>
    ),
}));

const makeAudit = (over: Partial<PortfolioTrustAudit>): PortfolioTrustAudit => ({
    portfolio_id: 'p1',
    as_of_date: '2026-12-12',
    computed_at: '2026-12-12T21:00:00Z',
    verdict: 'COLLECTING DATA',
    verdict_reason: '',
    live_days: 42,
    days_needed: 163,
    total_trades: 28,
    last_trade_at: '2026-12-12T15:50:00Z',
    portfolio_return_pct: 15,
    spy_return_pct: 1.45,
    excess_return_pct: 13.55,
    max_drawdown_pct: 3,
    info_ratio: 1.9,
    capm_alpha_annualized: 30,
    capm_beta: 0.1,
    p_hac: 0.055,
    p_boot: 0.06,
    p_seq: 0.796,
    q_bh: 0.584,
    p_holm: 0.9,
    cohort_size: 2,
    is_decaying: false,
    cusum_z: 0,
    rolling_60d_excess_pct: 13.55,
    up_day_excess_bps: 10,
    down_day_excess_bps: 2,
    alpaca_match_pct: 74,
    alpaca_all_time_match_pct: 74,
    auditor_passed: true,
    auditor_checked_at: null,
    ...over,
});

const METAS: Record<string, ArenaPortfolioMeta> = {
    p1: {
        portfolio_id: 'p1',
        owner_id: 'google/gemini-flash-lite',
        name: 'Gemini (flash-lite)',
        entity_type: 'llm',
        category_label: 'LLM',
    },
    p2: {
        portfolio_id: 'p2',
        owner_id: 'sys-sector-uncorr-7d',
        name: 'Sys Sector Uncorr 7d',
        entity_type: 'system',
        category_label: 'System',
    },
};

function renderedRowNames(): string[] {
    return screen
        .getAllByRole('row')
        .slice(1)
        .map((row) => row.querySelector('a')?.textContent ?? '');
}

function columnHeader(label: string): HTMLElement {
    const header = screen.getByText(label).closest('th');
    if (!header) throw new Error(`No column header for ${label}`);
    return header;
}

describe('PortfolioTrustAuditsTable', () => {
    it('filters by verdict gate and category, sorts by excess return, and navigates on row click', () => {
        mockNavigate.mockClear();
        const audits = {
            p1: makeAudit({
                portfolio_id: 'p1',
                verdict: 'COLLECTING DATA',
                live_days: 42,
                days_needed: 163,
                excess_return_pct: 13.55,
                p_seq: 0.796,
            }),
            p2: makeAudit({
                portfolio_id: 'p2',
                verdict: 'NO EDGE',
                live_days: 73,
                days_needed: 210,
                excess_return_pct: 4.52,
                p_seq: 0.412,
            }),
        };

        render(
            <PortfolioTrustAuditsTable
                trustAudits={audits}
                portfoliosMeta={METAS}
                leaderboardRows={[]}
            />,
        );

        expect(screen.getByText('42 sessions')).toBeInTheDocument();
        expect(screen.queryByText('42 / 163d')).not.toBeInTheDocument();
        expect(screen.queryByText('Live / Needed')).not.toBeInTheDocument();
        expect(screen.getByText("Chance it's luck (p_seq)")).toBeInTheDocument();
        expect(screen.getByText('Adjusted chance (q_bh)')).toBeInTheDocument();
        expect(screen.getByText('Independent ledger (since Dec 14)')).toBeInTheDocument();
        expect(screen.getAllByText('74% matched')).toHaveLength(2);
        expect(screen.getAllByText('all-time 74%')).toHaveLength(2);
        expect(screen.queryByText(/Alpaca/)).not.toBeInTheDocument();
        expect(screen.getByText('+13.55%')).toBeInTheDocument();
        expect(screen.queryByRole('button', { name: 'Trustworthy' })).not.toBeInTheDocument();
        expect(screen.queryByRole('button', { name: 'Excess Return' })).not.toBeInTheDocument();

        const table = screen.getByRole('table');
        const gateSelect = screen.getByLabelText('Filter by verdict gate');
        fireEvent.change(gateSelect, { target: { value: 'NO EDGE' } });
        expect(within(table).queryByText('Gemini (flash-lite)')).not.toBeInTheDocument();
        expect(within(table).getByText('Sys Sector Uncorr 7d')).toBeInTheDocument();

        fireEvent.change(gateSelect, { target: { value: 'ALL' } });
        fireEvent.click(screen.getByRole('button', { name: 'LLMs' }));
        expect(within(table).getByText('Gemini (flash-lite)')).toBeInTheDocument();
        expect(within(table).queryByText('Sys Sector Uncorr 7d')).not.toBeInTheDocument();

        fireEvent.click(within(table).getByText('42 sessions'));
        expect(mockNavigate).toHaveBeenCalledWith({
            to: '/portfolios/$portfolioId',
            params: { portfolioId: 'p1' },
        });
    });

    it('sorts rows from column headers with aria-sort and canonical trust tiebreak', () => {
        const audits = {
            pA: makeAudit({
                portfolio_id: 'pA',
                verdict: 'PROMOTED',
                live_days: 70,
                excess_return_pct: 5,
                p_seq: 0.02,
                q_bh: 0.03,
                alpaca_match_pct: 98,
            }),
            pB: makeAudit({
                portfolio_id: 'pB',
                verdict: 'NO EDGE',
                live_days: 80,
                excess_return_pct: 12,
                p_seq: 0.4,
                q_bh: 0.5,
                alpaca_match_pct: 90,
            }),
            pC: makeAudit({
                portfolio_id: 'pC',
                verdict: 'COLLECTING DATA',
                live_days: 60,
                excess_return_pct: 5,
                p_seq: 0.7,
                q_bh: 0.6,
                alpaca_match_pct: 95,
            }),
            pD: makeAudit({
                portfolio_id: 'pD',
                verdict: 'DECAYING',
                live_days: 90,
                excess_return_pct: 20,
                p_seq: 0.5,
                q_bh: 0.8,
                alpaca_match_pct: 40,
            }),
        };
        const metas = {
            pA: { ...METAS.p1, portfolio_id: 'pA', name: 'Alpha' },
            pB: { ...METAS.p1, portfolio_id: 'pB', name: 'Beta' },
            pC: { ...METAS.p1, portfolio_id: 'pC', name: 'Gamma' },
            pD: { ...METAS.p1, portfolio_id: 'pD', name: 'Delta' },
        };

        render(
            <PortfolioTrustAuditsTable
                trustAudits={audits}
                portfoliosMeta={metas}
                leaderboardRows={[]}
            />,
        );

        // Default: canonical trust order, no header marked active.
        expect(renderedRowNames()).toEqual(['Alpha', 'Gamma', 'Beta', 'Delta']);
        expect(columnHeader('Excess vs SPY')).toHaveAttribute('aria-sort', 'none');

        // Numeric header: first click high-to-low; ties fall back to canonical trust order.
        fireEvent.click(screen.getByRole('button', { name: 'Excess vs SPY' }));
        expect(renderedRowNames()).toEqual(['Delta', 'Beta', 'Alpha', 'Gamma']);
        expect(columnHeader('Excess vs SPY')).toHaveAttribute('aria-sort', 'descending');
        expect(columnHeader('Verdict Gate')).toHaveAttribute('aria-sort', 'none');

        fireEvent.click(screen.getByRole('button', { name: 'Excess vs SPY' }));
        expect(renderedRowNames()).toEqual(['Alpha', 'Gamma', 'Beta', 'Delta']);
        expect(columnHeader('Excess vs SPY')).toHaveAttribute('aria-sort', 'ascending');

        // Verdict header: best-first ascending, then reversed.
        fireEvent.click(screen.getByRole('button', { name: 'Verdict Gate' }));
        expect(renderedRowNames()).toEqual(['Alpha', 'Gamma', 'Beta', 'Delta']);
        expect(columnHeader('Verdict Gate')).toHaveAttribute('aria-sort', 'ascending');
        expect(columnHeader('Excess vs SPY')).toHaveAttribute('aria-sort', 'none');

        fireEvent.click(screen.getByRole('button', { name: 'Verdict Gate' }));
        expect(renderedRowNames()).toEqual(['Delta', 'Beta', 'Gamma', 'Alpha']);
        expect(columnHeader('Verdict Gate')).toHaveAttribute('aria-sort', 'descending');

        // Name header: A-to-Z first.
        fireEvent.click(screen.getByRole('button', { name: 'Portfolio / Model' }));
        expect(renderedRowNames()).toEqual(['Alpha', 'Beta', 'Delta', 'Gamma']);
        expect(columnHeader('Portfolio / Model')).toHaveAttribute('aria-sort', 'ascending');

        // Remaining numeric headers sort descending first.
        fireEvent.click(screen.getByRole('button', { name: 'Live sessions' }));
        expect(renderedRowNames()).toEqual(['Delta', 'Beta', 'Alpha', 'Gamma']);

        fireEvent.click(screen.getByRole('button', { name: "Chance it's luck (p_seq)" }));
        expect(renderedRowNames()).toEqual(['Gamma', 'Delta', 'Beta', 'Alpha']);

        fireEvent.click(screen.getByRole('button', { name: 'Adjusted chance (q_bh)' }));
        expect(renderedRowNames()).toEqual(['Delta', 'Gamma', 'Beta', 'Alpha']);

        fireEvent.click(screen.getByRole('button', { name: 'Independent ledger (since Dec 14)' }));
        expect(renderedRowNames()).toEqual(['Alpha', 'Gamma', 'Beta', 'Delta']);
    });

    it('keeps an exploding days_needed projection off the page', () => {
        render(
            <PortfolioTrustAuditsTable
                trustAudits={{
                    p1: makeAudit({ portfolio_id: 'p1', days_needed: 16_000, live_days: 42 }),
                }}
                portfoliosMeta={METAS}
                leaderboardRows={[]}
            />,
        );

        expect(screen.getByText('42 sessions')).toBeInTheDocument();
        expect(screen.queryByText(/16,?000/)).not.toBeInTheDocument();
        expect(screen.queryByText(/needed/i)).not.toBeInTheDocument();
    });

    it('hides an archived owner and classes non-MODELS owners as System', () => {
        const makeMeta = (
            portfolioId: string,
            ownerId: string,
            name: string,
            entityType: 'llm' | 'system' = 'llm',
            categoryLabel: 'LLM' | 'System' = 'LLM',
        ): ArenaPortfolioMeta => ({
            portfolio_id: portfolioId,
            owner_id: ownerId,
            name,
            entity_type: entityType,
            category_label: categoryLabel,
        });

        const metas: Record<string, ArenaPortfolioMeta> = {
            pLlm: makeMeta('pLlm', 'google/gemini-flash-lite', 'Gemini (flash-lite)'),
            pSys: makeMeta(
                'pSys',
                'sys-sector-uncorr-7d',
                'Sys Sector Uncorr 7d',
                'system',
                'System',
            ),
            pArchived: makeMeta('pArchived', 'deepseek-v4-flash', 'Archived DeepSeek'),
            // Deliberately wrong meta labels: classification must come from owner_id, not meta.
            pSpy: makeMeta('pSpy', 'live-spy-trader', 'Live Spy Trader'),
            pRenko: makeMeta(
                'pRenko',
                'lin-renko-agent-deepseek-flash',
                'Lin Renko Agent Deepseek Flash',
            ),
            pLegacy: makeMeta('pLegacy', 'claude-haiku-4-5', 'Claude Haiku 4.5'),
        };
        const auditFor = (portfolioId: string) =>
            makeAudit({ portfolio_id: portfolioId, total_trades: 28 });
        const audits = {
            pLlm: auditFor('pLlm'),
            pSys: auditFor('pSys'),
            pArchived: auditFor('pArchived'),
            pSpy: auditFor('pSpy'),
            pRenko: auditFor('pRenko'),
            pLegacy: auditFor('pLegacy'),
            'a1b2c3d4-0000-4000-8000-000000000009': auditFor(
                'a1b2c3d4-0000-4000-8000-000000000009',
            ),
        };

        render(
            <PortfolioTrustAuditsTable
                trustAudits={audits}
                portfoliosMeta={metas}
                leaderboardRows={[]}
            />,
        );

        const table = screen.getByRole('table');
        // 7 audits minus 1 archived = 6 rows (incl. the no-meta row).
        expect(screen.getByRole('option', { name: 'All verdicts (6)' })).toBeInTheDocument();
        expect(within(table).queryByText('Archived DeepSeek')).not.toBeInTheDocument();
        expect(within(table).queryByText('38f1d477')).not.toBeInTheDocument();
        // No-meta row keeps its full id, never an 8-char slice, and counts as System.
        expect(within(table).getByText('a1b2c3d4-0000-4000-8000-000000000009')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('button', { name: 'LLMs' }));
        expect(within(table).getByText('Gemini (flash-lite)')).toBeInTheDocument();
        expect(within(table).queryByText('Live Spy Trader')).not.toBeInTheDocument();
        expect(within(table).queryByText('Lin Renko Agent Deepseek Flash')).not.toBeInTheDocument();
        expect(within(table).queryByText('Claude Haiku 4.5')).not.toBeInTheDocument();

        fireEvent.click(screen.getByRole('button', { name: 'System' }));
        expect(within(table).queryByText('Gemini (flash-lite)')).not.toBeInTheDocument();
        expect(within(table).getByText('Live Spy Trader')).toBeInTheDocument();
        expect(within(table).getByText('Lin Renko Agent Deepseek Flash')).toBeInTheDocument();
        expect(within(table).getByText('Claude Haiku 4.5')).toBeInTheDocument();
        expect(within(table).getAllByText('System · 28 trades').length).toBe(5);
    });

    it('uses isArenaEligible for the Arena bar count and filter', () => {
        const audits = {
            pEligible: makeAudit({
                portfolio_id: 'pEligible',
                verdict: 'NO EDGE',
                live_days: 70,
                total_trades: 15,
                alpaca_match_pct: 98,
                auditor_passed: true,
            }),
            pLowMatch: makeAudit({
                portfolio_id: 'pLowMatch',
                verdict: 'NO EDGE',
                live_days: 70,
                total_trades: 15,
                alpaca_match_pct: 80,
                auditor_passed: true,
            }),
            pCollecting: makeAudit({
                portfolio_id: 'pCollecting',
                verdict: 'COLLECTING DATA',
                live_days: 70,
                total_trades: 15,
                alpaca_match_pct: 98,
                auditor_passed: true,
            }),
        };
        const metas = {
            pEligible: {
                portfolio_id: 'pEligible',
                owner_id: 'sys-eligible',
                name: 'Eligible Bot',
                entity_type: 'system' as const,
                category_label: 'System' as const,
            },
            pLowMatch: {
                portfolio_id: 'pLowMatch',
                owner_id: 'sys-low-match',
                name: 'Low Match Bot',
                entity_type: 'system' as const,
                category_label: 'System' as const,
            },
            pCollecting: {
                portfolio_id: 'pCollecting',
                owner_id: 'sys-collecting',
                name: 'Collecting Bot',
                entity_type: 'system' as const,
                category_label: 'System' as const,
            },
        };

        render(
            <PortfolioTrustAuditsTable
                trustAudits={audits}
                portfoliosMeta={metas}
                leaderboardRows={[]}
            />,
        );

        const table = screen.getByRole('table');
        expect(screen.getByRole('option', { name: 'Arena bar (1)' })).toBeInTheDocument();
        fireEvent.change(screen.getByLabelText('Filter by verdict gate'), {
            target: { value: 'CLEARED' },
        });
        expect(within(table).getByText('Eligible Bot')).toBeInTheDocument();
        expect(within(table).queryByText('Low Match Bot')).not.toBeInTheDocument();
        expect(within(table).queryByText('Collecting Bot')).not.toBeInTheDocument();
    });

    it('renders equal-width category chips and uniform-height sort headers', () => {
        render(
            <PortfolioTrustAuditsTable
                trustAudits={{ p1: makeAudit({}) }}
                portfoliosMeta={METAS}
                leaderboardRows={[]}
            />,
        );

        const chips = ['All', 'LLMs', 'System'].map((name) => screen.getByRole('button', { name }));
        expect(chips[0].parentElement).toHaveClass('grid', 'grid-cols-3');
        for (const chip of chips) {
            expect(chip).toHaveClass('w-full', 'whitespace-nowrap');
        }

        const headers = screen
            .getAllByRole('button')
            .filter((button) => button.closest('thead') !== null);
        expect(headers).toHaveLength(7);
        for (const header of headers) {
            expect(header).toHaveClass('w-full', 'h-22');
        }
    });

    it('renders badges only for PROMOTED/DECAYING verdicts and supports Enter key row navigation', () => {
        mockNavigate.mockClear();
        const audits = {
            pPromoted: makeAudit({ portfolio_id: 'pPromoted', verdict: 'PROMOTED' }),
            pCollecting: makeAudit({ portfolio_id: 'pCollecting', verdict: 'COLLECTING DATA' }),
            pNoEdge: makeAudit({ portfolio_id: 'pNoEdge', verdict: 'NO EDGE' }),
            pDecaying: makeAudit({ portfolio_id: 'pDecaying', verdict: 'DECAYING' }),
        };
        const metas = {
            pPromoted: { ...METAS.p1, portfolio_id: 'pPromoted', name: 'Promoted Bot' },
            pCollecting: { ...METAS.p1, portfolio_id: 'pCollecting', name: 'Collecting Bot' },
            pNoEdge: { ...METAS.p1, portfolio_id: 'pNoEdge', name: 'No Edge Bot' },
            pDecaying: { ...METAS.p1, portfolio_id: 'pDecaying', name: 'Decaying Bot' },
        };

        const { container } = render(
            <PortfolioTrustAuditsTable
                trustAudits={audits}
                portfoliosMeta={metas}
                leaderboardRows={[]}
            />,
        );

        const badgeTexts = Array.from(container.querySelectorAll('[data-color-scheme]')).map(
            (el) => el.textContent,
        );
        expect(badgeTexts).toEqual(['PROMOTED', 'DECAYING']);

        const table = screen.getByRole('table');
        const row = within(table).getByText('Collecting Bot').closest('tr');
        if (!row) throw new Error('Expected row for Collecting Bot');
        fireEvent.keyDown(row, { key: 'Enter' });
        expect(mockNavigate).toHaveBeenCalledWith({
            to: '/portfolios/$portfolioId',
            params: { portfolioId: 'pCollecting' },
        });
    });

    it('syncs the cohort distribution dot plot with filters and highlights the selected table row', () => {
        const audits = {
            p1: makeAudit({
                portfolio_id: 'p1',
                verdict: 'PROMOTED',
                live_days: 80,
                total_trades: 30,
                alpaca_match_pct: 99,
                excess_return_pct: 14.2,
            }),
            p2: makeAudit({
                portfolio_id: 'p2',
                verdict: 'NO EDGE',
                live_days: 75,
                total_trades: 22,
                alpaca_match_pct: 97,
                excess_return_pct: -3.4,
            }),
        };

        render(
            <PortfolioTrustAuditsTable
                trustAudits={audits}
                portfoliosMeta={METAS}
                leaderboardRows={[]}
            />,
        );

        const table = screen.getByRole('table');
        const plot = screen.getByTestId('cohort-distribution-svg');
        // Plot sits above the table inside #trust-audits.
        expect(plot.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

        // Defaults to highest-excess portfolio (p1) and highlights its row.
        expect(screen.getByTestId('cohort-dot-readout')).toHaveTextContent('Gemini (flash-lite)');
        const p1Row = within(table).getByText('Gemini (flash-lite)').closest('tr');
        const p2Row = within(table).getByText('Sys Sector Uncorr 7d').closest('tr');
        expect(p1Row).toHaveAttribute('data-selected', 'true');
        expect(p1Row).toHaveClass('bg-parchment');
        expect(p2Row).not.toHaveAttribute('data-selected', 'true');

        // Clicking dot p2 updates readout and moves table row highlight to p2.
        fireEvent.click(screen.getByTestId('cohort-dot-p2'));
        expect(screen.getByTestId('cohort-dot-readout')).toHaveTextContent('Sys Sector Uncorr 7d');
        expect(p2Row).toHaveAttribute('data-selected', 'true');
        expect(p1Row).not.toHaveAttribute('data-selected', 'true');

        // Filtering to LLMs drops p2 and resets selection to remaining leader p1.
        fireEvent.click(screen.getByRole('button', { name: 'LLMs' }));
        expect(screen.queryByTestId('cohort-dot-p2')).not.toBeInTheDocument();
        expect(screen.getByTestId('cohort-dot-p1')).toBeInTheDocument();
        expect(screen.getByTestId('cohort-dot-readout')).toHaveTextContent('Gemini (flash-lite)');
        expect(screen.getByText('1 of 1 beating SPY')).toBeInTheDocument();

        // Empty filter hides the dot plot cleanly.
        fireEvent.change(screen.getByLabelText('Filter by verdict gate'), {
            target: { value: 'COLLECTING DATA' },
        });
        expect(screen.queryByTestId('cohort-distribution-svg')).not.toBeInTheDocument();
    });
});
