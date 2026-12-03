import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { verifyTurnstileToken } from './turnstile';

describe('verifyTurnstileToken', () => {
    const origSecret = process.env.TURNSTILE_SECRET_KEY;

    beforeEach(() => {
        process.env.TURNSTILE_SECRET_KEY = 'test-turnstile-secret';
    });

    afterEach(() => {
        if (origSecret === undefined) {
            delete process.env.TURNSTILE_SECRET_KEY;
        } else {
            process.env.TURNSTILE_SECRET_KEY = origSecret;
        }
        vi.restoreAllMocks();
    });

    it('rejects missing token when TURNSTILE_SECRET_KEY is configured', async () => {
        await expect(verifyTurnstileToken(null, '1.2.3.4')).resolves.toEqual({
            ok: false,
            reason: 'Human verification required',
        });
    });

    it('returns ok: true when Cloudflare siteverify succeeds', async () => {
        vi.stubGlobal(
            'fetch',
            vi
                .fn()
                .mockResolvedValue(
                    new Response(JSON.stringify({ success: true }), { status: 200 }),
                ),
        );

        await expect(verifyTurnstileToken('valid-token', '1.2.3.4')).resolves.toEqual({
            ok: true,
        });
    });

    it('fails closed when Cloudflare siteverify returns success: false', async () => {
        vi.stubGlobal(
            'fetch',
            vi.fn().mockResolvedValue(
                new Response(
                    JSON.stringify({ success: false, 'error-codes': ['invalid-input-response'] }),
                    {
                        status: 200,
                    },
                ),
            ),
        );

        await expect(verifyTurnstileToken('bad-token', '1.2.3.4')).resolves.toEqual({
            ok: false,
            reason: 'Human verification failed',
        });
    });
});
