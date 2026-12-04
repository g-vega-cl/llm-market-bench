import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { loadQueuedCompile, saveQueuedCompile } from './queued-compile';
import { useBuilderChat } from './use-builder-chat';

const posthogCapture = vi.fn();

vi.mock('@posthog/react', () => ({
    usePostHog: () => ({ capture: posthogCapture }),
}));

vi.mock('./compile-queue', async (importOriginal) => ({
    // Keep the pure helpers real (the abandon threshold is behaviour under test);
    // only the server functions are faked.
    ...(await importOriginal<typeof import('./compile-queue')>()),
    enqueueCompileFn: vi.fn(),
    fetchCompileJobFn: vi.fn(),
    cancelCompileFn: vi.fn().mockResolvedValue({ cancelled: true }),
}));

import { cancelCompileFn, enqueueCompileFn, fetchCompileJobFn } from './compile-queue';

function wrapper({ children }: { children: React.ReactNode }) {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

function job(overrides: Record<string, unknown>) {
    return {
        id: 'job-1',
        status: 'completed',
        progress_pct: 100,
        result_json: null,
        error_message: null,
        ...overrides,
    };
}

beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.clear();
    vi.mocked(enqueueCompileFn).mockResolvedValue({ jobId: 'job-1' } as never);
});

