import { isRedirect } from '@tanstack/react-router';
import { describe, expect, it } from 'vitest';
import { redirectPortfoliosIndex } from './portfolios/index';

describe('/portfolios index', () => {
    it('301-redirects to /leaderboard instead of rendering a second index', () => {
        let thrown: unknown;
        try {
            redirectPortfoliosIndex();
        } catch (error) {
            thrown = error;
        }

        expect(thrown).toBeDefined();
        expect(isRedirect(thrown)).toBe(true);

        const redirect = thrown as { options?: { to?: string; statusCode?: number } };
        expect(redirect.options?.to).toBe('/leaderboard');
        expect(redirect.options?.statusCode).toBe(301);
    });
});
