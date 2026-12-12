import { Badge, Card } from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import type { TraderTrackPrompt } from '../types';

export function formatReturn(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return '—';
    return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
}

function returnClass(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return 'text-voxel-muted';
    return value >= 0 ? 'text-success' : 'text-danger';
}

/**
 * One autoresearch track: the models that run it, their 30-day returns, and the
 * tuned prompt's one-line change note. A track with no active prompt still shows
 * its models and says so, rather than disappearing.
 */
export function TraderTrackCard({ track }: { track: TraderTrackPrompt }) {
    const week = track.weekStart && track.weekEnd ? `${track.weekStart} → ${track.weekEnd}` : null;
    const detailLink = (
        <Link
            to="/prompts/trader/$track"
            params={{ track: track.trackId }}
            className="text-xs font-normal text-voxel-ink underline underline-offset-4 hover:text-accent"
        >
            Read the prompt
        </Link>
    );

    return (
        <Card
            variant="default"
            isHoverable
            className="flex flex-col justify-between w-full h-full gap-4"
        >
            <div className="flex flex-wrap items-center justify-between gap-2">
                <Badge colorScheme="accent" variant="soft" size="xs">
                    AI trader
                </Badge>
                {week && (
                    <span className="text-xs font-normal text-voxel-muted whitespace-nowrap">
                        {week}
                    </span>
                )}
            </div>

            <div className="flex flex-col gap-2">
                {track.hasActivePrompt ? (
                    <Link
                        to="/prompts/trader/$track"
                        params={{ track: track.trackId }}
                        className="text-sm font-bold text-voxel-ink hover:text-accent underline decoration-voxel-bevel-hi underline-offset-4"
                    >
                        {track.title}
                    </Link>
                ) : (
                    <span className="text-sm font-bold text-voxel-ink">{track.title}</span>
                )}

                <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                    {track.models.map((model) => (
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
                                {formatReturn(model.returnPct)}
                            </span>
                        </span>
                    ))}
                </div>

                {!track.hasActivePrompt ? (
                    <p className="text-xs font-normal text-voxel-muted">No active prompt.</p>
                ) : (
                    track.changeDescription && (
                        <p className="text-xs font-normal text-voxel-muted line-clamp-2">
                            {track.changeDescription}
                        </p>
                    )
                )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-voxel-bevel-hi pt-3">
                <span className="text-xs font-normal text-voxel-muted">
                    {track.promptChars.toLocaleString('en-US')} chars
                </span>
                {track.hasActivePrompt && detailLink}
            </div>
        </Card>
    );
}
