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
    });
    chain.select.mockReturnValue(chain);
    chain.order.mockReturnValue(chain);
    chain.limit.mockReturnValue(chain);
    chain.in.mockReturnValue(chain);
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

    it('joins swarm slots, balances, trust audits, and turns sorted by trust rank', async () => {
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
                    data: [
                        {
                            id: 'pid-1',
                            owner_id: 'swarm-exp-momentum',
                            total_equity: 10800,
                            cash_balance: 3000,
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'swarm_trust_audits') {
                return makeQuery({
                    data: [
                        {
                            portfolio_id: 'pid-1',
                            owner_id: 'swarm-exp-momentum',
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
                            cohort_size: 18,
                            trust_rank: 1,
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'swarm_turns') {
                return makeQuery({
                    data: [
                        {
                            id: 't-1',
                            owner_id: 'swarm-exp-momentum',
                            epoch_number: 1,
                            session_date: '2026-12-26',
                            prompt_variant_tag: 'v1',
                            status: 'ok',
                            decisions_count: 1,
                            trades_executed: 1,
                            tool_calls_count: 3,
                            tool_failures_count: 0,
                            summary: 'Bought NVDA',
                            error_message: null,
                            created_at: '2026-12-26T15:00:00Z',
                        },
                    ],
                    error: null,
                });
            }
            return makeQuery({ data: [], error: null });
        });

        const payload = await fetchSwarmDashboard();
        expect(payload.isSchemaReady).toBe(true);
        expect(payload.asOf).toBe('2026-12-27');
        expect(payload.books).toHaveLength(1);
        expect(payload.books[0]?.totalEquity).toBe(10800);
        expect(payload.books[0]?.trust?.excess_return_pct).toBe(6.0);
        expect(payload.books[0]?.recentTurns).toHaveLength(1);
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
