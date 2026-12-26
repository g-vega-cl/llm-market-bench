import { act, fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('../api/fetch-intraday-tape', async (importOriginal) => {
    const actual = await importOriginal<typeof import('../api/fetch-intraday-tape')>();
    return {
        ...actual,
        fetchLiveIntradayTape: vi.fn().mockResolvedValue({
            bars: [],
            agentState: null,
            isMarketOpen: true,
        }),
    };
});

vi.mock('../api/fetch-agent-queue', async (importOriginal) => {
    const actual = await importOriginal<typeof import('../api/fetch-agent-queue')>();
    return {
        ...actual,
        fetchAgentQueueStatus: vi.fn().mockResolvedValue({
            pendingCount: 0,
            latestAnswered: null,
        }),
    };
});

import { fetchLiveIntradayTape } from '../api/fetch-intraday-tape';
import { LiveAgentConsole } from './LiveAgentConsole';

const mockBars = [
    {
        time: '2026-10-29T14:00:00Z',
        open: 580.0,
        high: 581.0,
        low: 579.5,
        close: 580.5,
        volume: 10000,
    },
];

const mockAgentState = {
    action: 'BUY' as const,
    conviction: 82,
    thought: 'SPY bounced cleanly off the 15m VWAP with volume expansion.',
    marketDirection: 'BULLISH' as const,
    sentimentLabel: 'Accumulating Dips',
    modelUsed: 'Strata Orca',
    lastUpdated: '14:25 ET',
    technicals: {
        vwap: 580.2,
        rsi_14: 58.4,
        trend: 'BULLISH',
    },
    memoriesConsulted: ['Morning Dip Absorption #82'],
};

describe('LiveAgentConsole', () => {
    it('renders autonomous trader title and status telemetry', () => {
        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );
        expect(screen.getByText(/24\/7 Autonomous SPY Trader/i)).toBeInTheDocument();
        expect(screen.getByText(/LIVE SESSION/i)).toBeInTheDocument();
        expect(screen.getAllByText(/BULLISH/i).length).toBeGreaterThanOrEqual(1);
        expect(screen.getByText(/Accumulating Dips/i)).toBeInTheDocument();
    });

    it('renders telemetry in a recessed paper-slot and has zero badge elements', () => {
        const { container } = render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );
        const trough = container.querySelector('[data-testid="console-telemetry-trough"]');
        expect(trough).toBeInTheDocument();
        expect(trough?.className).toContain('paper-slot');
        expect(screen.getByText('BIAS:')).toBeInTheDocument();
        expect(screen.getByText('ACT:')).toBeInTheDocument();
        expect(trough?.querySelectorAll('[data-color-scheme]').length).toBe(0);
    });

    it('renders the thought trace title as a row above the turn meta row', () => {
        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );
        const title = screen.getByText(/Intraday Thought Trace/i);
        expect(title).toBeInTheDocument();
        expect(title.className).toContain('uppercase');

        const meta = screen.getByTestId('thought-trace-meta');
        expect(meta.className).toContain('flex-wrap');
        expect(meta.className).toContain('items-baseline');
        expect(meta.contains(title)).toBe(false);

        expect(screen.getByText(/^14:25 ET$/).className).toContain('whitespace-nowrap');
        expect(screen.getByText(/BUY DECISION/).className).toContain('whitespace-nowrap');
        expect(screen.getByText(/SPY bounced cleanly off the 15m VWAP/i)).toBeInTheDocument();
    });

    it('renders the afterThoughtTrace slot between the thought trace and audience queue', () => {
        render(
            <LiveAgentConsole
                bars={mockBars}
                agentState={mockAgentState}
                isMarketOpen={true}
                afterThoughtTrace={<div data-testid="after-thought-slot">Compact ledger</div>}
            />,
        );
        const slot = screen.getByTestId('after-thought-slot');
        const thought = screen.getByText(/SPY bounced cleanly off the 15m VWAP/i);
        const queue = screen.getByText(/Audience Interactive Queue/i);
        expect(
            thought.compareDocumentPosition(slot) & Node.DOCUMENT_POSITION_FOLLOWING,
        ).toBeTruthy();
        expect(slot.compareDocumentPosition(queue) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it('does not render VWAP or RSI technical badges', () => {
        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );
        expect(screen.queryByText(/^VWAP:/)).not.toBeInTheDocument();
        expect(screen.queryByText(/^RSI:/)).not.toBeInTheDocument();
    });

    it('renders the turn timestamp exactly once', () => {
        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );
        expect(screen.getAllByText(/14:25 ET/)).toHaveLength(1);
    });

    it('renders chat queue with sign in CTA when user is not authenticated', () => {
        render(
            <LiveAgentConsole
                bars={mockBars}
                agentState={mockAgentState}
                isMarketOpen={true}
                currentUser={null}
            />,
        );
        expect(screen.getByText(/Audience Interactive Queue/i)).toBeInTheDocument();
        expect(screen.getByText(/Sign In to Queue/i)).toBeInTheDocument();
    });

    it('renders chat queue input and 500-char limit when user is authenticated', () => {
        render(
            <LiveAgentConsole
                bars={mockBars}
                agentState={mockAgentState}
                isMarketOpen={true}
                currentUser={{ id: 'usr-1', email: 'trader@example.com' }}
            />,
        );
        expect(screen.getByText(/Audience Interactive Queue/i)).toBeInTheDocument();
        expect(
            screen.getByPlaceholderText(/Ask a question or thesis hypothesis \(max 500 chars\)/i),
        ).toBeInTheDocument();
        expect(screen.getByText(/0\/500/i)).toBeInTheDocument();
        expect(screen.getByText(/Logged in as analyst/i)).toBeInTheDocument();
    });

    it('displays closed banner when market is closed', () => {
        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={false} />,
        );
        expect(screen.getByText(/MARKET CLOSED/i)).toBeInTheDocument();
    });

    it('does not start a background interval polling fetchLiveIntradayTape', () => {
        vi.useFakeTimers();
        const mockFetch = vi.mocked(fetchLiveIntradayTape);
        mockFetch.mockClear();

        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );

        expect(mockFetch).not.toHaveBeenCalled();

        // Advance 60 seconds (what would have been 3 intervals under 20s polling)
        act(() => {
            vi.advanceTimersByTime(60000);
        });

        expect(mockFetch).not.toHaveBeenCalled();
        vi.useRealTimers();
    });

    it('triggers manual refresh when Refresh Tape button is clicked', async () => {
        const mockFetch = vi.mocked(fetchLiveIntradayTape);
        mockFetch.mockClear();
        const onRefreshTape = vi.fn();

        render(
            <LiveAgentConsole
                bars={mockBars}
                agentState={mockAgentState}
                isMarketOpen={true}
                onRefreshTape={onRefreshTape}
            />,
        );

        const refreshBtn = screen.getByRole('button', { name: /refresh/i });
        await act(async () => {
            fireEvent.click(refreshBtn);
        });

        expect(onRefreshTape).toHaveBeenCalledTimes(1);
        expect(mockFetch).toHaveBeenCalledTimes(1);
    });

    it('renders footer with memory vault link and zero Ref tags', () => {
        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );
        expect(screen.queryByText(/^Ref:/i)).not.toBeInTheDocument();
        expect(screen.getByText(/Autonomous intraday paper execution/i)).toBeInTheDocument();
        expect(screen.getByText(/Grounded in 1 memory reference/i)).toBeInTheDocument();
        expect(screen.getByRole('link', { name: /Memory Vault/i })).toHaveAttribute(
            'href',
            '/memories',
        );
        expect(screen.getByRole('link', { name: /Lab/i })).toHaveAttribute('href', '/lab');
    });

    it('renders the live desk portfolio strip when portfolio telemetry is present', () => {
        const stateWithPortfolio = {
            ...mockAgentState,
            portfolio: {
                total_equity: 10200,
                cash_balance: 8160,
                position_shares: 4,
                position_cost_basis: 510,
                position_market_value: 2040,
                unrealized_pnl: 40,
                realized_pnl: 0,
            },
        };
        const { container } = render(
            <LiveAgentConsole
                bars={mockBars}
                agentState={stateWithPortfolio}
                isMarketOpen={true}
            />,
        );
        expect(screen.getByTestId('console-portfolio-strip')).toBeInTheDocument();
        expect(screen.getByText('Live Desk Portfolio')).toBeInTheDocument();
        expect(screen.getByText('$10,200.00')).toBeInTheDocument();
        expect(screen.getByTestId('open-position-legend')).toHaveTextContent('OPEN auto-go');
        expect(screen.getByTestId('open-position-legend')).toHaveTextContent('$510.00');
        expect(container.querySelectorAll('.open-position-line--auto-go')).toHaveLength(1);
    });

    it('renders both auto-go and Jev open-position lines on the BTC chart', () => {
        const stateWithOpenPositions = {
            ...mockAgentState,
            portfolio: {
                total_equity: 10000,
                cash_balance: 8000,
                position_shares: 0.04,
                position_cost_basis: 49382.203,
                position_market_value: 2000,
                unrealized_pnl: 0,
                realized_pnl: 0,
            },
            jevStance: {
                owner_id: 'live-btc-jev',
                model_used: '~typesafe/jev-latest',
                action: 'HOLD' as const,
                conviction: 62,
                probabilities: { BUY: 0.3, HOLD: 0.62, SELL: 0.08 },
                thought: 'Jev BTC/USD classification: HOLD.',
                portfolio: {
                    total_equity: 10000,
                    cash_balance: 8000,
                    position_shares: 0.02,
                    position_cost_basis: 49500.5,
                    position_market_value: 2000,
                    unrealized_pnl: 0,
                    realized_pnl: 0,
                },
            },
        };
        const { container } = render(
            <LiveAgentConsole
                ticker="BTC/USD"
                bars={mockBars}
                agentState={stateWithOpenPositions}
                isMarketOpen={true}
            />,
        );
        const legend = screen.getByTestId('open-position-legend');
        expect(legend).toHaveTextContent('OPEN auto-go');
        expect(legend).toHaveTextContent('$49,382.20');
        expect(legend).toHaveTextContent('OPEN Jev');
        expect(legend).toHaveTextContent('$49,500.50');
        expect(container.querySelectorAll('.open-position-line--auto-go')).toHaveLength(1);
        expect(container.querySelectorAll('.open-position-line--jev')).toHaveLength(1);
    });

    it('renders no open-position line or legend when the portfolio is flat', () => {
        const flatState = {
            ...mockAgentState,
            portfolio: {
                total_equity: 10000,
                cash_balance: 10000,
                position_shares: 0,
                position_cost_basis: 0,
                position_market_value: 0,
                unrealized_pnl: 0,
                realized_pnl: 0,
            },
        };
        const { container } = render(
            <LiveAgentConsole bars={mockBars} agentState={flatState} isMarketOpen={true} />,
        );
        expect(container.querySelectorAll('.open-position-line')).toHaveLength(0);
        expect(screen.queryByTestId('open-position-legend')).not.toBeInTheDocument();
    });

    it('renders BTC 24/7 mode with SPY|BTC switcher and Jev classifier panel', () => {
        const onTickerChange = vi.fn();
        const btcState = {
            ...mockAgentState,
            action: 'BUY' as const,
            conviction: 76,
            thought: 'BTC holding above VWAP on steady inflows.',
            jevStance: {
                owner_id: 'live-btc-jev',
                model_used: '~typesafe/jev-latest',
                action: 'HOLD' as const,
                conviction: 62,
                probabilities: { BUY: 0.3, HOLD: 0.62, SELL: 0.08 },
                thought: 'Jev BTC/USD classification: HOLD (62% HOLD / 30% BUY / 8% SELL).',
                portfolio: {
                    total_equity: 10000,
                    cash_balance: 10000,
                    position_shares: 0,
                    position_cost_basis: 0,
                    position_market_value: 0,
                    unrealized_pnl: 0,
                    realized_pnl: 0,
                },
            },
        };
        render(
            <LiveAgentConsole
                ticker="BTC/USD"
                onTickerChange={onTickerChange}
                bars={mockBars}
                agentState={btcState}
                isMarketOpen={true}
            />,
        );
        expect(screen.getByText(/24\/7 Autonomous BTC Trader/i)).toBeInTheDocument();
        expect(screen.getByTestId('jev-stance-panel')).toBeInTheDocument();
        expect(screen.getByText(/Jev BTC\/USD classification: HOLD/i)).toBeInTheDocument();
        expect(screen.getByRole('tab', { name: 'SPY' })).toBeInTheDocument();
        expect(screen.getByRole('tab', { name: 'BTC' })).toBeInTheDocument();
        fireEvent.click(screen.getByRole('tab', { name: 'SPY' }));
        expect(onTickerChange).toHaveBeenCalledWith('SPY');
    });
});
