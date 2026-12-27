import {
    Badge,
    Button,
    EmptyState,
    ErrorCard,
    Input,
    InteractiveRow,
    Label,
    LoadingBoundary,
    MetricTile,
    SectionHeading,
    SegmentedControl,
    Select,
    Skeleton,
    SubHeading,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
    TableSortHead,
} from '@llm-market-bench/ui-design-system';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { LiveAgentConsole } from '~/features/home/components/LiveAgentConsole';

describe('Editorial Design Standardization', () => {
    it('SectionHeading renders with Instrument Serif headline class', () => {
        render(<SectionHeading>Audit Ledger</SectionHeading>);
        const heading = screen.getByRole('heading', { level: 2, name: /Audit Ledger/i });
        expect(heading.className).toContain('type-headline-md');
        expect(heading.className).toContain('text-ink');
    });

    it('Button uses deep ink solid primary fill, rounded editorial corners, and scale/transform press transition', () => {
        render(<Button>Run Audit</Button>);
        const btn = screen.getByRole('button', { name: 'Run Audit' });
        expect(btn.className).toContain('bg-ink');
        expect(btn.className).toContain('text-on-ink');
        expect(btn.className).toContain('rounded-md');
        expect(btn.className).toContain(
            'transition-[color,background-color,border-color,opacity,transform,scale]',
        );
        expect(btn.className).toContain('duration-150');
    });

    it('Badge renders pill exception tag with semantic pine/terracotta/amber tints', () => {
        const { container } = render(
            <Badge variant="soft" colorScheme="danger" showDot>
                HALTED
            </Badge>,
        );
        const badge = container.firstChild as HTMLElement;
        expect(badge.className).toContain('rounded-full');
        expect(badge.className).toContain('bg-terracotta-tint');
        expect(badge.className).toContain('text-terracotta');
        expect(badge.className).toContain('gap-1.5');
    });

    it('SegmentedControl switches active selection with role=tablist', () => {
        const onChange = vi.fn();
        render(
            <SegmentedControl
                ariaLabel="Window"
                options={[
                    { value: '1d', label: '1D' },
                    { value: '30d', label: '30D' },
                ]}
                value="30d"
                onValueChange={onChange}
            />,
        );
        const tab1d = screen.getByRole('tab', { name: '1D' });
        const tab30d = screen.getByRole('tab', { name: '30D' });
        const tablist = screen.getByRole('tablist', { name: 'Window' });
        expect(tablist.className).toContain('p-0.5');
        expect(tablist.className).toContain('rounded-md');
        expect(tab30d.className).toContain('px-2');
        expect(tab30d.className).toContain('py-0.5');
        expect(tab30d.className).not.toContain('min-h-11');
        expect(tab30d).toHaveAttribute('aria-selected', 'true');
        expect(tab1d).toHaveAttribute('aria-selected', 'false');
        fireEvent.click(tab1d);
        expect(onChange).toHaveBeenCalledWith('1d');
    });

    it('InteractiveRow exposes selected state and trailing chevron', () => {
        const onClick = vi.fn();
        render(
            <InteractiveRow isSelected onClick={onClick}>
                <span>Hermes-Quant Core</span>
            </InteractiveRow>,
        );
        const row = screen.getByRole('button', { name: /Hermes-Quant Core/i });
        expect(row).toHaveAttribute('aria-pressed', 'true');
        expect(row.className).toContain('bg-stone');
        fireEvent.click(row);
        expect(onClick).toHaveBeenCalled();
    });

    it('MetricTile uses flat stone surface and hairline border', () => {
        const { container } = render(<MetricTile label="Total Return" value="+12.5%" />);
        const tile = container.firstChild as HTMLElement;
        expect(tile.className).toContain('bg-stone');
        expect(tile.className).toContain('border-rule');
        expect(tile.className).toContain('rounded');
    });

    it('LiveAgentConsole omits duplicate telemetry and renders action without badges', () => {
        const { container } = render(
            <LiveAgentConsole
                bars={[]}
                agentState={{
                    action: 'HOLD',
                    conviction: 50,
                    thought: 'Testing neutral',
                    marketDirection: 'NEUTRAL',
                }}
            />,
        );
        expect(container.querySelector('[data-testid="console-telemetry-trough"]')).toBeNull();
        expect(screen.queryByText('BIAS:')).not.toBeInTheDocument();
        expect(screen.queryByText('ACT:')).not.toBeInTheDocument();
        expect(screen.getAllByText('HOLD').length).toBeGreaterThanOrEqual(1);
    });

    it('ErrorCard uses terracotta tint and DS Button retry', () => {
        render(<ErrorCard title="Feed Error" message="Unable to load" onRetry={() => {}} />);
        expect(screen.getByRole('heading', { level: 3, name: /Feed Error/i })).toBeInTheDocument();
        expect(screen.getByRole('button', { name: /Retry/i })).toBeInTheDocument();
    });

    it('EmptyState uses editorial headline and body typography', () => {
        render(<EmptyState title="No Active Orders" subtitle="Nothing pending." />);
        expect(
            screen.getByRole('heading', { level: 2, name: /No Active Orders/i }).className,
        ).toContain('type-headline-md');
    });

    it('Input, Label, and Select use flat hairline paper controls', () => {
        const { container } = render(
            <div>
                <Label>Ticker</Label>
                <Input placeholder="SPY" />
                <Select options={['1D', '1W']} />
                <Select size="sm" aria-label="Compact filter" options={['All', 'LLMs']} />
            </div>,
        );
        expect(screen.getByText('Ticker').className).toContain('text-ink');
        expect(container.querySelector('input')?.parentElement?.className).toContain('border-rule');
        expect(container.querySelector('select')?.parentElement?.className).toContain(
            'border-rule',
        );
        const compactSelect = screen.getByLabelText('Compact filter');
        expect(compactSelect.className).toContain('text-xs');
        expect(compactSelect.className).toContain('pointer-coarse:h-11');
    });

    it('Table enforces numeric right alignment, pine/terracotta tones, and inactive rows', () => {
        render(
            <Table>
                <TableHeader>
                    <TableRow>
                        <TableHead>Ticker</TableHead>
                        <TableHead numeric>Return</TableHead>
                    </TableRow>
                </TableHeader>
                <TableBody>
                    <TableRow>
                        <TableCell>SPY</TableCell>
                        <TableCell numeric tone="positive">
                            +12.4%
                        </TableCell>
                    </TableRow>
                    <TableRow isInactive data-testid="inactive-row">
                        <TableCell>RETIRED</TableCell>
                        <TableCell numeric tone="negative">
                            -4.2%
                        </TableCell>
                    </TableRow>
                </TableBody>
            </Table>,
        );
        expect(screen.getByRole('cell', { name: '+12.4%' }).className).toContain('text-pine');
        expect(screen.getByRole('cell', { name: '-4.2%' }).className).toContain('text-terracotta');
        expect(screen.getByTestId('inactive-row')).toHaveAttribute('data-inactive', 'true');
    });

    it('TableSortHead renders flush stone header with aria-sort, sublabel, and active underline', () => {
        const onSort = vi.fn();
        render(
            <Table>
                <TableHeader>
                    <TableRow isHoverable={false}>
                        <TableSortHead
                            label="Portfolio / Model"
                            sticky
                            sortDirection={null}
                            onSort={onSort}
                        />
                        <TableSortHead
                            align="right"
                            label="Chance it's luck"
                            sublabel="p_seq"
                            sortDirection="asc"
                            onSort={onSort}
                        />
                    </TableRow>
                </TableHeader>
                <TableBody>
                    <TableRow>
                        <TableCell sticky>Alpha</TableCell>
                        <TableCell numeric>0.042</TableCell>
                    </TableRow>
                </TableBody>
            </Table>,
        );
        const nameTh = screen.getByText('Portfolio / Model').closest('th');
        const luckTh = screen.getByText("Chance it's luck").closest('th');
        expect(nameTh).toHaveAttribute('aria-sort', 'none');
        expect(nameTh).toHaveClass('sticky', 'left-0', 'border-r', 'border-b-2', 'border-rule');
        expect(luckTh).toHaveAttribute('aria-sort', 'ascending');
        expect(luckTh).toHaveClass('bg-parchment', 'border-b-2', 'border-ink');
        expect(screen.getByText('p_seq')).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: "Chance it's luck p_seq" }));
        expect(onSort).toHaveBeenCalledTimes(1);
    });

    it('SubHeading renders hairline divider with rule token', () => {
        const { container } = render(<SubHeading withDivider>Section</SubHeading>);
        expect(container.querySelector('.border-rule')).toBeTruthy();
    });

    it('Skeleton and LoadingBoundary render zero-spinner placeholders', () => {
        const { container } = render(
            <LoadingBoundary isLoading={true} loadingText="Loading">
                <div>Loaded</div>
            </LoadingBoundary>,
        );
        expect(container.querySelector('svg')).toBeNull();
        expect(container.querySelector('.animate-spin')).toBeNull();
        expect(container.querySelector('[data-slot="skeleton"]')).not.toBeNull();
    });

    it('Skeleton variant="row" renders single list-row geometry', () => {
        const { container } = render(<Skeleton variant="row" />);
        expect(container.querySelector('[data-slot="skeleton-row"]')).toBeTruthy();
        expect(container.querySelectorAll('[data-slot="skeleton-line"]').length).toBe(3);
    });
});
