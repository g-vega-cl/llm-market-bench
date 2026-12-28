import { fireEvent, render, screen } from '@testing-library/react';
import type React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { SwarmLabView } from './SwarmLabView';
import type { SwarmDashboardPayload } from './types';

vi.mock('@tanstack/react-router', async () => {
    const actual = await vi.importActual('@tanstack/react-router');
    return {
        ...actual,
        Link: ({
            to,
            children,
            className,
        }: {
            to: string;
            children: React.ReactNode;
            className?: string;
        }) => (
            <a href={to} className={className}>
                {children}
            </a>
        ),
    };
});

const SAMPLE_PAYLOAD: SwarmDashboardPayload = {
    activeStaggerBatch: 2,
    isSchemaReady: true,
    asOf: '2026-12-27',
    books: [
        {
            slot: {
                owner_id: 'swarm-exp-momentum',
                portfolio_id: 'p-1',
                lane: 'daily_portfolio',
                role: 'exploratory',
                display_name: 'Momentum Trend',
                mirrored_target: null,
                mirrored_track_id: null,
                archetype: 'momentum_trend',
                charter: 'Ride confirmed multi-week relative strength leaders.',
                stagger_batch: 0,
                lifecycle_state: 'graduate_candidate',
                epoch_number: 1,
                cycle_started_at: '2026-10-01',
                consecutive_neg_cycles: 0,
                last_safety_check_at: '2026-12-27T01:00:00Z',
                last_monthly_review_at: '2026-12-20T01:00:00Z',
                active_variant_tag: 'v-mom-3',
            },
            totalEquity: 11850,
            cashBalance: 2200,
            returnPct: 18.5,
            trust: {
                portfolio_id: 'p-1',
                owner_id: 'swarm-exp-momentum',
                as_of_date: '2026-12-27',
                verdict: 'GRADUATE CANDIDATE',
                verdict_reason: 'Clears 60+ live days and isolated swarm Holm/BH bar.',
                live_days: 68,
                days_needed: 55,
                total_trades: 21,
                last_trade_at: '2026-12-26T15:00:00Z',
                portfolio_return_pct: 18.5,
                spy_return_pct: 4.2,
                excess_return_pct: 14.3,
                max_drawdown_pct: 3.1,
                info_ratio: 1.9,
                capm_alpha_annualized: 28.4,
                capm_beta: 0.92,
                p_seq: 0.012,
                q_bh: 0.024,
                p_holm: 0.031,
                is_decaying: false,
                cohort_size: 30,
                trust_rank: 1,
            },
            recentTurns: [
                {
                    id: 'turn-1',
                    owner_id: 'swarm-exp-momentum',
                    epoch_number: 1,
                    session_date: '2026-12-26',
                    prompt_variant_tag: 'v-mom-3',
                    status: 'ok',
                    decisions_count: 2,
                    trades_executed: 1,
                    tool_calls_count: 4,
                    tool_failures_count: 0,
                    summary: 'Bought NVDA on relative strength breakout',
                    error_message: null,
                    created_at: '2026-12-26T15:15:00Z',
                },
            ],
            activePrompt: {
                variant_tag: 'v-mom-3',
                prompt_name: 'SWARM_CORE_ANALYSIS_SYSTEM_PROMPT',
                track_id: 'swarm-exp-momentum',
                status: 'active',
                experiment_type: 'incremental',
                prompt_content: 'FULL SYSTEM PROMPT TEXT FOR MOMENTUM TREND',
                change_description: 'Tightened breakout confirmation rule.',
                parent_tag: 'v-mom-2',
                score_z: 1.42,
                excess_return_pct: 5.1,
                selected_prompt_blocks: ['let_winners_run', 'cut_losers_fast'],
                research_insight: 'Momentum leaders held gains better with trailing stops.',
                created_at: '2026-12-20T01:00:00Z',
            },
            promptHistory: [
                {
                    variant_tag: 'v-mom-3',
                    prompt_name: 'SWARM_CORE_ANALYSIS_SYSTEM_PROMPT',
                    track_id: 'swarm-exp-momentum',
                    status: 'active',
                    experiment_type: 'incremental',
                    prompt_content: 'FULL SYSTEM PROMPT TEXT FOR MOMENTUM TREND',
                    change_description: 'Tightened breakout confirmation rule.',
                    parent_tag: 'v-mom-2',
                    score_z: 1.42,
                    excess_return_pct: 5.1,
                    selected_prompt_blocks: ['let_winners_run', 'cut_losers_fast'],
                    research_insight: 'Momentum leaders held gains better with trailing stops.',
                    created_at: '2026-12-20T01:00:00Z',
                },
            ],
            recentPredictions: [],
            predictionSummary: null,
        },
        {
            slot: {
                owner_id: 'swarm-pred-spy-macro',
                portfolio_id: 'p-3',
                lane: 'daily_spy',
                role: 'exploratory',
                display_name: 'SPY Predictor: Macro & Rates',
                mirrored_target: null,
                mirrored_track_id: null,
                archetype: 'spy_macro_rates',
                charter: 'Forecast daily SPY from yield curve shifts.',
                stagger_batch: 0,
                lifecycle_state: 'active',
                epoch_number: 1,
                cycle_started_at: '2026-12-27',
                consecutive_neg_cycles: 0,
                last_safety_check_at: null,
                last_monthly_review_at: null,
                active_variant_tag: 'v-spy-1',
            },
            totalEquity: 10240,
            cashBalance: 10240,
            returnPct: 2.4,
            trust: null,
            recentTurns: [],
            activePrompt: {
                variant_tag: 'v-spy-1',
                prompt_name: 'SWARM_PREDICTOR_PROMPT',
                track_id: 'swarm-pred-spy-macro',
                status: 'active',
                experiment_type: 'baseline',
                prompt_content: 'SPY MACRO PREDICTOR PROMPT BODY',
                change_description: 'Seed predictor baseline',
                parent_tag: null,
                score_z: 0.0,
                excess_return_pct: null,
                selected_prompt_blocks: ['macro_regime_routing'],
                research_insight: null,
                created_at: '2026-12-27T01:00:00Z',
            },
            promptHistory: [],
            recentPredictions: [
                {
                    id: 'pred-1',
                    owner_id: 'swarm-pred-spy-macro',
                    lane: 'daily_spy',
                    epoch_number: 1,
                    target_date: '2026-12-28',
                    ticker: 'SPY',
                    direction: 'UP',
                    confidence: 74,
                    payload_json: { expected_return_pct: 0.45 },
                    prompt_variant_tag: 'v-spy-1',
                    entry_price: 590,
                    exit_price: 594,
                    actual_return_pct: 0.68,
                    is_correct: true,
                    brier_score: 0.0676,
                    status: 'settled',
                    settled_at: '2026-12-28T20:52:00Z',
                },
            ],
            predictionSummary: {
                totalCalls: 1,
                settledCount: 1,
                hitCount: 1,
                hitRatePct: 100.0,
                avgBrier: 0.0676,
            },
        },
        {
            slot: {
                owner_id: 'swarm-mirror-gpt-luna',
                portfolio_id: 'p-2',
                lane: 'daily_portfolio',
                role: 'mirror',
                display_name: 'Mirror: GPT-Luna Track',
                mirrored_target: 'gpt-luna',
                mirrored_track_id: 'track_openai',
                archetype: 'mirror_control',
                charter: 'Control mirror running the active track_openai prompt via auto-go.',
                stagger_batch: 0,
                lifecycle_state: 'active',
                epoch_number: 1,
                cycle_started_at: '2026-12-01',
                consecutive_neg_cycles: 0,
                last_safety_check_at: null,
                last_monthly_review_at: null,
                active_variant_tag: 'v-openai-9',
            },
            totalEquity: 10120,
            cashBalance: 6000,
            returnPct: 1.2,
            trust: null,
            recentTurns: [],
            activePrompt: null,
            promptHistory: [],
            recentPredictions: [],
            predictionSummary: null,
        },
    ],
};

