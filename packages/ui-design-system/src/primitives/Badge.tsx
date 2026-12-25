import * as React from 'react';
import { cn } from '../lib/cn';

/**
 * Badge primitive.
 *
 * Variant budget: exactly two variants (`solid`, `soft`).
 * Reserved for exceptions, alerts, and directional signals (routine states render plain text).
 */

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
    variant?: 'solid' | 'soft';
    size?: 'xs' | 'sm' | 'md';
    colorScheme?: 'accent' | 'success' | 'danger' | 'info' | 'warning' | 'neutral';
    showDot?: boolean;
}

const badgeColors: Record<string, Record<string, string>> = {
    accent: {
        solid: 'bg-ink text-on-ink',
        soft: 'bg-stone text-ink border border-rule',
    },
    success: {
        solid: 'bg-pine text-on-ink',
        soft: 'bg-pine-tint text-pine',
    },
    danger: {
        solid: 'bg-terracotta text-on-ink',
        soft: 'bg-terracotta-tint text-terracotta',
    },
    info: {
        solid: 'bg-info text-on-ink',
        soft: 'bg-info-tint text-info',
    },
    warning: {
        solid: 'bg-amber text-on-ink',
        soft: 'bg-amber-tint text-amber',
    },
    neutral: {
        solid: 'bg-muted text-on-ink',
        soft: 'bg-stone text-muted',
    },
};

const dotColors: Record<string, string> = {
    accent: 'bg-ink',
    success: 'bg-pine',
    danger: 'bg-terracotta',
    info: 'bg-info',
    warning: 'bg-amber',
    neutral: 'bg-muted',
};

const sizeMap = {
    xs: 'px-2 py-0.5 text-xs',
    sm: 'px-2 py-0.5 text-xs',
    md: 'px-2.5 py-1 text-xs',
};

export const Badge = React.forwardRef<HTMLSpanElement, BadgeProps>(
    (
        {
            variant = 'soft',
            size = 'md',
            colorScheme = 'neutral',
            showDot = false,
            className,
            children,
            ...props
        },
        ref,
    ) => {
        const base = 'inline-flex items-center gap-1.5 rounded-full font-medium whitespace-nowrap';
        const colorClasses = badgeColors[colorScheme]?.[variant] ?? badgeColors.neutral.soft;
        const dotColorClass =
            variant === 'solid' ? 'bg-on-ink' : (dotColors[colorScheme] ?? dotColors.neutral);

        return (
            <span
                ref={ref}
                data-color-scheme={colorScheme}
                className={cn(base, sizeMap[size], colorClasses, className)}
                {...props}
            >
                {showDot && (
                    <span className={cn('h-1.5 w-1.5 shrink-0 rounded-full', dotColorClass)} />
                )}
                {children}
            </span>
        );
    },
);

Badge.displayName = 'Badge';
