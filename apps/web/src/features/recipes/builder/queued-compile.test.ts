import { beforeEach, describe, expect, it } from 'vitest';
import {
    clearQueuedCompile,
    loadQueuedCompile,
    openingIdea,
    QUEUED_COMPILE_KEY,
    QUEUED_COMPILE_MAX_AGE_MS,
    saveQueuedCompile,
} from './queued-compile';

function write(raw: string): void {
    window.sessionStorage.setItem(QUEUED_COMPILE_KEY, raw);
}

describe('queued compile record', () => {
    beforeEach(() => {
        window.sessionStorage.clear();
    });

    it('round-trips the job, the sentence and the enqueue time', () => {
        const enqueuedAt = Date.now() - 4_000;
        saveQueuedCompile({ jobId: 'job-1', idea: 'buy chipmakers on AI capex', enqueuedAt });

        expect(loadQueuedCompile()).toEqual({
            jobId: 'job-1',
            idea: 'buy chipmakers on AI capex',
            enqueuedAt,
        });
    });

    it('is absent until something is queued, and gone after a clear', () => {
        expect(loadQueuedCompile()).toBeNull();
        saveQueuedCompile({ jobId: 'job-1', idea: 'buy chipmakers', enqueuedAt: Date.now() });
        clearQueuedCompile();
        expect(loadQueuedCompile()).toBeNull();
    });

    it('rejects anything that is not a complete record', () => {
        write('{not json');
        expect(loadQueuedCompile()).toBeNull();

        write('null');
        expect(loadQueuedCompile()).toBeNull();

        write('[]');
        expect(loadQueuedCompile()).toBeNull();

        write(JSON.stringify({ idea: 'buy chipmakers', enqueuedAt: Date.now() }));
        expect(loadQueuedCompile()).toBeNull();

        write(JSON.stringify({ jobId: '   ', idea: 'buy chipmakers', enqueuedAt: Date.now() }));
        expect(loadQueuedCompile()).toBeNull();

        write(JSON.stringify({ jobId: 'job-1', enqueuedAt: Date.now() }));
        expect(loadQueuedCompile()).toBeNull();

        // A blank sentence would adopt an empty box and lock the CTA behind `isRestoring`.
        write(JSON.stringify({ jobId: 'job-1', idea: '   ', enqueuedAt: Date.now() }));
        expect(loadQueuedCompile()).toBeNull();
    });

    it('expires a record the queue has already swept', () => {
        write(
            JSON.stringify({
                jobId: 'job-1',
                idea: 'buy chipmakers',
                enqueuedAt: Date.now() - QUEUED_COMPILE_MAX_AGE_MS - 1_000,
            }),
        );
        expect(loadQueuedCompile()).toBeNull();
    });

    it('rejects a clock far in the future instead of cancelling a live compile', () => {
        write(
            JSON.stringify({
                jobId: 'job-1',
                idea: 'buy chipmakers',
                enqueuedAt: Date.now() + 120_000,
            }),
        );
        expect(loadQueuedCompile()).toBeNull();
    });

    it('tolerates a few seconds of clock skew', () => {
        write(
            JSON.stringify({
                jobId: 'job-1',
                idea: 'buy chipmakers',
                enqueuedAt: Date.now() + 2_000,
            }),
        );
        expect(loadQueuedCompile()).not.toBeNull();
    });

    it('falls back to "queued just now" when the clock is missing', () => {
        write(JSON.stringify({ jobId: 'job-1', idea: 'buy chipmakers' }));
        const loaded = loadQueuedCompile();
        expect(loaded).not.toBeNull();
        expect(Math.abs((loaded?.enqueuedAt ?? 0) - Date.now())).toBeLessThan(2_000);
    });
});

describe('openingIdea', () => {
    it('keeps the sentence, not a later alignment answer block', () => {
        expect(
            openingIdea([
                { role: 'assistant', content: 'Alignment questions: 1. Which universe?' },
                { role: 'user', content: 'buy chipmakers on AI capex' },
                { role: 'assistant', content: 'Which chipmakers?' },
                { role: 'user', content: 'Alignment choices: - Which chipmakers?: All' },
            ]),
        ).toBe('buy chipmakers on AI capex');
    });

    it('is empty for a conversation with no user turn', () => {
        expect(openingIdea([{ role: 'assistant', content: 'hello' }])).toBe('');
    });
});