describe('SwarmLabView (/swarm)', () => {
    it('renders summary metrics, lane/role filters, full active prompt text, and autoresearch scores', () => {
        const onRoleFilterChange = vi.fn();
        const onLaneFilterChange = vi.fn();
        const onSelectOwner = vi.fn();

        render(
            <SwarmLabView
                data={SAMPLE_PAYLOAD}
                roleFilter="all"
                laneFilter="all"
                selectedOwner="swarm-exp-momentum"
                onRoleFilterChange={onRoleFilterChange}
                onLaneFilterChange={onLaneFilterChange}
                onSelectOwner={onSelectOwner}
            />,
        );

        expect(screen.getByRole('heading', { name: 'Auto-Go Research Swarm' })).toBeInTheDocument();
        expect(screen.getByText('Batch 2 / 4')).toBeInTheDocument();

        const inspector = screen.getByTestId('swarm-inspector-slot');
        expect(inspector).toHaveTextContent('Ride confirmed multi-week relative strength leaders.');
        expect(inspector).toHaveTextContent('FULL SYSTEM PROMPT TEXT FOR MOMENTUM TREND');
        expect(inspector).toHaveTextContent('v-mom-3 <- v-mom-2');
        expect(inspector).toHaveTextContent('Z +1.42');
        expect(inspector).toHaveTextContent('Bought NVDA on relative strength breakout');

        fireEvent.click(screen.getByText('Mirror: GPT-Luna Track'));
        expect(onSelectOwner).toHaveBeenCalledWith('swarm-mirror-gpt-luna');

        fireEvent.click(screen.getByRole('tab', { name: 'Predictors' }));
        expect(onLaneFilterChange).toHaveBeenCalledWith('predictors');

        fireEvent.click(screen.getByRole('tab', { name: 'Mirrors' }));
        expect(onRoleFilterChange).toHaveBeenCalledWith('mirror');
    });

    it('filters by laneFilter=predictors and renders predictor accuracy and Brier scores', () => {
        render(
            <SwarmLabView
                data={SAMPLE_PAYLOAD}
                roleFilter="all"
                laneFilter="predictors"
                selectedOwner="swarm-pred-spy-macro"
                onRoleFilterChange={vi.fn()}
                onLaneFilterChange={vi.fn()}
                onSelectOwner={vi.fn()}
            />,
        );

        expect(screen.getAllByText('SPY Predictor: Macro & Rates').length).toBeGreaterThanOrEqual(
            1,
        );
        expect(screen.queryByText('Momentum Trend')).not.toBeInTheDocument();

        const predSection = screen.getByTestId('swarm-predictions-section');
        expect(predSection).toHaveTextContent('100.0%');
        expect(predSection).toHaveTextContent('0.0676');
        expect(predSection).toHaveTextContent('SPY UP');
    });

    it('renders clean empty state when migration schema is not yet applied', () => {
        render(
            <SwarmLabView
                data={{
                    books: [],
                    activeStaggerBatch: 0,
                    isSchemaReady: false,
                    asOf: null,
                }}
                roleFilter="all"
                selectedOwner={null}
                onRoleFilterChange={vi.fn()}
                onSelectOwner={vi.fn()}
            />,
        );

        expect(screen.getByText('Swarm cohort not provisioned yet')).toBeInTheDocument();
    });

    it('renders ErrorCard on transient DB errors instead of misreporting missing schema', () => {
        render(
            <SwarmLabView
                data={{
                    books: [],
                    activeStaggerBatch: 1,
                    isSchemaReady: true,
                    asOf: null,
                    errorMessage: 'Connection refused by PostgREST',
                }}
                roleFilter="all"
                selectedOwner={null}
                onRoleFilterChange={vi.fn()}
                onSelectOwner={vi.fn()}
            />,
        );

        expect(screen.getByText('Swarm telemetry temporarily unavailable')).toBeInTheDocument();
        expect(screen.getByText('Connection refused by PostgREST')).toBeInTheDocument();
    });
});
