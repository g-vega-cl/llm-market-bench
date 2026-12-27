import { render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { LiveTraderLedgerPageResult } from '../api/fetch-live-trader-ledger';
import type { HomePageData } from './HomePage';
import { HomePage } from './HomePage';

vi.mock('@tanstack/react-router', () => ({
    Link: ({ children, to }: { children: React.ReactNode; to: string }) => (
        <a href={to}>{children}</a>
    ),
}));

const baseData: HomePageData = {
    feeling: {
        sentiment: 'BULLISH',
        summary: 'The market is experiencing positive momentum due to strong tech earnings.',
        sentimentLabel: 'Risk-On Rally',
        confidence: 85,
        primaryConcern: 'Inflation risks',
        secondaryConcern: 'Yield curve steepening',
        modelUsed: 'MiniMax-Text-01',
        lastAnalyzed: '14:30:00 ET',
        buyCount: 4,
        sellCount: 1,
    },
};

describe('HomePage live trader desk', () => {
    it('renders the console and ledger stack without the old desk header or removed blocks', () => {
        render(<HomePage data={baseData} />);

        expect(screen.queryByRole('heading', { name: 'Live Trader Desk' })).toBeNull();
        expect(
            screen.queryByText(
                'Autonomous SPY and 24/7 BTC live traders with independent execution receipts.',
            ),
        ).toBeNull();
        const dashboard = screen.getByTestId('dashboard');
        const feelingBlock = within(dashboard).getByTestId('home-block-feeling');

        expect(within(feelingBlock).getByText('24/7 Autonomous SPY Trader')).toBeInTheDocument();
        expect(within(feelingBlock).queryByText('BIAS:')).toBeNull();
        expect(within(feelingBlock).queryByText('ACT:')).toBeNull();
        expect(within(feelingBlock).getByText('Risk-On Rally')).toBeInTheDocument();
        expect(
            within(feelingBlock).getByText(/positive momentum due to strong tech earnings/),
        ).toBeInTheDocument();
        expect(
            within(feelingBlock).getByText(/Grounded in 1 memory reference/i),
        ).toBeInTheDocument();
        expect(within(feelingBlock).getByText(/14:30:00 ET/)).toBeInTheDocument();
        expect(within(feelingBlock).getByText(/Model: MiniMax-Text-01/)).toBeInTheDocument();
        expect(within(feelingBlock).queryByText(/^VWAP:/)).toBeNull();
        expect(within(feelingBlock).queryByText(/^RSI:/)).toBeNull();
        expect(within(feelingBlock).queryByText(/Expand Details/i)).toBeNull();
        expect(within(feelingBlock).getAllByTestId('confidence-segment')).toHaveLength(10);

        expect(screen.queryByText('S&P 500 Benchmark')).toBeNull();
        expect(screen.queryByText('Active Agent Portfolios')).toBeNull();
        expect(screen.queryByText(/Audience Interactive Queue/i)).toBeNull();
        expect(screen.queryByTestId('home-block-portfolios')).toBeNull();
    });

    it('uses intrinsic flex-wrap layout for the stack and chart rail without breakpoint prefixes', () => {
        render(<HomePage data={baseData} />);

        const dashboard = screen.getByTestId('dashboard');
        expect(dashboard.className).toContain('flex-col');
        expect(dashboard.className).not.toMatch(/\b(sm|md|lg|xl):/);
        const layout = screen.getByTestId('live-trader-layout');
        expect(layout.className).toContain('flex-wrap');
        expect(layout.className).not.toMatch(/\b(sm|md|lg|xl):/);
    });
});

const ledger: LiveTraderLedgerPageResult = {
    asset: 'spy',
    page: 1,
    pageSize: 10,
    totalTrades: 93,
    totalPages: 10,
    filter: 'all',
    allTrades: 93,
    unavailable: false,
    trades: [
        {
            id: 'trade-1',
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
};

describe('HomePage trade ledger', () => {
    it('renders the ledger full-width below the console and forwards page changes', () => {
        const onPageChange = vi.fn();
        render(
            <HomePage
                data={{ ...baseData, ledgers: { spy: ledger } }}
                onLedgerPageChange={onPageChange}
            />,
        );

        const heading = screen.getByRole('heading', { name: 'Trade Ledger' });
        const consoleBlock = screen.getByTestId('home-block-feeling');
        const ledgerBlock = screen.getByTestId('home-block-ledger');
        expect(within(ledgerBlock).getByTestId('trade-ledger')).toBeInTheDocument();
        expect(consoleBlock.contains(ledgerBlock)).toBe(false);
        const consoleEnd = screen.getByTestId('live-agent-console');
        expect(consoleEnd.contains(heading)).toBe(false);
        expect(
            consoleEnd.compareDocumentPosition(ledgerBlock) & Node.DOCUMENT_POSITION_FOLLOWING,
        ).toBeTruthy();
        expect(screen.getByText('Showing 1–10 of 93 trades')).toBeInTheDocument();

        screen.getByRole('button', { name: 'Next' }).click();
        expect(onPageChange).toHaveBeenCalledWith(2);
    });

    it('renders the BTC ledger with the Jev agent when BTC is active', () => {
        render(
            <HomePage
                data={{
                    ...baseData,
                    activeTicker: 'BTC/USD',
                    ledgers: {
                        spy: ledger,
                        btc: {
                            ...ledger,
                            asset: 'btc',
                            totalTrades: 12,
                            totalPages: 2,
                            allTrades: 12,
                        },
                    },
                }}
            />,
        );

        expect(screen.getByText('BTC/USD · auto-go + Jev · 12 trades')).toBeInTheDocument();
        expect(screen.getByText('Agent / Time')).toBeInTheDocument();
    });

    it('forwards ledger filter changes from the compact ledger controls', () => {
        const onLedgerFilterChange = vi.fn();
        render(
            <HomePage
                data={{
                    ...baseData,
                    activeTicker: 'BTC/USD',
                    ledgers: {
                        spy: ledger,
                        btc: {
                            ...ledger,
                            asset: 'btc',
                            totalTrades: 12,
                            totalPages: 2,
                            allTrades: 12,
                        },
                    },
                }}
                onLedgerFilterChange={onLedgerFilterChange}
            />,
        );

        screen.getByRole('tab', { name: 'Jev' }).click();
        expect(onLedgerFilterChange).toHaveBeenCalledWith('Jev');
        screen.getByRole('tab', { name: 'Exits only' }).click();
        expect(onLedgerFilterChange).toHaveBeenCalledWith('exits');
    });

    it('reads preloaded ledgers for both assets without requiring a route reload', () => {
        render(
            <HomePage
                data={{
                    ...baseData,
                    ledgers: {
                        spy: ledger,
                        btc: {
                            ...ledger,
                            asset: 'btc',
                            totalTrades: 12,
                            totalPages: 2,
                            allTrades: 12,
                        },
                    },
                }}
            />,
        );
        expect(screen.getByText('SPY · auto-go · 93 trades')).toBeInTheDocument();
    });

    it('shows loading states on the console and ledger while navigating', async () => {
        render(<HomePage data={{ ...baseData, ledgers: { spy: ledger } }} isNavigating />);
        expect(await screen.findByText('Loading...')).toBeInTheDocument();
        expect(await screen.findByText('Loading trades...')).toBeInTheDocument();
        expect(screen.getByTestId('trade-ledger')).toHaveAttribute('aria-busy', 'true');
        expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();
        expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled();
    });
});
