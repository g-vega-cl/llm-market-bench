import type * as React from 'react';
import { cn } from '../lib/cn';

/**
 * SubHeading pattern.
 */

export interface SubHeadingProps {
    children: React.ReactNode;
    className?: string;
    rightElement?: React.ReactNode;
    withDivider?: boolean;
}

export function SubHeading({
    children,
    className,
    rightElement,
    withDivider = false,
}: SubHeadingProps) {
    return (
        <div className={cn('flex items-center gap-3', className)}>
            <h2 className="text-sm font-semibold text-ink">{children}</h2>
            {withDivider && <div className="flex-1 border-t border-rule" />}
            {rightElement}
        </div>
    );
}
