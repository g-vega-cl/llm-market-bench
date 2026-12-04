import {
    Badge,
    Card,
    PageLayout,
    SectionHeading,
    SubHeading,
} from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import { entryModelLabels, PROMPT_CATALOG } from '../catalog';
import { PromptCard } from '../components/PromptCard';
import { TopPromptCard } from '../components/TopPromptCard';
import { TraderTrackCard } from '../components/TraderTrackCard';
import type { PromptIndexPayload, PromptSummary, TopPromptRow, TraderTrackPrompt } from '../types';

/**
 * Public prompt library index.
 *
 * Three blocks, in the order a visitor asks the question: which prompts actually
 * made money, which prompts are ours, and every prompt we run. The ranking reads
 * the per-window stats table filtered on stored `has_activity`, and states how
 * many bots were eligible so a short list reads as a small sample rather than a
 * curated podium.
 */

function normalizeRows(value: unknown): TopPromptRow[] {
    if (!Array.isArray(value)) return [];
    return value.filter(
        (row): row is TopPromptRow =>
            Boolean(row) &&
            typeof (row as TopPromptRow).recipeId === 'string' &&
            typeof (row as TopPromptRow).name === 'string',
    );
}

function normalizePrompts(value: unknown): PromptSummary[] {
    if (!Array.isArray(value)) return [];
    return value.filter(
        (prompt): prompt is PromptSummary =>
            Boolean(prompt) &&
            typeof (prompt as PromptSummary).recipeId === 'string' &&
            typeof (prompt as PromptSummary).excerpt === 'string',
    );
}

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

function rankingLine(
    rows: TopPromptRow[],
    eligibleCount: number,
    eligibleKnown: boolean,
    unavailable: boolean,
): string {
    if (unavailable) return 'The live ranking could not be read, so nothing is claimed here.';
    if (rows.length === 0) return 'No published bot has traded in the last 30 days yet.';
    const plural = eligibleCount === 1 ? 'bot' : 'bots';
    const population = eligibleKnown
        ? `Top ${rows.length} of ${eligibleCount} published ${plural}`
        : `Top ${rows.length} published ${plural}`;
    return `${population} with activity in the last 30 days, ranked by return (a bot younger than 30 days is measured since inception). Idle bots are excluded, because a flat 0.00% would outrank a real loss.`;
}

