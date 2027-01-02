import { act, fireEvent, render, screen, within } from '@testing-library/react';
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

const btcState = {
    ...mockAgentState,
    action: 'BUY' as const,
    conviction: 76,
    thought: 'BTC holding above VWAP on steady inflows.',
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
        thought: 'Jev BTC/USD classification: HOLD (62% HOLD / 30% BUY / 8% SELL).',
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

describe('LiveAgentConsole', () => {
    it('renders autonomous trader title and status telemetry', () => {
        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );
        expect(screen.getByText(/24\/7 Autonomous SPY Trader/i)).toBeInTheDocument();
        expect(screen.getByText(/LIVE SESSION/i)).toBeInTheDocument();
        expect(screen.getByText(/Accumulating Dips/i)).toBeInTheDocument();
    });

    it('keeps the session status label static when the tape stream opens', () => {
        class FakeEventSource {
            static instances: FakeEventSource[] = [];
            onopen: (() => void) | null = null;
            onerror: (() => void) | null = null;
            addEventListener() {}
            close() {}
            constructor() {
                FakeEventSource.instances.push(this);
            }
        }
        vi.stubGlobal('EventSource', FakeEventSource);
        try {
            render(
                <LiveAgentConsole
                    bars={mockBars}
                    agentState={mockAgentState}
                    isMarketOpen={true}
                />,
            );
            expect(screen.getByText('LIVE SESSION')).toBeInTheDocument();
            act(() => {
                FakeEventSource.instances[0]?.onopen?.();
            });
            expect(screen.getByText('LIVE SESSION')).toBeInTheDocument();
            expect(screen.queryByText(/STREAMING/)).not.toBeInTheDocument();
        } finally {
            vi.unstubAllGlobals();
        }
    });

    it('omits the duplicate header telemetry trough while keeping the stance telemetry', () => {
        const { container } = render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );
        expect(container.querySelector('[data-testid="console-telemetry-trough"]')).toBeNull();
        expect(screen.queryByText('BIAS:')).not.toBeInTheDocument();
        expect(screen.queryByText('ACT:')).not.toBeInTheDocument();
        expect(screen.getByTestId('active-agent-stance')).toHaveTextContent('BUY');
    });

    it('does not render the duplicate price header card above the chart', () => {
        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );
        expect(screen.queryByTestId('live-price-header')).not.toBeInTheDocument();
        expect(screen.queryByTestId('live-price-last')).not.toBeInTheDocument();
        expect(screen.queryByTestId('live-price-ohlc')).not.toBeInTheDocument();
        expect(screen.queryByText(/Audience Interactive Queue/i)).not.toBeInTheDocument();
    });

    it('renders the compact stance card above the chart and the thought trace in the right rail', () => {
        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );
        const layout = screen.getByTestId('live-trader-layout');
        const stance = screen.getByTestId('active-agent-stance');
        const chart = within(layout).getByTestId('live-chart-card');
        const rail = within(layout).getByTestId('live-trader-rail');
        const thought = within(rail).getByTestId('thought-trace');
        expect(stance.className).toContain('p-4');
        expect(within(layout).queryByTestId('active-agent-stance')).not.toBeInTheDocument();
        expect(
            stance.compareDocumentPosition(layout) & Node.DOCUMENT_POSITION_FOLLOWING,
        ).toBeTruthy();
        expect(
            stance.compareDocumentPosition(chart) & Node.DOCUMENT_POSITION_FOLLOWING,
        ).toBeTruthy();
        expect(chart.compareDocumentPosition(rail) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
        expect(
            thought.compareDocumentPosition(layout) & Node.DOCUMENT_POSITION_PRECEDING,
        ).toBeTruthy();
    });

    it('renders the thought trace title as a row above the turn meta row', () => {
        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );
        const title = screen.getByText(/Intraday Thought Trace/i);
        expect(title).toBeInTheDocument();
        expect(title.className).toContain('type-headline-md');
        expect(title.className).not.toContain('uppercase');

        const meta = screen.getByTestId('thought-trace-meta');
        expect(meta.className).toContain('flex-wrap');
        expect(meta.className).toContain('items-baseline');
        expect(meta.contains(title)).toBe(false);

        expect(screen.getByText(/^14:25 ET$/).className).toContain('whitespace-nowrap');
        expect(screen.getByText(/BUY DECISION/).className).toContain('whitespace-nowrap');
        expect(screen.getByText(/SPY bounced cleanly off the 15m VWAP/i)).toBeInTheDocument();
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

        act(() => {
            vi.advanceTimersByTime(60000);
        });

        expect(mockFetch).not.toHaveBeenCalled();
        vi.useRealTimers();
    });

    it('does not render a Refresh Tape control and keeps automatic refresh', async () => {
        const mockFetch = vi.mocked(fetchLiveIntradayTape);
        mockFetch.mockClear();

        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );

        expect(screen.queryByRole('button', { name: /refresh/i })).not.toBeInTheDocument();
        expect(screen.queryByText(/Refresh Tape/i)).not.toBeInTheDocument();
    });

    it('shows a pending navigation status while the next route data is loading', () => {
        render(
            <LiveAgentConsole
                bars={mockBars}
                agentState={mockAgentState}
                isMarketOpen={true}
                isNavigating
            />,
        );
        expect(screen.getByRole('status')).toHaveTextContent('Loading...');
    });

    it('renders only the memory grounding note without the removed disclosure or links', () => {
        render(
            <LiveAgentConsole bars={mockBars} agentState={mockAgentState} isMarketOpen={true} />,
        );
        expect(screen.queryByText(/^Ref:/i)).not.toBeInTheDocument();
        expect(screen.queryByText(/Autonomous intraday paper execution/i)).not.toBeInTheDocument();
        expect(screen.getByText(/Grounded in 1 memory reference/i)).toBeInTheDocument();
        expect(screen.queryByRole('link', { name: /Memory Vault/i })).not.toBeInTheDocument();
        expect(screen.queryByRole('link', { name: /^Lab$/i })).not.toBeInTheDocument();
    });

    it('renders stance metrics and the live desk portfolio strip', () => {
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
        const stance = screen.getByTestId('active-agent-stance');
        expect(within(stance).getByTestId('console-portfolio-strip')).toBeInTheDocument();
        expect(within(stance).getByText('Live Desk Portfolio')).toBeInTheDocument();
        expect(within(stance).getByText('$10,200.00')).toBeInTheDocument();
        expect(within(stance).getByText('Model: Strata Orca')).toBeInTheDocument();
        expect(within(stance).getByText('BUY')).toBeInTheDocument();
        expect(screen.getByTestId('open-position-legend')).toHaveTextContent('ENTRY auto');
        expect(screen.getByTestId('open-position-legend')).toHaveTextContent('$510.00');
        expect(container.querySelectorAll('.open-position-line--auto')).toHaveLength(1);
    });

    it('renders both auto and Jev open-position lines on the BTC chart', () => {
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
            jevStance: btcState.jevStance,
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
        expect(legend).toHaveTextContent('ENTRY auto');
        expect(legend).toHaveTextContent('$49,382.20');
        expect(legend).toHaveTextContent('ENTRY Jev');
        expect(legend).toHaveTextContent('$49,500.50');
        expect(container.querySelectorAll('.open-position-line--auto')).toHaveLength(1);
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

    it('renders BTC 24/7 mode with asset switcher and auto/Jev stance tabs', () => {
        const onTickerChange = vi.fn();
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
        expect(screen.getByRole('tab', { name: 'SPY' })).toBeInTheDocument();
        expect(screen.getByRole('tab', { name: 'BTC' })).toBeInTheDocument();

        const stance = screen.getByTestId('active-agent-stance');
        expect(within(stance).getByText('Live Desk Portfolio')).toBeInTheDocument();
        expect(screen.getByTestId('thought-trace')).toHaveTextContent(
            /BTC holding above VWAP on steady inflows/,
        );

        fireEvent.click(screen.getByRole('tab', { name: 'Jev' }));
        expect(within(stance).getByText('Jev BTC Portfolio')).toBeInTheDocument();
        expect(within(stance).getByText('Model: ~typesafe/jev-latest')).toBeInTheDocument();
        expect(screen.queryByTestId('stance-probabilities')).not.toBeInTheDocument();
        expect(within(stance).queryByText(/BUY 30%/)).not.toBeInTheDocument();
        const hold = within(stance).getByText('HOLD');
        expect(hold).toBeInTheDocument();
        expect(hold.className).toContain('text-ink');
        expect(screen.getByTestId('thought-trace')).toHaveTextContent(
            /Jev BTC\/USD classification: HOLD/,
        );
        const meta = screen.getByTestId('thought-trace-meta');
        expect(meta).toHaveTextContent('~typesafe/jev-latest');
        expect(meta).toHaveTextContent('HOLD DECISION');

        fireEvent.click(screen.getByRole('tab', { name: 'auto' }));
        expect(screen.getByTestId('thought-trace')).toHaveTextContent(
            /BTC holding above VWAP on steady inflows/,
        );
        expect(screen.queryByTestId('stance-probabilities')).not.toBeInTheDocument();

        fireEvent.click(screen.getByRole('tab', { name: 'SPY' }));
        expect(onTickerChange).toHaveBeenCalledWith('SPY');
    });

    it('shows only auto on SPY even when a Jev stance snapshot is present', () => {
        render(
            <LiveAgentConsole
                ticker="SPY"
                bars={mockBars}
                agentState={btcState}
                isMarketOpen={true}
            />,
        );
        expect(screen.queryByRole('tab', { name: 'Jev' })).not.toBeInTheDocument();
        expect(screen.queryByTestId('stance-probabilities')).not.toBeInTheDocument();
        expect(screen.getByTestId('active-agent-stance')).toHaveTextContent('Live Desk Portfolio');
    });

    it('anchors the evaluation countdown to the latest evaluation timestamp on reload', () => {
        vi.useFakeTimers();
        vi.setSystemTime(new Date('2026-12-27T04:26:00.000Z'));
        try {
            const state = {
                ...btcState,
                timestamp: '2026-12-27T04:24:04.000Z',
            };
            const first = render(
                <LiveAgentConsole
                    ticker="BTC/USD"
                    bars={mockBars}
                    agentState={state}
                    isMarketOpen={true}
                />,
            );
            expect(screen.getByText('Next evaluation in 03:04')).toBeInTheDocument();

            act(() => {
                vi.advanceTimersByTime(61000);
            });
            expect(screen.getByText('Next evaluation in 02:03')).toBeInTheDocument();
            first.unmount();

            render(
                <LiveAgentConsole
                    ticker="BTC/USD"
                    bars={mockBars}
                    agentState={state}
                    isMarketOpen={true}
                />,
            );
            expect(screen.getByText('Next evaluation in 02:03')).toBeInTheDocument();
            expect(screen.queryByText('Next evaluation in 04:45')).not.toBeInTheDocument();
        } finally {
            vi.useRealTimers();
        }
    });

    it('falls back to an ISO lastUpdated and reports an unknown countdown honestly', () => {
        vi.useFakeTimers();
        vi.setSystemTime(new Date('2026-12-27T04:26:00.000Z'));
        try {
            const isoSeed = {
                ...btcState,
                timestamp: undefined,
                lastUpdated: '2026-12-27T04:24:04.000Z',
            };
            const view = render(
                <LiveAgentConsole
                    ticker="BTC/USD"
                    bars={mockBars}
                    agentState={isoSeed}
                    isMarketOpen={true}
                />,
            );
            expect(screen.getByText('Next evaluation in 03:04')).toBeInTheDocument();
            view.unmount();

            render(
                <LiveAgentConsole
                    ticker="BTC/USD"
                    bars={mockBars}
                    agentState={mockAgentState}
                    isMarketOpen={true}
                />,
            );
            expect(screen.getByText('Next evaluation in --:--')).toBeInTheDocument();
        } finally {
            vi.useRealTimers();
        }
    });

    it('refreshes once at the target and throttles retries until a new turn arrives', async () => {
        vi.useFakeTimers();
        vi.setSystemTime(new Date('2026-12-27T04:26:00.000Z'));
        const mockFetch = vi.mocked(fetchLiveIntradayTape);
        mockFetch.mockClear();
        try {
            render(
                <LiveAgentConsole
                    ticker="BTC/USD"
                    bars={mockBars}
                    agentState={{ ...btcState, timestamp: '2026-12-27T04:24:04.000Z' }}
                    isMarketOpen={true}
                />,
            );
            expect(mockFetch).not.toHaveBeenCalled();

            await act(async () => {
                vi.advanceTimersByTime(184000);
                await Promise.resolve();
            });
            expect(screen.getByText('Next evaluation in 00:00')).toBeInTheDocument();
            expect(mockFetch).toHaveBeenCalledTimes(1);

            await act(async () => {
                vi.advanceTimersByTime(5000);
                await Promise.resolve();
            });
            expect(mockFetch).toHaveBeenCalledTimes(1);

            await act(async () => {
                vi.advanceTimersByTime(10000);
                await Promise.resolve();
            });
            expect(mockFetch).toHaveBeenCalledTimes(2);
        } finally {
            vi.useRealTimers();
        }
    });

    it('re-anchors and resets retry throttling when a refresh returns a newer turn', async () => {
        vi.useFakeTimers();
        vi.setSystemTime(new Date('2026-12-27T04:26:00.000Z'));
        const mockFetch = vi.mocked(fetchLiveIntradayTape);
        mockFetch.mockClear();
        mockFetch.mockResolvedValueOnce({
            bars: mockBars,
            agentState: { ...btcState, timestamp: '2026-12-27T04:29:04.000Z' },
            isMarketOpen: true,
        });
        try {
            render(
                <LiveAgentConsole
                    ticker="BTC/USD"
                    bars={mockBars}
                    agentState={{ ...btcState, timestamp: '2026-12-27T04:24:04.000Z' }}
                    isMarketOpen={true}
                />,
            );
            await act(async () => {
                vi.advanceTimersByTime(184000);
                await Promise.resolve();
            });
            expect(mockFetch).toHaveBeenCalledTimes(1);
            expect(screen.getByText('Next evaluation in 05:00')).toBeInTheDocument();

            await act(async () => {
                vi.advanceTimersByTime(15000);
                await Promise.resolve();
            });
            expect(mockFetch).toHaveBeenCalledTimes(1);
            expect(screen.getByText('Next evaluation in 04:45')).toBeInTheDocument();
        } finally {
            vi.useRealTimers();
        }
    });

    it('re-anchors from the SSE agent_turn updated_at, not client receipt time', async () => {
        class FakeEventSource {
            static instances: FakeEventSource[] = [];
            onopen: (() => void) | null = null;
            onerror: (() => void) | null = null;
            listeners: Record<string, ((e: MessageEvent) => void)[]> = {};
            addEventListener(type: string, handler: (e: MessageEvent) => void) {
                if (!this.listeners[type]) this.listeners[type] = [];
                this.listeners[type].push(handler);
            }
            emit(type: string, data: unknown) {
                const msg = new MessageEvent(type, { data: JSON.stringify(data) });
                for (const handler of this.listeners[type] ?? []) handler(msg);
            }
            close() {}
            constructor() {
                FakeEventSource.instances.push(this);
            }
        }
        vi.stubGlobal('EventSource', FakeEventSource);
        vi.useFakeTimers();
        vi.setSystemTime(new Date('2026-12-27T04:30:30.000Z'));
        const mockFetch = vi.mocked(fetchLiveIntradayTape);
        mockFetch.mockClear();
        try {
            render(
                <LiveAgentConsole
                    ticker="BTC/USD"
                    bars={mockBars}
                    agentState={{ ...btcState, timestamp: '2026-12-27T04:24:04.000Z' }}
                    isMarketOpen={true}
                />,
            );
            await act(async () => {
                await Promise.resolve();
            });
            expect(screen.getByText('Next evaluation in 00:00')).toBeInTheDocument();
            expect(mockFetch).toHaveBeenCalledTimes(1);

            act(() => {
                FakeEventSource.instances[0]?.emit('agent_turn', {
                    agent_state: {
                        action: 'HOLD',
                        conviction: 62,
                        thought: 'Delayed but timestamped turn',
                        marketDirection: 'NEUTRAL',
                        lastUpdated: '11:29 PM ET',
                    },
                    updated_at: '2026-12-27T04:29:04.000Z',
                });
            });

            // 04:29:04 + 5m = 04:34:04, so 3:34 remains at 04:30:30 (not 5:00 from receipt time)
            expect(screen.getByText('Next evaluation in 03:34')).toBeInTheDocument();

            await act(async () => {
                vi.advanceTimersByTime(15000);
                await Promise.resolve();
            });
            expect(mockFetch).toHaveBeenCalledTimes(1);

            await act(async () => {
                vi.advanceTimersByTime(199000);
                await Promise.resolve();
            });
            expect(screen.getByText('Next evaluation in 00:00')).toBeInTheDocument();
            expect(mockFetch).toHaveBeenCalledTimes(2);
        } finally {
            vi.useRealTimers();
            vi.unstubAllGlobals();
        }
    });

    it('renders SHORT action and passes negative short position into chart open-position legend', () => {
        render(
            <LiveAgentConsole
                ticker="SPY"
                bars={mockBars}
                agentState={{
                    ...mockAgentState,
                    action: 'SHORT',
                    marketDirection: 'BEARISH',
                    sentimentLabel: 'Shorting Breakdowns',
                    portfolio: {
                        total_equity: 10040,
                        cash_balance: 10000,
                        position_side: 'SHORT',
                        position_shares: -4,
                        position_cost_basis: 582.5,
                        position_market_value: 2290,
                        unrealized_pnl: 40,
                        realized_pnl: 0,
                    },
                }}
                isMarketOpen={true}
            />,
        );

        const stance = screen.getByTestId('active-agent-stance');
        expect(within(stance).getByText('SHORT')).toBeInTheDocument();
        expect(within(stance).getByText('SHORT 4 SPY (-22.8% alloc)')).toBeInTheDocument();
        expect(screen.getByTestId('open-position-legend')).toHaveTextContent('SHORT auto');
        expect(screen.getByTestId('open-position-legend')).toHaveTextContent('$582.50');
    });

    it('runs the 24/7 BTC evaluation countdown and refresh even when equity market is closed', async () => {
        vi.useFakeTimers();
        vi.setSystemTime(new Date('2026-12-27T04:26:00.000Z'));
        const mockFetch = vi.mocked(fetchLiveIntradayTape);
        mockFetch.mockClear();
        try {
            render(
                <LiveAgentConsole
                    ticker="BTC/USD"
                    bars={mockBars}
                    agentState={{ ...btcState, timestamp: '2026-12-27T04:24:04.000Z' }}
                    isMarketOpen={false}
                />,
            );
            expect(screen.getByText('LIVE 24/7')).toBeInTheDocument();
            expect(screen.getByText('Next evaluation in 03:04')).toBeInTheDocument();

            await act(async () => {
                vi.advanceTimersByTime(184000);
                await Promise.resolve();
            });
            expect(screen.getByText('Next evaluation in 00:00')).toBeInTheDocument();
            expect(mockFetch).toHaveBeenCalledTimes(1);
        } finally {
            vi.useRealTimers();
        }
    });
});
