import { Badge, Card } from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import type { TopPromptRow } from '../types';

export function formatReturn(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return '—';
    return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
}

export function formatPercent(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return '—';
    return `${value.toFixed(1)}%`;
}

export function formatScore(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return '—';
    return value.toFixed(1);
}

export function TopPromptCard({ row, place }: { row: TopPromptRow; place: number }) {
    const returnClass = (row.returnPct ?? 0) >= 0 ? 'text-success' : 'text-danger';

    return (
        <Card
            variant="default"
            isHoverable
            className="flex flex-col justify-between w-full h-full gap-4"
        >
            <div className="flex flex-wrap items-center justify-between gap-2">
                <Badge colorScheme={place === 1 ? 'success' : 'accent'} variant="solid" size="sm">
                    Place #{place}
                </Badge>
                <Badge colorScheme="info" variant="soft" size="xs">
                    User Bot
                </Badge>
            </div>

            <div className="flex flex-col gap-2">
                <Link
                    to="/prompts/$recipeId"
                    params={{ recipeId: row.recipeId }}
                    className="text-sm font-bold text-voxel-ink hover:text-accent underline decoration-voxel-bevel-hi underline-offset-4 line-clamp-2"
                >
                    {row.name}
                </Link>
                <p className={`text-sm font-bold font-mono tabular-nums ${returnClass}`}>
                    {formatReturn(row.returnPct)}
                </p>
            </div>

            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,6rem),1fr))] gap-2 border-t border-voxel-bevel-hi pt-3">
                <div className="flex flex-col gap-1">
                    <span className="text-xs font-normal text-voxel-muted">Consistency</span>
                    <span className="text-sm font-bold font-mono tabular-nums text-voxel-ink">
                        {formatScore(row.consistencyScore)}
                    </span>
                </div>
                <div className="flex flex-col gap-1">
                    <span className="text-xs font-normal text-voxel-muted">Trades</span>
                    <span className="text-sm font-bold font-mono tabular-nums text-voxel-ink">
                        {row.trades}
                    </span>
                </div>
                <div className="flex flex-col gap-1">
                    <span className="text-xs font-normal text-voxel-muted">Win rate</span>
                    <span className="text-sm font-bold font-mono tabular-nums text-voxel-ink">
                        {formatPercent(row.winRate)}
                    </span>
                </div>
            </div>
        </Card>
    );
}
