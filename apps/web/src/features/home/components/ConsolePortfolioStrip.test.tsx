import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ConsolePortfolioStrip } from './ConsolePortfolioStrip';

describe('ConsolePortfolioStrip', () => {
    it('returns null when portfolio is undefined', () => {
        const { container } = render(<ConsolePortfolioStrip portfolio={undefined} />);
        expect(container.firstChild).toBeNull();
    });

    it('renders 100% cash state when no shares held', () => {
        render(
            <ConsolePortfolioStrip
                portfolio={{
                    total_equity: 10000,
                    cash_balance: 10000,
                    position_shares: 0,
                    position_cost_basis: 0,
                    position_market_value: 0,
                    unrealized_pnl: 0,
                    realized_pnl: 0,
                }}
            />,
        );

        const strip = screen.getByTestId('console-portfolio-strip');
        expect(strip).toBeInTheDocument();
        expect(strip.className).toContain('repeat(auto-fit,minmax(min(100%,7rem),1fr))');
        expect(strip.className).not.toContain('grid-flow-row-dense');
        expect(screen.getByText('Live Desk Portfolio')).toBeInTheDocument();
        expect(screen.getByText('Equity')).toBeInTheDocument();
        expect(screen.getByText('Cash')).toBeInTheDocument();
        expect(screen.getByText('Position')).toBeInTheDocument();
        expect(screen.getByText('$10,000.00')).toBeInTheDocument();
        expect(screen.getByText('0 SPY (100% Cash)')).toBeInTheDocument();
    });

    it('renders active SPY position with allocation percentage and positive PnL', () => {
        render(
            <ConsolePortfolioStrip
                portfolio={{
                    total_equity: 10100,
                    cash_balance: 8080,
                    position_shares: 4,
                    position_cost_basis: 500,
                    position_market_value: 2020,
                    unrealized_pnl: 20,
                    realized_pnl: 0,
                }}
            />,
        );

        expect(screen.getByText('$10,100.00')).toBeInTheDocument();
        expect(screen.getByText('4 SPY (20.0% alloc)')).toBeInTheDocument();
        expect(screen.getByText('+$20.00 (+1.00%)')).toBeInTheDocument();
        expect(screen.getByText('P&L')).toBeInTheDocument();
    });

    it('renders fractional BTC position and target label for BTC/USD', () => {
        render(
            <ConsolePortfolioStrip
                ticker="BTC/USD"
                label="Jev BTC Portfolio"
                portfolio={{
                    total_equity: 10040,
                    cash_balance: 8000,
                    position_shares: 0.0404,
                    position_cost_basis: 49504.95,
                    position_market_value: 2040,
                    unrealized_pnl: 40,
                    realized_pnl: 0,
                }}
            />,
        );

        expect(screen.getByText('Jev BTC Portfolio')).toBeInTheDocument();
        expect(screen.getByText('Target')).toBeInTheDocument();
        expect(screen.getByText('25% BTC cap')).toBeInTheDocument();
        expect(screen.getByText('0.0404 BTC (20.3% alloc)')).toBeInTheDocument();
    });

    it('renders open short position with signed exposure and unrealized PnL', () => {
        render(
            <ConsolePortfolioStrip
                ticker="BTC/USD"
                label="Live Desk Portfolio"
                portfolio={{
                    total_equity: 10050,
                    cash_balance: 10000,
                    position_side: 'SHORT',
                    position_shares: -0.025,
                    position_cost_basis: 100000,
                    position_market_value: 2450,
                    unrealized_pnl: 50,
                    realized_pnl: 0,
                }}
            />,
        );

        expect(screen.getByText('$10,050.00')).toBeInTheDocument();
        expect(screen.getByText('SHORT 0.025 BTC (-24.4% alloc)')).toBeInTheDocument();
        expect(screen.getByText('+$50.00 (+2.00%)')).toBeInTheDocument();
    });

    it('preserves genuine $0 cash and equity instead of substituting $10,000', () => {
        render(
            <ConsolePortfolioStrip
                portfolio={{
                    total_equity: 0,
                    cash_balance: 0,
                    position_shares: 0,
                    position_cost_basis: 0,
                    position_market_value: 0,
                    unrealized_pnl: 0,
                    realized_pnl: 0,
                }}
            />,
        );

        expect(screen.getByText('$0.00')).toBeInTheDocument();
        expect(screen.getByText('$0.00 (100.0%)')).toBeInTheDocument();
        expect(screen.queryByText('$10,000.00')).not.toBeInTheDocument();
    });
});
