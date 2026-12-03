import {
    Badge,
    Card,
    ErrorCard,
    PageLayout,
    SectionHeading,
} from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import type { PromptLoadResult } from '../api';
import { CopyPromptButton } from '../components/CopyPromptButton';
import { ForkPromptButton } from '../components/ForkPromptButton';

interface PromptDetailPageProps {
    result: PromptLoadResult;
    isSignedIn: boolean;
    recipeId: string;
}

const BACK_LINK_CLASS =
    'text-xs font-normal text-voxel-ink underline underline-offset-4 hover:text-accent';

/**
 * One bot prompt, as the template the runner assembles.
 *
 * The text is the web prompt builder's template rendering: injected sections are
 * placeholders, and the live runner emits its own output-format block plus the
 * portfolio ledger and any previous-stage output. The page says so rather than
 * claiming this is byte-identical to a live call.
 */
export function PromptDetailPage({ result, isSignedIn, recipeId }: PromptDetailPageProps) {
    if (result.status !== 'ok') {
        const isUnavailable = result.status === 'unavailable';
        return (
            <div className="min-h-screen bg-voxel-canvas text-voxel-ink">
                <PageLayout maxWidth="xl" className="flex flex-col gap-6">
                    <ErrorCard
                        title={isUnavailable ? 'Prompt could not be read' : 'Prompt not available'}
                        message={
                            isUnavailable
                                ? 'The prompt read failed on the way to the database. Nothing is wrong with this bot as far as this page can tell; reload to try again.'
                                : 'This bot is private, archived or removed. Only public bots and starter templates are listed here.'
                        }
                    />
                    <Link to="/prompts" className={BACK_LINK_CLASS}>
                        Back to the prompt library
                    </Link>
                </PageLayout>
            </div>
        );
    }

    const prompt = result.prompt;

    return (
        <div className="min-h-screen bg-voxel-canvas text-voxel-ink">
            <PageLayout maxWidth="xl" className="flex flex-col gap-8">
                <header className="flex flex-col gap-3 pb-4 border-b-2 border-voxel-bevel-hi">
                    <div className="flex flex-wrap items-center gap-2">
                        <Badge
                            colorScheme={prompt.isTemplate ? 'accent' : 'info'}
                            variant="soft"
                            size="xs"
                        >
                            {prompt.isTemplate ? 'Starter bot' : 'Published bot'}
                        </Badge>
                        <Badge colorScheme="neutral" variant="soft" size="xs">
                            {prompt.cadence}
                        </Badge>
                        <Badge colorScheme="neutral" variant="soft" size="xs">
                            {`${prompt.promptChars.toLocaleString('en-US')} chars`}
                        </Badge>
                    </div>
                    <SectionHeading className="text-sm">{prompt.name}</SectionHeading>
                    {prompt.description && (
                        <p className="text-xs font-normal text-voxel-muted max-w-prose">
                            {prompt.description}
                        </p>
                    )}
                    <div className="flex flex-wrap items-center gap-4">
                        <CopyPromptButton text={prompt.promptText} />
                        <ForkPromptButton recipeId={recipeId} isSignedIn={isSignedIn} />
                        <Link
                            to="/recipes/$recipeId"
                            params={{ recipeId }}
                            className={BACK_LINK_CLASS}
                        >
                            Open bot page
                        </Link>
                    </div>
                </header>

                <section className="flex flex-col gap-3" aria-label="Prompt blocks">
                    <SectionHeading className="text-sm">Blocks in this prompt</SectionHeading>
                    <div className="flex flex-wrap gap-2">
                        {prompt.blocks.map((block) => (
                            <Badge key={block.type} colorScheme="neutral" variant="soft" size="sm">
                                {block.label}
                            </Badge>
                        ))}
                    </div>
                </section>

                <section className="flex flex-col gap-3" aria-label="Assembled prompt">
                    <SectionHeading className="text-sm">Assembled prompt (template)</SectionHeading>
                    <Card variant="outlined" padding="md">
                        <pre className="text-xs font-normal font-mono text-voxel-ink whitespace-pre-wrap break-words">
                            {prompt.promptText}
                        </pre>
                    </Card>
                    <p className="text-xs font-normal text-voxel-muted max-w-prose">
                        Injected sections are placeholders here. A live run fills news and memories
                        with point-in-time rows, prepends the portfolio ledger, emits its own
                        output-format block, and reads a strategy block longer than 4,000 characters
                        in full where this preview shows the first 4,000.
                    </p>
                </section>

                <Link to="/prompts" className={BACK_LINK_CLASS}>
                    Back to the prompt library
                </Link>
            </PageLayout>
        </div>
    );
}
