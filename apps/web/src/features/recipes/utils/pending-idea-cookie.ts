import { createServerFn } from '@tanstack/react-start';
import { readPendingIdeaFromCookieRecord } from './local-draft';

/**
 * Server-only read of the parked builder idea cookie.
 *
 * Wrapped in a server function so the server-only `getCookies` import is
 * stripped from the client bundle — a plain module in the client graph fails
 * TanStack Start's import protection at build time. The handler runs in-process
 * during SSR and over RPC on SPA navigation, so both paths read the same cookie.
 */
export const readPendingIdeaFn = createServerFn({ method: 'GET' }).handler(
    async (): Promise<string | null> => {
        const { getCookies } = await import('@tanstack/react-start/server');
        try {
            const idea = readPendingIdeaFromCookieRecord(getCookies());
            return idea;
        } catch {
            // No request context (unit tests, background callers).
            return null;
        }
    },
);
