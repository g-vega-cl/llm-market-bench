import { beforeEach, describe, expect, it, vi } from 'vitest';

const mockFrom = vi.fn();
const mockFetchLeaderboard = vi.fn(async (..._args: unknown[]) => [] as unknown[]);

vi.mock('~/lib/db', () => ({
    getDbServerClient: () => ({ from: mockFrom }),
}));

vi.mock('~/features/leaderboard/api/fetch-leaderboard', () => ({
    fetchLeaderboard: (...args: unknown[]) => mockFetchLeaderboard(...args),
}));

const { loadPromptIndex, loadTraderPrompt } = await import('./api');

interface QueryResult {
    data: unknown;
    error: unknown;
}

type Call = [method: string, args: unknown[]];

interface FakeQuery {
    calls: Call[];
    chain: Record<string, unknown>;
}

function builder(result: QueryResult): FakeQuery {
    const calls: Call[] = [];
    const chain = Promise.resolve(result) as unknown as Record<string, unknown>;
    for (const method of ['select', 'eq', 'order', 'limit', 'maybeSingle']) {
        chain[method] = (...args: unknown[]) => {
            calls.push([method, args]);
            return chain;
        };
    }
    return { calls, chain };
}

function arrange(...results: QueryResult[]): FakeQuery[] {
    const queries = results.map((result) => builder(result));
    for (const query of queries) mockFrom.mockReturnValueOnce(query.chain);
    return queries;
}

function traderRow(trackId: string, overrides: Record<string, unknown> = {}) {
    return {
        track_id: trackId,
        variant_tag: `v-${trackId}`,
        week_start: '2026-11-30',
        week_end: '2026-12-06',
        change_description: 'Tightened risk gating.',
        prompt_content: `You are the ${trackId} trader.\nFull tuned prompt body.`,
        ...overrides,
    };
}

describe('prompt library server reads', () => {
    beforeEach(() => {
        mockFrom.mockReset();
        mockFetchLeaderboard.mockReset();
        mockFetchLeaderboard.mockResolvedValue([]);
    });

    it('reads active non-backtest trader prompts and joins 30d returns', async () => {
        const [traderQuery] = arrange({
            data: [
                traderRow('track_openai'),
                traderRow('track_claude'),
                traderRow('track_default'),
            ],
            error: null,
        });
        // The RPC returns version-free slots; TRADER_TRACKS lists model version ids.
        mockFetchLeaderboard.mockResolvedValue([
            { model_name: 'gpt-luna', return_pct: 5.5 },
            { model_name: 'claude-haiku', return_pct: 2.0 },
            { model_name: 'deepseek-flash', return_pct: -1.0 },
            { model_name: 'minimax-flash', return_pct: 3.0 },
            { model_name: 'gemini-flash-lite', return_pct: 0.5 },
        ]);

        const payload = await loadPromptIndex();
        expect(payload.traders.unavailable).toBe(false);
        expect(payload.traders.tracks.map((track) => track.trackId)).toEqual([
            'track_openai',
            'track_claude',
            'track_default',
        ]);
        const openai = payload.traders.tracks[0];
        expect(openai.title).toBe('GPT Luna');
        expect(openai.models[0]).toMatchObject({ label: 'GPT Luna', returnPct: 5.5 });
        expect(openai.hasActivePrompt).toBe(true);
        expect(openai.excerpt).toContain('track_openai trader');
        expect(openai.promptChars).toBeGreaterThan(0);
        expect(payload.traders.tracks[1].models.map((model) => model.returnPct)).toEqual([
            2.0, -1.0,
        ]);

        const calls = traderQuery.calls;
        expect(
            calls.some(
                ([method, args]) => method === 'eq' && args[0] === 'status' && args[1] === 'active',
            ),
        ).toBe(true);
        expect(
            calls.some(
                ([method, args]) =>
                    method === 'eq' && args[0] === 'is_backtest' && args[1] === false,
            ),
        ).toBe(true);
        expect(
            calls.some(
                ([method, args]) =>
                    method === 'eq' &&
                    args[0] === 'prompt_name' &&
                    args[1] === 'CORE_ANALYSIS_SYSTEM_PROMPT',
            ),
        ).toBe(true);
    });

    it('shows a missing return as null and flags a track with no active prompt', async () => {
        arrange({ data: [traderRow('track_openai')], error: null });
        mockFetchLeaderboard.mockResolvedValue([{ model_name: 'gpt-luna', return_pct: 1.0 }]);

        const payload = await loadPromptIndex();
        const claude = payload.traders.tracks.find((track) => track.trackId === 'track_claude');
        expect(claude?.hasActivePrompt).toBe(false);
        expect(claude?.models.every((model) => model.returnPct === null)).toBe(true);
    });

    it('marks traders unavailable when the read fails, without claiming none exist', async () => {
        arrange({ data: null, error: { code: '42P01' } });

        const payload = await loadPromptIndex();
        expect(payload.traders.unavailable).toBe(true);
        expect(payload.traders.tracks).toEqual([]);
    });

    it('refuses an unknown track without touching the database', async () => {
        expect((await loadTraderPrompt('system')).status).toBe('missing');
        expect(mockFrom).not.toHaveBeenCalled();
    });

    it('returns the full prompt for a known track', async () => {
        arrange({ data: traderRow('track_openai'), error: null });

        const result = await loadTraderPrompt('track_openai');
        expect(result.status).toBe('ok');
        if (result.status !== 'ok') return;
        expect(result.prompt.title).toBe('GPT Luna');
        expect(result.prompt.promptText).toContain('Full tuned prompt body');
    });

    it('reports a known track with no active prompt as ok but empty', async () => {
        arrange({ data: null, error: null });

        const result = await loadTraderPrompt('track_claude');
        expect(result.status).toBe('ok');
        if (result.status !== 'ok') return;
        expect(result.prompt.hasActivePrompt).toBe(false);
        expect(result.prompt.promptText).toBe('');
    });

    it('distinguishes a failed trader read from a missing track', async () => {
        arrange({ data: null, error: { code: 'PGRST205' } });

        expect((await loadTraderPrompt('track_default')).status).toBe('unavailable');
    });
});
