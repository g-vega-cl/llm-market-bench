import { createFileRoute } from '@tanstack/react-router';
import { fetchTraderPromptFn, type TraderPromptLoadResult } from '~/features/prompts/api';
import { TraderPromptPage } from '~/features/prompts/pages/TraderPromptPage';
import { seo } from '~/lib/seo';

export const Route = createFileRoute('/prompts/trader/$track')({
    loader: async ({ params }) =>
        await fetchTraderPromptFn({ data: { trackId: params.track } }).catch((error) => {
            console.error(
                '[prompts] trader detail read failed; rendering the degraded state',
                error,
            );
            return { status: 'unavailable' } satisfies TraderPromptLoadResult;
        }),
    head: ({ loaderData }) => {
        const prompt = loaderData?.status === 'ok' ? loaderData.prompt : null;
        const metas = seo({
            title: prompt?.title
                ? `${prompt.title} trading prompt | Benchify`
                : 'AI trader prompt | Benchify',
            description:
                prompt?.changeDescription ||
                'The tuned prompt one of the benchmark’s own model traders runs right now, with its 30-day return.',
        });
        if (prompt) return { meta: metas };
        // Unknown and unavailable tracks both render a 200 state, so neither may
        // be indexed; `seo()` emits index,follow unconditionally.
        return {
            meta: [
                ...metas.filter((entry) => !('name' in entry && entry.name === 'robots')),
                { name: 'robots', content: 'noindex,follow' },
            ],
        };
    },
    component: RouteComponent,
});

export function RouteComponent() {
    const result = Route.useLoaderData();
    return <TraderPromptPage result={result} />;
}
