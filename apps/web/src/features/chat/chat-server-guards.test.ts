import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('~/lib/db', () => ({
    getDbServerClient: vi.fn(() => ({
        from: vi.fn(() => ({
            select: vi.fn(() => ({
                order: vi.fn(() => ({
                    limit: vi.fn().mockResolvedValue({ data: [], error: null }),
                })),
            })),
        })),
    })),
    getDbAdminClient: vi.fn(() => ({ from: vi.fn() })),
}));

import { prepareOutboundMessages } from './ChatInterface';
import {
    validateDistillMemoryPayload,
    validateFetchMemoriesPayload,
    validateSaveChatMemoryPayload,
} from './chat-memory-validators';
import { handleChatMessage, handleDistillChatMemory } from './chat-server';
import type { ChatMessage } from './chat-types';

describe('Chat server and client payload guards', () => {
    const origUrl = process.env.FREE_LLM_PROXY_URL;
    const origKey = process.env.FREE_PROXY_MASTER_KEY;

    beforeEach(() => {
        process.env.FREE_LLM_PROXY_URL = 'http://localhost:8000/v1';
        process.env.FREE_PROXY_MASTER_KEY = 'test-key';
    });

    afterEach(() => {
        process.env.FREE_LLM_PROXY_URL = origUrl;
        process.env.FREE_PROXY_MASTER_KEY = origKey;
        vi.restoreAllMocks();
    });

    it('uses current-turn tool output on tool-budget exhaustion instead of replaying prior turn assistant reply', async () => {
        vi.spyOn(globalThis, 'fetch').mockImplementation(() =>
            Promise.resolve(
                new Response(
                    JSON.stringify({
                        choices: [
                            {
                                message: {
                                    role: 'assistant',
                                    content: null,
                                    tool_calls: [
                                        {
                                            id: 'tc-1',
                                            type: 'function',
                                            function: {
                                                name: 'unknown_tool_name',
                                                arguments: 'null',
                                            },
                                        },
                                    ],
                                },
                            },
                        ],
                    }),
                    { status: 200, headers: { 'Content-Type': 'application/json' } },
                ),
            ),
        );
        const onStrike = vi.fn().mockResolvedValue({ strikes24h: 0, blocked: false });
        const reply = await handleChatMessage(
            {
                messages: [
                    { role: 'user', content: 'Turn 1' },
                    {
                        role: 'assistant',
                        content: '<off_topic>Stale turn 1 answer</off_topic>',
                    },
                    { role: 'user', content: 'Turn 2 question' },
                ],
            },
            {
                kind: 'user',
                userId: 'u-1',
                ownerKey: 'user:u-1',
                email: 'u@example.com',
            },
            onStrike,
        );
        expect(reply.content).not.toContain('Stale turn 1 answer');
        expect(reply.content).toContain('Unknown tool');
        expect(onStrike).not.toHaveBeenCalled();
    });

    it('windows outbound chat history to 40 messages and caps oversized content at 16,000 chars', () => {
        const longHistory: ChatMessage[] = Array.from({ length: 45 }, (_, idx) => ({
            role: idx % 2 === 0 ? 'user' : 'assistant',
            content: idx === 44 ? 'x'.repeat(20_000) : `msg-${idx}`,
        }));
        const prepared = prepareOutboundMessages(longHistory);
        expect(prepared).toHaveLength(40);
        expect(prepared[0].content).toBe('msg-5');
        expect(prepared[39].content).toHaveLength(16_000);
    });

    it('validates memory payloads and tolerates malformed LLM JSON types in handleDistillChatMemory', async () => {
        expect(validateFetchMemoriesPayload(undefined)).toEqual({});
        expect(validateFetchMemoriesPayload({ ticker: ' nvda ' })).toEqual({ ticker: 'NVDA' });
        expect(() => validateFetchMemoriesPayload({ ticker: 123 })).toThrow(/ticker/i);

        expect(() => validateSaveChatMemoryPayload(null)).toThrow(/invalid/i);
        expect(() => validateSaveChatMemoryPayload({ thesis: 123 })).toThrow(/required/i);
        expect(() => validateSaveChatMemoryPayload({ thesis: 'ok', tags: 'bad' })).toThrow(/tags/i);
        expect(
            validateSaveChatMemoryPayload({
                thesis: '  NVDA demand strong  ',
                ticker: 'nvda',
                importance_score: 99,
                tags: ['ai', 123, ''],
            }),
        ).toMatchObject({
            thesis: 'NVDA demand strong',
            ticker: 'NVDA',
            importance_score: 10,
            tags: ['ai'],
        });

        expect(() => validateDistillMemoryPayload(null)).toThrow(/invalid/i);
        expect(() =>
            validateDistillMemoryPayload({ assistantResponse: 'x'.repeat(16_001) }),
        ).toThrow(/maximum length/i);

        vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
            new Response(
                JSON.stringify({
                    choices: [
                        {
                            message: {
                                role: 'assistant',
                                content: JSON.stringify({
                                    ticker: ['NVDA'],
                                    thesis: ['non-string'],
                                    tags: ['macro', 42],
                                    importance_score: 12,
                                }),
                            },
                        },
                    ],
                }),
                { status: 200, headers: { 'Content-Type': 'application/json' } },
            ),
        );
        const distilled = await handleDistillChatMemory({
            userQuery: 'NVDA?',
            assistantResponse: 'NVDA beat estimates.',
        });
        expect(distilled.ticker).toBeUndefined();
        expect(distilled.tags).toEqual(['macro']);
        expect(distilled.importance_score).toBe(10);
    });
});
