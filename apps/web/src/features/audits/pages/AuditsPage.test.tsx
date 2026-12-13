import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { PaginatedAudits } from '../api/fetch-audits';
import type { LedgerReceipt } from '../api/fetch-ledger-receipts';
import { AuditsPage } from './AuditsPage';

function renderWithQueryClient(ui: React.ReactElement) {
    const queryClient = new QueryClient({
        defaultOptions: {
            queries: {
                retry: false,
            },
        },
    });
    return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>);
}

const mockAudits: PaginatedAudits = {
    data: [],
    hasMore: false,
    nextCursor: null,
};

const mockReceipts: LedgerReceipt[] = [
    {
        id: 'r1',
        dataset_source: 'live_recipe_paper',
        subject_key: 'live-paper-v1',
        subject_label: 'live-paper-v1',
        oracle_engine: 'vectorbt',
        date_window: '2026-12-01..2026-12-04',
        sample_size: 5,
        slippage_bps: 0,
        return_basis: 'close_to_close',
        hold_handling: 'carry_forward',
        passed: true,
        metrics: { max_abs_diff: 0 },
        audited_at: '2026-12-04T00:00:00Z',
    },
];

describe('AuditsPage', () => {
    it('renders audit sections and ledger receipts when fetchReceiptsFn succeeds', async () => {
        const fetchFn = vi.fn().mockResolvedValue(mockAudits);
        const fetchReceiptsFn = vi.fn().mockResolvedValue(mockReceipts);
        const fetchSealsFn = vi.fn().mockResolvedValue([]);

        renderWithQueryClient(
            <AuditsPage
                fetchFn={fetchFn}
                fetchReceiptsFn={fetchReceiptsFn}
                fetchSealsFn={fetchSealsFn}
            />,
        );

        await waitFor(() => {
            expect(screen.getByText('Database Audits')).toBeInTheDocument();
            expect(screen.getByText('System Log Analysis')).toBeInTheDocument();
            expect(screen.getByText('Ledger & IC Receipts')).toBeInTheDocument();
            expect(
                screen.getByText('On-Chain Ledger Anchors (Base + Bitcoin OTS)'),
            ).toBeInTheDocument();
            expect(screen.getByText('live-paper-v1')).toBeInTheDocument();
        });
    });

    it('degrades gracefully when fetchReceiptsFn rejects', async () => {
        const fetchFn = vi.fn().mockResolvedValue(mockAudits);
        const fetchReceiptsFn = vi.fn().mockRejectedValue(new Error('PGRST205'));

        renderWithQueryClient(<AuditsPage fetchFn={fetchFn} fetchReceiptsFn={fetchReceiptsFn} />);

        await waitFor(() => {
            expect(screen.getByText('Database Audits')).toBeInTheDocument();
            expect(screen.getByText('System Log Analysis')).toBeInTheDocument();
            expect(screen.getByText('Ledger & IC Receipts')).toBeInTheDocument();
            expect(screen.getByText('No receipts published yet.')).toBeInTheDocument();
        });
    });
});
