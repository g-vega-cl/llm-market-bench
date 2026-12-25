import * as React from 'react';
import { cn } from '../lib/cn';

/**
 * Editorial Table primitive suite.
 *
 * Crisp paper surface, stone header band, 1px hairline dividers,
 * right-aligned tabular mono numbers, and closed tone overrides.
 */

export interface TableProps extends React.HTMLAttributes<HTMLTableElement> {
    containerClassName?: string;
}

export const Table = React.forwardRef<HTMLTableElement, TableProps>(
    ({ className, containerClassName, children, ...props }, ref) => (
        <div
            className={cn(
                'overflow-x-auto rounded border border-rule bg-surface',
                containerClassName,
            )}
        >
            <table
                ref={ref}
                className={cn('w-full text-left border-collapse', className)}
                {...props}
            >
                {children}
            </table>
        </div>
    ),
);
Table.displayName = 'Table';

export const TableHeader = React.forwardRef<
    HTMLTableSectionElement,
    React.HTMLAttributes<HTMLTableSectionElement>
>(({ className, ...props }, ref) => (
    <thead ref={ref} className={cn('bg-stone border-b border-rule', className)} {...props} />
));
TableHeader.displayName = 'TableHeader';

export const TableBody = React.forwardRef<
    HTMLTableSectionElement,
    React.HTMLAttributes<HTMLTableSectionElement>
>(({ className, ...props }, ref) => (
    <tbody ref={ref} className={cn('divide-y divide-rule', className)} {...props} />
));
TableBody.displayName = 'TableBody';

export interface TableRowProps extends React.HTMLAttributes<HTMLTableRowElement> {
    isHoverable?: boolean;
    isInactive?: boolean;
}

export const TableRow = React.forwardRef<HTMLTableRowElement, TableRowProps>(
    ({ className, isHoverable = true, isInactive = false, ...props }, ref) => (
        <tr
            ref={ref}
            data-inactive={isInactive ? 'true' : undefined}
            className={cn(
                'transition-colors duration-100',
                isHoverable && !isInactive && 'hover:bg-parchment',
                isInactive && 'opacity-65 text-muted bg-parchment/60',
                className,
            )}
            {...props}
        />
    ),
);
TableRow.displayName = 'TableRow';

export interface TableHeadProps extends React.ThHTMLAttributes<HTMLTableCellElement> {
    align?: 'left' | 'center' | 'right';
    numeric?: boolean;
}

export const TableHead = React.forwardRef<HTMLTableCellElement, TableHeadProps>(
    ({ className, align = 'left', numeric = false, ...props }, ref) => {
        const effectiveAlign = numeric ? 'right' : align;
        return (
            <th
                ref={ref}
                className={cn(
                    'px-4 py-3 text-xs font-medium text-muted',
                    effectiveAlign === 'center' && 'text-center',
                    effectiveAlign === 'right' && 'text-right',
                    className,
                )}
                {...props}
            />
        );
    },
);
TableHead.displayName = 'TableHead';

export interface TableCellProps extends React.TdHTMLAttributes<HTMLTableCellElement> {
    align?: 'left' | 'center' | 'right';
    numeric?: boolean;
    tone?: TableCellTone;
}

export const TABLE_CELL_TONES = ['positive', 'negative', 'muted'] as const;

export type TableCellTone = (typeof TABLE_CELL_TONES)[number];

const TONE_CLASSES: Record<TableCellTone, string> = {
    positive: 'text-pine',
    negative: 'text-terracotta',
    muted: 'text-muted',
};

export const TableCell = React.forwardRef<HTMLTableCellElement, TableCellProps>(
    ({ className, align = 'left', numeric = false, tone, ...props }, ref) => {
        const effectiveAlign = numeric ? 'right' : align;
        return (
            <td
                ref={ref}
                className={cn(
                    'px-4 py-3 text-xs transition-colors',
                    tone ? TONE_CLASSES[tone] : 'text-ink',
                    'font-normal',
                    effectiveAlign === 'center' && 'text-center',
                    effectiveAlign === 'right' && 'text-right font-mono tabular-nums',
                    className,
                )}
                {...props}
            />
        );
    },
);
TableCell.displayName = 'TableCell';
