import { beforeEach, describe, expect, it, vi } from 'vitest';
import { handleChatMessage, requireSignedInCaller } from './chat-server';
import {
    executeChatTool,
    executeDatabaseQueryTool,
    executeGetMySavedThesesTool,
    executeStockContextTool,
    getDatabaseSchemaSummary,
} from './chat-tools';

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
const mockPublicFrom = vi.fn();

vi.mock('~/lib/db', () => ({
    getDbServerClient: () => ({
        from: mockPublicFrom,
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
                    insert: async () => ({ error: null }),
                    update: () => ({
                        eq: () => ({
                            eq: () => ({
                                eq: () => ({
                                    select: async () => ({
                                        data: [{ chat_messages: 1 }],
                                        error: null,
                                    }),
                                }),
                            }),
                        }),
                    }),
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
        expect(body.messages[0].content).toContain('allowlisted read-only PostgreSQL tables');
        expect(body.messages[0].content).not.toContain('against any PostgreSQL table');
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

    it('blocks non-allowlisted tables, rejects unknown tools, and never projects star or vectors', async () => {
        const mockSelect = vi.fn().mockReturnValue({
            eq: vi.fn().mockReturnThis(),
            ilike: vi.fn().mockReturnThis(),
            contains: vi.fn().mockReturnThis(),
            order: vi.fn().mockReturnValue({
                limit: vi.fn().mockResolvedValue({
                    data: [{ ticker: 'SPY', embedding: [1, 2], concept_vector: [3, 4] }],
                    error: null,
                }),
            }),
        });
        const mockClient = { from: vi.fn().mockReturnValue({ select: mockSelect }) };

        for (const forbidden of [
            'chat_memories',
            'blocked_identities',
            'guest_sessions',
            'llm_abuse_strikes',
        ]) {
            const blocked = await executeDatabaseQueryTool({ table_name: forbidden }, mockClient);
            expect(JSON.parse(blocked.result).error).toMatch(/not allowed/i);
        }
        expect(mockClient.from).not.toHaveBeenCalled();

        const unknown = await executeChatTool(
            'nonexistent_sql_tool',
            { table_name: 'trades' },
            mockClient,
        );
        expect(JSON.parse(unknown.result).error).toMatch(/unknown tool/i);
        expect(mockClient.from).not.toHaveBeenCalled();

        const allowed = await executeDatabaseQueryTool(
            { table_name: 'trades', select_columns: '*' },
            mockClient,
        );
        expect(mockSelect).toHaveBeenCalledWith(expect.not.stringContaining('*'));
        const parsed = JSON.parse(allowed.result);
        expect(parsed.rows[0].embedding).toBeUndefined();
        expect(parsed.rows[0].concept_vector).toBeUndefined();

        // Verify schema-aligned defaults for portfolio_positions (average_cost_basis, last_updated_at)
        const orderSpy = vi.fn().mockReturnValue({
            limit: vi.fn().mockResolvedValue({ data: [], error: null }),
        });
        const posSelect = vi.fn().mockReturnValue({
            order: orderSpy,
        });
        const posClient = { from: vi.fn().mockReturnValue({ select: posSelect }) };
        await executeDatabaseQueryTool({ table_name: 'portfolio_positions' }, posClient);
        expect(posSelect).toHaveBeenCalledWith(expect.stringContaining('average_cost_basis'));
        expect(posSelect).toHaveBeenCalledWith(expect.not.stringContaining('average_entry_price'));
        expect(orderSpy).toHaveBeenCalledWith('last_updated_at', { ascending: false });
    });

    it('fails closed in get_my_saved_theses when userId is missing', async () => {
        const mockClient = { from: vi.fn() };
        const out = await executeGetMySavedThesesTool({}, mockClient, undefined);
        expect(JSON.parse(out.result).error).toMatch(/authentication required/i);
        expect(mockClient.from).not.toHaveBeenCalled();
    });

    it('queries real trades and decisions columns and surfaces errors in get_stock_context_and_trades', async () => {
        const seenSelects: Array<{ table: string; cols: string; orderCol?: string }> = [];
        const mockClient = {
            from: vi.fn((table: string) => ({
                select: vi.fn((cols: string) => {
                    const entry: { table: string; cols: string; orderCol?: string } = {
                        table,
                        cols,
                    };
                    seenSelects.push(entry);
                    return {
                        eq: vi.fn().mockReturnThis(),
                        order: vi.fn((col: string) => {
                            entry.orderCol = col;
                            return {
                                limit: vi.fn().mockResolvedValue(
                                    table === 'trades'
                                        ? {
                                              data: [{ id: '1', ticker: 'NVDA', signal: 'BUY' }],
                                              error: null,
                                          }
                                        : { data: null, error: { message: 'db timeout' } },
                                ),
                            };
                        }),
                    };
                }),
            })),
        };

        const out = await executeStockContextTool({ ticker: 'NVDA' }, mockClient);
        expect(seenSelects[0].table).toBe('trades');
        expect(seenSelects[0].cols).toContain('signal');
        expect(seenSelects[0].cols).toContain('executed_at');
        expect(seenSelects[0].cols).not.toContain('action');
        expect(seenSelects[0].orderCol).toBe('executed_at');
        expect(seenSelects[1].table).toBe('decisions');
        expect(seenSelects[1].cols).toContain('signal');
        expect(seenSelects[1].cols).toContain('reasoning');
        expect(seenSelects[1].cols).not.toContain('action');
        expect(JSON.parse(out.result).error).toContain('db timeout');
    });

    it('uses the anon RLS client (not admin) for public query_database_table tool calls', async () => {
        mockPublicFrom.mockReturnValue({
            select: vi.fn().mockReturnValue({
                eq: vi.fn().mockReturnThis(),
                order: vi.fn().mockReturnValue({
                    limit: vi.fn().mockResolvedValue({
                        data: [{ ticker: 'AAPL', signal: 'BUY' }],
                        error: null,
                    }),
                }),
            }),
        });
        (global.fetch as ReturnType<typeof vi.fn>)
            .mockResolvedValueOnce({
                ok: true,
                json: async () => ({
                    choices: [
                        {
                            message: {
                                role: 'assistant',
                                content: null,
                                tool_calls: [
                                    {
                                        id: 'call_rls_1',
                                        type: 'function',
                                        function: {
                                            name: 'query_database_table',
                                            arguments: JSON.stringify({
                                                table_name: 'trades',
                                                limit: 2,
                                            }),
                                        },
                                    },
                                ],
                            },
                        },
                    ],
                }),
            })
            .mockResolvedValueOnce({
                ok: true,
                json: async () => ({
                    choices: [{ message: { role: 'assistant', content: 'Checked AAPL.' } }],
                }),
            });

        await handleChatMessage({ messages: [{ role: 'user', content: 'AAPL trades' }] });
        expect(mockPublicFrom).toHaveBeenCalledWith('trades');
        expect(mockFrom).not.toHaveBeenCalledWith('trades');
    });

    it('executeMarketSentimentTool selects schema columns, propagates DB errors, and validates table query filters', async () => {
        const { executeMarketSentimentTool, executeDatabaseQueryTool, QUERY_DATABASE_TABLE_TOOL } =
            await import('./chat-tools');

        expect(QUERY_DATABASE_TABLE_TOOL.function.description).not.toContain('leaderboard');

        let feelingSelect = '';
        const clientOk = {
            from: vi.fn((table: string) => {
                if (table === 'market_feeling') {
                    return {
                        select: (cols: string) => {
                            feelingSelect = cols;
                            return {
                                order: () => ({
                                    limit: async () => ({
                                        data: [
                                            {
                                                id: '1',
                                                sentiment_label: 'GREED',
                                                confidence_score: 0.72,
                                            },
                                        ],
                                        error: null,
                                    }),
                                }),
                            };
                        },
                    };
                }
                return {
                    select: () => ({
                        order: () => ({
                            limit: async () => ({
                                data: [
                                    {
                                        id: 'n1',
                                        title: 'Daily',
                                        content: 'Summary',
                                        created_at: '2026-01-01',
                                    },
                                ],
                                error: null,
                            }),
                        }),
                    }),
                };
            }),
        };

        const res = await executeMarketSentimentTool({}, clientOk);
        expect(feelingSelect).toContain('sentiment_label');
        expect(feelingSelect).toContain('confidence_score');
        expect(feelingSelect).not.toMatch(/\bsentiment\b(?!_)/);
        expect(res.trace.summary).toContain('GREED');

        const clientErr = {
            from: vi.fn(() => ({
                select: () => ({
                    order: () => ({
                        limit: async () => ({ data: null, error: 'DB failure' }),
                    }),
                }),
            })),
        };
        const errRes = await executeMarketSentimentTool({}, clientErr);
        expect(JSON.parse(errRes.result).error).toContain('DB failure');

        const badFilter = await executeDatabaseQueryTool(
            { table_name: 'trades', filter_column: 'embedding', filter_value: 'x' },
            clientOk,
        );
        expect(JSON.parse(badFilter.result).error).toMatch(/not allowed/i);

        const badOrder = await executeDatabaseQueryTool(
            { table_name: 'trades', order_by: 'nonexistent_col' },
            clientOk,
        );
        expect(JSON.parse(badOrder.result).error).toMatch(/not allowed/i);
    });
});
