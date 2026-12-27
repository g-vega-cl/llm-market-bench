import * as React from 'react';
import { cn } from '../lib/cn';

export interface SelectOption {
    label: string;
    value: string;
}

export interface SelectProps extends Omit<React.SelectHTMLAttributes<HTMLSelectElement>, 'size'> {
    options: (string | SelectOption)[];
    isError?: boolean;
    size?: 'sm' | 'md';
}

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
    ({ options, isError, size = 'md', className, children, ...props }, ref) => {
        const isSmall = size === 'sm';
        return (
            <div
                className={cn(
                    'relative flex items-center w-full rounded-sm border bg-surface transition-colors duration-150 ease-out focus-within:border-ink',
                    isSmall
                        ? 'px-2.5 py-1 pointer-coarse:h-[34px] pointer-coarse:py-0'
                        : 'px-3 py-2 pointer-coarse:min-h-11 pointer-coarse:py-0',
                    isError ? 'border-terracotta focus-within:border-terracotta' : 'border-rule',
                )}
            >
                <select
                    ref={ref}
                    className={cn(
                        'w-full bg-transparent font-normal text-ink focus:outline-none cursor-pointer pr-4',
                        isSmall
                            ? 'text-xs leading-5 pointer-coarse:h-11 pointer-coarse:-my-[5px]'
                            : 'text-sm pointer-coarse:min-h-11',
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
