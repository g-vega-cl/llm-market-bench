const TURNSTILE_VERIFY_URL = 'https://challenges.cloudflare.com/turnstile/v0/siteverify';

export interface TurnstileResult {
    ok: boolean;
    reason?: string;
}

/**
 * Verifies a Cloudflare Turnstile token server-side.
 *
 * When `TURNSTILE_SECRET_KEY` is unset (local dev or hermetic tests without
 * Cloudflare credentials), verification passes so local workflows are not
 * blocked. In production where the secret is set, missing or invalid tokens
 * fail closed.
 */
export async function verifyTurnstileToken(
    token: string | null | undefined,
    remoteIp?: string | null,
): Promise<TurnstileResult> {
    const secret = process.env.TURNSTILE_SECRET_KEY?.trim();
    if (!secret) {
        return { ok: true };
    }

    const trimmed = token?.trim();
    if (!trimmed) {
        return { ok: false, reason: 'Human verification required' };
    }

    try {
        const body = new URLSearchParams({
            secret,
            response: trimmed,
        });
        if (remoteIp) {
            body.set('remoteip', remoteIp);
        }

        const res = await fetch(TURNSTILE_VERIFY_URL, {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body,
        });
        if (!res.ok) {
            return { ok: false, reason: 'Human verification unavailable' };
        }
        const data = (await res.json()) as { success?: boolean };
        if (data.success === true) {
            return { ok: true };
        }
        return { ok: false, reason: 'Human verification failed' };
    } catch {
        return { ok: false, reason: 'Human verification failed' };
    }
}
