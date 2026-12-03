import { createFileRoute, redirect } from '@tanstack/react-router';
import { createServerFn } from '@tanstack/react-start';
import { getAuthServerClient } from '~/lib/auth';
import { sanitizePostAuthRedirect } from '~/shared/auth/redirect';

export const exchangeCodeFn = createServerFn({ method: 'GET' })
    .validator((d: { code: string }) => d)
    .handler(async ({ data }): Promise<{ errorCode?: string }> => {
        try {
            const authClient = getAuthServerClient();
            const { data: sessionData, error } = await authClient.auth.exchangeCodeForSession(
                data.code,
            );
            if (error) {
                console.error('Error exchanging code for session:', error.message);
                return { errorCode: 'exchange_failed' };
            }
            if (sessionData?.user?.id) {
                try {
                    const { getCookies } = await import('@tanstack/react-start/server');
                    const { getDbAdminClient } = await import('~/lib/db');
                    const { byteaHex, GUEST_COOKIE, hashCookieValue, verifyGuestCookie } =
                        await import('~/shared/auth/guest-cookie');
                    const secret =
                        process.env.GUEST_COOKIE_SECRET ||
                        process.env.ARCHIVE_DB_SERVICE_ROLE_KEY ||
                        process.env.SUPABASE_SERVICE_ROLE_KEY;
                    const rawGuest = getCookies()[GUEST_COOKIE];
                    if (secret && verifyGuestCookie(rawGuest, secret)) {
                        const db = getDbAdminClient();
                        const tokenHash = byteaHex(
                            hashCookieValue(rawGuest as string).toString('hex'),
                        );
                        const { data: guestRow } = await db
                            .from('guest_sessions')
                            .select('id')
                            .eq('token_hash', tokenHash)
                            .maybeSingle();
                        if (guestRow?.id) {
                            await db.rpc('claim_guest_workspace', {
                                p_guest_id: guestRow.id,
                                p_user_id: sessionData.user.id,
                            });
                        }
                    }
                } catch (claimErr) {
                    console.warn('[auth] guest workspace claim failed:', claimErr);
                }
            }
            return {};
        } catch (error) {
            console.error('Unexpected error exchanging code for session:', error);
            return { errorCode: 'exchange_failed' };
        }
    });

export const Route = createFileRoute('/auth_/callback')({
    preload: false,
    validateSearch: (search: Record<string, unknown>) => {
        return {
            code: typeof search.code === 'string' ? search.code : undefined,
            next: sanitizePostAuthRedirect(search.next),
            error: typeof search.error === 'string' ? search.error : undefined,
        };
    },
    loaderDeps: ({ search: { code, next, error } }) => ({
        code,
        next,
        error,
    }),
    loader: async ({ deps: { code, next, error } }) => {
        const safeNext = sanitizePostAuthRedirect(next);
        if (error) {
            throw redirect({
                to: '/login',
                search: {
                    redirect: safeNext !== '/' ? safeNext : undefined,
                    error: error === 'access_denied' ? 'access_denied' : 'oauth_failed',
                },
                replace: true,
            });
        }
        if (code) {
            const result = await exchangeCodeFn({ data: { code } });
            if (result?.errorCode) {
                throw redirect({
                    to: '/login',
                    search: {
                        redirect: safeNext !== '/' ? safeNext : undefined,
                        error: result.errorCode,
                    },
                    replace: true,
                });
            }
            throw redirect({ href: safeNext });
        }
        throw redirect({
            to: '/login',
            search: {
                redirect: safeNext !== '/' ? safeNext : undefined,
            },
            replace: true,
        });
    },
});
