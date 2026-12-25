import * as React from 'react';
import { cn } from '../lib/cn';

/**
 * Input and Label primitives.
 */

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
    isError?: boolean;
    leftAddon?: React.ReactNode;
    rightAddon?: React.ReactNode;
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
    ({ isError, leftAddon, rightAddon, className, ...props }, ref) => {
        return (
            <div
                className={cn(
                    'flex items-center gap-2 w-full rounded-sm border bg-surface px-3 py-2 transition-colors focus-within:border-ink',
                    isError ? 'border-terracotta focus-within:border-terracotta' : 'border-rule',
                )}
            >
                {leftAddon}
                <input
                    ref={ref}
                    className={cn(
                        'flex-1 min-w-0 bg-transparent text-sm font-normal text-ink placeholder:text-muted focus:outline-none',
                        className,
                    )}
                    {...props}
                />
                {rightAddon}
            </div>
        );
    },
);

Input.displayName = 'Input';

export interface LabelProps extends React.LabelHTMLAttributes<HTMLLabelElement> {}

export const Label = React.forwardRef<HTMLLabelElement, LabelProps>(
    ({ className, children, ...props }, ref) => {
        return (
            // biome-ignore lint/a11y/noLabelWithoutControl: Generic label wrapper component
            <label
                ref={ref}
                className={cn('block text-xs font-medium text-ink', className)}
                {...props}
            >
                {children}
            </label>
        );
    },
);
Label.displayName = 'Label';
