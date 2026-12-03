import { describe, expect, it } from 'vitest';
import { Route } from './chat';

describe('/chat guard', () => {
    it('does not install a beforeLoad login redirect so guests can access /chat', () => {
        expect(Route.options.beforeLoad).toBeUndefined();
    });
});
