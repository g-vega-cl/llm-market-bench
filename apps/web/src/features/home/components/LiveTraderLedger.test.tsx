import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { LiveTraderLedgerPageResult } from '../api/fetch-live-trader-ledger';
import { LiveTraderLedger } from './LiveTraderLedger';

function page(overrides: Partial<LiveTraderLedgerPageResult> = {}): LiveTraderLedgerPageResult {
    const result: LiveTraderLedgerPageResult = {
        asset: 'spy',
        page: 1,
        pageSize: 10,
        totalTrades: 2,
        totalPages: 1,
        filter: 'all',
        allTrades: overrides.totalTrades ?? 2,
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
    return { ...result, allTrades: overrides.allTrades ?? result.totalTrades };
}

describe('LiveTraderLedger', () => {
    it('renders a compact SPY table with filter chips and a selected trade rationale', () => {
        render(<LiveTraderLedger asset="SPY" ledger={page()} />);

        expect(screen.getByRole('heading', { name: 'Trade Ledger' })).toBeInTheDocument();
        expect(screen.getByText('SPY · auto-go · 2 trades')).toBeInTheDocument();
        expect(screen.getByRole('list', { name: 'SPY trade ledger' })).toBeInTheDocument();
        expect(screen.getByTestId('trade-ledger-columns')).toHaveTextContent('Agent / Time');
        expect(screen.getByTestId('trade-ledger-columns')).toHaveTextContent('Side');
        expect(screen.getByTestId('trade-ledger-columns')).toHaveTextContent('Price');
        expect(screen.getByTestId('trade-ledger-columns')).toHaveTextContent('P&L');
        expect(screen.getByRole('tablist', { name: 'Filter trades' })).toBeInTheDocument();
        expect(screen.getByRole('tab', { name: 'All (2)' })).toHaveAttribute(
            'aria-selected',
            'true',
        );
        expect(screen.getByRole('tab', { name: 'auto-go' })).toBeInTheDocument();
        expect(screen.getByRole('tab', { name: 'Exits only' })).toBeInTheDocument();
        expect(screen.queryByRole('tab', { name: 'Jev' })).toBeNull();

        const spyList = screen.getByRole('list', { name: 'SPY trade ledger' });
        expect(within(spyList).getAllByText('auto-go')).toHaveLength(2);
        const headerGrid = screen.getByTestId('trade-ledger-columns').querySelector('.grid');
        const rowGrid = spyList.querySelector('li .grid');
        expect(headerGrid?.className).toBe(rowGrid?.className);
        expect(headerGrid?.parentElement?.className).toContain('min-w-0 flex-1');
        expect(screen.getByRole('tab', { name: 'All (2)' })).toBeEnabled();
        expect(screen.getByRole('tablist', { name: 'Filter trades' })).not.toHaveAttribute(
            'aria-busy',
        );
        expect(screen.getByRole('tab', { name: 'Exits only' }).className).toContain(
            'pointer-coarse:before:-inset-y-2.5',
        );
        expect(within(spyList).getAllByRole('button')[0].className).toContain(
            'pointer-coarse:min-h-11',
        );
        expect(screen.getAllByText('Dec 22')).toHaveLength(2);
        expect(screen.getByText('3:48 PM')).toBeInTheDocument();
        expect(screen.getByText('2:48 PM')).toBeInTheDocument();
        expect(screen.getByText('+$1.78')).toBeInTheDocument();
        expect(screen.getByText('+0.12%')).toBeInTheDocument();
        expect(screen.getByText('$727.09')).toBeInTheDocument();

        const rationale = screen.getByTestId('trade-rationale');
        expect(rationale).toHaveTextContent('auto-go · SELL @ $727.09');
        expect(rationale).toHaveTextContent('Quantity 2');
        expect(rationale).toHaveTextContent('Dec 22, 2026');
        expect(rationale).toHaveTextContent('Below VWAP; liquidate into weakness.');
        expect(screen.getByText('Showing 1–2 of 2 trades')).toBeInTheDocument();
        expect(screen.queryByRole('navigation', { name: 'Trade ledger pagination' })).toBeNull();
    });

    it('switches the rationale panel when another trade row is tapped', () => {
        render(<LiveTraderLedger asset="SPY" ledger={page()} />);

        const list = screen.getByRole('list', { name: 'SPY trade ledger' });
        const rows = within(list).getAllByRole('button');
        expect(rows).toHaveLength(2);
        expect(rows[0]).toHaveAttribute('aria-pressed', 'true');
        expect(rows[1]).not.toHaveAttribute('aria-pressed');

        fireEvent.click(rows[1]);

        expect(rows[0]).not.toHaveAttribute('aria-pressed');
        expect(rows[1]).toHaveAttribute('aria-pressed', 'true');
        expect(screen.getByTestId('trade-rationale')).toHaveTextContent('auto-go · BUY @ $726.23');
        expect(screen.getByTestId('trade-rationale')).toHaveTextContent(
            'Opening under the 20% cap.',
        );
        expect(screen.queryByText('Below VWAP; liquidate into weakness.')).toBeNull();
    });

    it('scrolls the rationale panel into view when a trade row is tapped', () => {
        const scrollIntoView = vi.fn();
        const originalScrollIntoView = HTMLElement.prototype.scrollIntoView;
        HTMLElement.prototype.scrollIntoView = scrollIntoView;
        try {
            render(<LiveTraderLedger asset="SPY" ledger={page()} />);
            const list = screen.getByRole('list', { name: 'SPY trade ledger' });
            scrollIntoView.mockClear();
            fireEvent.click(within(list).getAllByRole('button')[1]);
            expect(scrollIntoView).toHaveBeenCalledWith({ block: 'nearest' });
        } finally {
            HTMLElement.prototype.scrollIntoView = originalScrollIntoView;
        }
    });

    it('renders embedded mode as a flat slot instead of a nested Card', () => {
        render(<LiveTraderLedger asset="SPY" ledger={page()} embedded />);

        const ledger = screen.getByTestId('trade-ledger');
        expect(ledger.className).toContain('bg-stone');
        expect(ledger.className).not.toContain('bg-surface');
        expect(ledger.className).not.toMatch(/(^|\s)p-4(\s|$)/);
        expect(ledger.className).toContain('border');
        expect(screen.getByRole('heading', { name: 'Trade Ledger' })).toBeInTheDocument();
        const entries = screen.getByTestId('trade-ledger-entries');
        expect(entries.className).not.toContain('min-w-[65rem]');
    });

    it('renders both BTC agent filter chips, fractional quantities, and losing P&L styling', () => {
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
        expect(screen.getByRole('tab', { name: 'All (2)' })).toBeInTheDocument();
        expect(screen.getByRole('tab', { name: 'auto-go' })).toBeInTheDocument();
        expect(screen.getByRole('tab', { name: 'Jev' })).toBeInTheDocument();
        expect(screen.getByRole('tab', { name: 'Exits only' })).toBeInTheDocument();

        const list = screen.getByRole('list', { name: 'BTC/USD trade ledger' });
        expect(within(list).getAllByText('auto-go')).toHaveLength(1);
        expect(within(list).getByText('Jev')).toBeInTheDocument();
        expect(within(list).getByText('$49,350.53')).toBeInTheDocument();
        expect(within(list).getByText('-$0.70')).toBeInTheDocument();
        expect(within(list).getByText('-0.53%')).toBeInTheDocument();
        expect(within(list).getAllByText('Dec 26')).toHaveLength(2);
        expect(within(list).getByText('11:05 AM')).toBeInTheDocument();
        expect(within(list).getByText('10:55 AM')).toBeInTheDocument();
        expect(screen.getByTestId('trade-rationale')).toHaveTextContent('Quantity 0.04080432');
        expect(screen.getByTestId('trade-rationale')).toHaveTextContent(
            'Momentum entry on BTC tape.',
        );
    });

    it('forwards filter changes and marks the active filter', () => {
        const onFilterChange = vi.fn();
        const { rerender } = render(
            <LiveTraderLedger asset="SPY" ledger={page()} onFilterChange={onFilterChange} />,
        );

        fireEvent.click(screen.getByRole('tab', { name: 'Exits only' }));
        expect(onFilterChange).toHaveBeenCalledWith('exits');

        rerender(
            <LiveTraderLedger
                asset="SPY"
                ledger={page({
                    filter: 'exits',
                    totalTrades: 1,
                    allTrades: 93,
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
                    ],
                })}
                onFilterChange={onFilterChange}
            />,
        );

        expect(screen.getByRole('tab', { name: 'All (93)' })).toBeInTheDocument();
        expect(screen.getByRole('tab', { name: 'Exits only' })).toHaveAttribute(
            'aria-selected',
            'true',
        );
        expect(screen.getByText('SPY · auto-go · 1 trade')).toBeInTheDocument();
    });

    it('shows a filter-specific empty state while keeping the filter chips available', () => {
        render(
            <LiveTraderLedger
                asset="BTC/USD"
                ledger={page({
                    asset: 'btc',
                    filter: 'Jev',
                    totalTrades: 0,
                    totalPages: 1,
                    allTrades: 28,
                    trades: [],
                })}
            />,
        );

        expect(screen.getByText('No trades match this filter.')).toBeInTheDocument();
        expect(screen.getByRole('tab', { name: 'All (28)' })).toBeInTheDocument();
        expect(screen.getByRole('tab', { name: 'Jev' })).toHaveAttribute('aria-selected', 'true');
        expect(screen.queryByTestId('trade-rationale')).toBeNull();
    });

    it('shows the full rationale in the panel without a fixed table min-width', () => {
        const longRationale =
            'SPY at $727.88 above intraday VWAP $727.60, bullish 120-minute trend, neutral RSI 51.4; constructive long with a measured entry under the 20% cap; headlines neutral.';
        render(
            <LiveTraderLedger
                asset="SPY"
                ledger={page({
                    totalTrades: 1,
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
                    ],
                })}
            />,
        );
        const list = screen.getByRole('list', { name: 'SPY trade ledger' });
        const rows = list.querySelectorAll('li');
        expect(rows).toHaveLength(1);
        for (const row of rows) {
            expect(row.className).not.toMatch(/min-w-\[/);
        }
        expect(screen.getByTestId('trade-ledger-entries').className).not.toContain('min-w-[65rem]');
        const rationale = screen.getByText(longRationale);
        expect(rationale.className).not.toContain('line-clamp-2');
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
        expect(screen.getByRole('tab', { name: 'All (93)' })).toBeDisabled();
        expect(screen.getByRole('tab', { name: 'Exits only' })).toBeDisabled();
        expect(screen.getByRole('tablist', { name: 'Filter trades' })).toHaveAttribute(
            'aria-busy',
            'true',
        );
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
        expect(screen.getByRole('tab', { name: 'All (0)' })).toBeInTheDocument();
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
        expect(screen.queryByRole('tab', { name: /All/ })).toBeNull();
    });

    it('shows a fallback rationale and a dash for missing exit P&L', () => {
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
                            realizedPnl: null,
                            realizedPnlPct: null,
                            rationale: '',
                        },
                    ],
                })}
            />,
        );
        const row = screen.getByText('$727.00').closest('li');
        expect(row).toBeDefined();
        if (row) expect(within(row).getByText('—')).toBeInTheDocument();
        expect(screen.getByTestId('trade-rationale')).toHaveTextContent(
            'No rationale recorded for this trade.',
        );
    });

    it('renders SHORT and COVER badges cleanly alongside realized P&L on COVER', () => {
        render(
            <LiveTraderLedger
                asset="BTC/USD"
                ledger={page({
                    asset: 'btc',
                    totalTrades: 2,
                    allTrades: 2,
                    trades: [
                        {
                            id: 'btc-cover',
                            executedAt: '2026-12-27T15:10:00Z',
                            side: 'COVER',
                            agent: 'Jev',
                            quantity: 0.025,
                            price: 96000,
                            realizedPnl: 99.9,
                            realizedPnlPct: 4.0,
                            rationale: 'Reclaimed VWAP; cover short.',
                        },
                        {
                            id: 'btc-short',
                            executedAt: '2026-12-27T14:30:00Z',
                            side: 'SHORT',
                            agent: 'Jev',
                            quantity: 0.025,
                            price: 100000,
                            realizedPnl: null,
                            realizedPnlPct: null,
                            rationale: 'Breakdown below EMA-20.',
                        },
                    ],
                })}
            />,
        );

        expect(screen.getByText('COVER')).toBeInTheDocument();
        expect(screen.getByText('SHORT')).toBeInTheDocument();
        expect(screen.getByText('+$99.90')).toBeInTheDocument();
    });
});
