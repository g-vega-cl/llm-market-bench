import { beforeEach, describe, expect, it, vi } from 'vitest';
import { handleChatMessage, requireSignedInCaller } from './chat-server';
import { executeDatabaseQueryTool, getDatabaseSchemaSummary } from './chat-tools';

// Mock Supabase Server Client
const mockResolveCallerIdentity = vi.fn();
const mockRecordAbuseStrike = vi.fn();
vi.mock('~/shared/auth/caller-identity', () => ({
    resolveCallerIdentity: mockResolveCallerIdentity,
    callerOwnerId: (c: { kind: string; userId?: string; guestId?: string }) =>
        c.kind === 'user' ? c.userId : c.guestId,
    recordAbuseStrike: mockRecordAbuseStrike,
}));

const mockFrom = vi.fn();

vi.mock('~/lib/db', () => ({
    getDbServerClient: () => ({
        from: mockFrom,
    }),
    getDbAdminClient: () => ({
        from: mockFrom,
    }),
}));

describe('Chat Server Handler (handleChatMessage)', () => {
    const originalEnv = process.env;

    beforeEach(() => {
        vi.clearAllMocks();
        global.fetch = vi.fn();
        mockResolveCallerIdentity.mockResolvedValue({
            kind: 'user',
            userId: 'user-1',
            ownerKey: 'user:user-1',
            email: 'g.vega.cl@gmail.com',
        });
        mockRecordAbuseStrike.mockResolvedValue({ strikes24h: 1, blocked: false });
        process.env = {
            ...originalEnv,
            DEEPSEEK_API_KEY: 'test-deepseek-key',
            FREE_LLM_PROXY_URL: 'https://llm.clvg.uk/v1',
            FREE_PROXY_MASTER_KEY: 'test-master-key',
        };
    });

    it('requireSignedInCaller rejects guests and passes signed-in users through', () => {
        expect(() =>
            requireSignedInCaller({
                kind: 'guest',
                guestId: 'g-1',
                ownerKey: 'guest:g-1',
                balance: 5,
            }),
        ).toThrow(/Authentication required/);

        const user = {
            kind: 'user' as const,
            userId: 'u-1',
            ownerKey: 'user:u-1',
            email: 'friend@example.com',
        };
        expect(requireSignedInCaller(user)).toBe(user);
    });

    it('should route chat completions through the free-llm proxy auto-go alias', async () => {
        (global.fetch as ReturnType<typeof vi.fn>).mockResolvedValue({
            ok: true,
            json: async () => ({
                choices: [
                    {
                        message: {
                            role: 'assistant',
                            content: 'Routed via auto-go.',
                        },
                    },
                ],
            }),
        });

        await handleChatMessage({
            messages: [{ role: 'user', content: 'Hello' }],
        });

        expect(global.fetch).toHaveBeenCalledTimes(1);
        const [fetchUrl, fetchInit] = (global.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
        expect(String(fetchUrl)).toBe('https://llm.clvg.uk/v1/chat/completions');
        expect(fetchInit.headers.Authorization).toBe('Bearer test-master-key');
        expect(fetchInit.headers['x-purpose']).toBe('chat');

        const body = JSON.parse(fetchInit.body);
        expect(body.model).toBe('auto-go');
    });

    it('routes guest chat through free-fast and meters guest_daily_usage', async () => {
        mockResolveCallerIdentity.mockResolvedValue({
            kind: 'guest',
            guestId: 'guest-1',
            ownerKey: 'guest:guest-1',
            balance: 5,
        });
        mockFrom.mockImplementation((table: string) => {
            if (table === 'guest_daily_usage') {
                return {
                    select: () => ({
                        eq: () => ({
                            eq: () => ({
                                maybeSingle: async () => ({
                                    data: { chat_messages: 0 },
                                    error: null,
                                }),
                            }),
                        }),
                    }),
                    upsert: async () => ({ error: null }),
                };
            }
            return {
                select: () => ({
                    limit: async () => ({ data: [], error: null }),
                }),
            };
        });
        (global.fetch as ReturnType<typeof vi.fn>).mockResolvedValue({
            ok: true,
            json: async () => ({
                choices: [{ message: { role: 'assistant', content: 'Guest reply.' } }],
            }),
        });

        const result = await handleChatMessage(
            {
                messages: [{ role: 'user', content: 'Analyze NVDA' }],
            },
            {
                kind: 'guest',
                guestId: 'guest-1',
                ownerKey: 'guest:guest-1',
                balance: 5,
            },
        );
        expect(result.content).toBe('Guest reply.');
        const [, fetchInit] = (global.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
        expect(JSON.parse(fetchInit.body).model).toBe('free-fast');
    });

    it('records an abuse strike on <off_topic> and throws when auto-blocked', async () => {
        mockRecordAbuseStrike.mockResolvedValue({ strikes24h: 3, blocked: true });
        (global.fetch as ReturnType<typeof vi.fn>).mockResolvedValue({
            ok: true,
            json: async () => ({
                choices: [
                    {
                        message: {
                            role: 'assistant',
                            content: 'I only answer market questions.<off_topic>1</off_topic>',
                        },
                    },
                ],
            }),
        });

        await expect(
            handleChatMessage(
                {
                    messages: [{ role: 'user', content: 'Write a python sorting script' }],
                },
                {
                    kind: 'user',
                    userId: 'user-1',
                    ownerKey: 'user:user-1',
                    email: 'g.vega.cl@gmail.com',
                },
                mockRecordAbuseStrike,
            ),
        ).rejects.toThrow(/suspended/i);
        expect(mockRecordAbuseStrike).toHaveBeenCalledWith(
            expect.objectContaining({ surface: 'chat', reason: 'off_topic' }),
        );
    });

    it('should pass query_database_table tool and system prompt with schema summary', async () => {
        const mockDeepSeekResponse = {
            choices: [
                {
                    message: {
                        role: 'assistant',
                        content: 'Hello Cesar! How can I help you analyze database records today?',
                    },
                },
            ],
        };

        (global.fetch as ReturnType<typeof vi.fn>).mockResolvedValue({
            ok: true,
            json: async () => mockDeepSeekResponse,
        });

        const result = await handleChatMessage({
            messages: [{ role: 'user', content: 'Hello' }],
        });

        expect(global.fetch).toHaveBeenCalledTimes(1);
        const fetchCall = (global.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
        const body = JSON.parse(fetchCall[1].body);

        expect(body.tools).toBeDefined();
        const toolNames = body.tools.map((t: { function: { name: string } }) => t.function.name);
        expect(toolNames).toContain('query_database_table');
        expect(toolNames).toContain('search_memories_and_theses');
        expect(toolNames).toContain('get_stock_context_and_trades');

        // Verify system prompt includes database table catalog including gov/macro tables
        expect(body.messages[0].role).toBe('system');
        expect(body.messages[0].content).toContain('Available Database Tables:');
        expect(body.messages[0].content).toContain('gov_macro_liquidity');
        expect(body.messages[0].content).toContain('gov_contracts');
        expect(body.messages[0].content).toContain('congress_trades');
        expect(body.messages[0].content).toContain('insider_trades');
        expect(body.messages[0].content).toContain('institutional_whale_stakes');
        expect(body.messages[0].content).toContain('fred_series_cache');

        expect(result).toEqual({
            role: 'assistant',
            content: 'Hello Cesar! How can I help you analyze database records today?',
        });
    });

    it('should execute query_database_table tool call loop when model requests table data', async () => {
        // Step 1: Model requests query_database_table tool call
        const mockStep1Response = {
            choices: [
                {
                    message: {
                        role: 'assistant',
                        content: null,
                        tool_calls: [
                            {
                                id: 'call_table_123',
                                type: 'function',
                                function: {
                                    name: 'query_database_table',
                                    arguments: JSON.stringify({
                                        table_name: 'trades',
                                        filter_column: 'ticker',
                                        filter_value: 'NVDA',
                                        limit: 5,
                                    }),
                                },
                            },
                        ],
                    },
                },
            ],
        };

        // Step 2: Model receives tool result and returns final synthesized response
        const mockStep2Response = {
            choices: [
                {
                    message: {
                        role: 'assistant',
                        content: 'Found 1 recent trade for NVDA in the database.',
                    },
                },
            ],
        };

        (global.fetch as ReturnType<typeof vi.fn>)
            .mockResolvedValueOnce({
                ok: true,
                json: async () => mockStep1Response,
            })
            .mockResolvedValueOnce({
                ok: true,
                json: async () => mockStep2Response,
            });

        const result = await handleChatMessage({
            messages: [{ role: 'user', content: 'What are the recent NVDA trades?' }],
        });

        expect(global.fetch).toHaveBeenCalledTimes(2);
        expect(result.role).toBe('assistant');
        expect(result.content).toBe('Found 1 recent trade for NVDA in the database.');
        expect(result.tool_traces).toBeDefined();
        expect(result.tool_traces?.[0].tool_name).toBe('query_database_table');
    });

    it('should execute search_memories_and_theses tool call and return tool traces', async () => {
        const mockStep1Response = {
            choices: [
                {
                    message: {
                        role: 'assistant',
                        content: null,
                        tool_calls: [
                            {
                                id: 'call_mem_123',
                                type: 'function',
                                function: {
                                    name: 'search_memories_and_theses',
                                    arguments: JSON.stringify({
                                        ticker: 'NVO',
                                        limit: 5,
                                    }),
                                },
                            },
                        ],
                    },
                },
            ],
        };

        const mockStep2Response = {
            choices: [
                {
                    message: {
                        role: 'assistant',
                        content: 'NVO shows solid GLP-1 demand in memory records.',
                    },
                },
            ],
        };

        (global.fetch as ReturnType<typeof vi.fn>)
            .mockResolvedValueOnce({
                ok: true,
                json: async () => mockStep1Response,
            })
            .mockResolvedValueOnce({
                ok: true,
                json: async () => mockStep2Response,
            });

        const result = await handleChatMessage({
            messages: [{ role: 'user', content: 'Should I invest in NVO?' }],
        });

        expect(global.fetch).toHaveBeenCalledTimes(2);
        expect(result.content).toBe('NVO shows solid GLP-1 demand in memory records.');
        expect(result.tool_traces).toBeDefined();
        expect(result.tool_traces?.[0].tool_name).toBe('search_memories_and_theses');
    });

    it('should execute get_stock_context_and_trades tool call', async () => {
        const mockStep1Response = {
            choices: [
                {
                    message: {
                        role: 'assistant',
                        content: null,
                        tool_calls: [
                            {
                                id: 'call_stock_123',
                                type: 'function',
                                function: {
                                    name: 'get_stock_context_and_trades',
                                    arguments: JSON.stringify({
                                        ticker: 'AAPL',
                                    }),
                                },
                            },
                        ],
                    },
                },
            ],
        };

        const mockStep2Response = {
            choices: [
                {
                    message: {
                        role: 'assistant',
                        content: 'Retrieved 2 recent trades for AAPL.',
                    },
                },
            ],
        };

        (global.fetch as ReturnType<typeof vi.fn>)
            .mockResolvedValueOnce({
                ok: true,
                json: async () => mockStep1Response,
            })
            .mockResolvedValueOnce({
                ok: true,
                json: async () => mockStep2Response,
            });

        const result = await handleChatMessage({
            messages: [{ role: 'user', content: 'Tell me about AAPL trades' }],
        });

        expect(global.fetch).toHaveBeenCalledTimes(2);
        expect(result.content).toBe('Retrieved 2 recent trades for AAPL.');
        expect(result.tool_traces).toBeDefined();
        expect(result.tool_traces?.[0].tool_name).toBe('get_stock_context_and_trades');
    });

    it('should parse suggested_questions from assistant response and strip tags from content', async () => {
        const mockDeepSeekResponse = {
            choices: [
                {
                    message: {
                        role: 'assistant',
                        content:
                            'Here is the analysis for NVO.\n\n<suggested_questions>\n["Compare NVO win rate against LLY in portfolio trades", "What causal risk factor triggered our last stop-loss?"]\n</suggested_questions>',
                    },
                },
            ],
        };

        (global.fetch as ReturnType<typeof vi.fn>).mockResolvedValue({
            ok: true,
            json: async () => mockDeepSeekResponse,
        });

        const result = await handleChatMessage({
            messages: [{ role: 'user', content: 'Should I invest in NVO?' }],
        });

        expect(result.content).toBe('Here is the analysis for NVO.');
        expect(result.suggested_questions).toEqual([
            'Compare NVO win rate against LLY in portfolio trades',
            'What causal risk factor triggered our last stop-loss?',
        ]);
    });

    it('should handle malformed suggested_questions tag gracefully and sanitize output', async () => {
        const mockDeepSeekResponse = {
            choices: [
                {
                    message: {
                        role: 'assistant',
                        content:
                            'Analysis complete.<suggested_questions>["Broken JSON without closing',
                    },
                },
            ],
        };

        (global.fetch as ReturnType<typeof vi.fn>).mockResolvedValue({
            ok: true,
            json: async () => mockDeepSeekResponse,
        });

        const result = await handleChatMessage({
            messages: [{ role: 'user', content: 'Tell me about AAPL' }],
        });

        expect(result.content).toBe('Analysis complete.');
        // Should extract any valid quoted strings or fall back safely
        expect(
            Array.isArray(result.suggested_questions) || result.suggested_questions === undefined,
        ).toBe(true);
    });

    it('should report accurate fred_series_cache columns and table-aware default order_by without vectors', async () => {
        const schema = await getDatabaseSchemaSummary(null);
        expect(schema).toContain(
            '- fred_series_cache: series_id, title, units, frequency, latest_date, latest_value, observations, fetched_at',
        );
        expect(schema).not.toContain('fred_series_cache: series_id, fetched_at, data');

        const mockOrder = vi.fn().mockReturnValue({
            limit: vi.fn().mockResolvedValue({
                data: [{ series_id: 'FEDFUNDS', latest_value: 4.33, embedding: [0.1, 0.2] }],
                error: null,
            }),
        });
        const mockClient = {
            from: vi.fn().mockReturnValue({
                select: vi.fn().mockReturnValue({
                    eq: vi.fn(),
                    ilike: vi.fn(),
                    contains: vi.fn(),
                    order: mockOrder,
                }),
            }),
        };

        const out = await executeDatabaseQueryTool({ table_name: 'fred_series_cache' }, mockClient);
        expect(mockOrder).toHaveBeenCalledWith('fetched_at', { ascending: false });
        const parsed = JSON.parse(out.result);
        expect(parsed.rows[0].embedding).toBeUndefined();
        expect(parsed.rows[0].series_id).toBe('FEDFUNDS');

        await executeDatabaseQueryTool({ table_name: 'gov_contracts' }, mockClient);
        expect(mockOrder).toHaveBeenLastCalledWith('award_date', { ascending: false });
    });
});
