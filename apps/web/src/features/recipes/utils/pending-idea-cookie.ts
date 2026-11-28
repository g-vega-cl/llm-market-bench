import { PENDING_BUILDER_COOKIE } from './local-draft';

/**
 * Reads the parked builder idea for the current request.
 *
 * Server (SSR): reads the request cookie so `/build` paints the "Saved in this
 * browser" card in the first frame instead of inserting it after hydration
 * (which shifts the form and stepper ~260px — CLS ~0.23 on mobile).
 *
 * Client (SPA navigation): reads the cookie the browser stored, so a soft
 * navigation into `/build` restores the card without a post-paint jump.
 *
 * The server-only `getCookies` is imported dynamically so this isomorphic module
 * never pulls a server runtime into the client bundle.
 */
export async function readPendingIdea(): Promise<string | null> {
    if (typeof window === 'undefined') {
        try {
            const { getCookies } = await import('@tanstack/react-start/server');
            const raw = getCookies()[PENDING_BUILDER_COOKIE];
            if (raw) {
                const idea = decodeURIComponent(raw).trim();
                if (idea) return idea;
            }
        } catch {
            // No request context (unit tests, background callers): fall through.
        }
        return null;
    }

    try {
        const prefix = `${PENDING_BUILDER_COOKIE}=`;
        const entry = document.cookie.split('; ').find((cookie) => cookie.startsWith(prefix));
        if (!entry) return null;
        const idea = decodeURIComponent(entry.slice(prefix.length)).trim();
        return idea || null;
    } catch {
        return null;
    }
}
