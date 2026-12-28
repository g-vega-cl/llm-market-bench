/// <reference types="vite/client" />

import { PostHogProvider, usePostHog } from '@posthog/react';
import {
    createRootRoute,
    HeadContent,
    Link,
    Outlet,
    rootRouteId,
    Scripts,
    useRouter,
} from '@tanstack/react-router';
import { TanStackRouterDevtools } from '@tanstack/react-router-devtools';
import { createIsomorphicFn, createServerFn } from '@tanstack/react-start';
import type { PostHog } from 'posthog-js';
import { type ReactNode, useEffect, useRef } from 'react';
import { DefaultCatchBoundary } from '~/components/ui/DefaultCatchBoundary';
import { NotFound } from '~/components/ui/NotFound';
import { SiteFooter } from '~/features/legal/SiteFooter';
import { getAuthServerClient } from '~/lib/auth';
import {
    applyRuntimePublicConfig,
    getClientPublicConfig,
    PUBLIC_CONFIG_SCRIPT_ID,
    type PublicRuntimeConfig,
    serializePublicConfig,
} from '~/lib/public-config';
import { QueryClientProviderWrapper } from '~/lib/query-client';
import { canonicalUrl, seo } from '~/lib/seo';
import { consumePendingGoogleAuth } from '~/shared/auth/pending-auth';
import { posthogBeforeSend } from '~/utils/posthog-filter';
import { warmRouteChunks } from '~/utils/route-warmup';
import appCss from '../styles/app.css?url';

if (typeof window !== 'undefined') {
    applyRuntimePublicConfig(getClientPublicConfig());
    window.addEventListener('unhandledrejection', (event) => {
        const reason = event?.reason;
        const text =
            typeof reason === 'string'
                ? reason
                : typeof reason?.message === 'string'
                  ? reason.message
                  : String(reason ?? '');
        if (
            typeof text === 'string' &&
            text.includes('Object Not Found Matching Id') &&
            text.includes('MethodName:')
        ) {
            event.preventDefault();
            event.stopImmediatePropagation?.();
            console.warn(
                '[PostHog] Suppressed CefSharp scanner rejection (dropped from telemetry):',
                text,
            );
        }
    });
}

export type AuthUser = {
    id: string;
    email: string;
};

export type { PublicRuntimeConfig };

const fetchRootContext = createServerFn({ method: 'GET' }).handler(
    async (): Promise<{ user: AuthUser | null; degraded: boolean }> => {
        try {
            const authClient = getAuthServerClient();
            const { data, error } = await authClient.auth.getUser();

            if (error) {
                if (error.name === 'AuthSessionMissingError') {
                    return { user: null, degraded: false };
                }
                console.warn('[fetchUser] Auth lookup failed; defaulting to guest:', error);
                return { user: null, degraded: true };
            }

            if (!data?.user?.id || !data?.user?.email) {
                return { user: null, degraded: false };
            }

            return {
                user: {
                    id: data.user.id,
                    email: data.user.email,
                },
                degraded: false,
            };
        } catch (err) {
            console.warn('[fetchUser] Failed to resolve auth user; defaulting to guest:', err);
            return { user: null, degraded: true };
        }
    },
);

const resolvePublicConfig = createIsomorphicFn()
    .server(async () => (await import('../lib/public-config.server')).getServerPublicConfig())
    .client(() => getClientPublicConfig());

let clientRootContext: { user: AuthUser | null } | null = null;

export function getCachedRootContext(): { user: AuthUser | null } | null {
    return clientRootContext;
}

export type RootContextResult = { user: AuthUser | null; degraded: boolean };

export async function resolveRootContext(
    fetchRoot: () => Promise<RootContextResult>,
): Promise<RootContextResult> {
    try {
        const resolved = await fetchRoot();
        return {
            user: resolved?.user ?? null,
            degraded: resolved?.degraded === true,
        };
    } catch (err) {
        console.warn('[root beforeLoad] Failed to resolve auth user; defaulting to guest:', err);
        return { user: null, degraded: true };
    }
}

export function shouldResetRootContext<TMatch extends { routeId: string }>(
    opts: { filter?: (match: TMatch) => boolean } | undefined,
    matches: ReadonlyArray<TMatch>,
): boolean {
    if (!opts?.filter) return true;
    const rootMatch = matches.find((match) => match.routeId === rootRouteId);
    return !rootMatch || opts.filter(rootMatch);
}

/**
 * Silent no-op PostHog client passed when no project token is configured so
 * `usePostHog()` consumers never hit `posthog-js` uninitialized console errors.
 */
