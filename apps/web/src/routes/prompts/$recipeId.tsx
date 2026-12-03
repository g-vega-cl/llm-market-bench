import { createFileRoute } from '@tanstack/react-router';
import { fetchPromptDetailFn, type PromptLoadResult } from '~/features/prompts/api';
import { PromptDetailPage } from '~/features/prompts/pages/PromptDetailPage';
import { seo } from '~/lib/seo';

export const Route = createFileRoute('/prompts/$recipeId')({
    loader: async ({ params }) =>
        await fetchPromptDetailFn({ data: { recipeId: params.recipeId } }).catch((error) => {
            console.error('[prompts] detail read failed; rendering the degraded state', error);
            return { status: 'unavailable' } satisfies PromptLoadResult;
        }),
    head: ({ loaderData }) => {
        const prompt = loaderData?.status === 'ok' ? loaderData.prompt : null;
        const metas = seo({
            title: prompt?.name
                ? `${prompt.name} prompt | Benchify`
                : 'Trading bot prompt | Benchify',
            description:
                prompt?.description ||
                'The prompt template a Benchify trading bot runs: strategy, injected news and memories, technical filters, and the output contract.',
        });
        if (prompt) return { meta: metas };
        // Missing and unavailable ids both render a 200 state, so neither may be
        // indexed; `seo()` emits index,follow unconditionally.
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
    const { user } = Route.useRouteContext();
    const { recipeId } = Route.useParams();
    return <PromptDetailPage result={result} isSignedIn={Boolean(user)} recipeId={recipeId} />;
}
