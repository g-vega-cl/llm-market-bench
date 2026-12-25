import * as React from 'react';
import { cn } from '../lib/cn';

/**
 * Editorial Skeleton placeholder primitive.
 *
 * Preserves feed, card, and row geometry during cold loads using quiet
 * stone paper fills with reduced-motion compliant pulse.
 */

export interface SkeletonProps extends React.HTMLAttributes<HTMLDivElement> {
    variant?: 'text' | 'block' | 'card' | 'row';
    lines?: number;
}

const LINE_WIDTHS = ['w-2/3', 'w-full', 'w-4/5', 'w-5/6'] as const;

function renderSkeletonLines(lineCount: number) {
    const lineSpecs = Array.from({ length: lineCount }, (_, pos) => ({
        id: `skeleton-line-${pos + 1}`,
        widthClass: LINE_WIDTHS[pos % LINE_WIDTHS.length],
    }));

    return lineSpecs.map((spec) => (
        <div
            key={spec.id}
            data-slot="skeleton-line"
            className={cn(
                'h-3 rounded-sm bg-rule animate-pulse motion-reduce:animate-none',
                spec.widthClass,
            )}
        />
    ));
}

export const Skeleton = React.forwardRef<HTMLDivElement, SkeletonProps>(
    ({ variant = 'block', lines = 3, className, ...props }, ref) => {
        if (variant === 'row') {
            return (
                <div
                    ref={ref}
                    aria-hidden="true"
                    data-slot="skeleton-row"
                    className={cn(
                        'flex items-center justify-between gap-4 border-b border-rule bg-surface px-4 py-3',
                        className,
                    )}
                    {...props}
                >
                    <div className="flex min-w-0 flex-1 flex-col gap-2">
                        <div
                            data-slot="skeleton-line"
                            className="h-3 w-1/3 rounded-sm bg-rule animate-pulse motion-reduce:animate-none"
                        />
                        <div
                            data-slot="skeleton-line"
                            className="h-3 w-2/3 rounded-sm bg-rule animate-pulse motion-reduce:animate-none"
                        />
                    </div>
                    <div
                        data-slot="skeleton-line"
                        className="h-3 w-16 shrink-0 rounded-sm bg-rule animate-pulse motion-reduce:animate-none"
                    />
                </div>
            );
        }

        if (variant === 'card') {
            const lineCount = Math.max(1, lines);
            return (
                <div
                    ref={ref}
                    aria-hidden="true"
                    data-slot="skeleton"
                    className={cn(
                        'rounded border border-rule bg-stone p-4 flex flex-col gap-3',
                        className,
                    )}
                    {...props}
                >
                    {renderSkeletonLines(lineCount)}
                </div>
            );
        }

        if (variant === 'text') {
            const lineCount = Math.max(1, lines);
            if (lineCount === 1) {
                return (
                    <div
                        ref={ref}
                        aria-hidden="true"
                        data-slot="skeleton"
                        className={cn(
                            'h-3 w-full rounded-sm bg-rule animate-pulse motion-reduce:animate-none',
                            className,
                        )}
                        {...props}
                    />
                );
            }
            return (
                <div
                    ref={ref}
                    aria-hidden="true"
                    data-slot="skeleton"
                    className={cn('flex flex-col gap-2 w-full', className)}
                    {...props}
                >
                    {renderSkeletonLines(lineCount)}
                </div>
            );
        }

        return (
            <div
                ref={ref}
                aria-hidden="true"
                data-slot="skeleton"
                className={cn(
                    'rounded border border-rule bg-stone animate-pulse motion-reduce:animate-none h-24 w-full',
                    className,
                )}
                {...props}
            />
        );
    },
);

Skeleton.displayName = 'Skeleton';
