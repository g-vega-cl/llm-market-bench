import type { ArenaPayload, PortfolioTrustAudit } from '@llm-market-bench/database';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { buildArenaFrame } from '../lib/arena-timeline';
import { ArenaChartPanel } from './ArenaChartPanel';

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
            {
                session_date: '2026-10-01',
                portfolio_id: 'p2',
                trust_rank: 2,
                verdict: 'NO EDGE',
                live_days: 72,
                days_needed: 210,
                total_trades: 40,
                excess_return_pct: 4.1,
                p_seq: 0.45,
                q_bh: 0.59,
                alpaca_match_pct: 72,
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
            {
                session_date: '2026-10-02',
                portfolio_id: 'p3',
                trust_rank: 2,
                verdict: 'COLLECTING DATA',
                live_days: 30,
                days_needed: 220,
                total_trades: 18,
                excess_return_pct: 5.0,
                p_seq: 0.75,
                q_bh: 0.65,
                alpaca_match_pct: 90,
            },
        ],
    },
    excessSeries: {
        p1: [
            { date: '2026-10-01', excessPct: 0 },
            { date: '2026-10-02', excessPct: 13.55 },
        ],
        p2: [
            { date: '2026-10-01', excessPct: 0 },
            { date: '2026-10-02', excessPct: -1.1 },
        ],
        p3: [{ date: '2026-10-02', excessPct: 0 }],
    },
    trades: [],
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
        p3: {
            portfolio_id: 'p3',
            owner_id: 'deepseek/deepseek-v4',
            name: 'DeepSeek V4',
            entity_type: 'llm',
            category_label: 'LLM',
        },
    },
};

const AUDITS: Record<string, PortfolioTrustAudit> = {
    p1: {
        portfolio_id: 'p1',
        as_of_date: '2026-10-02',
        computed_at: '2026-10-02T21:00:00Z',
        verdict: 'COLLECTING DATA',
        verdict_reason: '',
        live_days: 42,
        days_needed: 163,
        total_trades: 28,
        last_trade_at: '2026-10-02T15:55:00Z',
        portfolio_return_pct: 16,
        spy_return_pct: 2.45,
        excess_return_pct: 13.55,
        max_drawdown_pct: 3.1,
        info_ratio: 1.9,
        capm_alpha_annualized: 32,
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
        up_day_excess_bps: 12,
        down_day_excess_bps: 4,
        alpaca_match_pct: 74,
        alpaca_all_time_match_pct: 74,
        auditor_passed: true,
        auditor_checked_at: null,
    },
};

