import { createFileRoute, redirect } from '@tanstack/react-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { NotFound } from '~/components/ui/NotFound';
import { LlmLogsPage } from '~/features/llm-logs/LlmLogsPage';
import { canViewLlmLogsFn, fetchLlmLogsFn } from '~/features/llm-logs/llm-logs-server';
import type { LlmLogsFilter, LlmLogsResponse } from '~/features/llm-logs/llm-logs-types';
import { seo } from '~/lib/seo';
import { buildAuthRedirectSearch } from '~/shared/auth/redirect';

export const Route = createFileRoute('/llm-logs')({
    beforeLoad: ({ context, location }) => {
        if (!context.user) {
            throw redirect({
                to: '/login',
                search: buildAuthRedirectSearch(location.pathname, location.searchStr),
                replace: true,
            });
        }
    },
    head: () => ({
        meta: [
            { name: 'robots', content: 'noindex, nofollow' },
            ...seo({
                title: 'LLM Proxy Logs | Benchify',
                description: 'Private free LLM proxy audit logs.',
            }),
        ],
    }),
    component: LlmLogsRouteComponent,
});

function LlmLogsRouteComponent() {
    const [access, setAccess] = useState<'checking' | 'allowed' | 'denied'>('checking');
    const isAuthorized = access === 'allowed';

    const [filter, setFilter] = useState<LlmLogsFilter>({ limit: 200, offset: 0 });
    const [data, setData] = useState<LlmLogsResponse | null>(null);
    const [loadedOffset, setLoadedOffset] = useState<number>(0);
    const [errorMessage, setErrorMessage] = useState<string | null>(null);
    const [isLoading, setIsLoading] = useState<boolean>(false);
    const requestSeqRef = useRef(0);

    const loadLogs = useCallback(
        // biome-ignore lint/complexity/noExcessiveCognitiveComplexity: stale-response guards and status/error handling
        async (activeFilter: LlmLogsFilter) => {
            if (!isAuthorized) return;
            const requestSeq = ++requestSeqRef.current;
            setIsLoading(true);
            setErrorMessage(null);
            try {
                const res = await fetchLlmLogsFn({ data: activeFilter });
                if (requestSeq !== requestSeqRef.current) return;
                setData(res);
                setLoadedOffset(res.isFallbackRecentOnly ? 0 : (activeFilter.offset ?? 0));
            } catch (err) {
                if (requestSeq !== requestSeqRef.current) return;
                setErrorMessage(err instanceof Error ? err.message : 'Failed to load proxy logs');
            } finally {
                if (requestSeq === requestSeqRef.current) setIsLoading(false);
            }
        },
        [isAuthorized],
    );

    useEffect(() => {
        return () => {
            requestSeqRef.current += 1;
        };
    }, []);

    useEffect(() => {
        let cancelled = false;
        void canViewLlmLogsFn()
            .then((ok) => {
                if (!cancelled) setAccess(ok ? 'allowed' : 'denied');
            })
            .catch(() => {
                if (!cancelled) setAccess('denied');
            });
        return () => {
            cancelled = true;
        };
    }, []);

    useEffect(() => {
        if (isAuthorized) {
            void loadLogs(filter);
        }
    }, [isAuthorized, filter, loadLogs]);

    if (access === 'checking') {
        return null;
    }

    if (!isAuthorized) {
        return <NotFound />;
    }

    return (
        <LlmLogsPage
            data={data}
            loadedOffset={loadedOffset}
            errorMessage={errorMessage}
            isLoading={isLoading}
            filter={filter}
            onFilterChange={setFilter}
            onRefresh={() => void loadLogs(filter)}
        />
    );
}