export function PromptsIndexPage({ data }: { data: PromptIndexPayload }) {
    const library = (data?.library ?? { templates: [], bots: [] }) as unknown;
    const templates = normalizePrompts((library as { templates?: unknown }).templates);
    const bots = normalizePrompts((library as { bots?: unknown }).bots);
    const top = data?.top ?? {
        rows: [],
        windowDays: 30,
        eligibleCount: 0,
        eligibleKnown: false,
        unavailable: true,
    };
    const rows = normalizeRows(top.rows);
    const traders = normalizeTraders((data?.traders as { tracks?: unknown } | undefined)?.tracks);
    const tradersUnavailable = Boolean(
        (data?.traders as { unavailable?: boolean } | undefined)?.unavailable,
    );
    const libraryUnavailable = Boolean(data?.libraryUnavailable);
    const libraryTruncated = Boolean(data?.libraryTruncated);
    const listed = templates.length + bots.length;

    return (
        <div className="min-h-screen bg-voxel-canvas text-voxel-ink">
            <PageLayout maxWidth="xl" className="flex flex-col gap-8">
                <header className="flex flex-col gap-3 pb-4 border-b-2 border-voxel-bevel-hi">
                    <SectionHeading className="text-sm">Prompt library</SectionHeading>
                    <p className="text-xs font-normal text-voxel-muted max-w-prose">
                        Every trading prompt the benchmark runs, as the template the engine
                        assembles: strategy text, the news and memory blocks it reads, the technical
                        filters, and the output contract. Copy one, fork it into your own bot, or
                        read the numbers first.
                    </p>
                    <div className="flex flex-wrap items-center gap-4">
                        <Link
                            to="/recipes"
                            className="text-xs font-normal text-voxel-ink underline underline-offset-4 hover:text-accent"
                        >
                            Browse starter bots
                        </Link>
                        <Link
                            to="/leaderboard"
                            className="text-xs font-normal text-voxel-ink underline underline-offset-4 hover:text-accent"
                        >
                            Full leaderboard
                        </Link>
                    </div>
                </header>

                <section className="flex flex-col gap-4" aria-label="AI traders">
                    <div className="flex flex-col gap-2">
                        <SectionHeading className="text-sm">AI traders</SectionHeading>
                        <p className="text-xs font-normal text-voxel-muted max-w-prose">
                            The benchmark&apos;s own model traders, each shown with the tuned prompt
                            it trades on right now and its 30-day return. Where two models share a
                            track, they share the prompt.
                        </p>
                    </div>
                    {tradersUnavailable ? (
                        <Card padding="md">
                            <p className="text-xs font-normal text-voxel-muted">
                                The AI traders could not be read right now. The rest of the library
                                is still live; reload to try again.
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

                <section className="flex flex-col gap-4" aria-label="Most profitable prompts">
                    <div className="flex flex-col gap-2">
                        <SectionHeading className="text-sm">
                            Most profitable · 30-day return
                        </SectionHeading>
                        <p className="text-xs font-normal text-voxel-muted">
                            {rankingLine(
                                rows,
                                top.eligibleCount,
                                top.eligibleKnown,
                                top.unavailable,
                            )}
                        </p>
                    </div>
                    {rows.length > 0 ? (
                        <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-4 items-stretch">
                            {rows.map((row, index) => (
                                <TopPromptCard key={row.recipeId} row={row} place={index + 1} />
                            ))}
                        </div>
                    ) : (
                        <Card padding="md">
                            <p className="text-xs font-normal text-voxel-muted">
                                New bots join this strip as soon as they fill their first trade.
                            </p>
                        </Card>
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

                <section className="flex flex-col gap-4" aria-label="Bot prompts">
                    <div className="flex flex-col gap-2">
                        <SectionHeading className="text-sm">Bot prompts</SectionHeading>
                        <p className="text-xs font-normal text-voxel-muted max-w-prose">
                            {libraryTruncated
                                ? `Showing ${listed} of ${data.library.total} matching prompts, newest first. Every saved bot is public unless its owner hides it, so hiding one removes it from this page too.`
                                : `All ${listed} starter and saved bot prompts, with the prompt each one trades on. Every saved bot is public unless its owner hides it, so hiding one removes it from this page too.`}
                        </p>
                    </div>
                    {libraryUnavailable ? (
                        <Card padding="md">
                            <p className="text-xs font-normal text-voxel-muted">
                                The bot prompt library could not be read right now. The ranking
                                above and our own prompts are still live; reload to try again.
                            </p>
                        </Card>
                    ) : (
                        <>
                            {templates.length > 0 && (
                                <div className="flex flex-col gap-4">
                                    <SubHeading>Starter bots</SubHeading>
                                    <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-4 items-stretch">
                                        {templates.map((prompt) => (
                                            <PromptCard key={prompt.recipeId} prompt={prompt} />
                                        ))}
                                    </div>
                                </div>
                            )}
                            <div className="flex flex-col gap-4">
                                <SubHeading>Published bots</SubHeading>
                                {bots.length > 0 ? (
                                    <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-4 items-stretch">
                                        {bots.map((prompt) => (
                                            <PromptCard key={prompt.recipeId} prompt={prompt} />
                                        ))}
                                    </div>
                                ) : (
                                    <Card padding="md">
                                        <p className="text-xs font-normal text-voxel-muted">
                                            No published bot yet — the starter prompts above are
                                            live.
                                        </p>
                                    </Card>
                                )}
                            </div>
                        </>
                    )}
                </section>
            </PageLayout>
        </div>
    );
}
