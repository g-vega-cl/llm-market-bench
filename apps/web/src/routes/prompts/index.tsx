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
                    'Every AI trading and prediction prompt Benchify runs in production: autoresearch-tuned model trader prompts and frozen system prompts.',
            }),
        ],
    }),
    component: RouteComponent,
});

export function RouteComponent() {
    const data = Route.useLoaderData();
    return <PromptsIndexPage data={data} />;
}
