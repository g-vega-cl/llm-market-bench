import type * as React from 'react';
import { cn } from '../lib/cn';

/**
 * MetricTile pattern.
 */

export interface MetricTileProps {
    icon?: React.ReactNode;
    label: string;
    value: React.ReactNode;
    className?: string;
}

export function MetricTile({ icon, label, value, className }: MetricTileProps) {
    return (
        <div
            className={cn(
                'rounded border border-rule bg-stone p-3 hover:bg-parchment transition-colors flex flex-col justify-between gap-1',
                className,
            )}
        >
            <div className="flex items-center gap-1.5">
                {icon && <span className="text-xs text-muted">{icon}</span>}
                <span className="text-xs font-medium text-muted">{label}</span>
            </div>
            <div className="text-sm font-medium font-mono tabular-nums text-ink">{value}</div>
        </div>
    );
}
