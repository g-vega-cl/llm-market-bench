import { describe, expect, it } from 'vitest';
import { navItems } from './__root';
import { LAB_CATEGORIES } from './lab';

describe('Routing Migration TDD Verification', () => {
    it('should have Portfolios mapped to / and Lab to /lab in navItems (and no /recipes)', () => {
        const homeItem = navItems.find((item) => item.to === '/');
        expect(homeItem).toBeDefined();
        expect(homeItem?.ariaLabel).toBe('Portfolios');

        expect(navItems.find((item) => item.to === '/recipes')).toBeUndefined();

        const labItem = navItems.find((item) => item.to === '/lab');
        expect(labItem).toBeDefined();
        expect(labItem?.ariaLabel).toBe('Lab');
    });

    it('should map Backtests item to /autoresearch-backtest in the Lab directory', () => {
        const allLabItems = LAB_CATEGORIES.flatMap((c) => c.items);
        const backtestItem = allLabItems.find(
            (item) => item.label === 'Backtests' || item.label === 'Backtest',
        );
        expect(backtestItem).toBeDefined();
        expect(backtestItem?.to).toBe('/autoresearch-backtest');
    });
});
