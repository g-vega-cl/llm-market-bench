import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
    handleDistillChatMemory,
    handleFetchMyChatMemories,
    handleSaveChatMemory,
} from './chat-server';
import { executeGetMySavedThesesTool, executeSearchMemoriesTool } from './chat-tools';

// Mock Supabase Server Client
const mockFrom = vi.fn();

vi.mock('~/lib/auth', () => ({
    getAuthServerClient: () => ({
        auth: {
            getUser: vi.fn(),
        },
    }),
}));

vi.mock('~/lib/db', () => ({
    getDbServerClient: () => ({
        from: mockFrom,
    }),
    getDbAdminClient: () => ({
        from: mockFrom,
    }),
}));

describe('Chat Memories Server Handlers', () => {
    const originalEnv = process.env;

    beforeEach(() => {
        vi.clearAllMocks();
        global.fetch = vi.fn();
        process.env = {
            ...originalEnv,
            DEEPSEEK_API_KEY: 'test-deepseek-key',
            FREE_LLM_PROXY_URL: 'https://llm.clvg.uk/v1',
            FREE_PROXY_MASTER_KEY: 'test-master-key',
        };
    });

    describe('handleDistillChatMemory', () => {
        it('distills through the guest alias when the caller is a guest', async () => {
            (global.fetch as ReturnType<typeof vi.fn>).mockResolvedValue({
                ok: true,
                json: async () => ({
                    choices: [
                        {
                            message: {
                                role: 'assistant',
                                content: JSON.stringify({
                                    ticker: 'NVO',
                                    thesis: 'NVO margin expansion is stalling on manufacturing capex.',
                                    tags: ['GLP-1'],
                                    importance_score: 7,
                                }),
                            },
                        },
                    ],
                }),
            });

            await handleDistillChatMemory(
                {
                    userQuery: 'Should I invest in NVO?',
                    assistantResponse: 'NVO has strong GLP-1 revenue growth...',
                },
                { kind: 'guest', guestId: 'guest-7', ownerKey: 'guest:guest-7', balance: 4 },
            );

            const [, fetchInit] = (global.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
            expect(JSON.parse(fetchInit.body).model).toBe('free-fast');
        });

        it('should call the free-llm proxy auto-go alias with distillation prompt and return structured thesis', async () => {
            const mockDistilledPayload = {
                ticker: 'NVO',
                thesis: 'NVO revenue growth in obesity remains solid, but margin expansion is stalling due to manufacturing capex and intense LLY competition.',
                tags: ['GLP-1', 'margin-compression', 'pharma'],
                importance_score: 8,
            };

            (global.fetch as ReturnType<typeof vi.fn>).mockResolvedValue({
                ok: true,
                json: async () => ({
                    choices: [
                        {
                            message: {
                                role: 'assistant',
                                content: `\`\`\`json\n${JSON.stringify(mockDistilledPayload)}\n\`\`\``,
                            },
                        },
                    ],
                }),
            });

            const result = await handleDistillChatMemory({
                userQuery: 'Should I invest in NVO based on current memories and trades?',
                assistantResponse:
                    'NVO shows strong GLP-1 revenue growth, but recent agent trades trimmed exposure due to margin normalization.',
            });

            expect(global.fetch).toHaveBeenCalledTimes(1);
            const [fetchUrl, fetchInit] = (global.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
            expect(String(fetchUrl)).toBe('https://llm.clvg.uk/v1/chat/completions');
            expect(fetchInit.headers.Authorization).toBe('Bearer test-master-key');
            const body = JSON.parse(fetchInit.body);
            expect(body.model).toBe('auto-go');
            expect(result).toEqual(mockDistilledPayload);
        });

        it('should include custom instructions when provided', async () => {
            (global.fetch as ReturnType<typeof vi.fn>).mockResolvedValue({
                ok: true,
                json: async () => ({
                    choices: [
                        {
                            message: {
                                role: 'assistant',
                                content: JSON.stringify({
                                    ticker: 'NVO',
                                    thesis: 'Supply bottlenecks for Wegovy will cap near-term market share gains.',
                                    tags: ['supply-chain', 'pharma'],
                                    importance_score: 9,
                                }),
                            },
                        },
                    ],
                }),
            });

            await handleDistillChatMemory({
                userQuery: 'Tell me about NVO supply issues',
                assistantResponse: 'Production has faced delays...',
                customInstruction: 'Focus strictly on the manufacturing bottlenecks and timeline',
            });

            const fetchCall = (global.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
            const body = JSON.parse(fetchCall[1].body);
            expect(body.messages[1].content).toContain(
                'Focus strictly on the manufacturing bottlenecks and timeline',
            );
        });
    });

    describe('handleSaveChatMemory', () => {
        it('scopes a guest save to the guest id', async () => {
            const mockInsert = vi.fn().mockReturnValue({
                select: vi.fn().mockReturnValue({
                    single: vi.fn().mockResolvedValue({ data: { id: 'mem-guest' }, error: null }),
                }),
            });
            mockFrom.mockReturnValue({ insert: mockInsert });

            await handleSaveChatMemory(
                { ticker: 'NVO', thesis: 'A distilled thesis' },
                { kind: 'guest', guestId: 'guest-42', ownerKey: 'guest:guest-42', balance: 2 },
            );

            expect(mockInsert).toHaveBeenCalledWith(
                expect.objectContaining({ user_id: 'guest-42' }),
            );
        });

        it('should insert record into chat_memories with user_id', async () => {
            const insertedRow = {
                id: 'mem-999',
                user_id: 'user-123-abc',
                ticker: 'NVO',
                thesis: 'NVO margin pressure thesis',
                tags: ['GLP-1'],
                importance_score: 8,
                source_query: 'Should I invest in NVO?',
                created_at: '2026-09-04T12:00:00Z',
            };

            const mockInsert = vi.fn().mockReturnValue({
                select: vi.fn().mockReturnValue({
                    single: vi.fn().mockResolvedValue({ data: insertedRow, error: null }),
                }),
            });

            mockFrom.mockReturnValue({
                insert: mockInsert,
            });

            const result = await handleSaveChatMemory(
                {
                    ticker: 'NVO',
                    thesis: 'NVO margin pressure thesis',
                    tags: ['GLP-1'],
                    importance_score: 8,
                    sourceQuery: 'Should I invest in NVO?',
                },
                {
                    kind: 'user',
                    userId: 'user-123-abc',
                    ownerKey: 'user:user-123-abc',
                    email: 'g.vega.cl@gmail.com',
                },
            );

            expect(mockFrom).toHaveBeenCalledWith('chat_memories');
            expect(mockInsert).toHaveBeenCalledWith({
                user_id: 'user-123-abc',
                ticker: 'NVO',
                thesis: 'NVO margin pressure thesis',
                tags: ['GLP-1'],
                importance_score: 8,
                source_query: 'Should I invest in NVO?',
            });
            expect(result).toEqual(insertedRow);
        });

        it('should validate that thesis is provided and non-empty', async () => {
            await expect(
                handleSaveChatMemory(
                    {
                        ticker: 'NVO',
                        thesis: '   ',
                    },
                    {
                        kind: 'user',
                        userId: 'user-123-abc',
                        ownerKey: 'user:user-123-abc',
                        email: 'g.vega.cl@gmail.com',
                    },
                ),
            ).rejects.toThrow('Thesis content is required');
        });
    });

    describe('handleFetchMyChatMemories', () => {
        it('should fetch chat memories for the authenticated user only', async () => {
            const sampleRows = [
                {
                    id: 'mem-1',
                    user_id: 'user-123-abc',
                    ticker: 'NVO',
                    thesis: 'Thesis on NVO',
                    tags: ['pharma'],
                    importance_score: 8,
                    created_at: '2026-09-04T12:00:00Z',
                },
            ];

            const mockOrder = vi.fn().mockResolvedValue({ data: sampleRows, error: null });
            const mockEqUser = vi.fn().mockReturnValue({ order: mockOrder });
            const mockSelect = vi.fn().mockReturnValue({ eq: mockEqUser });

            mockFrom.mockReturnValue({
                select: mockSelect,
            });

            const result = await handleFetchMyChatMemories(
                {},
                {
                    kind: 'user',
                    userId: 'user-123-abc',
                    ownerKey: 'user:user-123-abc',
                    email: 'g.vega.cl@gmail.com',
                },
            );

            expect(mockFrom).toHaveBeenCalledWith('chat_memories');
            expect(mockEqUser).toHaveBeenCalledWith('user_id', 'user-123-abc');
            expect(result).toEqual(sampleRows);
        });
    });

    describe('executeGetMySavedThesesTool', () => {
        it('should retrieve user saved theses matching ticker from chat_memories', async () => {
            const mockSelect = vi.fn();
            const mockEqUser = vi.fn();
            const mockEqTicker = vi.fn();
            const mockOrder = vi.fn();

            const mockLimit = vi.fn().mockResolvedValue({
                data: [
                    {
                        id: 'mem-1',
                        ticker: 'NVO',
                        thesis: 'NVO capex margin drag',
                        tags: ['pharma'],
                        importance_score: 8,
                        created_at: '2026-09-04T12:00:00Z',
                    },
                ],
                error: null,
            });

            mockOrder.mockReturnValue({ limit: mockLimit });
            mockEqTicker.mockReturnValue({ order: mockOrder });
            mockEqUser.mockReturnValue({
                eq: mockEqTicker,
                order: mockOrder,
            });
            mockSelect.mockReturnValue({ eq: mockEqUser });

            const mockSupabase = {
                from: vi.fn().mockReturnValue({ select: mockSelect }),
            };

            const { result, trace } = await executeGetMySavedThesesTool(
                { ticker: 'NVO' },
                mockSupabase,
                'user-123-abc',
            );

            expect(mockSupabase.from).toHaveBeenCalledWith('chat_memories');
            expect(mockEqUser).toHaveBeenCalledWith('user_id', 'user-123-abc');
            expect(mockEqTicker).toHaveBeenCalledWith('ticker', 'NVO');
            expect(trace.tool_name).toBe('get_my_saved_theses');
            expect(trace.summary).toContain('Retrieved 1 saved thesis for NVO');
            expect(result).toContain('NVO capex margin drag');
        });
    });

    describe('executeSearchMemoriesTool', () => {
        it('returns structured historical_parallel in search_memories_and_theses results', async () => {
            const mockMemories = [
                {
                    id: 'mem-1',
                    title: 'Strait of Hormuz Escalation',
                    content: 'Naval tensions threaten Gulf tanker traffic.',
                    tickers: ['USO'],
                    tags: ['oil', 'geopolitics'],
                    importance_score: 8,
                    possible_scenarios: null,
                    metadata: {
                        historical_parallel: {
                            title: '2024 Red Sea Disruptions',
                            timeframe: 'Jan - Mar 2024',
                            precedent: 'Drone attacks rerouted shipping.',
                            market_reaction: 'Brent jumped 12%.',
                            takeaway: 'Short-term spike faded.',
                            affected_assets: ['USO'],
                        },
                    },
                    created_at: '2026-09-09T10:00:00Z',
                },
            ];

            const mockLimit = vi.fn().mockResolvedValue({ data: mockMemories, error: null });
            const mockOrder = vi.fn().mockReturnValue({ limit: mockLimit });
            const mockIlike = vi.fn().mockReturnValue({
                order: mockOrder,
                limit: vi.fn().mockResolvedValue({ data: [], error: null }),
            });
            const mockContains = vi.fn().mockReturnValue({
                limit: vi.fn().mockResolvedValue({ data: [], error: null }),
            });
            const mockSelect = vi.fn().mockReturnValue({
                ilike: mockIlike,
                contains: mockContains,
            });

            const mockSupabase = {
                from: vi.fn().mockReturnValue({ select: mockSelect }),
            };

            const { result, trace } = await executeSearchMemoriesTool(
                { ticker: 'USO' },
                mockSupabase,
            );

            expect(mockSupabase.from).toHaveBeenCalledWith('memories');
            expect(mockIlike).toHaveBeenCalledWith('content', '%USO%');
            expect(mockContains).toHaveBeenCalledWith('tags', ['USO']);
            expect(trace.tool_name).toBe('search_memories_and_theses');
            expect(trace.summary).toContain('Retrieved 1 memories');

            const parsed = JSON.parse(result);
            expect(parsed.memories).toHaveLength(1);
            expect(parsed.memories[0].historical_parallel).toBeDefined();
            expect(parsed.memories[0].historical_parallel.title).toBe('2024 Red Sea Disruptions');
            expect(parsed.memories[0].historical_parallel.market_reaction).toBe(
                'Brent jumped 12%.',
            );
            expect(parsed.memories[0].historical_parallel.affected_assets).toContain('USO');
        });
    });
});