const NOOP_POSTHOG_CLIENT = {
    __loaded: false,
    capture: () => undefined,
    captureException: () => undefined,
    identify: () => undefined,
    reset: () => undefined,
    get_distinct_id: () => '',
    reloadFeatureFlags: () => undefined,
    isFeatureEnabled: () => undefined,
    getFeatureFlag: () => undefined,
    getFeatureFlagResult: () => undefined,
    onFeatureFlags: () => () => undefined,
    featureFlags: {
        hasLoadedFlags: false,
        getFlags: () => [],
    },
} as unknown as PostHog;

export const Route = createRootRoute({
    beforeLoad: async () => {
        const publicConfig = await resolvePublicConfig();
        // beforeLoad re-runs on every search navigation and leaf-scoped
        // invalidation. Reuse the client user resolved during hydration or the
        // last full navigation instead of paying a server round trip; a failed
        // lookup degrades to guest and is retried on the next navigation.
        if (typeof window !== 'undefined' && clientRootContext) {
            return {
                user: clientRootContext.user,
                publicConfig,
                rootContextDegraded: false,
            };
        }
        const resolved = await resolveRootContext(fetchRootContext);
        const context = {
            user: resolved.user,
            publicConfig,
            rootContextDegraded: resolved.degraded,
        };
        if (typeof window !== 'undefined' && !resolved.degraded) {
            clientRootContext = { user: resolved.user };
        }
        return context;
    },
    head: () => ({
        meta: [
            {
                charSet: 'utf-8',
            },
            {
                name: 'viewport',
                content: 'width=device-width, initial-scale=1',
            },
            ...seo({
                title: 'Benchify: Audited live trading strategies',
                description:
                    'Live AI and systematic trading portfolios benchmarked against SPY with full trade ledgers, independent ledger receipts, and postmortem audits.',
                keywords:
                    'audited trading strategies, LLM benchmark, independent ledger receipts, paper trading, Benchify',
            }),
        ],
        links: [
            { rel: 'stylesheet', href: appCss },
            { rel: 'icon', href: '/favicon.ico', sizes: '16x16 32x32 48x48' },
            { rel: 'icon', href: '/icon.svg', type: 'image/svg+xml' },
            { rel: 'apple-touch-icon', href: '/apple-touch-icon.png', sizes: '180x180' },
        ],
    }),
    errorComponent: (props) => {
        return (
            <RootDocument>
                <DefaultCatchBoundary {...props} />
            </RootDocument>
        );
    },
    notFoundComponent: () => <NotFound />,
    component: RootComponent,
});

export function useIdleRouteWarmup() {
    const router = useRouter();

    useEffect(() => {
        if (typeof window === 'undefined') return;

        const win = window as Window & {
            requestIdleCallback?: (cb: () => void, options?: { timeout: number }) => number;
            cancelIdleCallback?: (id: number) => void;
        };

        const schedule =
            typeof win.requestIdleCallback === 'function'
                ? (cb: () => void) => win.requestIdleCallback?.(cb, { timeout: 2000 }) ?? 0
                : (cb: () => void) => window.setTimeout(cb, 50);

        const cancel =
            typeof win.cancelIdleCallback === 'function'
                ? (id: number) => win.cancelIdleCallback?.(id)
                : (id: number) => window.clearTimeout(id);

        const controller = new AbortController();
        const handle = schedule(() => {
            void warmRouteChunks(router, controller.signal);
        });

        return () => {
            controller.abort();
            cancel(handle);
        };
    }, [router]);
}

function RootComponent() {
    useIdleRouteWarmup();
    return (
        <RootDocument>
            <QueryClientProviderWrapper>
                <Outlet />
            </QueryClientProviderWrapper>
        </RootDocument>
    );
}

export function BriefcaseIcon() {
    return (
        <svg
            className="w-4 h-4 shrink-0"
            aria-hidden="true"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
        >
            <rect x="2" y="7" width="20" height="14" rx="1" />
            <path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
            <path d="M2 12h20" />
        </svg>
    );
}

export function BeakerIcon() {
    return (
        <svg
            className="w-4 h-4 shrink-0"
            aria-hidden="true"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
        >
            <path d="M9 3h6" />
            <path d="M10 3v5.2L4.2 18.2A2 2 0 0 0 6 21h12a2 2 0 0 0 1.8-2.8L14 8.2V3" />
            <path d="M6.5 15h11" />
        </svg>
    );
}

export function LoginIcon() {
    return (
        <svg
            className="w-4 h-4 shrink-0"
            aria-hidden="true"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
        >
            <path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4" />
            <polyline points="10 17 15 12 10 7" />
            <line x1="15" y1="12" x2="3" y2="12" />
        </svg>
    );
}