describe('ArenaChartPanel', () => {
    it('renders 180D framing, SPY = 0.0% baseline, synchronized SPY strip, grid legend, swap pulse, and zero speed toggle', () => {
        const onScrub = vi.fn();
        const onSelectPortfolio = vi.fn();
        const onTogglePlay = vi.fn();
        const spySeries = [
            { date: '2026-10-01', price: 500, cumReturnPct: 0 },
            { date: '2026-10-02', price: 525, cumReturnPct: 5 },
        ];
        const auditsWithEligible: Record<string, PortfolioTrustAudit> = {
            ...AUDITS,
            p2: {
                ...AUDITS.p1,
                portfolio_id: 'p2',
                verdict: 'NO EDGE',
                live_days: 72,
                total_trades: 40,
                alpaca_match_pct: 98,
                alpaca_all_time_match_pct: 98,
                excess_return_pct: 4.1,
                p_seq: 0.45,
            },
        };

        const frame = buildArenaFrame(PAYLOAD, 1, 'playhead', null);
        const { container } = render(
            <ArenaChartPanel
                payload={PAYLOAD}
                frame={frame}
                spySeries={spySeries}
                trustAudits={auditsWithEligible}
                isPlaying={true}
                isSwapDwelling={true}
                selectedPortfolioId={null}
                onTogglePlay={onTogglePlay}
                onScrub={onScrub}
                onSelectPortfolio={onSelectPortfolio}
            />,
        );

        const heading = screen.getByRole('heading', {
            level: 2,
            name: '180D All Portfolios vs SPY',
        });
        expect(heading).toHaveClass('type-headline-md');
        expect(heading.className).not.toContain('font-bold');
        const pauseBtn = screen.getByRole('button', { name: 'Pause' });
        expect(pauseBtn.className).toContain('min-w-28');
        expect(pauseBtn.className).toContain('rounded-sm');
        expect(pauseBtn.className).toContain('pointer-coarse:min-h-11');
        expect(screen.getByTestId('arena-session-readout').className).toContain('min-w-56');
        expect(screen.getByTestId('arena-significance-bar')).toHaveTextContent('0/2 PROMOTED');
        expect(screen.getByTestId('arena-significance-bar')).toHaveTextContent(
            '1/2 cleared Arena bar',
        );
        expect(screen.getByTestId('arena-significance-bar')).toHaveTextContent(
            "Chance it's luck 0.450",
        );
        expect(screen.getByTestId('arena-significance-bar')).toHaveTextContent('1 UNPROVEN');
        expect(screen.getByTestId('arena-significance-bar')).not.toHaveTextContent('NO EDGE');
        expect(screen.getByTestId('arena-significance-bar')).not.toHaveTextContent('72/163');
        expect(screen.getByTestId('arena-significance-bar')).not.toHaveTextContent('p_seq');
        expect(screen.queryByText('SPY = 0.0% BENCHMARK')).not.toBeInTheDocument();
        expect(screen.queryByText(/Active excess d_t = r_p - r_SPY/)).not.toBeInTheDocument();
        expect(screen.getByTestId('arena-spy-strip')).toBeInTheDocument();
        expect(screen.getByTestId('arena-spy-readout')).toHaveTextContent('SPY ACTUAL +5.0%');
        expect(screen.queryByRole('button', { name: /^[125]x$/ })).not.toBeInTheDocument();

        const chartSvg = screen.getByTestId('portfolio-comparison-svg');
        const sessionReadout = screen.getByTestId('arena-session-readout');
        const sigBar = screen.getByTestId('arena-significance-bar');
        expect(
            Boolean(chartSvg.compareDocumentPosition(sigBar) & Node.DOCUMENT_POSITION_FOLLOWING),
        ).toBe(true);
        expect(
            Boolean(
                sessionReadout.compareDocumentPosition(sigBar) & Node.DOCUMENT_POSITION_FOLLOWING,
            ),
        ).toBe(true);

        const legend = screen.getByTestId('arena-top5-legend');
        expect(legend.className).toContain('flex-nowrap');
        expect(legend.className).toContain('overflow-x-auto');
        expect(legend.className).toContain('scrollbar-hide');
        expect(legend.className).toContain('h-10');
        expect(legend.className).toContain('pointer-coarse:h-12');
        expect(legend.nextElementSibling).toHaveAttribute('data-testid', 'arena-exit-status');
        expect(legend.className).not.toContain('grid');
        expect(legend.className).not.toContain('min-h-48');
        expect(legend.innerHTML).not.toContain('max-w-64');
        expect(
            screen.queryByText(/Filtered to portfolios clearing the Arena bar/i),
        ).not.toBeInTheDocument();
        expect(screen.getByTestId('arena-significance-bar').textContent).not.toContain('·');
        expect(screen.getByText('#2 DeepSeek V4')).toBeInTheDocument();
        expect(screen.getByText('+0.0% [IN]')).toBeInTheDocument();

        const exitStatus = screen.getByTestId('arena-exit-status');
        expect(exitStatus).toHaveTextContent('SWAP: OUT Sys Sector Uncorr 7d -> IN DeepSeek V4');
        expect(exitStatus.className).toContain('text-accent');

        const exitingGroup = container.querySelector('[data-curve-status="exiting"]');
        expect(exitingGroup).toBeTruthy();
        expect(screen.getByText('[OUT]')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('button', { name: /#1 Gemini 3.5 Flash Lite/ }));
        expect(onSelectPortfolio).toHaveBeenCalledWith('p1');

        fireEvent.click(screen.getByRole('button', { name: 'Pause' }));
        expect(onTogglePlay).toHaveBeenCalledTimes(1);

        fireEvent.change(screen.getByLabelText('Scrub 180-day trading session'), {
            target: { value: '0' },
        });
        expect(onScrub).toHaveBeenCalledWith(0);
    });

    it('uses SVG clipPath and smoothly interpolated head marker during active playback', () => {
        const frame = buildArenaFrame(PAYLOAD, 0, 'playhead', null);
        const { container } = render(
            <ArenaChartPanel
                payload={PAYLOAD}
                frame={frame}
                trustAudits={AUDITS}
                isPlaying={true}
                playheadProgress={0.5}
                selectedPortfolioId={null}
                onTogglePlay={vi.fn()}
                onScrub={vi.fn()}
                onSelectPortfolio={vi.fn()}
            />,
        );

        expect(container.querySelector('clipPath')).toBeTruthy();
        const rects = Array.from(container.querySelectorAll('g[data-curve-status="active"] rect'));
        expect(rects.length).toBeGreaterThan(0);
        const playheadLine = container.querySelector('line[stroke="#1e1b2e"]');
        expect(playheadLine).toBeTruthy();
        const playheadX = Number(playheadLine?.getAttribute('x1'));
        const headCenterX = Number(rects[0]?.getAttribute('x')) + 3;
        expect(Math.abs(headCenterX - playheadX)).toBeLessThan(0.5);
    });

    it('keeps SVG clipPath and interpolated head marker aligned when paused mid-session', () => {
        const frame = buildArenaFrame(PAYLOAD, 0, 'playhead', null);
        const { container } = render(
            <ArenaChartPanel
                payload={PAYLOAD}
                frame={frame}
                trustAudits={AUDITS}
                isPlaying={false}
                playheadProgress={0.5}
                selectedPortfolioId={null}
                onTogglePlay={vi.fn()}
                onScrub={vi.fn()}
                onSelectPortfolio={vi.fn()}
            />,
        );

        expect(container.querySelector('clipPath')).toBeTruthy();
        const rects = Array.from(container.querySelectorAll('g[data-curve-status="active"] rect'));
        expect(rects.length).toBeGreaterThan(0);
        const playheadLine = container.querySelector('line[stroke="#1e1b2e"]');
        const playheadX = Number(playheadLine?.getAttribute('x1'));
        const headCenterX = Number(rects[0]?.getAttribute('x')) + 3;
        expect(Math.abs(headCenterX - playheadX)).toBeLessThan(0.5);
    });

    it('never leaks future SPY points past the playhead when paused on an integer session', () => {
        const frame = buildArenaFrame(PAYLOAD, 0, 'playhead', null);
        const spySeries = [
            { date: '2026-10-01', price: 500, cumReturnPct: 0 },
            { date: '2026-10-02', price: 525, cumReturnPct: 5 },
        ];
        const { container } = render(
            <ArenaChartPanel
                payload={PAYLOAD}
                frame={frame}
                spySeries={spySeries}
                trustAudits={AUDITS}
                isPlaying={false}
                playheadProgress={0}
                selectedPortfolioId={null}
                onTogglePlay={vi.fn()}
                onScrub={vi.fn()}
                onSelectPortfolio={vi.fn()}
            />,
        );

        const spyStrip = screen.getByTestId('arena-spy-strip');
        expect(screen.getByTestId('arena-spy-readout')).toHaveTextContent('SPY ACTUAL +0.0%');
        expect(screen.getByTestId('arena-spy-readout')).not.toHaveTextContent('+5.0%');
        expect(spyStrip.querySelector('g[clip-path]')?.getAttribute('clip-path')).toBeTruthy();
        const clipRect = container.querySelector('clipPath rect');
        const playheadLine = container.querySelector('line[stroke="#1e1b2e"]');
        expect(Number(clipRect?.getAttribute('width'))).toBeCloseTo(
            Number(playheadLine?.getAttribute('x1')),
            1,
        );
    });

    it('holds the chart box with a skeleton until the frame is measured, then draws at the measured width', () => {
        const originalResizeObserver = globalThis.ResizeObserver;
        let trigger: ((width: number, height: number) => void) | null = null;
        class ManualResizeObserver implements ResizeObserver {
            constructor(private readonly callback: ResizeObserverCallback) {}
            observe(target: Element) {
                trigger = (width, height) => {
                    this.callback(
                        [
                            {
                                target,
                                contentRect: {
                                    width,
                                    height,
                                    top: 0,
                                    left: 0,
                                    bottom: height,
                                    right: width,
                                    x: 0,
                                    y: 0,
                                    toJSON: () => ({}),
                                },
                            } as unknown as ResizeObserverEntry,
                        ],
                        this,
                    );
                };
            }
            unobserve() {}
            disconnect() {}
        }
        globalThis.ResizeObserver = ManualResizeObserver as unknown as typeof ResizeObserver;
        try {
            const frame = buildArenaFrame(PAYLOAD, 1, 'playhead', null);
            render(
                <ArenaChartPanel
                    payload={PAYLOAD}
                    frame={frame}
                    trustAudits={AUDITS}
                    isPlaying={false}
                    selectedPortfolioId={null}
                    onTogglePlay={vi.fn()}
                    onScrub={vi.fn()}
                    onSelectPortfolio={vi.fn()}
                />,
            );

            // No width yet (SSR + first hydrate): placeholder only, no 600-unit SVG.
            expect(screen.getByTestId('arena-chart-skeleton')).toHaveClass('h-84');
            expect(screen.queryByTestId('portfolio-comparison-svg')).not.toBeInTheDocument();

            act(() => {
                trigger?.(715, 336);
            });

            const svg = screen.getByTestId('portfolio-comparison-svg');
            expect(svg).toHaveAttribute('width', '715');
            expect(svg).toHaveAttribute('viewBox', '0 0 715 336');
            expect(screen.queryByTestId('arena-chart-skeleton')).not.toBeInTheDocument();
        } finally {
            globalThis.ResizeObserver = originalResizeObserver;
        }
    });

    it('matches empty state height to skeleton height (h-84) to avoid CLS', () => {
        const emptyPayload: ArenaPayload = {
            sessions: [],
            dailyTop5: {},
            excessSeries: {},
            trades: [],
            portfolios: {},
        };
        const emptyFrame = buildArenaFrame(emptyPayload, 0, 'playhead', null);
        render(
            <ArenaChartPanel
                payload={emptyPayload}
                frame={emptyFrame}
                trustAudits={{}}
                isPlaying={false}
                selectedPortfolioId={null}
                onTogglePlay={vi.fn()}
                onScrub={vi.fn()}
                onSelectPortfolio={vi.fn()}
            />,
        );
        const emptyText = screen.getByText(/Awaiting live portfolio performance history/i);
        expect(emptyText).toHaveClass('h-84');
    });

    it('captures the pointer while scrubbing so leaving the SVG does not break drag, and isolates a curve on mouse hover', () => {
        const onScrub = vi.fn();
        const frame = buildArenaFrame(PAYLOAD, 1, 'playhead', null);
        const { container } = render(
            <ArenaChartPanel
                payload={PAYLOAD}
                frame={frame}
                trustAudits={AUDITS}
                isPlaying={false}
                selectedPortfolioId={null}
                onTogglePlay={vi.fn()}
                onScrub={onScrub}
                onSelectPortfolio={vi.fn()}
            />,
        );

        const svg = screen.getByTestId('portfolio-comparison-svg') as unknown as SVGSVGElement;
        const captured = new Set<number>();
        const setPointerCapture = vi.fn((id: number) => {
            captured.add(id);
        });
        const releasePointerCapture = vi.fn((id: number) => {
            captured.delete(id);
        });
        const hasPointerCapture = vi.fn((id: number) => captured.has(id));
        svg.setPointerCapture = setPointerCapture;
        svg.releasePointerCapture = releasePointerCapture;
        svg.hasPointerCapture = hasPointerCapture;
        svg.getBoundingClientRect = () =>
            ({
                left: 0,
                top: 0,
                width: 600,
                height: 336,
                right: 600,
                bottom: 336,
                x: 0,
                y: 0,
                toJSON: () => ({}),
            }) as DOMRect;

        // Non-primary button (right-click) must not start a scrub drag.
        fireEvent.pointerDown(svg, { pointerId: 3, button: 2, clientX: 50 });
        expect(setPointerCapture).not.toHaveBeenCalled();
        expect(onScrub).not.toHaveBeenCalled();

        // Primary drag captures pointer and survives leaving SVG bounds.
        fireEvent.pointerDown(svg, { pointerId: 7, button: 0, clientX: 50 });
        expect(setPointerCapture).toHaveBeenCalledWith(7);
        fireEvent.pointerLeave(svg, { pointerId: 7 });
        fireEvent.pointerMove(svg, { pointerId: 7, clientX: 580 });
        expect(onScrub).toHaveBeenLastCalledWith(1);
        fireEvent.pointerUp(svg, { pointerId: 7 });
        expect(releasePointerCapture).toHaveBeenCalledWith(7);

        // Losing pointer capture (e.g. Alt-Tab / context menu) clears the drag latch cleanly.
        onScrub.mockClear();
        releasePointerCapture.mockClear();
        fireEvent.pointerDown(svg, { pointerId: 9, button: 0, clientX: 50 });
        captured.delete(9);
        fireEvent(svg, new Event('lostpointercapture', { bubbles: true }));
        onScrub.mockClear();
        fireEvent.pointerMove(svg, { pointerId: 9, clientX: 580 });
        expect(onScrub).not.toHaveBeenCalled();
        expect(releasePointerCapture).not.toHaveBeenCalled();

        // Hovering a legend item with a mouse pointer isolates that curve and dims siblings.
        const btn1 = screen.getByRole('button', { name: /#1 Gemini 3.5 Flash Lite/ });
        fireEvent.pointerEnter(btn1, { pointerType: 'mouse' });
        const curves = Array.from(container.querySelectorAll('g[data-curve-status]'));
        const opacities = curves.map((node) => node.getAttribute('opacity'));
        expect(opacities).toContain('0.25');
        fireEvent.pointerLeave(btn1, { pointerType: 'mouse' });
        const restored = Array.from(
            container.querySelectorAll(
                'g[data-curve-status="active"], g[data-curve-status="entering"]',
            ),
        ).map((node) => node.getAttribute('opacity'));
        expect(restored.every((op) => op === '1')).toBe(true);
    });

    it('shows the nearest collecting book and its distance to the verdict gate', () => {
        const frame = buildArenaFrame(PAYLOAD, 1, 'playhead', null);
        const leadingAudits: Record<string, PortfolioTrustAudit> = {
            p1: {
                ...AUDITS.p1,
                live_days: 59,
                total_trades: 12,
                alpaca_match_pct: 100,
                verdict: 'COLLECTING DATA',
            },
            p2: {
                ...AUDITS.p1,
                portfolio_id: 'p2',
                live_days: 72,
                total_trades: 40,
                alpaca_match_pct: 98,
                verdict: 'NO EDGE',
            },
            p3: {
                ...AUDITS.p1,
                portfolio_id: 'p3',
                live_days: 50,
                total_trades: 73,
                alpaca_match_pct: 100,
                verdict: 'COLLECTING DATA',
            },
        };
        render(
            <ArenaChartPanel
                payload={PAYLOAD}
                frame={frame}
                trustAudits={leadingAudits}
                isPlaying={false}
                selectedPortfolioId={null}
                onTogglePlay={vi.fn()}
                onScrub={vi.fn()}
                onSelectPortfolio={vi.fn()}
            />,
        );

        const row = screen.getByTestId('arena-next-verdict');
        expect(row).toHaveTextContent('Next verdict in 1 session:');
        expect(row).toHaveTextContent('Gemini 3.5 Flash Lite');
        expect(row).toHaveTextContent('59/60 sessions');
        expect(row).toHaveTextContent('12/10 trades');
        expect(row).toHaveTextContent('100% ledger');
        expect(row).toHaveTextContent('2/3 collecting');
        expect(screen.getByTestId('arena-significance-bar')).not.toHaveTextContent('Next verdict');
    });

    it('hides the next-verdict row when no book is collecting', () => {
        const frame = buildArenaFrame(PAYLOAD, 1, 'playhead', null);
        const settledAudits: Record<string, PortfolioTrustAudit> = {
            p1: {
                ...AUDITS.p1,
                live_days: 72,
                total_trades: 40,
                alpaca_match_pct: 98,
                verdict: 'NO EDGE',
            },
        };
        render(
            <ArenaChartPanel
                payload={PAYLOAD}
                frame={frame}
                trustAudits={settledAudits}
                isPlaying={false}
                selectedPortfolioId={null}
                onTogglePlay={vi.fn()}
                onScrub={vi.fn()}
                onSelectPortfolio={vi.fn()}
            />,
        );

        expect(screen.queryByTestId('arena-next-verdict')).not.toBeInTheDocument();
    });

    it('renders collision-avoided right-edge endpoint pills for active curves only', () => {
        const clusteredPayload: ArenaPayload = {
            ...PAYLOAD,
            dailyTop5: {
                '2026-10-01': [
                    { ...PAYLOAD.dailyTop5['2026-10-01'][0], portfolio_id: 'p1', trust_rank: 1 },
                    { ...PAYLOAD.dailyTop5['2026-10-01'][1], portfolio_id: 'p2', trust_rank: 2 },
                ],
                '2026-10-02': [
                    { ...PAYLOAD.dailyTop5['2026-10-02'][0], portfolio_id: 'p1', trust_rank: 1 },
                    { ...PAYLOAD.dailyTop5['2026-10-02'][1], portfolio_id: 'p3', trust_rank: 2 },
                ],
            },
            excessSeries: {
                p1: [
                    { date: '2026-10-01', excessPct: 0 },
                    { date: '2026-10-02', excessPct: 5.0 },
                ],
                p2: [
                    { date: '2026-10-01', excessPct: 0 },
                    { date: '2026-10-02', excessPct: -2.0 },
                ],
                p3: [
                    { date: '2026-10-01', excessPct: 0 },
                    { date: '2026-10-02', excessPct: 5.0 },
                ],
            },
        };
        const frame = buildArenaFrame(clusteredPayload, 1, 'playhead', null);
        render(
            <ArenaChartPanel
                payload={clusteredPayload}
                frame={frame}
                trustAudits={AUDITS}
                isPlaying={false}
                selectedPortfolioId={null}
                onTogglePlay={vi.fn()}
                onScrub={vi.fn()}
                onSelectPortfolio={vi.fn()}
            />,
        );

        const pillContainer = screen.getByTestId('arena-endpoint-pills');
        const pills = Array.from(pillContainer.querySelectorAll('[data-endpoint-pill]'));
        expect(pills.map((el) => el.getAttribute('data-endpoint-pill')).sort()).toEqual([
            'p1',
            'p3',
        ]);
        const ys = pills.map((el) => Number(el.getAttribute('data-pill-y'))).sort((a, b) => a - b);
        expect(ys[1] - ys[0]).toBeGreaterThanOrEqual(18);
        expect(pills[0]).toHaveTextContent('+5.0%');
        expect(pills[1]).toHaveTextContent('+5.0%');
    });

    it('renders rank 6+ curves muted without endpoint pills until selected', () => {
        const ids = ['p1', 'p2', 'p3', 'p4', 'p5', 'p6'];
        const manyPayload: ArenaPayload = {
            sessions: ['2026-10-01', '2026-10-02'],
            dailyTop5: {
                '2026-10-01': ids.map((id, idx) => ({
                    session_date: '2026-10-01',
                    portfolio_id: id,
                    trust_rank: idx + 1,
                    verdict: 'COLLECTING DATA' as const,
                    live_days: 20,
                    days_needed: 160,
                    total_trades: 10,
                    excess_return_pct: 6 - idx,
                    p_seq: 0.5,
                    q_bh: 0.5,
                    alpaca_match_pct: 90,
                })),
                '2026-10-02': ids.map((id, idx) => ({
                    session_date: '2026-10-02',
                    portfolio_id: id,
                    trust_rank: idx + 1,
                    verdict: 'COLLECTING DATA' as const,
                    live_days: 21,
                    days_needed: 160,
                    total_trades: 10,
                    excess_return_pct: 10 - idx * 2,
                    p_seq: 0.5,
                    q_bh: 0.5,
                    alpaca_match_pct: 90,
                })),
            },
            excessSeries: Object.fromEntries(
                ids.map((id, idx) => [
                    id,
                    [
                        { date: '2026-10-01', excessPct: 0 },
                        { date: '2026-10-02', excessPct: 10 - idx * 2 },
                    ],
                ]),
            ),
            trades: [],
            portfolios: Object.fromEntries(
                ids.map((id, idx) => [
                    id,
                    {
                        portfolio_id: id,
                        owner_id: `sys-book-${idx + 1}`,
                        name: `Book ${idx + 1}`,
                        entity_type: 'system' as const,
                        category_label: 'System' as const,
                    },
                ]),
            ),
        };
        const frame = buildArenaFrame(manyPayload, 1, 'playhead', null);
        const { rerender } = render(
            <ArenaChartPanel
                payload={manyPayload}
                frame={frame}
                trustAudits={{}}
                isPlaying={false}
                selectedPortfolioId={null}
                onTogglePlay={vi.fn()}
                onScrub={vi.fn()}
                onSelectPortfolio={vi.fn()}
            />,
        );

        expect(screen.getByTestId('arena-top5-legend')).toHaveTextContent('#6 Book 6');
        const initialPills = Array.from(
            screen.getByTestId('arena-endpoint-pills').querySelectorAll('[data-endpoint-pill]'),
        ).map((el) => el.getAttribute('data-endpoint-pill'));
        expect(initialPills).toHaveLength(5);
        expect(initialPills).not.toContain('p6');

        // Selecting rank 6 adds its endpoint pill so the focused line reads clearly.
        rerender(
            <ArenaChartPanel
                payload={manyPayload}
                frame={frame}
                trustAudits={{}}
                isPlaying={false}
                selectedPortfolioId="p6"
                onTogglePlay={vi.fn()}
                onScrub={vi.fn()}
                onSelectPortfolio={vi.fn()}
            />,
        );
        const selectedPills = Array.from(
            screen.getByTestId('arena-endpoint-pills').querySelectorAll('[data-endpoint-pill]'),
        ).map((el) => el.getAttribute('data-endpoint-pill'));
        expect(selectedPills).toContain('p6');
        expect(selectedPills).toHaveLength(6);
    });
});
