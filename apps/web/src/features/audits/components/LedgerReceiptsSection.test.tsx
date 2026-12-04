import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { LedgerReceipt } from '../api/fetch-ledger-receipts';
import { LedgerReceiptsSection } from './LedgerReceiptsSection';

function receipt(overrides: Partial<LedgerReceipt>): LedgerReceipt {
    return {
        id: 'r1',
        dataset_source: 'live_recipe_paper',
        subject_key: 'recipe-1',
        subject_label: 'Quality Value Screener',
        oracle_engine: 'independent-python-ledger-oracle',
        date_window: '2026-11-10 09:30 ET .. 2026-11-12 12:30 ET',
        sample_size: 4,
        slippage_bps: 5,
        return_basis: 'net_equity',
        hold_handling: 'open_positions_marked_at_latest_price',
        passed: true,
        metrics: {
            engine_return_pct: 2.37,
            oracle_return_pct: 2.37,
            final_equity_drift_bps: 0.02,
        },
        audited_at: '2026-12-04T21:00:00+00:00',
        ...overrides,
    };
}

describe('LedgerReceiptsSection', () => {
    it('renders every label for a reconciliation receipt with PASS status', () => {
        render(<LedgerReceiptsSection receipts={[receipt({})]} />);

        expect(screen.getByText('Quality Value Screener')).toBeTruthy();
        expect(screen.getByText('PASS')).toBeTruthy();
        expect(screen.getByText(/live_recipe_paper/)).toBeTruthy();
        expect(screen.getByText(/independent-python-ledger-oracle/)).toBeTruthy();
        expect(screen.getByText(/N=4/)).toBeTruthy();
        expect(screen.getByText(/5 bps/)).toBeTruthy();
        expect(screen.getByText(/0\.02 bps/)).toBeTruthy();
    });

    it('marks failed checks as FAIL and shows NA for missing drift', () => {
        render(
            <LedgerReceiptsSection
                receipts={[receipt({ passed: false, metrics: { final_equity_drift_bps: null } })]}
            />,
        );

        expect(screen.getByText('FAIL')).toBeTruthy();
        expect(screen.getAllByText(/NA/).length).toBeGreaterThan(0);
    });

    it('renders IC receipts as INFO with NA for null statistics', () => {
        render(
            <LedgerReceiptsSection
                receipts={[
                    receipt({
                        dataset_source: 'daily_predictions',
                        subject_label: 'deepseek-flash on SPY',
                        passed: null,
                        slippage_bps: 0,
                        metrics: {
                            signal_ic_pearson: 0.41,
                            signal_rank_ic_spearman: null,
                            expected_return_rank_ic_spearman: 0.25,
                        },
                    }),
                ]}
            />,
        );

        expect(screen.getByText('INFO')).toBeTruthy();
        expect(screen.getByText(/IC 0\.4100/)).toBeTruthy();
        expect(screen.getByText(/Rank-IC NA/)).toBeTruthy();
    });

    it('shows an explicit empty state instead of vanishing', () => {
        render(<LedgerReceiptsSection receipts={[]} />);
        expect(screen.getByText(/No receipts published yet/)).toBeTruthy();
    });
});