export function LogoutIcon() {
    return (
        <svg
            className="w-4 h-4 shrink-0"
            aria-hidden="true"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
        >
            <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
            <polyline points="16 17 21 12 16 7" />
            <line x1="21" y1="12" x2="9" y2="12" />
        </svg>
    );
}

export const navItems = [
    { to: '/', label: 'Portfolios', ariaLabel: 'Portfolios', exact: true },
    { to: '/chat', label: 'Chat', ariaLabel: 'Chat' },
    { to: '/lab', label: 'Lab', ariaLabel: 'Lab' },
    { to: '/how-it-works', label: 'Methodology', ariaLabel: 'Methodology' },
];

export function NavLink({
    to,
    label,
    ariaLabel,
    exact,
}: {
    to: string;
    label: ReactNode;
    ariaLabel: string;
    exact?: boolean;
}) {
    return (
        <Link
            to={to}
            aria-label={ariaLabel}
            activeProps={{
                className: 'text-ink border-b-2 border-ink',
            }}
            inactiveProps={{
                className: 'text-muted border-b-2 border-transparent hover:text-ink',
            }}
            activeOptions={{ exact }}
            className="inline-flex items-center px-0.5 sm:px-1 py-1.5 text-xs sm:text-sm font-medium whitespace-nowrap transition-colors duration-100 ease-out pointer-coarse:min-h-11"
        >
            {label}
        </Link>
    );
}

function isPostHogReady(posthog: unknown): boolean {
    return (posthog as { __loaded?: boolean } | null | undefined)?.__loaded !== false;
}

function capturePendingGoogleAuth(posthog: {
    capture?: (eventName: string, properties?: Record<string, unknown>) => unknown;
}) {
    if (typeof posthog.capture !== 'function') return;
    const provider = consumePendingGoogleAuth();
    if (!provider) return;
    posthog.capture('auth_completed', { provider });
}

export function PostHogAuthSync({ user: userProp }: { user?: AuthUser | null } = {}) {
    const routeContext = Route.useRouteContext();
    const user = userProp !== undefined ? userProp : routeContext?.user;
    const posthog = usePostHog();
    const prevUserIdRef = useRef<string | null>(null);

    useEffect(() => {
        if (!posthog) return;

        const sync = () => {
            if (!isPostHogReady(posthog)) return false;

            if (user?.id) {
                if (posthog.get_distinct_id?.() !== user.id) {
                    posthog.identify?.(user.id, {
                        email: user.email,
                    });
                }
                capturePendingGoogleAuth(posthog);
                prevUserIdRef.current = user.id;
            } else if (prevUserIdRef.current && !user) {
                posthog.reset?.();
                prevUserIdRef.current = null;
            }
            return true;
        };

        if (sync()) return;

        // PostHogProvider runs init() in its own useEffect (after child effects);
        // yield one macrotask on cold full-page loads (e.g. OAuth callback 307)
        // so identify() and auth_completed do not drop before __loaded is true.
        const timerId = window.setTimeout(() => {
            sync();
        }, 0);
        return () => window.clearTimeout(timerId);
    }, [user, posthog]);

    return null;
}

