import { getAuthServerClient } from '~/lib/auth';
import { getDbAdminClient } from '~/lib/db';
import { assertUserNotBlocked } from './blocked-identities';
import { type EnsureGuestOptions, ensureGuestSession } from './guest-session';
import { guestOwnerKey, userOwnerKey } from './owner-keys';

export type CallerIdentity =
    | {
          kind: 'user';
          userId: string;
          ownerKey: string;
          email: string | null;
      }
    | {
          kind: 'guest';
          guestId: string;
          ownerKey: string;
          balance: number;
      };

export type SignedInCaller = Extract<CallerIdentity, { kind: 'user' }>;

/**
 * Resolves an authenticated user for signed-in-only server functions. Rejects
 * anonymous callers before any guest session is created or minted.
 */
export async function resolveSignedInCaller(): Promise<SignedInCaller> {
    const auth = getAuthServerClient();
    const {
        data: { user },
    } = await auth.auth.getUser();
    if (!user?.id) {
        throw new Error('Authentication required: sign in with Google to use chat.');
    }
    await assertUserNotBlocked(user.id);
    return {
        kind: 'user',
        userId: user.id,
        ownerKey: userOwnerKey(user.id),
        email: user.email ?? null,
    };
}

/**
 * Resolves the caller as either an authenticated user or a verified guest,
 * failing closed if the user is suspended in `blocked_identities` or if the
 * guest session is blocked / fails Turnstile.
 */
export async function resolveCallerIdentity(
    guestOptions: EnsureGuestOptions = {},
): Promise<CallerIdentity> {
    const auth = getAuthServerClient();
    const {
        data: { user },
    } = await auth.auth.getUser();

    if (user?.id) {
        await assertUserNotBlocked(user.id);
        return {
            kind: 'user',
            userId: user.id,
            ownerKey: userOwnerKey(user.id),
            email: user.email ?? null,
        };
    }

    const guest = await ensureGuestSession(guestOptions);
    return {
        kind: 'guest',
        guestId: guest.guestId,
        ownerKey: guestOwnerKey(guest.guestId),
        balance: guest.balance,
    };
}

export function callerOwnerId(caller: CallerIdentity): string {
    return caller.kind === 'user' ? caller.userId : caller.guestId;
}

/**
 * Records an off-topic or jailbreak strike in `llm_abuse_strikes`. Returns the
 * 24h strike count and whether the 3-strike auto-block just triggered.
 */
export async function recordAbuseStrike(params: {
    actorKey: string;
    surface: 'chat' | 'build';
    reason: string;
    ipHash?: string | null;
    fpHash?: string | null;
}): Promise<{ strikes24h: number; blocked: boolean }> {
    const db = getDbAdminClient();
    const { data, error } = await db.rpc('record_llm_abuse_strike', {
        p_actor_key: params.actorKey,
        p_surface: params.surface,
        p_reason: params.reason,
        p_ip_hash: params.ipHash ?? null,
        p_fp_hash: params.fpHash ?? null,
    });
    if (error) {
        console.error('[abuse] failed to record strike:', error.message);
        return { strikes24h: 0, blocked: false };
    }
    const row = Array.isArray(data) ? data[0] : data;
    return {
        strikes24h: Number((row as { strikes_24h?: number } | null)?.strikes_24h ?? 0),
        blocked: Boolean((row as { blocked?: boolean } | null)?.blocked),
    };
}
