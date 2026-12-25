import * as React from 'react';
import { cn } from '../lib/cn';

export interface SelectOption {
    label: string;
    value: string;
}

export interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
    options: (string | SelectOption)[];
    isError?: boolean;
}

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
    ({ options, isError, className, children, ...props }, ref) => {
        return (
            <div
                className={cn(
                    'relative flex items-center w-full rounded-sm border bg-surface px-3 py-2 transition-colors focus-within:border-ink',
                    isError ? 'border-terracotta focus-within:border-terracotta' : 'border-rule',
                )}
            >
                <select
                    ref={ref}
                    className={cn(
                        'w-full bg-transparent text-sm font-normal text-ink focus:outline-none cursor-pointer pr-4',
                        className,
                    )}
                    {...props}
                >
                    {children}
                    {options.map((opt) => {
                        const value = typeof opt === 'string' ? opt : opt.value;
                        const label = typeof opt === 'string' ? opt : opt.label;
                        return (
                            <option
                                key={value}
                                value={value}
                                className="bg-surface text-ink text-sm font-normal"
                            >
                                {label}
                            </option>
                        );
                    })}
                </select>
            </div>
        );
    },
);

Select.displayName = 'Select';
