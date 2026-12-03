import { createFileRoute } from '@tanstack/react-router';
import { findCatalogPrompt } from '~/features/prompts/catalog';
import { SystemPromptPage } from '~/features/prompts/pages/SystemPromptPage';
import { seo } from '~/lib/seo';

export const Route = createFileRoute('/prompts/system/$slug')({
    loader: ({ params }) => findCatalogPrompt(params.slug),
    head: ({ loaderData }) => {
        const metas = seo({
            title: loaderData?.title
                ? `${loaderData.title} prompt | Benchify`
                : 'System prompt | Benchify',
            description:
                loaderData?.summary ||
                'One of the system prompts behind the Benchify benchmark, published with its frozen constraints and mutable strategy sections.',
        });
        if (loaderData) return { meta: metas };
        // Unknown slugs render a 200 not-found card, so they must not be indexed.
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
    const entry = Route.useLoaderData();
    return <SystemPromptPage entry={entry} />;
}
