import type * as React from 'react';
import { cn } from '../lib/cn';

/**
 * Apple-style segmented control primitive.
 *
 * Stone track with crisp white active segment and subtle hairline border.
 * Keeps raw <button> elements inside the design-system package.
 */

export interface SegmentedControlOption<T extends string = string> {
    value: T;
    label: React.ReactNode;
}

export interface SegmentedControlProps<T extends string = string> {
    options: ReadonlyArray<SegmentedControlOption<T>>;
    value: T;
    onValueChange: (value: T) => void;
    ariaLabel: string;
    disabled?: boolean;
    className?: string;
}

export function SegmentedControl<T extends string = string>({
    options,
    value,
    onValueChange,
    ariaLabel,
    disabled = false,
    className,
}: SegmentedControlProps<T>) {
    return (
        <div
            role="tablist"
            aria-label={ariaLabel}
            aria-busy={disabled || undefined}
            className={cn(
                'inline-flex flex-wrap items-center gap-0.5 rounded-md border border-rule bg-stone p-0.5 pointer-coarse:gap-y-5',
                className,
            )}
        >
            {options.map((opt) => {
                const isSelected = opt.value === value;
                return (
                    <button
                        key={opt.value}
                        type="button"
                        role="tab"
                        aria-selected={isSelected}
                        disabled={disabled}
                        onClick={() => onValueChange(opt.value)}
                        className={cn(
                            "pointer-coarse:relative pointer-coarse:inline-flex pointer-coarse:min-h-7 pointer-coarse:items-center pointer-coarse:before:absolute pointer-coarse:before:inset-x-0 pointer-coarse:before:-inset-y-2.5 pointer-coarse:before:content-[''] rounded-sm px-2 py-0.5 text-xs font-medium transition-colors duration-100 ease-out whitespace-nowrap focus:outline-none focus-visible:ring-2 focus-visible:ring-ink/30 disabled:cursor-not-allowed disabled:opacity-60",
                            isSelected
                                ? 'bg-surface text-ink border border-rule'
                                : 'border border-transparent text-muted hover:text-ink',
                        )}
                    >
                        {opt.label}
                    </button>
                );
            })}
        </div>
    );
}
