import { beforeEach, describe, expect, it } from 'vitest';
import type { PushStrategy } from '../types';
import {
    clearLocalDraft,
    clearPendingIdea,
    DRAFT_STORAGE_KEY,
    loadLocalDraft,
    loadPendingIdea,
    readPendingIdeaFromCookieRecord,
    saveLocalDraft,
    savePendingIdea,
} from './local-draft';

const strategy = {
    version: '2.0-push',
    name: 'Chip Momentum',
    cadence: '3h',
    stages: [{ id: 's1', blocks: [{ id: 'b1', type: 'output_format' }], selected_tools: [] }],
} as PushStrategy;

function cookieRecord(): Record<string, string> {
    return Object.fromEntries(
        document.cookie
            .split(';')
            .map((part) => part.trim())
            .filter(Boolean)
            .map((part) => {
                const separator = part.indexOf('=');
                return [part.slice(0, separator), part.slice(separator + 1)] as const;
            }),
    );
}

function decodedCookieRecord(): Record<string, string> {
    return Object.fromEntries(
        Object.entries(cookieRecord()).map(([name, value]) => {
            try {
                return [name, decodeURIComponent(value)] as const;
            } catch {
                return [name, value] as const;
            }
        }),
    );
}

describe('local recipe draft', () => {
    beforeEach(() => {
        window.localStorage.clear();
    });

    it('round-trips a draft with its source and timestamp', () => {
        saveLocalDraft(strategy, 'builder');
        const draft = loadLocalDraft();
        expect(draft?.strategy.name).toBe('Chip Momentum');
        expect(draft?.source).toBe('builder');
        expect(typeof draft?.savedAt).toBe('string');
    });

    it('returns null for malformed storage instead of throwing', () => {
        window.localStorage.setItem(DRAFT_STORAGE_KEY, '{not json');
        expect(loadLocalDraft()).toBeNull();
    });

    it('ignores a draft whose graph is not single-stage', () => {
        window.localStorage.setItem(
            DRAFT_STORAGE_KEY,
            JSON.stringify({
                strategy: { ...strategy, stages: [] },
                savedAt: 'x',
                source: 'studio',
            }),
        );
        expect(loadLocalDraft()).toBeNull();
    });

    it('clears the draft', () => {
        saveLocalDraft(strategy);
        clearLocalDraft();
        expect(loadLocalDraft()).toBeNull();
    });
});

describe('pending builder idea', () => {
    beforeEach(() => {
        window.localStorage.clear();
        clearPendingIdea();
    });

    it('keeps the anonymous message across the login redirect', () => {
        savePendingIdea('buy chips on capex news');
        expect(loadPendingIdea()).toBe('buy chips on capex news');
    });

    it('mirrors the pending idea to a cookie so the server can render it on first paint', () => {
        savePendingIdea('buy chips on capex');
        expect(cookieRecord().bfy_builder_idea).toMatch(/^[A-Za-z0-9_-]+$/);
        expect(readPendingIdeaFromCookieRecord(decodedCookieRecord())).toBe('buy chips on capex');
    });

    it('preserves a literal percent sign without double-decoding', () => {
        const idea = 'Buy 50% of NVDA';
        savePendingIdea(idea);
        expect(cookieRecord().bfy_builder_idea).not.toContain('%');
        expect(readPendingIdeaFromCookieRecord(decodedCookieRecord())).toBe(idea);
        expect(loadPendingIdea()).toBe(idea);
    });

    it('preserves percent-encoded-looking text without decoding it twice', () => {
        const idea = 'Use 20%20 rule';
        savePendingIdea(idea);
        expect(cookieRecord().bfy_builder_idea).not.toContain('%');
        expect(readPendingIdeaFromCookieRecord(decodedCookieRecord())).toBe(idea);
        expect(loadPendingIdea()).toBe(idea);
    });

    it('splits a long idea across cookie chunks and clears every chunk', () => {
        const idea = '😀'.repeat(1000);
        savePendingIdea(idea);

        const record = cookieRecord();
        const chunkNames = Object.keys(record)
            .filter((name) => name === 'bfy_builder_idea' || name.startsWith('bfy_builder_idea.'))
            .sort();
        expect(chunkNames.length).toBeGreaterThan(1);
        expect(chunkNames).toContain('bfy_builder_idea');
        expect(readPendingIdeaFromCookieRecord(decodedCookieRecord())).toBe(idea);

        clearPendingIdea();
        expect(
            Object.keys(cookieRecord()).some(
                (name) => name === 'bfy_builder_idea' || name.startsWith('bfy_builder_idea.'),
            ),
        ).toBe(false);
    });

    it('keeps a maximum-length Unicode idea within the cookie header budget', () => {
        const idea = '市'.repeat(2000);
        savePendingIdea(idea);

        const chunkNames = Object.keys(cookieRecord()).filter(
            (name) => name === 'bfy_builder_idea' || name.startsWith('bfy_builder_idea.'),
        );
        expect(chunkNames.length).toBeGreaterThan(1);
        expect(document.cookie.length).toBeLessThan(16000);
        expect(readPendingIdeaFromCookieRecord(decodedCookieRecord())).toBe(idea);
    });

    it('ignores a blank idea', () => {
        savePendingIdea('   ');
        expect(loadPendingIdea()).toBeNull();
        expect(cookieRecord()).not.toHaveProperty('bfy_builder_idea');
    });

    it('clears the pending idea and its cookie once the recipe is compiled', () => {
        savePendingIdea('buy chips');
        clearPendingIdea();
        expect(loadPendingIdea()).toBeNull();
        expect(cookieRecord()).not.toHaveProperty('bfy_builder_idea');
    });
});
