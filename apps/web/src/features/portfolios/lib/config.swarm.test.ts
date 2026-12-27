import { describe, expect, it } from 'vitest';
import { isSwarmPortfolio } from './config';

describe('isSwarmPortfolio', () => {
    it('identifies swarm books by owner prefix or explicit cohort tag', () => {
        expect(isSwarmPortfolio('swarm-exp-momentum')).toBe(true);
        expect(isSwarmPortfolio('SWARM-mirror-baseline')).toBe(true);
        expect(isSwarmPortfolio('sys-custom', 'swarm')).toBe(true);
        expect(isSwarmPortfolio('gpt-luna', 'benchmark')).toBe(false);
        expect(isSwarmPortfolio('sys-max-pain', null)).toBe(false);
        expect(isSwarmPortfolio(null, null)).toBe(false);
    });
});
