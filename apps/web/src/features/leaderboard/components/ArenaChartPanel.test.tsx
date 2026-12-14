import type { ArenaPayload, PortfolioTrustAudit } from '@llm-market-bench/database';
import { fireEvent, render, screen } from '@testing-library/react';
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
            owner_id: 'google/gemini-3.5-flash-lite',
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
        auditor_passed: true,
        auditor_checked_at: null,
    },
};

describe('ArenaChartPanel', () => {
    it('renders above-the-fold significance gate, SPY 0% baseline, and entering/exiting Top 5 cues', () => {
        const onScrub = vi.fn();
        const onSelectPortfolio = vi.fn();
        const onTogglePlay = vi.fn();
        const onCycleSpeed = vi.fn();

        const frame = buildArenaFrame(PAYLOAD, 1, 'playhead', null);
        const { container } = render(
            <ArenaChartPanel
                payload={PAYLOAD}
                frame={frame}
                trustAudits={AUDITS}
                isPlaying={false}
                speed={1}
                selectedPortfolioId={null}
                onTogglePlay={onTogglePlay}
                onCycleSpeed={onCycleSpeed}
                onScrub={onScrub}
                onSelectPortfolio={onSelectPortfolio}
            />,
        );

        expect(screen.getByTestId('arena-significance-bar')).toHaveTextContent('0/1 PROMOTED');
        expect(screen.getByTestId('arena-significance-bar')).toHaveTextContent('p_seq 0.796');
        expect(screen.getByText('SPY 0.0%')).toBeInTheDocument();
        expect(screen.getByText(/DeepSeek V4.*\+0\.0% \[IN\]/)).toBeInTheDocument();
        expect(screen.getByText(/Exited Top 5: Sys Sector Uncorr 7d/)).toBeInTheDocument();

        const exitingGroup = container.querySelector('[data-curve-status="exiting"]');
        expect(exitingGroup).toBeTruthy();

        fireEvent.click(screen.getByRole('button', { name: /#1 Gemini 3.5 Flash Lite/ }));
        expect(onSelectPortfolio).toHaveBeenCalledWith('p1');

        fireEvent.click(screen.getByRole('button', { name: 'Replay' }));
        expect(onTogglePlay).toHaveBeenCalledTimes(1);

        fireEvent.change(screen.getByLabelText('Scrub 90-day trading session'), {
            target: { value: '0' },
        });
        expect(onScrub).toHaveBeenCalledWith(0);
        expect(screen.getByTestId('arena-exit-status')).toBeInTheDocument();
    });

    it('uses SVG clipPath and smoothly interpolated head marker during active Replay playback', () => {
        const frame = buildArenaFrame(PAYLOAD, 0, 'playhead', null);
        const { container } = render(
            <ArenaChartPanel
                payload={PAYLOAD}
                frame={frame}
                trustAudits={AUDITS}
                isPlaying={true}
                playheadProgress={0.5}
                speed={1}
                selectedPortfolioId={null}
                onTogglePlay={vi.fn()}
                onCycleSpeed={vi.fn()}
                onScrub={vi.fn()}
                onSelectPortfolio={vi.fn()}
            />,
        );

        expect(container.querySelector('clipPath')).toBeTruthy();
        const rects = Array.from(container.querySelectorAll('g[data-curve-status="active"] rect'));
        expect(rects.length).toBeGreaterThan(0);
        const playheadLine = container.querySelector('line[stroke="#f0a830"]');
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
                speed={1}
                selectedPortfolioId={null}
                onTogglePlay={vi.fn()}
                onCycleSpeed={vi.fn()}
                onScrub={vi.fn()}
                onSelectPortfolio={vi.fn()}
            />,
        );

        expect(container.querySelector('clipPath')).toBeTruthy();
        const rects = Array.from(container.querySelectorAll('g[data-curve-status="active"] rect'));
        expect(rects.length).toBeGreaterThan(0);
        const playheadLine = container.querySelector('line[stroke="#f0a830"]');
        const playheadX = Number(playheadLine?.getAttribute('x1'));
        const headCenterX = Number(rects[0]?.getAttribute('x')) + 3;
        expect(Math.abs(headCenterX - playheadX)).toBeLessThan(0.5);
    });
});