describe('useBuilderChat (a compile that outlives a reload)', () => {
    beforeEach(() => {
        window.sessionStorage.clear();
    });

    const queued = (overrides: Record<string, unknown> = {}) => ({
        jobId: 'job-reload-1',
        idea: 'buy chipmakers on AI capex',
        enqueuedAt: Date.now() - 65_000,
        ...overrides,
    });

    it('reattaches to the job and puts the sentence back in the box, not in a new card', async () => {
        vi.mocked(fetchCompileJobFn).mockResolvedValue(
            job({ status: 'pending', progress_pct: 0 }) as never,
        );
        saveQueuedCompile(queued());

        const { result } = renderHook(() => useBuilderChat({}), { wrapper });

        // The restored page keeps the describe step: no conversation, no pipeline,
        // so the SSR frame and the hydrated frame have the same shape.
        expect(result.current.messages).toEqual([]);
        expect(result.current.draft).toBe('buy chipmakers on AI capex');
        expect(result.current.isRestoring).toBe(true);
        expect(result.current.isCompiling).toBe(false);

        await waitFor(() => expect(result.current.phase).toBe('queued'));
        // The strip keeps counting from when the job was queued, not from the reload.
        expect(result.current.elapsedMs).toBeGreaterThanOrEqual(60_000);
        expect(result.current.statusDetail).toMatch(/still queued/i);
        expect(result.current.isRestoring).toBe(true);
    });

    it('keeps a result that landed while the tab was closed instead of cancelling it', async () => {
        // Six minutes old — past the client give-up window, so the job already ran.
        vi.mocked(fetchCompileJobFn).mockResolvedValue(
            job({
                result_json: {
                    content: JSON.stringify({
                        status: 'question',
                        question: 'Which chipmakers?',
                        options: ['All', 'Large-cap'],
                    }),
                },
            }) as never,
        );
        saveQueuedCompile(queued({ enqueuedAt: Date.now() - 6 * 60_000 }));

        const { result } = renderHook(() => useBuilderChat({}), { wrapper });

        await waitFor(() => expect(result.current.phase).toBe('question'));
        expect(cancelCompileFn).not.toHaveBeenCalled();
        expect(result.current.error).toBeNull();
        // The conversation is seeded at settle time, in order.
        expect(result.current.messages.map((message) => message.role)).toEqual([
            'user',
            'assistant',
        ]);
        expect(result.current.messages[0]?.content).toBe('buy chipmakers on AI capex');
        // The sentence moved into the transcript, so the box is empty and the enabled CTA
        // cannot re-spend a compile on the idea that just landed an answer.
        expect(result.current.draft).toBe('');
        expect(loadQueuedCompile()).toBeNull();
    });

    it('clears the record when the restored job fails and keeps the sentence in the transcript', async () => {
        vi.mocked(fetchCompileJobFn).mockResolvedValue(
            job({ status: 'failed', result_json: null, error_message: 'provider 503' }) as never,
        );
        saveQueuedCompile(queued());

        const { result } = renderHook(() => useBuilderChat({}), { wrapper });

        await waitFor(() => expect(result.current.phase).toBe('error'));
        expect(result.current.error).toBe('provider 503');
        // The sentence moved into the transcript, so `Try again` re-sends it rather than
        // doing nothing (a `Try again` beside an empty conversation would be inert).
        expect(result.current.messages[0]?.content).toBe('buy chipmakers on AI capex');
        expect(result.current.draft).toBe('');
        expect(loadQueuedCompile()).toBeNull();
    });

    it('clears the record when the queue is abandoned', async () => {
        vi.useFakeTimers();
        try {
            vi.mocked(fetchCompileJobFn).mockResolvedValue(
                job({ status: 'pending', progress_pct: 0 }) as never,
            );
            saveQueuedCompile(queued({ enqueuedAt: Date.now() }));

            const { result } = renderHook(() => useBuilderChat({}), { wrapper });
            await act(async () => {
                await vi.advanceTimersByTimeAsync(301_000);
            });

            expect(result.current.phase).toBe('error');
            expect(result.current.error).toMatch(/never picked this request up/i);
            expect(cancelCompileFn).toHaveBeenCalledWith({ data: { jobId: 'job-reload-1' } });
            expect(loadQueuedCompile()).toBeNull();
        } finally {
            vi.useRealTimers();
        }
    });

    it('recovers from a vanished row by re-sending the sentence in the box', async () => {
        // First poll: the row is gone. The retry then enqueues the sentence from the box.
        vi.mocked(fetchCompileJobFn).mockResolvedValue(null as never);
        saveQueuedCompile(queued());

        const { result } = renderHook(() => useBuilderChat({}), { wrapper });
        await waitFor(() => expect(result.current.phase).toBe('error'));

        await act(async () => {
            result.current.retry();
            await Promise.resolve();
        });

        expect(enqueueCompileFn).toHaveBeenCalledWith({
            data: { messages: [{ role: 'user', content: 'buy chipmakers on AI capex' }] },
        });
    });

    it('leaves a ?idea= deep link alone and keeps the record for a later visit', async () => {
        vi.mocked(fetchCompileJobFn).mockResolvedValue(
            job({ status: 'pending', progress_pct: 0 }) as never,
        );
        saveQueuedCompile(queued());

        const { result } = renderHook(() => useBuilderChat({ idea: 'sentence from the URL' }), {
            wrapper,
        });

        // Adopting here would clear the seeded turn after hydration and change the card's
        // shape, so the URL wins the page and the paid job stays adoptable next time.
        expect(result.current.messages).toEqual([
            { role: 'user', content: 'sentence from the URL' },
        ]);
        expect(result.current.draft).toBe('');
        expect(result.current.isRestoring).toBe(false);
        expect(loadQueuedCompile()).not.toBeNull();
        expect(fetchCompileJobFn).not.toHaveBeenCalled();
    });

    it('keeps the record when the poll fails in transport, so a reload can still reattach', async () => {
        vi.mocked(fetchCompileJobFn).mockRejectedValue(new Error('Failed to fetch') as never);
        saveQueuedCompile(queued());

        const { result } = renderHook(() => useBuilderChat({}), { wrapper });

        await waitFor(() => expect(result.current.phase).toBe('error'));
        expect(result.current.error).toBe('Failed to fetch');
        // The row may still be pending/processing and its token is spent: a transport error is
        // not a settle, so the handle survives for the next load.
        expect(loadQueuedCompile()).not.toBeNull();
        expect(result.current.isRestoring).toBe(false);
    });

    it('does not seed a stale adopted sentence after a transport failure', async () => {
        vi.mocked(fetchCompileJobFn)
            .mockRejectedValueOnce(new Error('Failed to fetch') as never)
            .mockResolvedValueOnce(
                job({
                    result_json: {
                        content: JSON.stringify({
                            status: 'question',
                            question: 'Which chipmakers?',
                            options: ['All', 'Large-cap'],
                        }),
                    },
                }) as never,
            );
        saveQueuedCompile(queued());

        const { result } = renderHook(() => useBuilderChat({}), { wrapper });
        await waitFor(() => expect(result.current.phase).toBe('error'));

        // The visitor moves on with a different sentence; the transcript must belong to it,
        // not to the sentence the failed adoption left in the box.
        await act(async () => {
            await result.current.send('a completely different sentence');
        });
        await waitFor(() => expect(result.current.phase).toBe('question'));

        expect(result.current.messages[0]?.content).toBe('a completely different sentence');
        expect(result.current.messages).toHaveLength(2);
    });

    it('never cancels a job the worker is already running', async () => {
        vi.useFakeTimers();
        try {
            vi.mocked(fetchCompileJobFn).mockResolvedValue(
                job({ status: 'processing', progress_pct: 30 }) as never,
            );
            saveQueuedCompile(queued());

            const { result } = renderHook(() => useBuilderChat({}), { wrapper });
            await act(async () => {
                await vi.advanceTimersByTimeAsync(2_500);
            });
            expect(result.current.phase).toBe('compiling');

            // Past the client give-up window: an unclaimed row would be cancelled here,
            // but a claimed one keeps its result and the queue's own sweep owns failure.
            await act(async () => {
                await vi.advanceTimersByTimeAsync(301_000);
            });

            expect(cancelCompileFn).not.toHaveBeenCalled();
            expect(result.current.phase).toBe('compiling');
            expect(result.current.error).toBeNull();
            expect(loadQueuedCompile()).not.toBeNull();
        } finally {
            vi.useRealTimers();
        }
    });

    it('re-arms the give-up window after a claimed row goes back to pending', async () => {
        vi.useFakeTimers();
        try {
            vi.mocked(fetchCompileJobFn).mockResolvedValue(
                job({ status: 'processing', progress_pct: 30 }) as never,
            );
            saveQueuedCompile(queued());

            const { result } = renderHook(() => useBuilderChat({}), { wrapper });
            await act(async () => {
                await vi.advanceTimersByTimeAsync(2_500);
            });
            await act(async () => {
                await vi.advanceTimersByTimeAsync(301_000);
            });
            expect(cancelCompileFn).not.toHaveBeenCalled();

            // The queue reaps a stalled `processing` row back to `pending`. If the timer had
            // exited for good at the first threshold, nothing would ever give up from here.
            vi.mocked(fetchCompileJobFn).mockResolvedValue(
                job({ status: 'pending', progress_pct: 0 }) as never,
            );
            await act(async () => {
                await vi.advanceTimersByTimeAsync(305_000);
            });

            expect(cancelCompileFn).toHaveBeenCalledTimes(1);
            expect(result.current.phase).toBe('error');
            expect(result.current.error).toMatch(/never picked this request up/i);
            expect(loadQueuedCompile()).toBeNull();
        } finally {
            vi.useRealTimers();
        }
    });

    it('treats a row that no longer exists as a failure, not as a pending compile', async () => {
        vi.mocked(fetchCompileJobFn).mockResolvedValue(null as never);
        saveQueuedCompile(queued());

        const { result } = renderHook(() => useBuilderChat({}), { wrapper });

        await waitFor(() => expect(result.current.phase).toBe('error'));
        expect(result.current.error).toMatch(/no longer available/i);
        expect(result.current.isRestoring).toBe(false);
        expect(result.current.isCompiling).toBe(false);
        expect(loadQueuedCompile()).toBeNull();
    });

    it('refuses a second compile while the restored one is still running', async () => {
        vi.mocked(fetchCompileJobFn).mockResolvedValue(
            job({ status: 'processing', progress_pct: 40 }) as never,
        );
        saveQueuedCompile(queued());

        const { result } = renderHook(() => useBuilderChat({}), { wrapper });
        await waitFor(() => expect(result.current.phase).toBe('compiling'));

        await act(async () => {
            await result.current.send('a second idea');
        });
        expect(enqueueCompileFn).not.toHaveBeenCalled();
        expect(result.current.draft).toBe('buy chipmakers on AI capex');
    });

    it('forgets the record on reset', () => {
        saveQueuedCompile(queued());
        const { result } = renderHook(() => useBuilderChat({}), { wrapper });

        act(() => result.current.reset());

        expect(loadQueuedCompile()).toBeNull();
        expect(result.current.draft).toBe('');
        expect(result.current.isRestoring).toBe(false);
    });
});
