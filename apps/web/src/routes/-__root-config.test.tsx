import {
    createMemoryHistory,
    createRootRoute,
    createRouter,
    RouterProvider,
} from '@tanstack/react-router';
import { cleanup, render, screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PUBLIC_CONFIG_SCRIPT_ID, type PublicRuntimeConfig } from '~/lib/public-config';
import {
    getCachedRootContext,
    RootDocument,
    Route,
    resolveRootContext,
    shouldResetRootContext,
} from './__root';

vi.mock('@posthog/react', () => ({
    PostHogProvider: ({ children }: { children?: ReactNode }) => <>{children}</>,
    usePostHog: () => ({ capture: vi.fn() }),
}));

afterEach(() => {
    cleanup();
    document.getElementById(PUBLIC_CONFIG_SCRIPT_ID)?.remove();
    vi.restoreAllMocks();
});

describe('RootDocument public config embedding', () => {
    it('embeds the public runtime config inline as escaped JSON in the document head', async () => {
        const publicConfig: PublicRuntimeConfig = {
            archiveDbUrl: 'https://benchify-archive-db.clvg.uk',
            archiveDbAnonKey: 'archive-anon',
            authUrl: 'https://auth.example.co',
            authAnonKey: 'auth-anon',
            posthogProjectToken: 'phc_</script><script>alert(1)</script>',
            posthogHost: 'https://us.i.posthog.com',
        };
        vi.spyOn(Route, 'useRouteContext').mockReturnValue({ user: null, publicConfig });

        const testRoute = createRootRoute({
            component: () => (
                <RootDocument>
                    <div>Config Content</div>
                </RootDocument>
            ),
        });
        const router = createRouter({
            routeTree: testRoute,
            history: createMemoryHistory({ initialEntries: ['/'] }),
        });

        render(<RouterProvider router={router} />, {
            container: document.documentElement.parentNode as HTMLElement,
        });

        await screen.findByText('Config Content');
        const script = document.getElementById(PUBLIC_CONFIG_SCRIPT_ID);
        expect(script).toHaveAttribute('type', 'application/json');
        expect(script?.textContent?.toLowerCase()).not.toContain('</script');
        expect(JSON.parse(script?.textContent ?? 'null')).toEqual(publicConfig);
    });

    it('omits the inline config script when route context has no publicConfig', async () => {
        vi.spyOn(Route, 'useRouteContext').mockReturnValue({ user: null });

        const testRoute = createRootRoute({
            component: () => (
                <RootDocument>
                    <div>No Config Content</div>
                </RootDocument>
            ),
        });
        const router = createRouter({
            routeTree: testRoute,
            history: createMemoryHistory({ initialEntries: ['/'] }),
        });

        render(<RouterProvider router={router} />, {
            container: document.documentElement.parentNode as HTMLElement,
        });

        await screen.findByText('No Config Content');
        expect(document.getElementById(PUBLIC_CONFIG_SCRIPT_ID)).toBeNull();
    });
});

describe('root context failure handling', () => {
    it('resolves the authenticated user when the root context lookup succeeds', async () => {
        const user = { id: 'usr-1', email: 'user@example.com' };

        await expect(resolveRootContext(async () => ({ user, degraded: false }))).resolves.toEqual({
            user,
            degraded: false,
        });
    });

    it('treats a clean guest response as non-degraded', async () => {
        await expect(
            resolveRootContext(async () => ({ user: null, degraded: false })),
        ).resolves.toEqual({
            user: null,
            degraded: false,
        });
    });

    it('propagates a degraded auth lookup instead of reporting it as a clean guest', async () => {
        await expect(
            resolveRootContext(async () => ({ user: null, degraded: true })),
        ).resolves.toEqual({ user: null, degraded: true });
    });

    it('falls back to guest context instead of throwing when the lookup rejects', async () => {
        const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});

        await expect(
            resolveRootContext(async () => {
                throw new TypeError('Failed to fetch');
            }),
        ).resolves.toEqual({ user: null, degraded: true });
        expect(warn).toHaveBeenCalled();
    });

    it('clears the cached root context on unfiltered invalidate but keeps it on leaf-scoped invalidate', () => {
        const root = { routeId: '__root__' };
        const leaf = { routeId: '/live-trader' };
        const leafFilter = (match: { routeId: string }) => match.routeId === '/live-trader';

        expect(shouldResetRootContext(undefined, [root, leaf])).toBe(true);
        expect(shouldResetRootContext({ filter: leafFilter }, [root, leaf])).toBe(false);
        expect(shouldResetRootContext({ filter: leafFilter }, [leaf])).toBe(true);
        expect(shouldResetRootContext({ filter: () => true }, [root, leaf])).toBe(true);
    });
});

describe('RootDocument root context cache', () => {
    it('does not cache degraded root context and clears a stale cached context', async () => {
        const spy = vi.spyOn(Route, 'useRouteContext').mockReturnValue({
            user: null,
            rootContextDegraded: false,
        });
        const history = createMemoryHistory({ initialEntries: ['/'] });
        const testRoute = createRootRoute({
            component: () => (
                <RootDocument>
                    <div>Hydrated Content</div>
                </RootDocument>
            ),
        });
        const router = createRouter({ routeTree: testRoute, history });

        render(<RouterProvider router={router} />, {
            container: document.documentElement.parentNode as HTMLElement,
        });
        await screen.findByText('Hydrated Content');
        expect(getCachedRootContext()).toEqual({ user: null });

        cleanup();
        spy.mockReturnValue({ user: null, rootContextDegraded: true });
        const degradedRouter = createRouter({
            routeTree: testRoute,
            history: createMemoryHistory({ initialEntries: ['/'] }),
        });

        render(<RouterProvider router={degradedRouter} />, {
            container: document.documentElement.parentNode as HTMLElement,
        });
        await screen.findByText('Hydrated Content');
        expect(getCachedRootContext()).toBeNull();
    });
});
