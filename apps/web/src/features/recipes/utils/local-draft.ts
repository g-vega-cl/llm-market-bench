import type { PushStrategy } from '../types';

/**
 * A strategy graph the visitor was editing when a save failed, kept in this
 * browser so a reload does not cost them the work.
 *
 * The builder's own idea is deliberately NOT persisted here: an unsubmitted
 * sentence lives only in the page. The one exception is a compile that has
 * already been queued — see `builder/queued-compile.ts`.
 */
export const DRAFT_STORAGE_KEY = 'recipe_draft:v1';

export interface LocalDraft {
    strategy: PushStrategy;
    savedAt: string;
    source: 'builder' | 'studio';
}

function readJson<T>(key: string): T | null {
    if (typeof window === 'undefined') return null;
    try {
        const raw = window.localStorage.getItem(key);
        if (!raw) return null;
        return JSON.parse(raw) as T;
    } catch {
        return null;
    }
}

function writeJson(key: string, value: unknown): void {
    if (typeof window === 'undefined') return;
    try {
        window.localStorage.setItem(key, JSON.stringify(value));
    } catch {
        // Storage full or disabled (private mode): the draft simply stays in memory.
    }
}

/** Keep the visitor's work in this browser until they sign in and run it. */
export function saveLocalDraft(
    strategy: PushStrategy,
    source: LocalDraft['source'] = 'studio',
): void {
    writeJson(DRAFT_STORAGE_KEY, {
        strategy,
        savedAt: new Date().toISOString(),
        source,
    } satisfies LocalDraft);
}

export function loadLocalDraft(): LocalDraft | null {
    const draft = readJson<LocalDraft>(DRAFT_STORAGE_KEY);
    if (!draft || typeof draft !== 'object' || !draft.strategy) return null;
    if (!Array.isArray(draft.strategy.stages) || draft.strategy.stages.length !== 1) return null;
    return draft;
}

export function clearLocalDraft(): void {
    if (typeof window === 'undefined') return;
    try {
        window.localStorage.removeItem(DRAFT_STORAGE_KEY);
    } catch {
        // Nothing to do: a failed clear must not block navigation.
    }
}
