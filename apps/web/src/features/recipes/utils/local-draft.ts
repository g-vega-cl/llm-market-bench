import type { PushStrategy } from '../types';

export const DRAFT_STORAGE_KEY = 'recipe_draft:v1';
export const PENDING_BUILDER_KEY = 'recipe_builder_pending:v1';
/**
 * Mirror of the parked builder idea, readable by the server during SSR. The
 * localStorage copy keeps the idea across a sign-in redirect; the cookie lets
 * the server paint the "Saved in this browser" card in the first frame instead
 * of inserting it after hydration (which shifts the form and stepper ~260px).
 */
export const PENDING_BUILDER_COOKIE = 'bfy_builder_idea';
export const PENDING_BUILDER_COOKIE_MAX_AGE = 60 * 60 * 24 * 30;
const PENDING_BUILDER_COOKIE_CHUNK_SIZE = 3000;
const PENDING_BUILDER_COOKIE_MAX_CHUNKS = 8;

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

/**
 * An anonymous visitor's first builder message. It is stored before the login
 * redirect and replayed on return, so signing in never costs them their idea.
 */
export function savePendingIdea(idea: string): void {
    writeJson(PENDING_BUILDER_KEY, { idea, savedAt: new Date().toISOString() });
    const trimmed = idea.trim();
    if (trimmed) writePendingIdeaCookie(trimmed);
    else clearPendingIdeaCookie();
}

export function loadPendingIdea(): string | null {
    const pending = readJson<{ idea?: string }>(PENDING_BUILDER_KEY);
    const idea = pending?.idea?.trim();
    return idea ? idea : null;
}

/**
 * Reconstruct the parked idea from cookie values.
 *
 * The payload is base64url, so the server's cookie parser has nothing to
 * percent-decode. Joining the chunks and decoding UTF-8 restores the exact
 * user input, including literal percent signs and percent-encoded text.
 */
export function readPendingIdeaFromCookieRecord(
    cookies: Record<string, string | undefined>,
): string | null {
    const first = cookies[PENDING_BUILDER_COOKIE];
    if (!first) return null;

    let encoded = first;
    for (let index = 1; index < PENDING_BUILDER_COOKIE_MAX_CHUNKS; index += 1) {
        const chunk = cookies[pendingIdeaCookieName(index)];
        if (chunk === undefined) break;
        encoded += chunk;
    }

    try {
        return decodePendingIdea(encoded)?.trim() || null;
    } catch {
        return null;
    }
}

export function clearPendingIdea(): void {
    clearPendingIdeaCookie();
    if (typeof window === 'undefined') return;
    try {
        window.localStorage.removeItem(PENDING_BUILDER_KEY);
    } catch {
        // Ignore: the idea is advisory only.
    }
}

function pendingIdeaCookieName(index: number): string {
    return index === 0 ? PENDING_BUILDER_COOKIE : `${PENDING_BUILDER_COOKIE}.${String(index)}`;
}

function encodePendingIdea(idea: string): string {
    const bytes = new TextEncoder().encode(idea);
    let binary = '';
    const sliceSize = 0x8000;
    for (let index = 0; index < bytes.length; index += sliceSize) {
        binary += String.fromCharCode(...bytes.subarray(index, index + sliceSize));
    }
    return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function decodePendingIdea(encoded: string): string | null {
    const base64 = encoded.replace(/-/g, '+').replace(/_/g, '/');
    const padded = base64.padEnd(Math.ceil(base64.length / 4) * 4, '=');
    const binary = atob(padded);
    const bytes = Uint8Array.from(binary, (character) => character.charCodeAt(0));
    return new TextDecoder().decode(bytes);
}

function writePendingIdeaCookie(idea: string): void {
    if (typeof document === 'undefined') return;
    try {
        clearPendingIdeaCookie();
        const secure = typeof location !== 'undefined' && location.protocol === 'https:';
        const encoded = encodePendingIdea(idea);
        const chunks: string[] = [];
        for (let index = 0; index < encoded.length; index += PENDING_BUILDER_COOKIE_CHUNK_SIZE) {
            chunks.push(encoded.slice(index, index + PENDING_BUILDER_COOKIE_CHUNK_SIZE));
        }

        chunks.forEach((chunk, index) => {
            writeCookie(
                `${pendingIdeaCookieName(index)}=${chunk}; path=/; max-age=${PENDING_BUILDER_COOKIE_MAX_AGE}; sameSite=lax${secure ? '; secure' : ''}`,
            );
        });
    } catch {
        // Cookies blocked (private mode, disabled): localStorage stays the fallback.
    }
}

/**
 * The Cookie Store API is Chromium-only, so the chunked pending-idea hint still
 * rides on document.cookie; localStorage remains the primary store.
 */
function writeCookie(serialized: string): void {
    // biome-ignore lint/suspicious/noDocumentCookie: no cross-browser cookie writer exists
    document.cookie = serialized;
}

function clearPendingIdeaCookie(): void {
    if (typeof document === 'undefined') return;
    try {
        for (let index = 0; index < PENDING_BUILDER_COOKIE_MAX_CHUNKS; index += 1) {
            writeCookie(`${pendingIdeaCookieName(index)}=; path=/; max-age=0; sameSite=lax`);
        }
    } catch {
        // Ignore: a failed clear must not block navigation.
    }
}
