import type { PortfolioTrustAudit } from '@llm-market-bench/database';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchTrustAudits, filterOutArchivedAudits } from './fetch-trust-audits';

const mockFrom = vi.fn();

vi.mock('~/lib/db', () => ({
    getDbServerClient: () => ({
        from: mockFrom,
    }),
}));

function makeQueryChain(resolved: { data: unknown; error: unknown }) {
    const chain = {
        select: vi.fn().mockReturnThis(),
        limit: vi.fn().mockReturnThis(),
        in: vi.fn().mockReturnThis(),
        // biome-ignore lint/suspicious/noThenProperty: Supabase query builders are thenables
        then: (onFulfilled: (v: unknown) => unknown) => Promise.resolve(resolved).then(onFulfilled),
    };
    return chain;
}

describe('fetchTrustAudits', () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    it('drops audits whose portfolio owner is archived', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolio_trust_audits') {
                return makeQueryChain({
                    data: [{ portfolio_id: 'p-active' }, { portfolio_id: 'p-archived' }],
                    error: null,
                });
            }
            if (table === 'portfolios') {
                return makeQueryChain({
                    data: [
                        { id: 'p-active', owner_id: 'sys-max-pain' },
                        { id: 'p-archived', owner_id: 'deepseek-v4-flash' },
                    ],
                    error: null,
                });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const audits = await fetchTrustAudits();
        expect(Object.keys(audits)).toEqual(['p-active']);
    });

    it('returns empty when the owner lookup fails', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolio_trust_audits') {
                return makeQueryChain({
                    data: [{ portfolio_id: 'p1' }],
                    error: null,
                });
            }
            if (table === 'portfolios') {
                return makeQueryChain({ data: null, error: { message: 'boom' } });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const audits = await fetchTrustAudits();
        expect(audits).toEqual({});
    });

    it('returns empty when the owner lookup returns no rows', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolio_trust_audits') {
                return makeQueryChain({
                    data: [{ portfolio_id: 'p-active' }, { portfolio_id: 'p-archived' }],
                    error: null,
                });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const audits = await fetchTrustAudits();
        expect(audits).toEqual({});
    });
});

describe('filterOutArchivedAudits', () => {
    const audit = { portfolio_id: 'p1' } as unknown as PortfolioTrustAudit;

    it('drops archived owners and audits whose owner is unknown', () => {
        expect(Object.keys(filterOutArchivedAudits({ p1: audit }, {}))).toEqual([]);
        expect(
            Object.keys(filterOutArchivedAudits({ p1: audit }, { p1: 'deepseek-v4-flash' })),
        ).toEqual([]);
        expect(Object.keys(filterOutArchivedAudits({ p1: audit }, { p1: 'sys-max-pain' }))).toEqual(
            ['p1'],
        );
    });
});
