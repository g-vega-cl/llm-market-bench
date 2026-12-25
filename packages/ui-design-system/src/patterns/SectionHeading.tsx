import type * as React from 'react';
import { cn } from '../lib/cn';

/**
 * SectionHeading pattern.
 *
 * Instrument Serif editorial section heading.
 */

export interface SectionHeadingProps {
    children: React.ReactNode;
    className?: string;
}

export function SectionHeading({ children, className }: SectionHeadingProps) {
    return <h2 className={cn('type-headline-md text-ink', className)}>{children}</h2>;
}
