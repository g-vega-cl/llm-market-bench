import { beforeEach, describe, expect, it, vi } from 'vitest';

const mockFrom = vi.fn();

vi.mock('~/lib/db', () => ({
    getDbServerClient: () => ({ from: mockFrom }),
}));

const { loadPromptDetail, loadPromptIndex } = await import('./api');

interface QueryResult {
    data: unknown;
    error: unknown;
    count?: number | null;
}

type Call = [method: string, args: unknown[]];

interface FakeQuery {
    calls: Call[];
    chain: Record<string, unknown>;
}

function builder(result: QueryResult): FakeQuery {
    const calls: Call[] = [];
    // Supabase builders are awaited directly, so the fake chain starts from a
    // resolved Promise and every filter method records what it was asked for.
    const chain = Promise.resolve(result) as unknown as Record<string, unknown>;
    for (const method of ['select', 'or', 'is', 'eq', 'order', 'limit', 'maybeSingle']) {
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

function graph() {
    return {
        version: '2.0-push',
        name: 'Fader',
        description: 'Fades panic.',
        cadence: '5m',
        stages: [
            {
                id: 'stage-1',
                selected_tools: [],
                blocks: [{ id: 'p', type: 'prompt', text: 'Fade the panic.' }],
            },
        ],
    };
}

function recipeRow(overrides: Record<string, unknown> = {}) {
    return {
        id: '0b3f9e6e-9c85-4c12-9f0f-6f6f4b1e1a11',
        name: 'Headline Panic Fader',
        description: 'Fades panic.',
        cadence: '5m',
        is_template: false,
        is_public: true,
        is_live: true,
        archived_at: null,
        graph_json: graph(),
        ...overrides,
    };
}

function rankingRow() {
    return {
        recipe_id: '11111111-1111-4111-8111-111111111111',
        return_pct: 4.2,
        total_trades: '7',
        win_rate: 55,
        consistency_score: 61.5,
        strategy_recipes: { name: 'Momentum Bot' },
    };
}

describe('prompt library reads', () => {
    beforeEach(() => {
        mockFrom.mockReset();
    });

    it('never sends a non-uuid segment to the uuid column', async () => {
        const result = await loadPromptDetail('system');
        expect(result.status).toBe('missing');
        expect(mockFrom).not.toHaveBeenCalled();
    });

    it('returns missing for a private or archived bot', async () => {
        arrange({ data: recipeRow({ is_public: false }), error: null });
        expect((await loadPromptDetail(recipeRow().id as string)).status).toBe('missing');

        arrange({ data: recipeRow({ archived_at: '2026-12-01T00:00:00Z' }), error: null });
        expect((await loadPromptDetail(recipeRow().id as string)).status).toBe('missing');
    });

    it('distinguishes a failed read from a missing bot', async () => {
        arrange({ data: null, error: { code: 'PGRST205' } });
        expect((await loadPromptDetail(recipeRow().id as string)).status).toBe('unavailable');
    });

    it('assembles a readable public prompt', async () => {
        arrange({ data: recipeRow(), error: null });
        const result = await loadPromptDetail(recipeRow().id as string);
        expect(result.status).toBe('ok');
        if (result.status !== 'ok') return;
        expect(result.prompt.name).toBe('Headline Panic Fader');
        expect(result.prompt.promptText).toContain('Fade the panic.');
        expect(result.prompt.blocks.map((block) => block.label)).toEqual(['Strategy']);
    });

    it('ranks on activity inside the window, with an exact count', async () => {
        const [libraryQuery, rankingQuery] = arrange(
            { data: [recipeRow({ is_template: true })], error: null, count: 1 },
            { data: [rankingRow()], error: null, count: 12 },
        );

        const payload = await loadPromptIndex();
        expect(payload.top.rows[0]).toMatchObject({
            name: 'Momentum Bot',
            returnPct: 4.2,
            trades: 7,
            consistencyScore: 61.5,
        });
        expect(payload.top.eligibleCount).toBe(12);
        expect(payload.top.eligibleKnown).toBe(true);

        // The predicate and the population are part of the query. Reverting to a
        // page-of-rows filter, or to a total_trades predicate, fails here.
        const rankingCalls = rankingQuery.calls;
        expect(
            rankingCalls.some(
                ([method, args]) =>
                    method === 'eq' && args[0] === 'has_activity' && args[1] === true,
            ),
        ).toBe(true);
        expect(
            rankingCalls.some(
                ([method, args]) =>
                    method === 'eq' && args[0] === 'time_window_days' && args[1] === 30,
            ),
        ).toBe(true);
        expect(
            rankingCalls.some(
                ([method, args]) =>
                    method === 'select' &&
                    typeof args[0] === 'string' &&
                    args[0].includes('strategy_recipes!inner') &&
                    (args[1] as { count?: string } | undefined)?.count === 'exact',
            ),
        ).toBe(true);
        expect(rankingCalls.some(([method, args]) => method === 'limit' && args[0] === 3)).toBe(
            true,
        );
        expect(
            rankingCalls.filter(([method, args]) => method === 'order' && args[0] === 'recipe_id'),
        ).toHaveLength(1);

        const libraryCalls = libraryQuery.calls;
        expect(
            libraryCalls.some(
                ([method, args]) =>
                    method === 'or' && String(args[0]).includes('is_template.eq.true'),
            ),
        ).toBe(true);
        expect(
            libraryCalls.some(([method, args]) => method === 'is' && args[0] === 'archived_at'),
        ).toBe(true);
        expect(libraryCalls.some(([method, args]) => method === 'limit' && args[0] === 200)).toBe(
            true,
        );
    });

    it('withholds the count and claims nothing when the ranking read fails', async () => {
        arrange({ data: [], error: null, count: 0 }, { data: null, error: { code: 'PGRST205' } });

        const payload = await loadPromptIndex();
        expect(payload.top.unavailable).toBe(true);
        expect(payload.top.eligibleKnown).toBe(false);
        expect(payload.top.rows).toEqual([]);
    });

    it('reports a truncated library instead of implying it is complete', async () => {
        arrange(
            { data: [recipeRow()], error: null, count: 250 },
            { data: [rankingRow()], error: null, count: 1 },
        );

        const payload = await loadPromptIndex();
        expect(payload.libraryTruncated).toBe(true);
        expect(payload.library.total).toBe(250);
        expect(payload.library.listed).toBe(1);
    });

    it('marks the library unavailable when the read fails, without claiming it is empty', async () => {
        arrange({ data: null, error: { code: '42P01' } }, { data: [], error: null, count: 0 });

        const payload = await loadPromptIndex();
        expect(payload.libraryUnavailable).toBe(true);
        expect(payload.library.listed).toBe(0);
    });
});
