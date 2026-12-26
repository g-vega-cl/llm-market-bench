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
                className={cn('w-full text-left border-separate border-spacing-0', className)}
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
    <thead ref={ref} className={cn('bg-stone', className)} {...props} />
));
TableHeader.displayName = 'TableHeader';

export const TableBody = React.forwardRef<
    HTMLTableSectionElement,
    React.HTMLAttributes<HTMLTableSectionElement>
>(({ className, ...props }, ref) => <tbody ref={ref} className={cn(className)} {...props} />);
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
                'group transition-colors duration-100',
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
                    'px-4 py-3 text-xs font-medium text-muted border-b border-rule',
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

export type TableSortDirection = 'asc' | 'desc' | null;

export interface TableSortHeadProps
    extends Omit<React.ThHTMLAttributes<HTMLTableCellElement>, 'children'> {
    align?: 'left' | 'center' | 'right';
    numeric?: boolean;
    label: string;
    sublabel?: string;
    sortDirection?: TableSortDirection;
    sticky?: boolean;
    onSort: () => void;
}

function SortIcon({ direction }: { direction: TableSortDirection }) {
    if (direction === 'asc') {
        return (
            <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="w-3.5 h-3.5 shrink-0"
                aria-hidden="true"
            >
                <path d="M12 19V5" />
                <path d="m5 12 7-7 7 7" />
            </svg>
        );
    }
    if (direction === 'desc') {
        return (
            <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="w-3.5 h-3.5 shrink-0"
                aria-hidden="true"
            >
                <path d="M12 5v14" />
                <path d="m19 12-7 7-7-7" />
            </svg>
        );
    }
    return (
        <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            className="w-3.5 h-3.5 shrink-0"
            aria-hidden="true"
        >
            <path d="m7 15 5 5 5-5" />
            <path d="m7 9 5-5 5 5" />
        </svg>
    );
}

export const TableSortHead = React.forwardRef<HTMLTableCellElement, TableSortHeadProps>(
    (
        {
            className,
            align = 'left',
            numeric = false,
            label,
            sublabel,
            sortDirection = null,
            sticky = false,
            onSort,
            ...props
        },
        ref,
    ) => {
        const effectiveAlign = numeric ? 'right' : align;
        const isActive = sortDirection !== null;
        return (
            <th
                ref={ref}
                scope="col"
                aria-sort={
                    sortDirection === null
                        ? 'none'
                        : sortDirection === 'asc'
                          ? 'ascending'
                          : 'descending'
                }
                className={cn(
                    'p-0 align-bottom transition-colors duration-100',
                    sticky && 'sticky left-0 z-10 min-w-44 max-w-48 border-r border-rule',
                    isActive
                        ? 'bg-parchment border-b-2 border-ink'
                        : 'bg-stone border-b-2 border-rule',
                    className,
                )}
                {...props}
            >
                <button
                    type="button"
                    onClick={onSort}
                    className={cn(
                        'w-full min-h-14 flex items-center gap-1.5 px-4 py-3 text-xs font-medium whitespace-nowrap select-none transition-colors duration-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ink/30',
                        effectiveAlign === 'left' && 'justify-between text-left',
                        effectiveAlign === 'center' && 'justify-center text-center',
                        effectiveAlign === 'right' && 'justify-end text-right',
                        isActive
                            ? 'text-ink hover:bg-parchment'
                            : 'text-muted hover:text-ink hover:bg-parchment',
                    )}
                >
                    <span
                        className={cn(
                            'flex flex-col leading-tight',
                            effectiveAlign === 'right'
                                ? 'items-end'
                                : effectiveAlign === 'center'
                                  ? 'items-center'
                                  : 'items-start',
                        )}
                    >
                        <span className="whitespace-nowrap">{label}</span>
                        {sublabel ? (
                            <>
                                {' '}
                                <span className="font-mono text-xs font-normal text-muted whitespace-nowrap">
                                    {sublabel}
                                </span>
                            </>
                        ) : null}
                    </span>
                    <SortIcon direction={sortDirection} />
                </button>
            </th>
        );
    },
);
TableSortHead.displayName = 'TableSortHead';

export interface TableCellProps extends React.TdHTMLAttributes<HTMLTableCellElement> {
    align?: 'left' | 'center' | 'right';
    numeric?: boolean;
    tone?: TableCellTone;
    sticky?: boolean;
}

export const TABLE_CELL_TONES = ['positive', 'negative', 'muted'] as const;

export type TableCellTone = (typeof TABLE_CELL_TONES)[number];

const TONE_CLASSES: Record<TableCellTone, string> = {
    positive: 'text-pine',
    negative: 'text-terracotta',
    muted: 'text-muted',
};

export const TableCell = React.forwardRef<HTMLTableCellElement, TableCellProps>(
    ({ className, align = 'left', numeric = false, tone, sticky = false, ...props }, ref) => {
        const effectiveAlign = numeric ? 'right' : align;
        return (
            <td
                ref={ref}
                className={cn(
                    'px-4 py-3 text-xs transition-colors border-b border-rule group-last:border-b-0',
                    tone ? TONE_CLASSES[tone] : 'text-ink',
                    'font-normal',
                    effectiveAlign === 'center' && 'text-center',
                    effectiveAlign === 'right' && 'text-right font-mono tabular-nums',
                    sticky &&
                        'sticky left-0 z-10 min-w-44 max-w-48 border-r border-rule bg-surface group-hover:bg-parchment group-data-[selected=true]:bg-parchment',
                    className,
                )}
                {...props}
            />
        );
    },
);
TableCell.displayName = 'TableCell';
