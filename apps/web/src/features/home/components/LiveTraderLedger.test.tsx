import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { LiveTraderLedgerPageResult } from '../api/fetch-live-trader-ledger';
import { LiveTraderLedger } from './LiveTraderLedger';

function page(overrides: Partial<LiveTraderLedgerPageResult> = {}): LiveTraderLedgerPageResult {
    return {
        asset: 'spy',
        page: 1,
        pageSize: 10,
        totalTrades: 2,
        totalPages: 1,
        unavailable: false,
        trades: [
            {
                id: 'sell-1',
                executedAt: '2026-12-22T20:48:54.373705+00:00',
                side: 'SELL',
                agent: 'auto-go',
                quantity: 2,
                price: 727.09,
                realizedPnl: 1.78,
                realizedPnlPct: 0.12,
                rationale: 'Below VWAP; liquidate into weakness.',
            },
            {
                id: 'buy-1',
                executedAt: '2026-12-22T19:48:54+00:00',
                side: 'BUY',
                agent: 'auto-go',
                quantity: 2,
                price: 726.23,
                realizedPnl: null,
                realizedPnlPct: null,
                rationale: 'Opening under the 20% cap.',
            },
        ],
        ...overrides,
    };
}

describe('LiveTraderLedger', () => {
    it('renders the SPY ledger with stored ratios, full rationale, and no Agent column', () => {
        render(<LiveTraderLedger asset="SPY" ledger={page()} />);

        expect(screen.getByRole('heading', { name: 'Trade Ledger' })).toBeInTheDocument();
        expect(screen.getByText('SPY · auto-go · 2 trades')).toBeInTheDocument();
        expect(screen.getByRole('list', { name: 'SPY trade ledger' })).toBeInTheDocument();
        expect(screen.queryByText('Executed')).toBeNull();
        expect(screen.queryByText('Agent')).toBeNull();
        expect(screen.getAllByText('Quantity')).toHaveLength(2);
        expect(screen.getAllByText('Realized P&L')).toHaveLength(2);
        expect(screen.getAllByText('Dec 22, 2026')).toHaveLength(2);
        expect(screen.getByText('3:48:54 PM ET')).toBeInTheDocument();
        expect(screen.getByText('2:48:54 PM ET')).toBeInTheDocument();
        expect(screen.getByText('+$1.78')).toBeInTheDocument();
        expect(screen.getByText('+0.12%')).toBeInTheDocument();
        expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(1);
        expect(screen.getByText('Below VWAP; liquidate into weakness.')).toBeInTheDocument();
        expect(screen.getByText('Showing 1–2 of 2 trades')).toBeInTheDocument();
        expect(screen.queryByRole('navigation', { name: 'Trade ledger pagination' })).toBeNull();
    });

    it('renders embedded mode as a flat slot instead of a nested Card', () => {
        render(<LiveTraderLedger asset="SPY" ledger={page()} embedded />);

        const ledger = screen.getByTestId('trade-ledger');
        expect(ledger.className).toContain('bg-stone');
        expect(ledger.className).not.toContain('bg-surface');
        expect(ledger.className).not.toMatch(/(^|\s)p-4(\s|$)/);
        expect(screen.getByRole('heading', { name: 'Trade Ledger' })).toBeInTheDocument();
        const entries = screen.getByTestId('trade-ledger-entries');
        expect(entries.className).toContain('border-x-0');
        expect(entries.className).toContain('px-4');
    });

    it('renders both BTC agents, fractional quantities, and losing P&L styling', () => {
        render(
            <LiveTraderLedger
                asset="BTC/USD"
                ledger={page({
                    asset: 'btc',
                    trades: [
                        {
                            id: 'btc-auto',
                            executedAt: '2026-12-26T16:05:00+00:00',
                            side: 'BUY',
                            agent: 'auto-go',
                            quantity: 0.04080432,
                            price: 49350.525,
                            realizedPnl: null,
                            realizedPnlPct: null,
                            rationale: 'Momentum entry on BTC tape.',
                        },
                        {
                            id: 'btc-jev',
                            executedAt: '2026-12-26T15:55:00+00:00',
                            side: 'SELL',
                            agent: 'Jev',
                            quantity: 0.0002,
                            price: 49312.41,
                            realizedPnl: -0.7,
                            realizedPnlPct: -0.53,
                            rationale: 'Jev classifies momentum as weak.',
                        },
                    ],
                })}
            />,
        );

        expect(screen.getByText('BTC/USD · auto-go + Jev · 2 trades')).toBeInTheDocument();
        expect(screen.getByRole('list', { name: 'BTC/USD trade ledger' })).toBeInTheDocument();
        expect(screen.getAllByText('Agent')).toHaveLength(2);
        expect(screen.getByText('auto-go')).toBeInTheDocument();
        expect(screen.getByText('Jev')).toBeInTheDocument();
        expect(screen.getByText('0.04080432')).toBeInTheDocument();
        expect(screen.getByText('$49,350.53')).toBeInTheDocument();
        expect(screen.getByText('-$0.70')).toBeInTheDocument();
        expect(screen.getByText('-0.53%')).toBeInTheDocument();
    });

    it('clamps long rationales to two lines and never imposes a fixed table min-width', () => {
        const longRationale =
            'SPY at $727.88 above intraday VWAP $727.60, bullish 120-minute trend, neutral RSI 51.4; constructive long with a measured entry under the 20% cap; headlines neutral.';
        render(
            <LiveTraderLedger
                asset="SPY"
                ledger={page({
                    totalTrades: 2,
                    trades: [
                        {
                            id: 'long',
                            executedAt: '2026-12-22T20:48:54+00:00',
                            side: 'BUY',
                            agent: 'auto-go',
                            quantity: 2,
                            price: 727.89,
                            realizedPnl: null,
                            realizedPnlPct: null,
                            rationale: longRationale,
                        },
                        {
                            id: 'short',
                            executedAt: '2026-12-22T19:48:54+00:00',
                            side: 'BUY',
                            agent: 'auto-go',
                            quantity: 2,
                            price: 727.23,
                            realizedPnl: null,
                            realizedPnlPct: null,
                            rationale: 'Opening under the 20% cap.',
                        },
                    ],
                })}
            />,
        );
        const list = screen.getByRole('list', { name: 'SPY trade ledger' });
        const rows = list.querySelectorAll('li');
        expect(rows).toHaveLength(2);
        for (const row of rows) {
            expect(row.className).not.toMatch(/min-w-\[/);
        }
        expect(screen.getByTestId('trade-ledger-entries').className).not.toContain('min-w-[65rem]');
        const rationale = screen.getByText(longRationale);
        expect(rationale.className).toContain('line-clamp-2');
        expect(rationale.className).toContain('type-body-sm');
    });

    it('shows a loading status and disables pagination while the next page loads', () => {
        render(
            <LiveTraderLedger
                asset="SPY"
                ledger={page({ page: 1, totalTrades: 93, totalPages: 10 })}
                onPageChange={vi.fn()}
                isLoading
            />,
        );
        expect(screen.getByRole('status')).toHaveTextContent('Loading trades...');
        expect(screen.getByTestId('trade-ledger')).toHaveAttribute('aria-busy', 'true');
        expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled();
        expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();
    });

    it('paginates forward and backward with disabled edge controls', () => {
        const onPageChange = vi.fn();
        const { rerender } = render(
            <LiveTraderLedger
                asset="SPY"
                ledger={page({ page: 1, totalTrades: 93, totalPages: 10 })}
                onPageChange={onPageChange}
            />,
        );

        expect(screen.getByText('Showing 1–10 of 93 trades')).toBeInTheDocument();
        expect(screen.getByText('Page 1 of 10')).toBeInTheDocument();
        expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled();
        fireEvent.click(screen.getByRole('button', { name: 'Next' }));
        expect(onPageChange).toHaveBeenCalledWith(2);

        rerender(
            <LiveTraderLedger
                asset="SPY"
                ledger={page({ page: 5, totalTrades: 93, totalPages: 10 })}
                onPageChange={onPageChange}
            />,
        );
        expect(screen.getByText('Showing 41–50 of 93 trades')).toBeInTheDocument();
        expect(screen.getByRole('button', { name: /prev/i }).className).toContain(
            'pointer-coarse:min-h-11',
        );
        expect(screen.getByRole('button', { name: /next/i }).className).toContain(
            'pointer-coarse:min-h-11',
        );
        fireEvent.click(screen.getByRole('button', { name: /prev/i }));
        expect(onPageChange).toHaveBeenCalledWith(4);
        fireEvent.click(screen.getByRole('button', { name: /next/i }));
        expect(onPageChange).toHaveBeenCalledWith(6);

        rerender(
            <LiveTraderLedger
                asset="SPY"
                ledger={page({ page: 10, totalTrades: 93, totalPages: 10 })}
                onPageChange={onPageChange}
            />,
        );
        expect(screen.getByText('Showing 91–93 of 93 trades')).toBeInTheDocument();
        expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();
    });

    it('renders empty and unavailable states without pagination', () => {
        const { rerender } = render(
            <LiveTraderLedger asset="SPY" ledger={page({ totalTrades: 0, trades: [] })} />,
        );
        expect(screen.getByText('No executed trades for SPY yet.')).toBeInTheDocument();
        expect(screen.queryByRole('navigation', { name: 'Trade ledger pagination' })).toBeNull();

        rerender(
            <LiveTraderLedger
                asset="SPY"
                ledger={page({ totalTrades: 0, trades: [], unavailable: true })}
            />,
        );
        expect(screen.getByText('Trade ledger is unavailable right now.')).toBeInTheDocument();
        expect(screen.getByText('SPY · auto-go')).toBeInTheDocument();
        expect(screen.queryByText(/0 trades/)).toBeNull();
        expect(screen.queryByRole('button', { name: 'Next' })).toBeNull();
    });

    it('shows an em dash when a sell rationale is missing', () => {
        render(
            <LiveTraderLedger
                asset="SPY"
                ledger={page({
                    totalTrades: 1,
                    trades: [
                        {
                            id: 'no-reason',
                            executedAt: '2026-12-22T20:48:54+00:00',
                            side: 'SELL',
                            agent: 'auto-go',
                            quantity: 1,
                            price: 727,
                            realizedPnl: 2,
                            realizedPnlPct: 0.28,
                            rationale: '',
                        },
                    ],
                })}
            />,
        );
        const row = screen.getByText('+$2.00').closest('li');
        expect(row).toBeDefined();
        if (row) expect(within(row).getByText('—')).toBeInTheDocument();
    });
});
