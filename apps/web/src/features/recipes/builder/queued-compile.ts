import type { BuilderMessage } from './compiler';

/**
 * The one piece of builder state that survives a reload: a compile that is
 * already queued. The job lives on the recipe queue and the token is already
 * spent, so a refresh must not cost the visitor their sentence or a second
 * compile — the page reattaches to the job id and keeps counting from the moment
 * it was enqueued.
 *
 * The record holds three primitives on purpose. The hook needs the job id, the
 * sentence to put back in the box, and the enqueue time; keeping the whole
 * conversation would buy nothing (adoption only ever restores the opening
 * sentence) and would drag a malformed-message matrix into a storage boundary
 * that should stay boring.
 *
 * sessionStorage, not localStorage: it belongs to this tab, dies with it, and is
 * never a saved draft. Nothing is written before `enqueueCompileFn` returns.
 */
export const QUEUED_COMPILE_KEY = 'builder_queued_compile:v1';

/**
 * A record older than this is stale: the queue's own sweep fails unclaimed rows
 * after ten minutes, so there is nothing left to reattach to and resurrecting it
 * would cancel a job the worker already finished.
 */
export const QUEUED_COMPILE_MAX_AGE_MS = 10 * 60 * 1000;
/** Tolerance for a clock that runs a few seconds ahead of ours. */
const QUEUED_COMPILE_MAX_SKEW_MS = 5_000;

export interface QueuedCompile {
    jobId: string;
    /** The opening sentence, so the box is restored rather than the whole transcript. */
    idea: string;
    enqueuedAt: number;
}

function storage(): Storage | null {
    if (typeof window === 'undefined') return null;
    try {
        return window.sessionStorage;
    } catch {
        return null;
    }
}

/** The opening user turn — the sentence typed, not a later alignment-answer block. */
export function openingIdea(messages: BuilderMessage[]): string {
    return messages.find((message) => message.role === 'user')?.content ?? '';
}

export function saveQueuedCompile(value: QueuedCompile): void {
    const store = storage();
    if (!store) return;
    try {
        store.setItem(QUEUED_COMPILE_KEY, JSON.stringify(value));
    } catch {
        // Full or blocked: the page keeps the job in memory and simply cannot outlive a reload.
    }
}

/** The queued compile, or null for anything absent, malformed or expired. */
export function loadQueuedCompile(): QueuedCompile | null {
    const store = storage();
    if (!store) return null;
    try {
        const raw = store.getItem(QUEUED_COMPILE_KEY);
        if (!raw) return null;
        const parsed = JSON.parse(raw) as Partial<QueuedCompile>;
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null;
        if (typeof parsed.jobId !== 'string' || !parsed.jobId.trim()) return null;
        // A record with no sentence would adopt an empty box and then lock the CTA and chips
        // behind `isRestoring`, so it is malformed rather than merely unhelpful.
        if (typeof parsed.idea !== 'string' || !parsed.idea.trim()) return null;
        // A clock that is missing or slightly ahead is not a reason to cancel someone's
        // paid compile: fall back to "queued just now" and let the poll decide. A record
        // past the sweep window, or far in the future, never loads at all.
        const now = Date.now();
        const enqueuedAt =
            typeof parsed.enqueuedAt === 'number' && Number.isFinite(parsed.enqueuedAt)
                ? parsed.enqueuedAt
                : now;
        if (enqueuedAt > now + QUEUED_COMPILE_MAX_SKEW_MS) return null;
        if (enqueuedAt < now - QUEUED_COMPILE_MAX_AGE_MS) return null;
        return { jobId: parsed.jobId, idea: parsed.idea, enqueuedAt };
    } catch {
        return null;
    }
}

export function clearQueuedCompile(): void {
    const store = storage();
    if (!store) return;
    try {
        store.removeItem(QUEUED_COMPILE_KEY);
    } catch {
        // Nothing to do: a failed clear must never block the page.
    }
}
