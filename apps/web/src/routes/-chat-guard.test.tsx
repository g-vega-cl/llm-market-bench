import { describe, expect, it } from 'vitest';
import { Route } from './chat';

describe('/chat guard', () => {
    it('redirects unauthenticated visitors to /login with the return path', () => {
        const beforeLoad = Route.options.beforeLoad;
        expect(beforeLoad).toBeTypeOf('function');

        let thrown: unknown;
        try {
            beforeLoad?.({
                context: { user: null },
                location: { pathname: '/chat', searchStr: '?ticker=NVDA' },
            } as never);
        } catch (err) {
            thrown = err;
        }

        expect(thrown).toBeDefined();
        expect(thrown).toMatchObject({
            options: {
                to: '/login',
                replace: true,
            },
        });
    });

    it('allows any signed-in user through', () => {
        const beforeLoad = Route.options.beforeLoad;
        expect(() =>
            beforeLoad?.({
                context: { user: { id: 'user-1', email: 'friend@example.com' } },
                location: { pathname: '/chat', searchStr: '' },
            } as never),
        ).not.toThrow();
    });
});
