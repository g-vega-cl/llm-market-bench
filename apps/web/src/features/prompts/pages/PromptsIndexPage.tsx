import { Badge, Card, PageLayout, SectionHeading } from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import { entryModelLabels, PROMPT_CATALOG } from '../catalog';
import { TraderTrackCard } from '../components/TraderTrackCard';
import type { PromptIndexPayload, TraderTrackPrompt } from '../types';

function normalizeTraders(value: unknown): TraderTrackPrompt[] {
    if (!Array.isArray(value)) return [];
    return value.filter(
        (track): track is TraderTrackPrompt =>
            Boolean(track) &&
            typeof (track as TraderTrackPrompt).trackId === 'string' &&
            typeof (track as TraderTrackPrompt).title === 'string' &&
            Array.isArray((track as TraderTrackPrompt).models),
    );
}

export function PromptsIndexPage({ data }: { data: PromptIndexPayload }) {
    const traders = normalizeTraders((data?.traders as { tracks?: unknown } | undefined)?.tracks);
    const tradersUnavailable = Boolean(
        (data?.traders as { unavailable?: boolean } | undefined)?.unavailable,
    );

    return (
        <div className="min-h-screen bg-voxel-canvas text-voxel-ink">
            <PageLayout maxWidth="xl" className="flex flex-col gap-8">
                <header className="flex flex-col gap-3 pb-4 border-b-2 border-voxel-bevel-hi">
                    <SectionHeading className="text-sm">Prompt library</SectionHeading>
                    <p className="text-xs font-normal text-voxel-muted max-w-prose">
                        Every trading and prediction prompt Benchify runs in production: the
                        autoresearch-tuned model trader prompts and the frozen system prompts behind
                        the daily and sector benchmarks.
                    </p>
                    <div className="flex flex-wrap items-center gap-4">
                        <Link
                            to="/"
                            className="text-xs font-normal text-voxel-ink underline underline-offset-4 hover:text-accent"
                        >
                            Audited strategies
                        </Link>
                    </div>
                </header>

                <section className="flex flex-col gap-4" aria-label="AI traders">
                    <div className="flex flex-col gap-2">
                        <SectionHeading className="text-sm">AI traders</SectionHeading>
                        <p className="text-xs font-normal text-voxel-muted max-w-prose">
                            Benchify&apos;s own model traders, each shown with the tuned prompt it
                            trades on right now and its 30-day return. Where two models share a
                            track, they share the prompt.
                        </p>
                    </div>
                    {tradersUnavailable ? (
                        <Card padding="md">
                            <p className="text-xs font-normal text-voxel-muted">
                                The AI traders could not be read right now. System prompts are still
                                live below; reload to try again.
                            </p>
                        </Card>
                    ) : (
                        <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-4 items-stretch">
                            {traders.map((track) => (
                                <TraderTrackCard key={track.trackId} track={track} />
                            ))}
                        </div>
                    )}
                </section>

                <section className="flex flex-col gap-4" aria-label="System prompts">
                    <div className="flex flex-col gap-2">
                        <SectionHeading className="text-sm">System prompts</SectionHeading>
                        <p className="text-xs font-normal text-voxel-muted max-w-prose">
                            The prediction prompts behind the benchmark itself, each shown with the
                            models that actually run it. Where the autoresearcher is allowed to
                            write, the frozen constraints and the tuned strategy stay separate.
                        </p>
                    </div>
                    <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-4 items-stretch">
                        {PROMPT_CATALOG.map((entry) => (
                            <Card
                                key={entry.slug}
                                variant="default"
                                isHoverable
                                className="flex flex-col justify-between w-full h-full gap-4"
                            >
                                <div className="flex flex-col gap-2">
                                    <Badge colorScheme="accent" variant="soft" size="xs">
                                        {entry.domain}
                                    </Badge>
                                    <Link
                                        to="/prompts/system/$slug"
                                        params={{ slug: entry.slug }}
                                        className="text-sm font-bold text-voxel-ink hover:text-accent underline decoration-voxel-bevel-hi underline-offset-4"
                                    >
                                        {entry.title}
                                    </Link>
                                    <p className="text-xs font-normal text-voxel-muted">
                                        {entry.summary}
                                    </p>
                                    <p className="text-xs font-normal text-voxel-muted">
                                        {`Run on ${entryModelLabels(entry).join(' · ')}`}
                                    </p>
                                </div>
                                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-voxel-bevel-hi pt-3">
                                    <span className="text-xs font-normal text-voxel-muted">
                                        {entry.charCount.toLocaleString('en-US')} chars
                                    </span>
                                    <Link
                                        to="/prompts/system/$slug"
                                        params={{ slug: entry.slug }}
                                        className="text-xs font-normal text-voxel-ink underline underline-offset-4 hover:text-accent"
                                    >
                                        Read the prompt
                                    </Link>
                                </div>
                            </Card>
                        ))}
                    </div>
                </section>
            </PageLayout>
        </div>
    );
}
