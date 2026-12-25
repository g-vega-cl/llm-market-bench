import * as React from 'react';
import { cn } from '../lib/cn';

/**
 * Card primitive.
 *
 * Variant budget: exactly two variants (`default`, `outlined`).
 * `default` = crisp white surface card; `outlined` = recessed stone slot.
 */

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
    variant?: 'default' | 'outlined';
    padding?: 'none' | 'sm' | 'md' | 'lg';
    isHoverable?: boolean;
}

const cardVariants = {
    default: 'bg-surface border border-rule text-ink',
    outlined: 'bg-stone border border-rule text-ink',
};

const paddingMap = {
    none: '',
    sm: 'p-4',
    md: 'p-6',
    lg: 'p-8',
};

export const Card = React.forwardRef<HTMLDivElement, CardProps>(
    (
        { variant = 'default', padding = 'md', isHoverable = false, className, children, ...props },
        ref,
    ) => {
        const variantClasses = cardVariants[variant];

        return (
            <div
                ref={ref}
                className={cn(
                    'group rounded transition-colors duration-150',
                    variantClasses,
                    isHoverable && 'hover:bg-parchment',
                    paddingMap[padding],
                    className,
                )}
                {...props}
            >
                {children}
            </div>
        );
    },
);

Card.displayName = 'Card';
