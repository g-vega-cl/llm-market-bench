import type {
    ArenaPayload,
    DailyLedgerSeal,
    PortfolioTrustAudit,
} from '@llm-market-bench/database';
import { act, fireEvent, render, screen } from '@testing-library/react';
import type * as React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { LeaderboardPage } from './LeaderboardPage';

const mockNavigate = vi.fn();

vi.mock('@tanstack/react-router', () => ({
    useNavigate: () => mockNavigate,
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

const makeTrustAudit = (over: Partial<PortfolioTrustAudit>): PortfolioTrustAudit => ({
    portfolio_id: 'p1',
    as_of_date: '2026-12-12',
    computed_at: '2026-12-12T21:00:00Z',
    verdict: 'COLLECTING DATA',
    verdict_reason: '',
    live_days: 42,
    days_needed: 163,
    total_trades: 28,
    last_trade_at: '2026-12-12T15:58:00Z',
    portfolio_return_pct: 15.0,
    spy_return_pct: 1.45,
    excess_return_pct: 13.55,
    max_drawdown_pct: 3.2,
    info_ratio: 1.9,
    capm_alpha_annualized: 32.0,
    capm_beta: 0.0,
    p_hac: 0.055,
    p_boot: 0.06,
    p_seq: 0.796,
    q_bh: 0.584,
    p_holm: 0.9,
    cohort_size: 2,
    is_decaying: false,
    cusum_z: 0,
    rolling_60d_excess_pct: 13.55,
    up_day_excess_bps: 10,
    down_day_excess_bps: 2,
    alpaca_match_pct: 74,
    alpaca_all_time_match_pct: 74,
    auditor_passed: true,
    auditor_checked_at: null,
    ...over,
});

const ARENA_PAYLOAD: ArenaPayload = {
    sessions: ['2026-12-11', '2026-12-12'],
    dailyTop5: {
        '2026-12-11': [
            {
                session_date: '2026-12-11',
                portfolio_id: 'p2',
                trust_rank: 1,
                verdict: 'NO EDGE',
                live_days: 72,
                days_needed: 210,
                total_trades: 40,
                excess_return_pct: 4.1,
                p_seq: 0.42,
                q_bh: 0.59,
                alpaca_match_pct: 72,
            },
        ],
        '2026-12-12': [
            {
                session_date: '2026-12-12',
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
            { date: '2026-12-11', excessPct: 0 },
            { date: '2026-12-12', excessPct: 13.55 },
        ],
        p2: [
            { date: '2026-12-11', excessPct: 0 },
            { date: '2026-12-12', excessPct: 4.52 },
        ],
    },
    trades: [
        {
            id: 'tr-latest',
            portfolio_id: 'p1',
            ticker: 'SPY',
            signal: 'BUY',
            quantity: 45,
            price: 598.4,
            executed_at: '2026-12-12T15:58:04-05:00',
            alpaca_status: 'FILLED',
            alpaca_order_id: 'alp-94821',
            base_tx_hash: '0x1111aaaa',
            anchor_lag_seconds: 9,
            reasoning_excerpt: 'Bear Flattener tilt; SPY accumulation capped.',
        },
        {
            id: 'tr-earlier',
            portfolio_id: 'p2',
            ticker: 'MSFT',
            signal: 'BUY',
            quantity: 20,
            price: 446.8,
            executed_at: '2026-12-11T14:55:11-05:00',
            alpaca_status: 'FILLED',
            alpaca_order_id: 'alp-94788',
            base_tx_hash: '0x2222bbbb',
            anchor_lag_seconds: 15,
            reasoning_excerpt: 'Sector dispersion rebalance.',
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
        p2: {
            portfolio_id: 'p2',
            owner_id: 'sys-sector-uncorr-7d',
            name: 'Sys Sector Uncorr 7d',
            entity_type: 'system',
            category_label: 'System',
        },
    },
};

const SEAL: DailyLedgerSeal = {
    id: 'seal-1',
    session_date: '2026-12-12',
    seal_kind: 'daily',
    prev_seal_root: null,
    merkle_root: 'abcdef1234567890',
    trade_count: 16,
    attestation_count: 16,
    portfolio_count: 43,
    base_tx_hash: '0x9999',
    base_nonce: 4,
    base_block_number: 12345,
    base_block_timestamp: '2026-12-12T21:10:00Z',
    anchor_address: '0x3542C9D8A0516D809Caa4C1CdCf2dcD6c96623C7',
    ots_status: 'CONFIRMED',
    ots_proof_b64: null,
    btc_block_height: 890123,
    btc_block_time: '2026-12-12T22:00:00Z',
    github_commit_sha: 'deadbeef',
    sealed_at: '2026-12-12T21:10:00Z',
    upgraded_at: '2026-12-12T22:05:00Z',
};

describe('LeaderboardPage live Top-5 arena', () => {
    beforeEach(() => {
        mockNavigate.mockClear();
        Object.defineProperty(window, 'matchMedia', {
            writable: true,
            value: vi.fn().mockImplementation((query: string) => ({
                matches: query === '(prefers-reduced-motion: reduce)',
                media: query,
                onchange: null,
                addEventListener: vi.fn(),
                removeEventListener: vi.fn(),
                addListener: vi.fn(),
                removeListener: vi.fn(),
                dispatchEvent: vi.fn(),
            })),
        });
    });

    it('renders honest paper-trading framing, above-fold significance gate, two-sided arena, audits table, and footer stage', () => {
        const audits = {
            p1: makeTrustAudit({ portfolio_id: 'p1', excess_return_pct: 13.55, p_seq: 0.796 }),
            p2: makeTrustAudit({
                portfolio_id: 'p2',
                verdict: 'NO EDGE',
                live_days: 73,
                days_needed: 210,
                excess_return_pct: 4.52,
                p_seq: 0.412,
            }),
        };

        render(
            <LeaderboardPage
                initialTrustAudits={audits}
                initialLatestSeal={SEAL}
                initialArenaPayload={ARENA_PAYLOAD}
                initialHeaderStats={[
                    {
                        windowDays: 1,
                        anchorDate: null,
                        asOf: null,
                        cohortSize: 0,
                        bestExcessPct: null,
                        avgExcessPct: null,
                        medExcessPct: null,
                        spyPct: null,
                    },
                    {
                        windowDays: 7,
                        anchorDate: '2026-12-09',
                        asOf: '2026-12-16',
                        cohortSize: 24,
                        bestExcessPct: 7.32,
                        avgExcessPct: 3.97,
                        medExcessPct: 3.91,
                        spyPct: -3.89,
                    },
                    {
                        windowDays: 30,
                        anchorDate: '2026-11-16',
                        asOf: '2026-12-16',
                        cohortSize: 24,
                        bestExcessPct: 13.62,
                        avgExcessPct: 6.49,
                        medExcessPct: 6.6,
                        spyPct: -5.86,
                    },
                    {
                        windowDays: 90,
                        anchorDate: '2026-09-17',
                        asOf: '2026-12-16',
                        cohortSize: 11,
                        bestExcessPct: 18.4,
                        avgExcessPct: 1.3,
                        medExcessPct: 0.4,
                        spyPct: 3.8,
                    },
                    {
                        windowDays: 0,
                        anchorDate: null,
                        asOf: '2026-12-16',
                        cohortSize: 24,
                        bestExcessPct: 31.3,
                        avgExcessPct: 4.2,
                        medExcessPct: 1.9,
                        spyPct: null,
                    },
                ]}
            />,
        );

        expect(
            screen.queryByRole('heading', { level: 1, name: 'Can AI outperform the market?' }),
        ).toBeNull();
        expect(screen.getByRole('heading', { level: 1 })).toHaveClass('sr-only');
        const cohortPlot = screen.getByTestId('cohort-distribution-card');
        const chartHeading = screen.getByRole('heading', {
            level: 2,
            name: '180D All Portfolios vs SPY',
        });
        expect(
            cohortPlot.compareDocumentPosition(chartHeading) & Node.DOCUMENT_POSITION_FOLLOWING,
        ).toBeTruthy();
        expect(screen.getByTestId('cohort-dot-readout')).toHaveTextContent('Gemini 3.5 Flash Lite');
        expect(screen.queryByText(/Alpaca paper accounts vs SPY/i)).not.toBeInTheDocument();
        expect(screen.queryByText(/real capital/i)).not.toBeInTheDocument();
        expect(screen.getByRole('columnheader', { name: 'vs SPY' })).toBeInTheDocument();
        expect(screen.getByRole('table', { name: 'vs SPY' })).toHaveTextContent(
            'Best—+7.3%+13.6%+18.4%+31.3%',
        );
        expect(screen.getByTestId('homepage-header-bar')).toHaveTextContent('+13.6%');
        expect(screen.getByTestId('homepage-header-bar')).toHaveTextContent('+31.3%');
        expect(screen.getByTestId('homepage-header-bar')).toHaveTextContent('vs SPY');
        expect(screen.queryByRole('link', { name: /books/i })).not.toBeInTheDocument();
        expect(screen.getByTestId('homepage-header-bar')).not.toHaveTextContent(
            "24 books' excess vs SPY:",
        );
        expect(screen.getByTestId('homepage-header-bar')).not.toHaveTextContent('SPY: -5.86%');

        // Each receipt fragment is its own trough so the strip can wrap between
        // them instead of overflowing the section on narrow viewports.
        expect(screen.getByText('56 fills')).toBeInTheDocument();
        expect(screen.getByText('independent ledger 74%')).toBeInTheDocument();
        expect(screen.getByText('since Dec 14 · all-time 74%')).toBeInTheDocument();
        expect(screen.queryByText('Live / Needed')).not.toBeInTheDocument();
        expect(screen.queryByText(/Alpaca/)).not.toBeInTheDocument();
        expect(
            screen.queryByRole('region', { name: 'Featured standings' }),
        ).not.toBeInTheDocument();
        expect(screen.getByTestId('arena-top5-legend')).toBeInTheDocument();
        expect(screen.getByTestId('arena-significance-bar')).toHaveTextContent('0/2 PROMOTED');
        expect(screen.getByTestId('arena-session-readout')).toHaveTextContent(
            'Session 2 / 2 · 2026-12-12',
        );
        expect(screen.getByTestId('arena-receipts-list')).toHaveTextContent('SPY');
        expect(screen.getByRole('button', { name: 'Replay 180D' })).toBeInTheDocument();
        expect(screen.getByTestId('arena-tape-subtitle')).toHaveTextContent(
            'Session 2 · 2026-12-12',
        );
        expect(
            screen.queryByRole('tablist', { name: 'Trade receipts mode' }),
        ).not.toBeInTheDocument();
        expect(screen.queryByRole('tab', { name: 'Playhead' })).not.toBeInTheDocument();
        expect(screen.queryByRole('tab', { name: 'Latest' })).not.toBeInTheDocument();

        // Scrubbing back to Session 1 switches Top 5 to p2 and the synced tape to playhead mode (MSFT).
        fireEvent.change(screen.getByLabelText('Scrub 180-day trading session'), {
            target: { value: '0' },
        });
        expect(screen.getByTestId('arena-session-readout')).toHaveTextContent(
            'Session 1 / 2 · 2026-12-11',
        );
        expect(screen.getByTestId('arena-receipts-list')).toHaveTextContent('MSFT');
        expect(screen.getByTestId('arena-receipts-list')).not.toHaveTextContent('SPY');
        expect(screen.getByRole('button', { name: 'Play' })).toBeInTheDocument();
        expect(screen.getByTestId('arena-tape-subtitle')).toHaveTextContent(
            'Session 1 · 2026-12-11',
        );

        // Returning to the last session (button says Replay) restores newest/live fills.
        fireEvent.change(screen.getByLabelText('Scrub 180-day trading session'), {
            target: { value: '1' },
        });
        expect(screen.getByRole('button', { name: 'Replay 180D' })).toBeInTheDocument();
        expect(screen.getByTestId('arena-receipts-list')).toHaveTextContent('SPY');
        expect(screen.getByTestId('arena-tape-subtitle')).toHaveTextContent(
            'Session 2 · 2026-12-12',
        );

        // Footer keeps the Cedar Ridge stage with Base + BTC seal and methodology link.
        expect(screen.getByText(/Base \+ BTC #890,123/)).toBeInTheDocument();
        expect(screen.getByRole('link', { name: /Methodology/ })).toHaveAttribute(
            'href',
            '/how-it-works',
        );
    });

    it('hides live-trader fills on the trade tape by default and links to the live portfolios page', () => {
        const liveRow = {
            session_date: '2026-12-12',
            portfolio_id: 'p-live',
            trust_rank: 2,
            verdict: 'COLLECTING DATA' as const,
            live_days: 42,
            days_needed: 163,
            total_trades: 28,
            excess_return_pct: 5,
            p_seq: 0.7,
            q_bh: 0.6,
            alpaca_match_pct: 100,
        };
        const payload: ArenaPayload = {
            ...ARENA_PAYLOAD,
            dailyTop5: {
                ...ARENA_PAYLOAD.dailyTop5,
                '2026-12-12': [...ARENA_PAYLOAD.dailyTop5['2026-12-12'], liveRow],
            },
            excessSeries: {
                ...ARENA_PAYLOAD.excessSeries,
                'p-live': [
                    { date: '2026-12-11', excessPct: 0 },
                    { date: '2026-12-12', excessPct: 5 },
                ],
            },
            trades: [
                ...ARENA_PAYLOAD.trades,
                {
                    ...ARENA_PAYLOAD.trades[0],
                    id: 'tr-live',
                    portfolio_id: 'p-live',
                    ticker: 'BTC/USD',
                    executed_at: '2026-12-12T16:00:00-05:00',
                    reasoning_excerpt: 'Live BTC swing re-entry.',
                },
            ],
            portfolios: {
                ...ARENA_PAYLOAD.portfolios,
                'p-live': {
                    portfolio_id: 'p-live',
                    owner_id: 'live-btc-trader',
                    name: 'Live BTC Auto-Go',
                    entity_type: 'system',
                    category_label: 'System',
                },
            },
        };
        render(
            <LeaderboardPage
                initialTrustAudits={{ p1: makeTrustAudit({ portfolio_id: 'p1' }) }}
                initialLatestSeal={SEAL}
                initialArenaPayload={payload}
            />,
        );
        const list = screen.getByTestId('arena-receipts-list');
        expect(list).toHaveTextContent('SPY');
        expect(list).not.toHaveTextContent('BTC/USD');
        expect(screen.queryByRole('button', { name: 'Show live trades' })).not.toBeInTheDocument();
        const liveLink = screen.getByRole('link', { name: /Live portfolios/ });
        expect(liveLink).toHaveAttribute('href', '/live-trader');
    });

    it('derives latest tape fills from the last session, including fills after the session date', () => {
        const payload: ArenaPayload = {
            ...ARENA_PAYLOAD,
            trades: [
                ...ARENA_PAYLOAD.trades,
                {
                    ...ARENA_PAYLOAD.trades[0],
                    id: 'tr-post-session',
                    ticker: 'NVDA',
                    executed_at: '2026-12-13T09:35:00-05:00',
                    reasoning_excerpt: 'Overnight live fill after the last recorded session.',
                },
            ],
        };
        render(
            <LeaderboardPage
                initialTrustAudits={{ p1: makeTrustAudit({ portfolio_id: 'p1' }) }}
                initialLatestSeal={SEAL}
                initialArenaPayload={payload}
            />,
        );
        expect(screen.getByRole('button', { name: 'Replay 180D' })).toBeInTheDocument();
        expect(screen.getByTestId('arena-receipts-list')).toHaveTextContent('NVDA');

        fireEvent.change(screen.getByLabelText('Scrub 180-day trading session'), {
            target: { value: '0' },
        });
        const scrubbedList = screen.getByTestId('arena-receipts-list');
        expect(scrubbedList).not.toHaveTextContent('NVDA');
        expect(scrubbedList).toHaveTextContent('MSFT');
        expect(screen.getByRole('button', { name: 'Play' })).toBeInTheDocument();
    });
});

function buildMultiSessionPayload(count: number): ArenaPayload {
    const sessions = Array.from({ length: count }, (_, idx) => {
        const day = String(idx + 1).padStart(2, '0');
        return `2026-10-${day}`;
    });
    const dailyTop5: ArenaPayload['dailyTop5'] = {};
    const p1Series: Array<{ date: string; excessPct: number }> = [];
    const p2Series: Array<{ date: string; excessPct: number }> = [];

    sessions.forEach((date, idx) => {
        p1Series.push({ date, excessPct: idx * 0.8 });
        p2Series.push({ date, excessPct: idx * 0.3 });
        dailyTop5[date] = [
            {
                session_date: date,
                portfolio_id: 'p1',
                trust_rank: 1,
                verdict: 'COLLECTING DATA',
                live_days: idx + 1,
                days_needed: 163,
                total_trades: idx + 1,
                excess_return_pct: idx * 0.8,
                p_seq: 0.796,
                q_bh: 0.584,
                alpaca_match_pct: 74,
            },
            {
                session_date: date,
                portfolio_id: 'p2',
                trust_rank: 2,
                verdict: 'NO EDGE',
                live_days: idx + 20,
                days_needed: 210,
                total_trades: idx + 5,
                excess_return_pct: idx * 0.3,
                p_seq: 0.412,
                q_bh: 0.584,
                alpaca_match_pct: 72,
            },
        ];
    });

    return {
        sessions,
        dailyTop5,
        excessSeries: { p1: p1Series, p2: p2Series },
        trades: ARENA_PAYLOAD.trades,
        portfolios: ARENA_PAYLOAD.portfolios,
    };
}

function buildMultiSessionWithSwapPayload(count: number, swapIdx: number): ArenaPayload {
    const base = buildMultiSessionPayload(count);
    const p3Series = base.sessions.slice(swapIdx).map((date, idx) => ({
        date,
        excessPct: idx * 0.6,
    }));
    const dailyTop5 = { ...base.dailyTop5 };
    base.sessions.forEach((date, idx) => {
        if (idx >= swapIdx) {
            dailyTop5[date] = [
                base.dailyTop5[date][0],
                {
                    ...base.dailyTop5[date][1],
                    portfolio_id: 'p3',
                },
            ];
        }
    });
    return {
        ...base,
        dailyTop5,
        excessSeries: { ...base.excessSeries, p3: p3Series },
        portfolios: {
            ...base.portfolios,
            p3: {
                portfolio_id: 'p3',
                owner_id: 'deepseek/deepseek-v4',
                name: 'DeepSeek V4',
                entity_type: 'llm',
                category_label: 'LLM',
            },
        },
    };
}

describe('LeaderboardPage settled-first load and on-demand 16s RAF replay', () => {
    let nowMs = 0;
    let nextRafId = 1;
    let rafQueue = new Map<number, FrameRequestCallback>();

    beforeEach(() => {
        nowMs = 0;
        nextRafId = 1;
        rafQueue = new Map();
        window.sessionStorage.clear();
        Object.defineProperty(window, 'matchMedia', {
            writable: true,
            value: vi.fn().mockImplementation((query: string) => ({
                matches: false,
                media: query,
                onchange: null,
                addEventListener: vi.fn(),
                removeEventListener: vi.fn(),
                addListener: vi.fn(),
                removeListener: vi.fn(),
                dispatchEvent: vi.fn(),
            })),
        });
        vi.spyOn(performance, 'now').mockImplementation(() => nowMs);
        vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => {
            const id = nextRafId++;
            rafQueue.set(id, cb);
            return id;
        });
        vi.spyOn(window, 'cancelAnimationFrame').mockImplementation((id) => {
            rafQueue.delete(id);
        });
    });

    afterEach(() => {
        vi.restoreAllMocks();
    });

    const stepRaf = (deltaMs: number) => {
        nowMs += deltaMs;
        const batch = Array.from(rafQueue.entries());
        rafQueue.clear();
        for (const [, cb] of batch) {
            cb(nowMs);
        }
    };

    const readSessionNumber = () => {
        const text = screen.getByTestId('arena-session-readout').textContent ?? '';
        const match = text.match(/Session (\d+) \/ 15/);
        return match ? Number.parseInt(match[1], 10) : -1;
    };

    const renderPlaybackPage = () =>
        render(
            <LeaderboardPage
                initialTrustAudits={{
                    p1: makeTrustAudit({ portfolio_id: 'p1', excess_return_pct: 11.2 }),
                    p2: makeTrustAudit({ portfolio_id: 'p2', excess_return_pct: 4.2 }),
                    p3: makeTrustAudit({ portfolio_id: 'p3', excess_return_pct: 6.0 }),
                }}
                initialLatestSeal={SEAL}
                initialArenaPayload={buildMultiSessionWithSwapPayload(15, 5)}
            />,
        );

    it('opens settled on the latest session with no mount autoplay, then replays on demand with swap dwells', () => {
        renderPlaybackPage();

        // First visit lands directly on today's live session with no mount RAF loop.
        expect(screen.getByTestId('arena-session-readout')).toHaveTextContent('Session 15 / 15');
        expect(screen.getByRole('button', { name: 'Replay 180D' })).toBeInTheDocument();
        expect(rafQueue.size).toBe(0);
        expect(screen.queryByRole('button', { name: /^[125]x$/ })).not.toBeInTheDocument();

        // Clicking Replay 180D starts the 16s one-shot sweep from Session 1.
        fireEvent.click(screen.getByRole('button', { name: 'Replay 180D' }));
        expect(readSessionNumber()).toBe(1);
        expect(screen.getByRole('button', { name: 'Pause' })).toBeInTheDocument();

        // Advance smoothly until the playhead crosses swap session index 5 (Session 6 / 15).
        const observed: number[] = [];
        for (let step = 0; step < 30; step++) {
            act(() => {
                stepRaf(400);
            });
            observed.push(readSessionNumber());
            if (screen.getByTestId('arena-exit-status').textContent?.includes('SWAP:')) break;
        }
        for (let i = 1; i < observed.length; i++) {
            expect(observed[i]).toBeGreaterThanOrEqual(observed[i - 1]);
        }
        expect(readSessionNumber()).toBe(6);
        expect(screen.getByTestId('arena-exit-status')).toHaveTextContent(
            'SWAP: OUT Sys Sector Uncorr 7d -> IN DeepSeek V4',
        );

        // During the 900ms swap dwell, advancing 500ms keeps the playhead pinned at Session 6.
        act(() => {
            stepRaf(500);
        });
        expect(readSessionNumber()).toBe(6);

        // After the remaining dwell finishes, playback resumes forward cleanly to Session 15.
        for (let step = 0; step < 30; step++) {
            act(() => {
                stepRaf(500);
            });
            if (readSessionNumber() === 15) break;
        }
        expect(readSessionNumber()).toBe(15);

        // The sweep is one-shot: it settles on Session 15 instead of looping back to Session 1.
        act(() => {
            stepRaf(4000);
        });
        expect(readSessionNumber()).toBe(15);
        expect(screen.getByRole('button', { name: 'Replay 180D' })).toBeInTheDocument();

        // Starting another pass and clicking a legend model pauses mid-sweep.
        fireEvent.click(screen.getByRole('button', { name: 'Replay 180D' }));
        expect(readSessionNumber()).toBe(1);
        act(() => {
            stepRaf(1200);
        });
        expect(readSessionNumber()).toBeGreaterThan(1);
        fireEvent.click(screen.getByRole('button', { name: /#1 Gemini 3.5 Flash Lite/ }));
        expect(screen.getByRole('button', { name: 'Play' })).toBeInTheDocument();
        const frozenSession = readSessionNumber();
        act(() => {
            stepRaf(3000);
        });
        expect(readSessionNumber()).toBe(frozenSession);
    });

    it('renders the S&P 500 benchmark strip directly below the vs SPY header', () => {
        render(
            <LeaderboardPage
                initialHeaderStats={[]}
                initialBenchmark={{ todayPct: 2.37, weekPct: -0.22 }}
            />,
        );

        const header = screen.getByTestId('homepage-header-bar');
        const strip = screen.getByTestId('sp-benchmark-strip');
        expect(
            header.compareDocumentPosition(strip) & Node.DOCUMENT_POSITION_FOLLOWING,
        ).toBeTruthy();
        expect(strip).toHaveTextContent('S&P 500 Benchmark');
        expect(strip).toHaveTextContent('+2.37%');
        expect(strip).toHaveTextContent('-0.22%');
    });
});
