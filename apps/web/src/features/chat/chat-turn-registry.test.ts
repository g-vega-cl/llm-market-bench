import { beforeEach, describe, expect, it, vi } from 'vitest';
import { handleChatMessage, LLM_CALL_TIMEOUT_MS, sendChatTurnOnce } from './chat-server';

vi.mock('~/lib/db', () => ({
    getDbServerClient: () => ({ from: vi.fn() }),
    getDbAdminClient: () => ({ from: vi.fn() }),
}));

describe('Chat turn registry (sendChatTurnOnce)', () => {
    const originalEnv = process.env;
    const caller = {
        kind: 'user' as const,
        userId: 'user-1',
        ownerKey: 'user:user-1',
        email: 'g.vega.cl@gmail.com',
    };

    function completion(content: string) {
        return {
            ok: true,
            json: async () => ({
                choices: [{ message: { role: 'assistant', content } }],
            }),
        };
    }

    beforeEach(() => {
        vi.clearAllMocks();
        global.fetch = vi.fn();
        process.env = {
            ...originalEnv,
            FREE_LLM_PROXY_URL: 'https://llm.clvg.uk/v1',
            FREE_PROXY_MASTER_KEY: 'test-master-key',
        };
    });

    it('attaches a retry carrying the same requestId to the turn already in flight', async () => {
        let releaseFetch: () => void = () => {};
        const gate = new Promise<void>((resolve) => {
            releaseFetch = resolve;
        });
        (global.fetch as ReturnType<typeof vi.fn>).mockImplementation(async () => {
            await gate;
            return completion('One run only.');
        });

        const payload = {
            messages: [{ role: 'user' as const, content: 'Hello' }],
            requestId: 'turn-in-flight-1',
        };
        const first = sendChatTurnOnce(payload, caller);
        const second = sendChatTurnOnce(payload, caller);
        releaseFetch();

        const [a, b] = await Promise.all([first, second]);
        expect(global.fetch).toHaveBeenCalledTimes(1);
        expect(a.content).toBe('One run only.');
        expect(b.content).toBe('One run only.');
    });

    it('serves a completed turn to a retry that lands after the socket died', async () => {
        (global.fetch as ReturnType<typeof vi.fn>).mockResolvedValue(
            completion('Answer after the drop.'),
        );
        const payload = {
            messages: [{ role: 'user' as const, content: 'Hello' }],
            requestId: 'turn-completed-1',
        };

        const first = await sendChatTurnOnce(payload, caller);
        const retry = await sendChatTurnOnce(payload, caller);

        expect(global.fetch).toHaveBeenCalledTimes(1);
        expect(first.content).toBe('Answer after the drop.');
        expect(retry.content).toBe('Answer after the drop.');
    });

    it('runs a separate job for a different requestId and scopes the key by caller', async () => {
        (global.fetch as ReturnType<typeof vi.fn>).mockResolvedValue(completion('Fresh.'));
        const messages = [{ role: 'user' as const, content: 'Hello' }];

        await sendChatTurnOnce({ messages, requestId: 'turn-distinct-1' }, caller);
        await sendChatTurnOnce({ messages, requestId: 'turn-distinct-2' }, caller);
        await sendChatTurnOnce(
            { messages, requestId: 'turn-distinct-1' },
            {
                ...caller,
                ownerKey: 'user:someone-else',
            },
        );

        expect(global.fetch).toHaveBeenCalledTimes(3);
    });

    it('drops a failed turn so the next attempt starts a fresh run', async () => {
        const fetchMock = global.fetch as ReturnType<typeof vi.fn>;
        fetchMock.mockRejectedValueOnce(new Error('proxy down'));
        fetchMock.mockResolvedValueOnce(completion('Recovered.'));
        const payload = {
            messages: [{ role: 'user' as const, content: 'Hello' }],
            requestId: 'turn-failed-1',
        };

        await expect(sendChatTurnOnce(payload, caller)).rejects.toThrow('proxy down');
        const retry = await sendChatTurnOnce(payload, caller);

        expect(fetchMock).toHaveBeenCalledTimes(2);
        expect(retry.content).toBe('Recovered.');
    });

    it('bounds every gateway call with a 60 second timeout and names the timeout to the user', async () => {
        const timeoutSpy = vi.spyOn(AbortSignal, 'timeout');
        (global.fetch as ReturnType<typeof vi.fn>).mockResolvedValue(completion('Fine.'));
        await handleChatMessage({ messages: [{ role: 'user', content: 'Hello' }] }, caller);

        expect(LLM_CALL_TIMEOUT_MS).toBe(60_000);
        expect(timeoutSpy).toHaveBeenCalledWith(60_000);
        expect((global.fetch as ReturnType<typeof vi.fn>).mock.calls[0][1].signal).toBeInstanceOf(
            AbortSignal,
        );

        const abort = new DOMException('The operation was aborted due to timeout', 'TimeoutError');
        (global.fetch as ReturnType<typeof vi.fn>).mockRejectedValueOnce(abort);
        await expect(
            handleChatMessage({ messages: [{ role: 'user', content: 'Hello' }] }, caller),
        ).rejects.toThrow(/longer than 60 seconds/);
        timeoutSpy.mockRestore();
    });
});
