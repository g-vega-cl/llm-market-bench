import {
    Badge,
    Card,
    ErrorCard,
    PageLayout,
    SectionHeading,
} from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import { catalogPromptText, entryModelLabels } from '../catalog';
import { CopyPromptButton } from '../components/CopyPromptButton';
import type { PromptCatalogEntry } from '../types';

interface SystemPromptPageProps {
    entry: PromptCatalogEntry | null;
}

/**
 * One of the benchmark own prompts, with the frozen and mutable sections named.
 *
 * The split is the point: the header and output-format footer are constraints the
 * autoresearcher cannot touch, and the middle section is the strategy it rewrites
 * between experiments. Rendering them as separate blocks makes that boundary the
 * first thing a reader sees.
 */
export function SystemPromptPage({ entry }: SystemPromptPageProps) {
    if (!entry) {
        return (
            <div className="min-h-screen bg-voxel-canvas text-voxel-ink">
                <PageLayout maxWidth="xl" className="flex flex-col gap-6">
                    <ErrorCard
                        title="Prompt not found"
                        message="That prompt is not in the catalogue. Regenerate it from the engine and try again."
                    />
                    <Link
                        to="/prompts"
                        className="text-xs font-normal text-voxel-ink underline underline-offset-4 hover:text-accent"
                    >
                        Back to the prompt library
                    </Link>
                </PageLayout>
            </div>
        );
    }

    return (
        <div className="min-h-screen bg-voxel-canvas text-voxel-ink">
            <PageLayout maxWidth="xl" className="flex flex-col gap-8">
                <header className="flex flex-col gap-3 pb-4 border-b-2 border-voxel-bevel-hi">
                    <div className="flex flex-wrap items-center gap-2">
                        <Badge colorScheme="accent" variant="soft" size="xs">
                            {entry.domain}
                        </Badge>
                        <Badge colorScheme="neutral" variant="soft" size="xs">
                            {`${entry.charCount.toLocaleString('en-US')} chars`}
                        </Badge>
                        <Badge colorScheme="neutral" variant="soft" size="xs">
                            {`Run on ${entryModelLabels(entry).join(' · ')}`}
                        </Badge>
                    </div>
                    <SectionHeading className="text-sm">{entry.title}</SectionHeading>
                    <p className="text-xs font-normal text-voxel-muted max-w-prose">
                        {entry.summary}
                    </p>
                    {entry.runtimeNote && (
                        <p className="text-xs font-normal text-voxel-muted max-w-prose">
                            {entry.runtimeNote}
                        </p>
                    )}
                    <div className="flex flex-wrap items-center gap-4">
                        <CopyPromptButton
                            text={catalogPromptText(entry)}
                            ariaLabel="Copy the full prompt to clipboard"
                        />
                        <Link
                            to="/prompts"
                            className="text-xs font-normal text-voxel-ink underline underline-offset-4 hover:text-accent"
                        >
                            All prompts
                        </Link>
                    </div>
                </header>

                {entry.sections.map((section) => (
                    <section
                        key={section.label}
                        className="flex flex-col gap-3"
                        aria-label={section.label}
                    >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                            <SectionHeading className="text-sm">{section.label}</SectionHeading>
                            <CopyPromptButton
                                text={section.text}
                                label="Copy section"
                                ariaLabel={`Copy the ${section.label} section to clipboard`}
                            />
                        </div>
                        <Card variant="outlined" padding="md">
                            <pre className="text-xs font-normal font-mono text-voxel-ink whitespace-pre-wrap break-words">
                                {section.text}
                            </pre>
                        </Card>
                    </section>
                ))}

                <p className="text-xs font-normal text-voxel-muted">
                    {`Source: ${entry.source}. Regenerated from the engine constants, never copied by hand.`}
                </p>
            </PageLayout>
        </div>
    );
}
