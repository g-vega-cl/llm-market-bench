import * as React from 'react';
import { cn } from '../lib/cn';

/**
 * Button primitive.
 *
 * Variant budget: exactly two variants (`solid`, `outline`).
 * Sizes: `sm`, `md`.
 * Deep ink (#1E1B2E) drives primary actions; pine/terracotta/amber are semantic.
 */

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
    variant?: 'solid' | 'outline';
    size?: 'sm' | 'md';
    colorScheme?: 'accent' | 'success' | 'danger' | 'info' | 'warning' | 'neutral';
    isLoading?: boolean;
    leftIcon?: React.ReactNode;
    rightIcon?: React.ReactNode;
}

const colorSchemeMap: Record<string, Record<string, string>> = {
    accent: {
        solid: 'bg-ink text-on-ink border border-ink hover:bg-accent-hover',
        outline: 'border border-rule bg-surface text-ink hover:bg-parchment',
    },
    success: {
        solid: 'bg-pine text-on-ink border border-pine hover:opacity-90',
        outline: 'border border-pine/40 bg-surface text-pine hover:bg-pine-tint',
    },
    danger: {
        solid: 'bg-terracotta text-on-ink border border-terracotta hover:opacity-90',
        outline: 'border border-terracotta/40 bg-surface text-terracotta hover:bg-terracotta-tint',
    },
    info: {
        solid: 'bg-info text-on-ink border border-info hover:opacity-90',
        outline: 'border border-info/40 bg-surface text-info hover:bg-info-tint',
    },
    warning: {
        solid: 'bg-amber text-on-ink border border-amber hover:opacity-90',
        outline: 'border border-amber/40 bg-surface text-amber hover:bg-amber-tint',
    },
    neutral: {
        solid: 'bg-stone text-ink border border-rule hover:bg-parchment',
        outline: 'border border-rule bg-surface text-muted hover:text-ink hover:bg-parchment',
    },
};

const sizeMap = {
    sm: 'px-3 py-1.5 text-xs rounded-sm',
    md: 'px-4 py-2 text-sm rounded-md',
};

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
    (
        {
            variant = 'solid',
            size = 'md',
            colorScheme = 'accent',
            isLoading = false,
            leftIcon,
            rightIcon,
            className,
            children,
            disabled,
            ...props
        },
        ref,
    ) => {
        const base =
            'inline-flex items-center justify-center gap-2 font-medium transition-[color,background-color,border-color,opacity,transform,scale] duration-150 ease-out active:scale-[0.98] motion-reduce:active:scale-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-ink/30 disabled:opacity-50 disabled:cursor-not-allowed aria-disabled:opacity-50 aria-disabled:pointer-events-none aria-disabled:cursor-not-allowed';
        const colorClasses = colorSchemeMap[colorScheme]?.[variant] ?? colorSchemeMap.accent.solid;
        const sizeClasses = sizeMap[size];

        return (
            <button
                type="button"
                ref={ref}
                className={cn(base, colorClasses, sizeClasses, className)}
                disabled={disabled || isLoading}
                aria-busy={isLoading || undefined}
                {...props}
            >
                {isLoading && (
                    <span
                        aria-hidden="true"
                        data-slot="button-pending-dot"
                        className="inline-block w-1.5 h-1.5 rounded-full bg-current animate-pulse motion-reduce:animate-none"
                    />
                )}
                {!isLoading && leftIcon}
                {children}
                {!isLoading && rightIcon}
            </button>
        );
    },
);

Button.displayName = 'Button';
