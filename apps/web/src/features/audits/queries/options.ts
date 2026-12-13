import type { DailyLedgerSeal } from '@llm-market-bench/database';
import { infiniteQueryOptions, queryOptions } from '@tanstack/react-query';
import type { PaginatedAudits } from '../api/fetch-audits';
import type { LedgerReceipt } from '../api/fetch-ledger-receipts';
import { auditsQueryKeys } from './keys';

export const auditsQueries = {
    list: <T extends PaginatedAudits>(opts?: {
        cursor?: string;
        fetchFn?: (cursor: string | undefined) => Promise<T>;
    }) =>
        infiniteQueryOptions({
            queryKey: auditsQueryKeys.list(opts?.cursor),
            queryFn: ({ pageParam }) =>
                opts?.fetchFn
                    ? opts.fetchFn(pageParam)
                    : Promise.reject(new Error('fetchFn required')),
            initialPageParam: undefined as string | undefined,
            getNextPageParam: (lastPage: T) => lastPage?.nextCursor ?? undefined,
            staleTime: 1000 * 60 * 5,
        }),
    ledgerReceipts: (opts?: { fetchFn?: () => Promise<LedgerReceipt[]> }) =>
        queryOptions({
            queryKey: auditsQueryKeys.ledgerReceipts(),
            queryFn: () =>
                opts?.fetchFn ? opts.fetchFn() : Promise.reject(new Error('fetchFn required')),
            staleTime: 1000 * 60 * 5,
        }),
    dailySeals: (opts?: { fetchFn?: () => Promise<DailyLedgerSeal[]> }) =>
        queryOptions({
            queryKey: auditsQueryKeys.dailySeals(),
            queryFn: () =>
                opts?.fetchFn ? opts.fetchFn() : Promise.reject(new Error('fetchFn required')),
            staleTime: 1000 * 60 * 5,
        }),
};
