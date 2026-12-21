import type { TradeWithReasoning } from '@llm-market-bench/database';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { type Position, PositionsTable } from './PositionsTable';

const mockPositions: Position[] = [
    {
        position_id: '1',
        portfolio_id: 'p1',
        owner_id: 'owner1',
        ticker: 'AAPL',
        quantity: 10,
        average_cost_basis: 150,
        current_price: 160,
        price_fetched_at: '2026-01-01',
        unrealized_pnl_usd: 100,
        unrealized_pnl_pct: 6.67,
        reasoning: 'Strong iPhone sales and services growth.',
    },
    {
        position_id: '2',
        portfolio_id: 'p1',
        owner_id: 'owner1',
        ticker: 'TSLA',
        quantity: 5,
        average_cost_basis: 700,
        current_price: 650,
        price_fetched_at: '2026-01-01',
        unrealized_pnl_usd: -250,
        unrealized_pnl_pct: -7.14,
        reasoning: 'Macro headwinds affecting EV demand.',
    },
];

// Calculate expected invested cash and percentages
const totalInvested = mockPositions.reduce(
    (sum, p) => sum + (p.quantity ?? 0) * (p.average_cost_basis ?? 0),
    0,
);

describe('PositionsTable', () => {
    it('renders all positions in the table', () => {
        render(<PositionsTable positions={mockPositions} />);
        expect(screen.getByText('AAPL')).toBeInTheDocument();
        expect(screen.getByText('TSLA')).toBeInTheDocument();
        expect(screen.getByText('10')).toBeInTheDocument();
        expect(screen.getByText('5')).toBeInTheDocument();
    });

    it('expands reasoning when a row is clicked', () => {
        render(<PositionsTable positions={mockPositions} />);
        expect(
            screen.queryByText('Strong iPhone sales and services growth.'),
        ).not.toBeInTheDocument();
        const aaplRow = screen.getByTestId('position-row-AAPL');
        fireEvent.click(aaplRow);
        expect(screen.getByText('Strong iPhone sales and services growth.')).toBeInTheDocument();
        expect(screen.getByText('Thinking Process')).toBeInTheDocument();
        fireEvent.click(aaplRow);
        expect(
            screen.queryByText('Strong iPhone sales and services growth.'),
        ).not.toBeInTheDocument();
    });

    it('shows empty state when no positions are provided', () => {
        render(<PositionsTable positions={[]} />);
        expect(screen.getByText('No active positions in this portfolio.')).toBeInTheDocument();
    });

    it('displays invested cash and portfolio percentage correctly', () => {
        render(<PositionsTable positions={mockPositions} />);
        // Invested cash values
        expect(
            screen.getByText(
                `$${(10 * 150).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`,
            ),
        ).toBeInTheDocument();
        expect(
            screen.getByText(
                `$${(5 * 700).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`,
            ),
        ).toBeInTheDocument();
        // Percentage values
        const aaplPct = `${(((10 * 150) / totalInvested) * 100).toFixed(2)}%`;
        const tslaPct = `${(((5 * 700) / totalInvested) * 100).toFixed(2)}%`;
        expect(screen.getByText(aaplPct)).toBeInTheDocument();
        expect(screen.getByText(tslaPct)).toBeInTheDocument();
    });

    it('formats currency and percentages correctly', () => {
        render(<PositionsTable positions={mockPositions} />);
        expect(screen.getByText('$150.00')).toBeInTheDocument();
        expect(screen.getByText('$160.00')).toBeInTheDocument();
        expect(screen.getByText((_, el) => el?.textContent === '+$100.00')).toBeInTheDocument();
        expect(screen.getByText((_, el) => el?.textContent === '+6.67%')).toBeInTheDocument();
        expect(screen.getByText((_, el) => el?.textContent === '-$250.00')).toBeInTheDocument();
        expect(screen.getByText((_, el) => el?.textContent === '-7.14%')).toBeInTheDocument();
    });

    it('colors the P/L columns green for gains and red for losses', () => {
        render(<PositionsTable positions={mockPositions} />);

        const gainUsd = screen
            .getByText((_, el) => el?.textContent === '+$100.00')
            .closest('td') as HTMLElement;
        const gainPct = screen
            .getByText((_, el) => el?.textContent === '+6.67%')
            .closest('td') as HTMLElement;
        const lossUsd = screen
            .getByText((_, el) => el?.textContent === '-$250.00')
            .closest('td') as HTMLElement;
        const lossPct = screen
            .getByText((_, el) => el?.textContent === '-7.14%')
            .closest('td') as HTMLElement;

        for (const cell of [gainUsd, gainPct]) {
            expect(cell.className).toContain('text-success');
            expect(cell.className).toContain('font-normal');
            expect(cell.className).not.toContain('text-voxel-ink');
            expect(cell.className).not.toContain('text-danger');
        }
        for (const cell of [lossUsd, lossPct]) {
            expect(cell.className).toContain('text-danger');
            expect(cell.className).toContain('font-normal');
            expect(cell.className).not.toContain('text-voxel-ink');
            expect(cell.className).not.toContain('text-success');
        }
    });

    it('leaves the P/L columns neutral when the value is missing', () => {
        const positionsWithUnknownPnl: Position[] = [
            {
                ...(mockPositions[0] as Position),
                unrealized_pnl_usd: null,
                unrealized_pnl_pct: null,
            },
        ];
        render(<PositionsTable positions={positionsWithUnknownPnl} />);

        const neutralCells = screen.getAllByText('—').map((el) => el.closest('td') as HTMLElement);
        expect(neutralCells).toHaveLength(2);
        for (const cell of neutralCells) {
            expect(cell.className).toContain('text-voxel-ink');
            expect(cell.className).not.toContain('text-success');
            expect(cell.className).not.toContain('text-danger');
        }
    });

    it('applies the min-width to the inner table rather than the container', () => {
        const { container } = render(<PositionsTable positions={mockPositions} />);
        const outerWrapper = container.firstChild as HTMLElement;
        expect(outerWrapper).toBeInTheDocument();
        expect(outerWrapper.className).not.toContain('min-w-[800px]');

        const table = container.querySelector('table');
        expect(table).toBeInTheDocument();
        expect(table?.className).toContain('min-w-[800px]');
    });

    it('displays exact bought time in expanded row when trades are provided', () => {
        const mockBuyTrades = [
            {
                id: 't-aapl',
                portfolio_id: 'p1',
                ticker: 'AAPL',
                signal: 'BUY',
                quantity: 10,
                price: 150,
                total_cost: 1500,
                alpaca_note: null,
                model_version: null,
                idempotency_key: null,
                reasoning_trace: null,
                executed_at: '2026-01-01T12:00:00Z',
                alpaca_status: 'FILLED',
                alpaca_order_id: null,
                alpaca_submitted_at: null,
                alpaca_filled_at: null,
                audit_flag: null,
                audit_note: null,
                realized_pnl: null,
                realized_pnl_pct: null,
                decision_id: null,
                reasoning: 'Momentum entry.',
            },
        ];

        render(<PositionsTable positions={mockPositions} trades={mockBuyTrades} />);
        const aaplRow = screen.getByTestId('position-row-AAPL');
        fireEvent.click(aaplRow);

        expect(screen.getByText(/Bought:/i)).toBeInTheDocument();
        expect(screen.getByText(/7:00:00 AM ET/)).toBeInTheDocument();
    });

    it('renders short positions with SHORT badge and Sold Short timestamp', () => {
        const mockPositionsWithShort: Position[] = [
            {
                position_id: '3',
                portfolio_id: 'p1',
                owner_id: 'owner1',
                ticker: 'XHB',
                quantity: 26,
                average_cost_basis: 96.55,
                current_price: 94.2,
                price_fetched_at: '2026-10-02',
                unrealized_pnl_usd: 61.1,
                unrealized_pnl_pct: 2.43,
                reasoning: 'Weak housing starts and rate sensitivity.',
                side: 'SHORT',
            },
        ];

        const mockShortTrades = [
            {
                id: 't-xhb',
                portfolio_id: 'p1',
                ticker: 'XHB',
                signal: 'SHORT',
                quantity: 26,
                price: 96.55,
                total_cost: 2510.3,
                alpaca_note: null,
                model_version: null,
                idempotency_key: null,
                reasoning_trace: null,
                executed_at: '2026-10-02T13:35:00Z',
                alpaca_status: null,
                alpaca_order_id: null,
                alpaca_submitted_at: null,
                alpaca_filled_at: null,
                audit_flag: null,
                audit_note: null,
                realized_pnl: null,
                realized_pnl_pct: null,
                decision_id: null,
                reasoning: 'Systematic short entry.',
            },
        ];

        render(<PositionsTable positions={mockPositionsWithShort} trades={mockShortTrades} />);
        expect(screen.getByText('XHB')).toBeInTheDocument();
        expect(screen.getByText('SHORT')).toBeInTheDocument();

        const xhbRow = screen.getByTestId('position-row-XHB');
        fireEvent.click(xhbRow);

        expect(screen.getByText(/Sold Short:/i)).toBeInTheDocument();
        expect(screen.getByText(/9:35:00 AM ET/)).toBeInTheDocument();
    });

    it('keeps separate entry timestamps for simultaneous LONG and SHORT lots of the same ticker', () => {
        const dualPositions: Position[] = [
            {
                position_id: 'pos-long-1',
                portfolio_id: 'p1',
                owner_id: 'owner1',
                ticker: 'XHB',
                side: 'LONG',
                quantity: 10,
                average_cost_basis: 95.0,
                current_price: 96.0,
                price_fetched_at: '2026-10-02',
                unrealized_pnl_usd: 10.0,
                unrealized_pnl_pct: 1.05,
                reasoning: 'Long core thesis.',
            },
            {
                position_id: 'pos-short-1',
                portfolio_id: 'p1',
                owner_id: 'owner1',
                ticker: 'XHB',
                side: 'SHORT',
                quantity: 10,
                average_cost_basis: 97.0,
                current_price: 96.0,
                price_fetched_at: '2026-10-02',
                unrealized_pnl_usd: 10.0,
                unrealized_pnl_pct: 1.03,
                reasoning: 'Short hedge thesis.',
            },
        ];

        const dualTrades: TradeWithReasoning[] = [
            {
                id: 't-long-1',
                portfolio_id: 'p1',
                ticker: 'XHB',
                signal: 'BUY',
                quantity: 10,
                price: 95.0,
                total_cost: 950.0,
                alpaca_note: null,
                model_version: null,
                idempotency_key: null,
                reasoning_trace: null,
                executed_at: '2026-10-02T14:05:00Z',
                alpaca_status: null,
                alpaca_order_id: null,
                alpaca_submitted_at: null,
                alpaca_filled_at: null,
                audit_flag: null,
                audit_note: null,
                realized_pnl: null,
                realized_pnl_pct: null,
                decision_id: null,
                reasoning: 'Long core thesis.',
            },
            {
                id: 't-short-1',
                portfolio_id: 'p1',
                ticker: 'XHB',
                signal: 'SHORT',
                quantity: 10,
                price: 97.0,
                total_cost: 970.0,
                alpaca_note: null,
                model_version: null,
                idempotency_key: null,
                reasoning_trace: null,
                executed_at: '2026-10-02T13:35:00Z',
                alpaca_status: null,
                alpaca_order_id: null,
                alpaca_submitted_at: null,
                alpaca_filled_at: null,
                audit_flag: null,
                audit_note: null,
                realized_pnl: null,
                realized_pnl_pct: null,
                decision_id: null,
                reasoning: 'Short hedge thesis.',
            },
        ];

        render(<PositionsTable positions={dualPositions} trades={dualTrades} />);

        const rows = screen.getAllByTestId('position-row-XHB');
        fireEvent.click(rows[0]);
        expect(screen.getByText(/Bought:/i)).toBeInTheDocument();
        expect(screen.getByText(/10:05:00 AM ET/)).toBeInTheDocument();

        fireEvent.click(rows[1]);
        expect(screen.getByText(/Sold Short:/i)).toBeInTheDocument();
        expect(screen.getByText(/9:35:00 AM ET/)).toBeInTheDocument();
    });

    it('supports keyboard sort buttons with aria-sort and Enter/Space row expansion with aria-expanded', () => {
        render(<PositionsTable positions={mockPositions} />);

        const investedBtn = screen.getByRole('button', { name: /Invested/i });
        const investedHead = investedBtn.closest('th') as HTMLElement;
        expect(investedHead).toHaveAttribute('aria-sort', 'none');

        fireEvent.click(investedBtn);
        expect(investedHead).toHaveAttribute('aria-sort', 'descending');
        fireEvent.click(investedBtn);
        expect(investedHead).toHaveAttribute('aria-sort', 'ascending');

        const aaplRow = screen.getByTestId('position-row-AAPL');
        expect(aaplRow).toHaveAttribute('aria-expanded', 'false');
        fireEvent.keyDown(aaplRow, { key: 'Enter' });
        expect(aaplRow).toHaveAttribute('aria-expanded', 'true');
        expect(screen.getByText('Strong iPhone sales and services growth.')).toBeInTheDocument();

        fireEvent.keyDown(aaplRow, { key: ' ' });
        expect(aaplRow).toHaveAttribute('aria-expanded', 'false');
        expect(
            screen.queryByText('Strong iPhone sales and services growth.'),
        ).not.toBeInTheDocument();
    });
});