export function RootDocument({ children }: { children: ReactNode }) {
    const context = Route.useRouteContext() as
        | {
              user?: AuthUser | null;
              publicConfig?: PublicRuntimeConfig;
              rootContextDegraded?: boolean;
          }
        | undefined;
    const user = context?.user;
    const publicConfig = context?.publicConfig;
    useEffect(() => {
        if (typeof window === 'undefined' || !context) return;
        if (context.rootContextDegraded) {
            clientRootContext = null;
        } else {
            clientRootContext = { user: user ?? null };
        }
    }, [context, user]);
    const router = useRouter();
    useEffect(() => {
        const originalInvalidate = router.invalidate;
        const wrappedInvalidate: typeof router.invalidate = (opts) => {
            if (shouldResetRootContext(opts, router.state.matches)) {
                clientRootContext = null;
            }
            return originalInvalidate(opts);
        };
        router.invalidate = wrappedInvalidate;
        return () => {
            if (router.invalidate === wrappedInvalidate) {
                router.invalidate = originalInvalidate;
            }
        };
    }, [router]);
    const canonical = canonicalUrl(router.state.location.pathname);

    applyRuntimePublicConfig(publicConfig);

    const posthogApiKey =
        import.meta.env.VITE_PUBLIC_POSTHOG_PROJECT_TOKEN ||
        publicConfig?.posthogProjectToken ||
        '';
    const posthogHost =
        import.meta.env.VITE_PUBLIC_POSTHOG_HOST ||
        publicConfig?.posthogHost ||
        'https://us.i.posthog.com';

    const appShell = (
        <>
            <nav
                aria-label="Primary navigation"
                className="sticky top-0 z-50 border-b border-rule bg-ground"
            >
                <div className="mx-auto flex max-w-7xl items-center gap-1.5 sm:gap-4 px-2 sm:px-6 py-3 min-w-0">
                    <Link
                        to="/"
                        className="type-headline-md text-ink whitespace-nowrap shrink-0 pointer-coarse:inline-flex pointer-coarse:min-h-11 pointer-coarse:items-center"
                    >
                        Benchify
                    </Link>

                    <div className="flex items-center gap-1.5 sm:gap-4 min-w-0 overflow-x-auto scrollbar-hide">
                        {navItems.map((item) => (
                            <NavLink
                                key={item.to}
                                to={item.to}
                                label={item.label}
                                ariaLabel={item.ariaLabel}
                                exact={item.exact}
                            />
                        ))}
                    </div>

                    <div className="ml-auto flex items-center shrink-0">
                        {user ? (
                            <Link
                                to="/logout"
                                aria-label="Logout"
                                className="inline-flex items-center rounded border border-rule bg-surface px-2 sm:px-3 py-1.5 text-xs font-medium text-ink whitespace-nowrap transition-colors duration-100 hover:bg-parchment pointer-coarse:min-h-11"
                            >
                                Logout
                            </Link>
                        ) : (
                            <Link
                                to="/login"
                                aria-label="Login"
                                className="inline-flex items-center rounded bg-ink px-2 sm:px-3 py-1.5 text-xs font-medium text-on-ink whitespace-nowrap transition-colors duration-100 hover:bg-accent-hover pointer-coarse:min-h-11"
                            >
                                Login
                            </Link>
                        )}
                    </div>
                </div>
            </nav>
            <main id="main-content" className="flex-1 flex flex-col">
                {children}
            </main>
            <SiteFooter />
            <TanStackRouterDevtools position="bottom-right" />
            <Scripts />
        </>
    );

    return (
        <html lang="en">
            <head>
                <HeadContent />
                {publicConfig ? (
                    <script
                        id={PUBLIC_CONFIG_SCRIPT_ID}
                        type="application/json"
                        // biome-ignore lint/security/noDangerouslySetInnerHtml: escaped public runtime config JSON
                        dangerouslySetInnerHTML={{ __html: serializePublicConfig(publicConfig) }}
                    />
                ) : null}
                <link rel="canonical" href={canonical} />
                <meta property="og:url" content={canonical} />
                <link rel="preconnect" href="https://fonts.googleapis.com" />
                <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
                <link
                    rel="stylesheet"
                    href="https://fonts.googleapis.com/css2?family=Instrument+Serif&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap"
                    media="print"
                    suppressHydrationWarning
                    onLoad={(e) => {
                        e.currentTarget.media = 'all';
                    }}
                />
                <noscript suppressHydrationWarning>
                    <link
                        rel="stylesheet"
                        href="https://fonts.googleapis.com/css2?family=Instrument+Serif&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap"
                    />
                </noscript>
            </head>
            <body className="min-h-svh flex flex-col">
                {posthogApiKey ? (
                    <PostHogProvider
                        apiKey={posthogApiKey}
                        options={{
                            api_host: typeof window !== 'undefined' ? '/p' : posthogHost,
                            ui_host: 'https://us.posthog.com',
                            defaults: '2025-05-24',
                            autocapture: true,
                            // No PostHog cookie or localStorage: analytics state lives
                            // in page memory, so nothing persistent is written before a
                            // visitor asks us to. Signed-in users stay whole because
                            // PostHogAuthSync re-identifies on every load.
                            persistence: 'memory',
                            capture_exceptions: {
                                capture_unhandled_errors: true,
                                capture_unhandled_rejections: true,
                                capture_console_errors: true,
                            },
                            enable_recording_console_log: true,
                            logs: {
                                captureConsoleLogs: true,
                            },
                            debug: import.meta.env.DEV,
                            session_recording: {
                                maskAllInputs: true,
                                maskTextSelector: '[data-ph-mask]',
                            },
                            disable_surveys: true,
                            before_send: posthogBeforeSend,
                        }}
                    >
                        <PostHogAuthSync user={user} />
                        {appShell}
                    </PostHogProvider>
                ) : (
                    <PostHogProvider client={NOOP_POSTHOG_CLIENT}>
                        <PostHogAuthSync user={user} />
                        {appShell}
                    </PostHogProvider>
                )}
            </body>
        </html>
    );
}
