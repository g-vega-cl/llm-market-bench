import { beforeEach, describe, expect, it, vi } from 'vitest';

const mockGetUser = vi.fn();
const mockEnsureGuestSession = vi.fn();
const mockMaybeSingle = vi.fn();

vi.mock('~/lib/auth', () => ({
    getAuthServerClient: () => ({
        auth: { getUser: mockGetUser },
    }),
}));

vi.mock('./guest-session', () => ({
    ensureGuestSession: mockEnsureGuestSession,
}));

vi.mock('~/lib/db', () => ({
    getDbAdminClient: () => ({
        from: () => ({
            select: () => ({
                eq: () => ({
                    eq: () => ({
                        maybeSingle: mockMaybeSingle,
                    }),
                }),
            }),
        }),
    }),
}));

const { resolveCallerIdentity, resolveSignedInCaller } = await import('./caller-identity');

beforeEach(() => {
    mockGetUser.mockReset();
    mockEnsureGuestSession.mockReset();
    mockMaybeSingle.mockReset();
    mockMaybeSingle.mockResolvedValue({ data: null, error: null });
});

describe('resolveCallerIdentity', () => {
    it('returns user identity when authenticated and not suspended', async () => {
        mockGetUser.mockResolvedValue({
            data: { user: { id: 'user-1', email: 'a@example.com' } },
            error: null,
        });

        await expect(resolveCallerIdentity()).resolves.toEqual({
            kind: 'user',
            userId: 'user-1',
            ownerKey: 'user:user-1',
            email: 'a@example.com',
        });
    });

    it('throws when authenticated user is suspended in blocked_identities', async () => {
        mockGetUser.mockResolvedValue({
            data: { user: { id: 'user-1', email: 'a@example.com' } },
            error: null,
        });
        mockMaybeSingle.mockResolvedValue({
            data: { reason: 'Auto-suspended: 3 abuse strikes in 24h', expires_at: null },
            error: null,
        });

        await expect(resolveCallerIdentity()).rejects.toThrow(/suspended/i);
    });

    it('fails closed when blocked_identities lookup errors', async () => {
        mockGetUser.mockResolvedValue({
            data: { user: { id: 'user-1', email: 'a@example.com' } },
            error: null,
        });
        mockMaybeSingle.mockResolvedValue({ data: null, error: { message: 'db down' } });

        await expect(resolveCallerIdentity()).rejects.toThrow(/verify access status/i);
    });

    it('rejects anonymous callers for signed-in-only functions before guest minting', async () => {
        mockGetUser.mockResolvedValue({ data: { user: null }, error: null });

        await expect(resolveSignedInCaller()).rejects.toThrow(/Authentication required/i);
        expect(mockEnsureGuestSession).not.toHaveBeenCalled();
    });

    it('falls back to verified guest identity when logged out', async () => {
        mockGetUser.mockResolvedValue({ data: { user: null }, error: null });
        mockEnsureGuestSession.mockResolvedValue({
            guestId: 'guest-1',
            ownerKey: 'guest:guest-1',
            balance: 5,
            isNew: false,
        });

        await expect(
            resolveCallerIdentity({ turnstileToken: 'tok', fingerprint: 'fp-1' }),
        ).resolves.toEqual({
            kind: 'guest',
            guestId: 'guest-1',
            ownerKey: 'guest:guest-1',
            balance: 5,
        });
    });
});
