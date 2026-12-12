import {
    Badge,
    Card,
    ErrorCard,
    PageLayout,
    SectionHeading,
} from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import type { TraderPromptLoadResult } from '../api';
import { CopyPromptButton } from '../components/CopyPromptButton';
import { formatReturn } from '../components/TraderTrackCard';

interface TraderPromptPageProps {
    result: TraderPromptLoadResult;
}

const BACK_LINK_CLASS =
    'text-xs font-normal text-voxel-ink underline underline-offset-4 hover:text-accent';

function returnClass(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return 'text-voxel-muted';
    return value >= 0 ? 'text-success' : 'text-danger';
}

/**
 * One autoresearch track's tuned prompt, in full.
 *
 * The text is the exact `prompt_content` the engine runs for this track (the
 * live, non-backtest active row). Unlike the bot prompts, it is a single
 * assembled blob rather than the frozen/mutable/output split, so it renders as
 * one block without inventing section boundaries.
 */
export function TraderPromptPage({ result }: TraderPromptPageProps) {
    if (result.status !== 'ok') {
        const isUnavailable = result.status === 'unavailable';
        return (
            <div className="min-h-screen bg-voxel-canvas text-voxel-ink">
                <PageLayout maxWidth="xl" className="flex flex-col gap-6">
                    <ErrorCard
                        title={isUnavailable ? 'Prompt could not be read' : 'Trader not available'}
                        message={
                            isUnavailable
                                ? 'The prompt read failed on the way to the database. Reload to try again.'
                                : 'This is not one of the benchmark’s model traders.'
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
    const week =
        prompt.weekStart && prompt.weekEnd ? `${prompt.weekStart} → ${prompt.weekEnd}` : null;

    return (
        <div className="min-h-screen bg-voxel-canvas text-voxel-ink">
            <PageLayout maxWidth="xl" className="flex flex-col gap-8">
                <header className="flex flex-col gap-3 pb-4 border-b-2 border-voxel-bevel-hi">
                    <div className="flex flex-wrap items-center gap-2">
                        <Badge colorScheme="accent" variant="soft" size="xs">
                            AI trader
                        </Badge>
                        {week && (
                            <Badge colorScheme="neutral" variant="soft" size="xs">
                                {week}
                            </Badge>
                        )}
                        <Badge colorScheme="neutral" variant="soft" size="xs">
                            {`${prompt.promptChars.toLocaleString('en-US')} chars`}
                        </Badge>
                    </div>
                    <SectionHeading className="text-sm">{prompt.title}</SectionHeading>

                    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                        {prompt.models.map((model) => (
                            <span
                                key={model.modelName}
                                className="flex items-baseline gap-1.5 min-w-0 whitespace-nowrap"
                            >
                                <span className="text-xs font-normal text-voxel-muted">
                                    {model.label}
                                </span>
                                <span
                                    className={`text-xs font-bold font-mono tabular-nums ${returnClass(model.returnPct)}`}
                                >
                                    {`30d ${formatReturn(model.returnPct)}`}
                                </span>
                            </span>
                        ))}
                    </div>

                    {prompt.hasActivePrompt && (
                        <div className="flex flex-wrap items-center gap-4">
                            <CopyPromptButton text={prompt.promptText} />
                        </div>
                    )}
                </header>

                {prompt.hasActivePrompt ? (
                    <>
                        {prompt.changeDescription && (
                            <section className="flex flex-col gap-2" aria-label="What changed">
                                <SectionHeading className="text-sm">
                                    What changed this week
                                </SectionHeading>
                                <p className="text-xs font-normal text-voxel-muted max-w-prose">
                                    {prompt.changeDescription}
                                </p>
                            </section>
                        )}
                        <section className="flex flex-col gap-3" aria-label="Tuned prompt">
                            <SectionHeading className="text-sm">Tuned prompt</SectionHeading>
                            <Card variant="outlined" padding="md">
                                <pre className="text-xs font-normal font-mono text-voxel-ink whitespace-pre-wrap break-words">
                                    {prompt.promptText}
                                </pre>
                            </Card>
                        </section>
                    </>
                ) : (
                    <Card padding="md">
                        <p className="text-xs font-normal text-voxel-muted">
                            No active prompt for this track right now.
                        </p>
                    </Card>
                )}

                <Link to="/prompts" className={BACK_LINK_CLASS}>
                    Back to the prompt library
                </Link>
            </PageLayout>
        </div>
    );
}
