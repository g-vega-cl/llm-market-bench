import { Badge, Card } from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import type { PromptSummary } from '../types';

export function PromptCard({ prompt }: { prompt: PromptSummary }) {
    const badge = prompt.isTemplate ? 'Starter' : 'Bot';

    return (
        <Card
            variant={prompt.isTemplate ? 'default' : 'outlined'}
            isHoverable
            className="flex flex-col justify-between w-full h-full gap-4"
        >
            <div className="flex flex-wrap items-center justify-between gap-2">
                <Badge colorScheme={prompt.isTemplate ? 'accent' : 'info'} variant="soft" size="xs">
                    {badge}
                </Badge>
                <span className="text-xs font-normal text-voxel-muted">
                    {prompt.blocks.length} blocks
                </span>
            </div>

            <div className="flex flex-col gap-2">
                <Link
                    to="/prompts/$recipeId"
                    params={{ recipeId: prompt.recipeId }}
                    className="text-sm font-bold text-voxel-ink hover:text-accent underline decoration-voxel-bevel-hi underline-offset-4 line-clamp-2"
                >
                    {prompt.name}
                </Link>
                <p className="text-xs font-normal text-voxel-muted">{prompt.excerpt}</p>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-voxel-bevel-hi pt-3">
                <span className="text-xs font-normal text-voxel-muted">
                    {prompt.promptChars.toLocaleString('en-US')} chars
                </span>
                <Link
                    to="/prompts/$recipeId"
                    params={{ recipeId: prompt.recipeId }}
                    className="text-xs font-normal text-voxel-ink underline underline-offset-4 hover:text-accent"
                >
                    Read the prompt
                </Link>
            </div>
        </Card>
    );
}
