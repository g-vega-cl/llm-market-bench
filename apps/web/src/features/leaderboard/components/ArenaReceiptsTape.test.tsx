import type { ArenaPayload } from '@llm-market-bench/database';
import { fireEvent, render, screen } from '@testing-library/react';
import type * as React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { buildArenaFrame } from '../lib/arena-timeline';
import { ArenaReceiptsTape } from './ArenaReceiptsTape';

vi.mock('@tanstack/react-router', () => ({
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

const PAYLOAD: ArenaPayload = {
    sessions: ['2026-10-01', '2026-10-02'],
    dailyTop5: {
        '2026-10-01': [
            {
                session_date: '2026-10-01',
                portfolio_id: 'p1',
                trust_rank: 1,
                verdict: 'COLLECTING DATA',
                live_days: 41,
                days_needed: 163,
                total_trades: 27,
                excess_return_pct: 12.1,
                p_seq: 0.81,
                q_bh: 0.6,
                alpaca_match_pct: 74,
            },
        ],
        '2026-10-02': [
            {
                session_date: '2026-10-02',
                portfolio_id: 'p1',
                trust_rank: 1,
                verdict: 'COLLECTING DATA',
                live_days: 42,
                days_needed: 163,
                total_trades: 28,
                excess_return_pct: 13.55,
                p_seq: 0.796,
                q_bh: 0.584,
                alpaca_match_pct: 74,
            },
        ],
    },
    excessSeries: {
        p1: [
            { date: '2026-10-01', excessPct: 0 },
            { date: '2026-10-02', excessPct: 13.55 },
        ],
    },
    trades: [
        {
            id: 'tr-1',
            portfolio_id: 'p1',
            ticker: 'SPY',
            signal: 'BUY',
            quantity: 45,
            price: 598.4,
            executed_at: '2026-10-02T15:58:04-04:00',
            alpaca_status: 'FILLED',
            alpaca_order_id: 'alp-94821-long',
            base_tx_hash: '0x3542abcdef1234',
            anchor_lag_seconds: 12,
            reasoning_excerpt: 'Bear Flattener tilt; SPY accumulation capped at risk limit.',
        },
    ],
    portfolios: {
        p1: {
            portfolio_id: 'p1',
            owner_id: 'google/gemini-3.5-flash-lite',
            name: 'Gemini 3.5 Flash Lite',
            entity_type: 'llm',
            category_label: 'LLM',
        },
    },
};

describe('ArenaReceiptsTape', () => {
    it('renders AI reasoning, fill price, per-trade BaseScan tx link, Alpaca order badge, and portfolio link', () => {
        const onTapeModeChange = vi.fn();
        const onClearModelFilter = vi.fn();
        const frame = buildArenaFrame(PAYLOAD, 1, 'playhead', null);

        render(
            <ArenaReceiptsTape
                payload={PAYLOAD}
                frame={frame}
                tapeMode="playhead"
                selectedPortfolioId={null}
                onTapeModeChange={onTapeModeChange}
                onClearModelFilter={onClearModelFilter}
            />,
        );

        expect(screen.getByText('SPY')).toBeInTheDocument();
        expect(screen.getByText('45 sh @ $598.40')).toBeInTheDocument();
        expect(
            screen.getByText('Bear Flattener tilt; SPY accumulation capped at risk limit.'),
        ).toBeInTheDocument();

        const txLink = screen.getByRole('link', { name: /Base 0x3542ab… ↗/ });
        expect(txLink).toHaveAttribute('href', 'https://basescan.org/tx/0x3542abcdef1234');

        const portfolioLink = screen.getByRole('link', { name: 'Gemini 3.5 Flash Lite' });
        expect(portfolioLink).toHaveAttribute('href', '/portfolios/p1');

        expect(screen.getByText('FILLED #alp-9482')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('button', { name: 'Latest' }));
        expect(onTapeModeChange).toHaveBeenCalledWith('latest');
    });
});
