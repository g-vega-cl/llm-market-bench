import { createFileRoute } from '@tanstack/react-router';
import { fetchPromptIndexFn } from '~/features/prompts/api';
import { PromptsIndexPage } from '~/features/prompts/pages/PromptsIndexPage';
import { seo } from '~/lib/seo';

export const Route = createFileRoute('/prompts/')({
    loader: async () => await fetchPromptIndexFn(),
    head: () => ({
        meta: [
            ...seo({
                title: 'Prompt library | Benchify',
                description:
                    'Every AI trading prompt the benchmark runs: the most profitable bot prompts over 30 days, our own model prompts, and every starter recipe with the template the runner assembles.',
            }),
        ],
    }),
    component: RouteComponent,
});

export function RouteComponent() {
    const data = Route.useLoaderData();
    return <PromptsIndexPage data={data} />;
}
