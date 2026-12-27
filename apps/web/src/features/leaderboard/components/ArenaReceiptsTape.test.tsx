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
            owner_id: 'google/gemini-flash-lite',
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

        const heading = screen.getByRole('heading', { level: 2, name: 'Trade Receipts' });
        expect(heading).toHaveClass('type-headline-md');
        expect(heading.className).not.toContain('font-bold');

        expect(screen.getByText('FILLED #alp-9482')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('tab', { name: 'Latest' }));
        expect(onTapeModeChange).toHaveBeenCalledWith('latest');
    });

    it('fades only newly added cards, never survivors or the first paint', () => {
        const makeTrade = (id: string, ticker: string, executedAt: string) => ({
            ...PAYLOAD.trades[0],
            id,
            ticker,
            executed_at: executedAt,
        });
        const payload: ArenaPayload = {
            ...PAYLOAD,
            sessions: ['2026-10-01', '2026-10-02', '2026-10-03'],
            dailyTop5: {
                '2026-10-01': PAYLOAD.dailyTop5['2026-10-01'],
                '2026-10-02': PAYLOAD.dailyTop5['2026-10-02'],
                '2026-10-03': PAYLOAD.dailyTop5['2026-10-02'],
            },
            trades: [
                ...PAYLOAD.trades,
                makeTrade('tr-2', 'QQQ', '2026-10-02T15:59:00-04:00'),
                makeTrade('tr-3', 'IWM', '2026-10-03T10:00:00-04:00'),
            ],
        };
        const props = {
            payload,
            tapeMode: 'playhead' as const,
            selectedPortfolioId: null,
            onTapeModeChange: vi.fn(),
            onClearModelFilter: vi.fn(),
        };

        const first = render(
            <ArenaReceiptsTape {...props} frame={buildArenaFrame(payload, 2, 'playhead', null)} />,
        );
        expect(screen.getByText('SPY').closest('li')).not.toHaveClass('tape-enter');
        expect(screen.getByText('IWM').closest('li')).not.toHaveClass('tape-enter');
        first.unmount();

        const { rerender } = render(
            <ArenaReceiptsTape {...props} frame={buildArenaFrame(payload, 1, 'playhead', null)} />,
        );
        expect(screen.queryByText('IWM')).not.toBeInTheDocument();
        rerender(
            <ArenaReceiptsTape {...props} frame={buildArenaFrame(payload, 2, 'playhead', null)} />,
        );
        expect(screen.getByText('IWM').closest('li')).toHaveClass('tape-enter');
        expect(screen.getByText('SPY').closest('li')).not.toHaveClass('tape-enter');
        expect(screen.getByText('QQQ').closest('li')).not.toHaveClass('tape-enter');

        // The committed id set is remembered: the next render with the same ids
        // animates nothing, so surviving cards never re-fade.
        rerender(
            <ArenaReceiptsTape {...props} frame={buildArenaFrame(payload, 2, 'playhead', null)} />,
        );
        expect(screen.getByText('IWM').closest('li')).not.toHaveClass('tape-enter');
        expect(screen.getByText('SPY').closest('li')).not.toHaveClass('tape-enter');
    });

    it('renders the selected portfolio filter inline in the header without adding a separate bar above the list', () => {
        const onClearModelFilter = vi.fn();
        const frame = buildArenaFrame(PAYLOAD, 1, 'playhead', 'p1');
        render(
            <ArenaReceiptsTape
                payload={PAYLOAD}
                frame={frame}
                tapeMode="playhead"
                selectedPortfolioId="p1"
                onTapeModeChange={vi.fn()}
                onClearModelFilter={onClearModelFilter}
            />,
        );

        const list = screen.getByTestId('arena-receipts-list');
        const section = list.closest('section');
        expect(section?.children).toHaveLength(3);
        const clearBtn = screen.getByRole('button', { name: /All Top 5/i });
        fireEvent.click(clearBtn);
        expect(onClearModelFilter).toHaveBeenCalledTimes(1);
    });

    it('filters receipts by side (All / Buy / Sell) without adding a section child', () => {
        const payload: ArenaPayload = {
            ...PAYLOAD,
            trades: [
                PAYLOAD.trades[0],
                {
                    ...PAYLOAD.trades[0],
                    id: 'tr-sell',
                    ticker: 'QQQ',
                    signal: 'SELL',
                    executed_at: '2026-10-02T15:59:00-04:00',
                    reasoning_excerpt: 'Trim QQQ on momentum reversal.',
                },
            ],
        };
        const frame = buildArenaFrame(payload, 1, 'playhead', null);
        render(
            <ArenaReceiptsTape
                payload={payload}
                frame={frame}
                tapeMode="playhead"
                selectedPortfolioId={null}
                onTapeModeChange={vi.fn()}
                onClearModelFilter={vi.fn()}
            />,
        );

        const list = screen.getByTestId('arena-receipts-list');
        expect(list.closest('section')?.children).toHaveLength(3);
        expect(screen.getByText('SPY')).toBeInTheDocument();
        expect(screen.getByText('QQQ')).toBeInTheDocument();
        expect(screen.getByText('1 buys · 1 sells shown')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('tab', { name: 'Buy' }));
        expect(screen.getByText('SPY')).toBeInTheDocument();
        expect(screen.queryByText('QQQ')).not.toBeInTheDocument();
        expect(screen.getByText('1 buys · 0 sells shown')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('tab', { name: 'Sell' }));
        expect(screen.queryByText('SPY')).not.toBeInTheDocument();
        expect(screen.getByText('QQQ')).toBeInTheDocument();
        expect(screen.getByText('0 buys · 1 sells shown')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('tab', { name: 'All' }));
        expect(screen.getByText('SPY')).toBeInTheDocument();
        expect(screen.getByText('QQQ')).toBeInTheDocument();
    });

    it('styles COVER fills with info badges and counts them separately from sells', () => {
        const payload: ArenaPayload = {
            ...PAYLOAD,
            trades: [
                {
                    ...PAYLOAD.trades[0],
                    id: 'tr-cover',
                    ticker: 'UUP',
                    signal: 'COVER',
                    executed_at: '2026-10-02T15:59:00-04:00',
                    reasoning_excerpt: 'Close short dollar proxy.',
                },
                {
                    ...PAYLOAD.trades[0],
                    id: 'tr-sell',
                    ticker: 'GLD',
                    signal: 'SELL',
                    executed_at: '2026-10-02T15:58:00-04:00',
                    reasoning_excerpt: 'Trim gold.',
                },
            ],
        };
        const frame = buildArenaFrame(payload, 1, 'playhead', null);
        render(
            <ArenaReceiptsTape
                payload={payload}
                frame={frame}
                tapeMode="playhead"
                selectedPortfolioId={null}
                onTapeModeChange={vi.fn()}
                onClearModelFilter={vi.fn()}
            />,
        );

        const coverBadge = screen.getByText('COVER');
        expect(coverBadge).toHaveAttribute('data-color-scheme', 'info');
        expect(screen.getByText('0 buys · 1 sells · 1 covers shown')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('tab', { name: 'Cover' }));
        expect(screen.getByText('UUP')).toBeInTheDocument();
        expect(screen.queryByText('GLD')).not.toBeInTheDocument();
        expect(screen.getByText('0 buys · 0 sells · 1 covers shown')).toBeInTheDocument();
    });
});
