import * as React from 'react';
import { cn } from '../lib/cn';

/**
 * Full-row interactive button surface for clickable lists and audit ledgers.
 *
 * Uses flat paper hover/selected fills and a trailing chevron.
 * Keeps raw <button> elements inside the design-system package.
 */

export interface InteractiveRowProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
    isSelected?: boolean;
    hideChevron?: boolean;
    density?: 'default' | 'compact';
}

export const InteractiveRow = React.forwardRef<HTMLButtonElement, InteractiveRowProps>(
    (
        {
            isSelected = false,
            hideChevron = false,
            density = 'default',
            className,
            children,
            ...props
        },
        ref,
    ) => {
        return (
            <button
                type="button"
                ref={ref}
                aria-pressed={isSelected || undefined}
                data-selected={isSelected ? 'true' : undefined}
                className={cn(
                    'w-full flex items-center justify-between text-left transition-colors duration-100 ease-out focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ink/30',
                    density === 'compact'
                        ? 'gap-2 px-3 py-2 pointer-coarse:min-h-11'
                        : 'gap-4 px-4 py-3',
                    isSelected ? 'bg-stone text-ink' : 'bg-surface text-ink hover:bg-parchment',
                    className,
                )}
                {...props}
            >
                <div className="min-w-0 flex-1">{children}</div>
                {!hideChevron && (
                    <span aria-hidden="true" className="font-mono text-xs text-muted shrink-0">
                        ›
                    </span>
                )}
            </button>
        );
    },
);

InteractiveRow.displayName = 'InteractiveRow';
