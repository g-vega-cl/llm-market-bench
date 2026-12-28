import { describe, expect, it, vi } from 'vitest';
import { computeActiveStaggerBatch, fetchSwarmDashboard } from './fetch-swarm';

const mockFrom = vi.fn();

vi.mock('~/lib/db', () => ({
    getDbServerClient: () => ({
        from: mockFrom,
    }),
}));

function makeQuery(result: { data: unknown; error: unknown }) {
    const promise = Promise.resolve(result);
    const chain = Object.assign(promise, {
        select: vi.fn(),
        order: vi.fn(),
        limit: vi.fn(),
        in: vi.fn(),
        eq: vi.fn(),
    });
    chain.select.mockReturnValue(chain);
    chain.order.mockReturnValue(chain);
    chain.limit.mockReturnValue(chain);
    chain.in.mockReturnValue(chain);
    chain.eq.mockReturnValue(chain);
    return chain;
}

describe('fetchSwarmDashboard', () => {
    it('returns schema-not-ready state gracefully on PGRST205 before migration', async () => {
        mockFrom.mockReset();
        mockFrom.mockReturnValue(
            makeQuery({
                data: null,
                error: { code: 'PGRST205', message: 'Could not find the table public.swarm_slots' },
            }),
        );

        const payload = await fetchSwarmDashboard();
        expect(payload.isSchemaReady).toBe(false);
        expect(payload.books).toEqual([]);
    });

    it('joins slots, balances, trust audits, turns, prompts, and predictions cleanly', async () => {
        const fixtures: Record<string, unknown[]> = {
            swarm_slots: [
                {
                    owner_id: 'swarm-pred-spy-macro',
                    portfolio_id: 'pid-1',
                    lane: 'daily_spy',
                    role: 'exploratory',
                    display_name: 'SPY Predictor: Macro & Rates',
                    mirrored_target: null,
                    mirrored_track_id: null,
                    archetype: 'spy_macro_rates',
                    charter: 'Forecast SPY from macro.',
                    stagger_batch: 0,
                    lifecycle_state: 'active',
                    epoch_number: 1,
                    cycle_started_at: '2026-12-01',
                    consecutive_neg_cycles: 0,
                    last_safety_check_at: null,
                    last_monthly_review_at: null,
                    active_variant_tag: 'swarm-pred-v1',
                },
            ],
            portfolios: [
                {
                    id: 'pid-1',
                    owner_id: 'swarm-pred-spy-macro',
                    total_equity: 10800,
                    cash_balance: 10800,
                },
            ],
            swarm_trust_audits: [
                {
                    portfolio_id: 'pid-1',
                    owner_id: 'swarm-pred-spy-macro',
                    as_of_date: '2026-12-27',
                    verdict: 'COLLECTING DATA',
                    verdict_reason: 'Need 60 days',
                    live_days: 15,
                    days_needed: 45,
                    total_trades: 8,
                    last_trade_at: null,
                    portfolio_return_pct: 8.0,
                    spy_return_pct: 2.0,
                    excess_return_pct: 6.0,
                    max_drawdown_pct: 1.5,
                    info_ratio: 1.2,
                    capm_alpha_annualized: 12.0,
                    capm_beta: 0.9,
                    p_seq: 0.2,
                    q_bh: 0.3,
                    p_holm: 0.3,
                    is_decaying: false,
                    cohort_size: 30,
                    trust_rank: 1,
                },
            ],
            swarm_turns: [
                {
                    id: 't-1',
                    owner_id: 'swarm-pred-spy-macro',
                    epoch_number: 1,
                    session_date: '2026-12-26',
                    prompt_variant_tag: 'swarm-pred-v1',
                    status: 'ok',
                    decisions_count: 1,
                    trades_executed: 1,
                    tool_calls_count: 0,
                    tool_failures_count: 0,
                    summary: 'SPY UP',
                    error_message: null,
                    created_at: '2026-12-26T15:00:00Z',
                },
            ],
            prompt_experiments: [
                {
                    variant_tag: 'swarm-pred-v1',
                    prompt_name: 'SWARM_PREDICTOR_PROMPT',
                    track_id: 'swarm-pred-spy-macro',
                    status: 'active',
                    experiment_type: 'baseline',
                    prompt_content: 'Full predictor prompt content',
                    change_description: 'Seed baseline',
                    parent_tag: null,
                    metrics: { score_z: 0.85, excess_return_pct: 2.5 },
                    research_output: {
                        selected_prompt_blocks: ['macro_regime_routing'],
                        research_insight: 'Rates lead SPY opens.',
                    },
                    created_at: '2026-12-26T10:00:00Z',
                },
            ],
            swarm_predictions: [
                ...Array.from({ length: 12 }, (_, idx) => ({
                    id: `pr-${idx + 1}`,
                    owner_id: 'swarm-pred-spy-macro',
                    lane: 'daily_spy',
                    epoch_number: 1,
                    target_date: `2026-12-${String(26 - idx).padStart(2, '0')}`,
                    ticker: 'SPY',
                    direction: 'UP',
                    confidence: 70,
                    payload_json: {},
                    prompt_variant_tag: 'swarm-pred-v1',
                    entry_price: 590,
                    exit_price: 595,
                    actual_return_pct: 0.85,
                    is_correct: true,
                    brier_score: 0.09,
                    status: 'settled',
                    settled_at: '2026-12-26T20:52:00Z',
                })),
                // Prior-epoch prediction must be excluded from current epoch stats.
                {
                    id: 'pr-old-epoch',
                    owner_id: 'swarm-pred-spy-macro',
                    lane: 'daily_spy',
                    epoch_number: 0,
                    target_date: '2026-11-01',
                    ticker: 'SPY',
                    direction: 'DOWN',
                    confidence: 90,
                    payload_json: {},
                    prompt_variant_tag: 'swarm-pred-v0',
                    entry_price: 580,
                    exit_price: 590,
                    actual_return_pct: 1.7,
                    is_correct: false,
                    brier_score: 0.81,
                    status: 'settled',
                    settled_at: '2026-11-01T20:52:00Z',
                },
            ],
        };

        const promptChains: ReturnType<typeof makeQuery>[] = [];
        mockFrom.mockReset();
        mockFrom.mockImplementation((table: string) => {
            const q = makeQuery({ data: fixtures[table] ?? [], error: null });
            if (table === 'prompt_experiments') promptChains.push(q);
            return q;
        });

        const payload = await fetchSwarmDashboard();
        expect(payload.isSchemaReady).toBe(true);
        expect(payload.asOf).toBe('2026-12-27');
        expect(payload.books).toHaveLength(1);
        const book = payload.books[0];
        expect(book?.totalEquity).toBe(10800);
        expect(book?.activePrompt?.prompt_content).toBe('Full predictor prompt content');
        expect(book?.activePrompt?.score_z).toBe(0.85);
        // Full epoch stats count all 12 calls while recentPredictions caps UI list at 10.
        expect(book?.predictionSummary?.totalCalls).toBe(12);
        expect(book?.predictionSummary?.hitRatePct).toBe(100);
        expect(book?.predictionSummary?.avgBrier).toBe(0.09);
        expect(book?.recentPredictions).toHaveLength(10);
        expect(promptChains[0]?.eq).toHaveBeenCalledWith('is_backtest', false);
    });

    it('gracefully tolerates missing swarm_predictions table (PGRST205) before Phase 2 migration', async () => {
        mockFrom.mockReset();
        mockFrom.mockImplementation((table: string) => {
            if (table === 'swarm_slots') {
                return makeQuery({
                    data: [
                        {
                            owner_id: 'swarm-pred-spy-macro',
                            portfolio_id: 'pid-1',
                            lane: 'daily_spy',
                            role: 'exploratory',
                            display_name: 'SPY Predictor: Macro & Rates',
                            mirrored_target: null,
                            mirrored_track_id: null,
                            archetype: 'spy_macro_rates',
                            charter: 'Forecast SPY from macro.',
                            stagger_batch: 0,
                            lifecycle_state: 'active',
                            epoch_number: 1,
                            cycle_started_at: '2026-12-01',
                            consecutive_neg_cycles: 0,
                            last_safety_check_at: null,
                            last_monthly_review_at: null,
                            active_variant_tag: null,
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'swarm_predictions') {
                return makeQuery({
                    data: null,
                    error: {
                        code: 'PGRST205',
                        message: 'Could not find the table public.swarm_predictions',
                    },
                });
            }
            return makeQuery({ data: [], error: null });
        });

        const payload = await fetchSwarmDashboard();
        expect(payload.isSchemaReady).toBe(true);
        expect(payload.books[0]?.recentPredictions).toEqual([]);
    });

    it('throws when secondary swarm queries fail instead of masking as empty $10k balances', async () => {
        mockFrom.mockReset();
        mockFrom.mockImplementation((table: string) => {
            if (table === 'swarm_slots') {
                return makeQuery({
                    data: [
                        {
                            owner_id: 'swarm-exp-momentum',
                            portfolio_id: 'pid-1',
                            lane: 'daily_portfolio',
                            role: 'exploratory',
                            display_name: 'Momentum Trend',
                            mirrored_target: null,
                            mirrored_track_id: null,
                            archetype: 'momentum_trend',
                            charter: 'Ride winners.',
                            stagger_batch: 0,
                            lifecycle_state: 'active',
                            epoch_number: 1,
                            cycle_started_at: '2026-12-01',
                            consecutive_neg_cycles: 0,
                            last_safety_check_at: null,
                            last_monthly_review_at: null,
                            active_variant_tag: 'v1',
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'portfolios') {
                return makeQuery({
                    data: null,
                    error: { code: '500', message: 'PostgREST upstream unavailable' },
                });
            }
            return makeQuery({ data: [], error: null });
        });

        await expect(fetchSwarmDashboard()).rejects.toMatchObject({
            message: 'PostgREST upstream unavailable',
        });
    });

    it('computes stagger batch 0..3 across four consecutive weeks', () => {
        const seen = new Set(
            [0, 7, 14, 21].map((offset) =>
                computeActiveStaggerBatch(new Date(Date.UTC(2026, 11, 6 + offset))),
            ),
        );
        expect(seen).toEqual(new Set([0, 1, 2, 3]));
    });
});
