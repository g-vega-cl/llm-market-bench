import {
    createMemoryHistory,
    createRootRoute,
    createRoute,
    createRouter,
    Outlet,
    RouterProvider,
} from '@tanstack/react-router';
import { act, fireEvent, render as renderRaw, screen, waitFor } from '@testing-library/react';
import type * as React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { PortfolioComparisonSelector } from './PortfolioComparisonSelector';

async function render(ui: React.ReactNode, initialEntries: string[] = ['/']) {
    const history = createMemoryHistory({ initialEntries });

    const testRootRoute = createRootRoute({
        component: () => (
            <>
                <Outlet />
                {ui}
            </>
        ),
    });

    const detailRoute = createRoute({
        getParentRoute: () => testRootRoute,
        path: '/portfolios/$portfolioId',
        component: () => {
            const { portfolioId } = detailRoute.useParams();
            return <div data-testid="portfolio-detail-page">{String(portfolioId)}</div>;
        },
    });

    testRootRoute.addChildren([detailRoute]);

    const router = createRouter({ routeTree: testRootRoute, history });

    const renderResult = renderRaw(<RouterProvider router={router} />);

    // Flush the router's initial pending transition so the route tree is committed
    await act(async () => {
        // intentionally empty
    });

    return {
        ...renderResult,
        router,
        history,
    };
}

describe('PortfolioComparisonSelector', () => {
    const mockAvailable = [
        { portfolioId: 'p-1', ownerId: 'agent-alpha' },
        { portfolioId: 'p-2', ownerId: 'agent-beta' },
        { portfolioId: 'p-3', ownerId: 'agent-gamma' },
        { portfolioId: 'p-4', ownerId: 'agent-delta' },
        { portfolioId: 'p-5', ownerId: 'agent-epsilon' },
        { portfolioId: 'p-6', ownerId: 'agent-zeta' },
    ];

    const mockColors = {
        'p-1': '#0ea5e9',
        'p-2': '#10b981',
        'p-3': '#8b5cf6',
        'p-4': '#ec4899',
        'p-5': '#06b6d4',
        'p-6': '#f59e0b',
    };

    it('renders selected portfolios as chips with their remove buttons', async () => {
        const onRemove = vi.fn();
        const onAdd = vi.fn();

        await render(
            <PortfolioComparisonSelector
                availablePortfolios={mockAvailable}
                selectedIds={['p-1', 'p-2', 'p-3']}
                portfolioColors={mockColors}
                onAdd={onAdd}
                onRemove={onRemove}
            />,
        );

        expect(screen.getByText('agent alpha')).toBeInTheDocument();
        expect(screen.getByText('agent beta')).toBeInTheDocument();
        expect(screen.getByText('agent gamma')).toBeInTheDocument();
        expect(screen.getByText('3 / 5')).toBeInTheDocument();

        // Click remove on agent-alpha
        const removeButton = screen.getByRole('button', {
            name: /remove agent alpha from comparison/i,
        });
        fireEvent.click(removeButton);
        expect(onRemove).toHaveBeenCalledWith('p-1');
    });

    it('renders signed percentage values inside chips when provided', async () => {
        await render(
            <PortfolioComparisonSelector
                availablePortfolios={mockAvailable}
                selectedIds={['p-1', 'p-2']}
                portfolioColors={mockColors}
                values={{ 'p-1': 4.2, 'p-2': -1.5 }}
                onAdd={vi.fn()}
                onRemove={vi.fn()}
            />,
        );

        expect(screen.getByText('+4.20%')).toBeInTheDocument();
        expect(screen.getByText('-1.50%')).toBeInTheDocument();
    });

    it('allows user to select and add an unselected portfolio when count is less than 5', async () => {
        const onAdd = vi.fn();
        const onRemove = vi.fn();

        await render(
            <PortfolioComparisonSelector
                availablePortfolios={mockAvailable}
                selectedIds={['p-1', 'p-2']}
                portfolioColors={mockColors}
                onAdd={onAdd}
                onRemove={onRemove}
            />,
        );

        const select = screen.getByRole('combobox', {
            name: /add agent to comparison/i,
        });
        expect(select).not.toBeDisabled();

        fireEvent.change(select, { target: { value: 'p-3' } });
        expect(onAdd).toHaveBeenCalledWith('p-3');
    });

    it('disables the add selector when max limit of 5 is reached', async () => {
        const onAdd = vi.fn();
        const onRemove = vi.fn();

        await render(
            <PortfolioComparisonSelector
                availablePortfolios={mockAvailable}
                selectedIds={['p-1', 'p-2', 'p-3', 'p-4', 'p-5']}
                portfolioColors={mockColors}
                onAdd={onAdd}
                onRemove={onRemove}
            />,
        );

        expect(screen.getByText('5 / 5')).toBeInTheDocument();
        const select = screen.getByRole('combobox', {
            name: /add agent to comparison/i,
        });
        expect(select).toBeDisabled();
        expect(screen.getByText('+ Add Agent (Max 5)')).toBeInTheDocument();
    });

    it('supports showing fewer than 5 portfolios, including 0 portfolios', async () => {
        await render(
            <PortfolioComparisonSelector
                availablePortfolios={mockAvailable}
                selectedIds={[]}
                portfolioColors={mockColors}
                onAdd={vi.fn()}
                onRemove={vi.fn()}
            />,
        );

        expect(screen.getByText('0 / 5')).toBeInTheDocument();
        expect(screen.getByText(/no agents selected/i)).toBeInTheDocument();
    });

    it('calls onReset when Reset to Top 5 button is clicked', async () => {
        const onReset = vi.fn();

        await render(
            <PortfolioComparisonSelector
                availablePortfolios={mockAvailable}
                selectedIds={['p-1']}
                portfolioColors={mockColors}
                onAdd={vi.fn()}
                onRemove={vi.fn()}
                onReset={onReset}
            />,
        );

        const resetButton = screen.getByRole('button', { name: /reset to top 5/i });
        fireEvent.click(resetButton);
        expect(onReset).toHaveBeenCalledTimes(1);
    });

    it('renders all portfolio chips in an equal-sized CSS grid with ellipsis truncation and Voxel tokens (zero dark: classes)', async () => {
        const variedPortfolios = [
            { portfolioId: 'p-short', ownerId: 'ai' },
            {
                portfolioId: 'p-long',
                ownerId: 'sys-smid-quality-compounder-extremely-long-portfolio-name',
            },
            { portfolioId: 'p-3', ownerId: 'deepseek-flash' },
            { portfolioId: 'p-4', ownerId: 'claude-3-5-sonnet' },
            { portfolioId: 'p-5', ownerId: 'gemini-3-5-pro' },
        ];

        const { container } = await render(
            <PortfolioComparisonSelector
                availablePortfolios={variedPortfolios}
                selectedIds={['p-short', 'p-long', 'p-3', 'p-4', 'p-5']}
                portfolioColors={mockColors}
                values={{ 'p-short': 1.25, 'p-long': -12.34 }}
                onAdd={vi.fn()}
                onRemove={vi.fn()}
            />,
        );

        const chipsGrid = container.querySelector('[data-testid="portfolio-selector-grid"]');
        expect(chipsGrid).not.toBeNull();
        expect(chipsGrid?.className).toContain(
            'grid-cols-[repeat(auto-fit,minmax(min(100%,11rem),1fr))]',
        );
        expect(chipsGrid?.className).toContain('items-stretch');

        const chips = container.querySelectorAll('[data-testid="portfolio-selector-chip"]');
        expect(chips.length).toBe(5);
        for (const chip of chips) {
            expect(chip.className).toContain('w-full');
            expect(chip.className).toContain('min-w-0');
            expect(chip.className).toContain('h-9');
            const nameSpan = chip.querySelector('[data-testid="portfolio-chip-name"]');
            expect(nameSpan).not.toBeNull();
            expect(nameSpan?.className).toContain('truncate');
            expect(nameSpan?.className).toContain('min-w-0');
            expect(nameSpan?.className).toContain('flex-1');
        }

        expect(container.innerHTML).not.toContain('dark:');
    });

    it('wraps each performer chip in a link to its portfolio page', async () => {
        await render(
            <PortfolioComparisonSelector
                availablePortfolios={mockAvailable}
                selectedIds={['p-1', 'p-2']}
                portfolioColors={mockColors}
                onAdd={vi.fn()}
                onRemove={vi.fn()}
            />,
        );

        const chips = screen.getAllByTestId('portfolio-selector-chip');
        expect(chips).toHaveLength(2);

        expect(chips[0].closest('a')?.getAttribute('href')).toBe('/portfolios/p-1');
        expect(chips[1].closest('a')?.getAttribute('href')).toBe('/portfolios/p-2');
    });

    it('navigates to the portfolio page when a performer chip is pressed', async () => {
        const { router } = await render(
            <PortfolioComparisonSelector
                availablePortfolios={mockAvailable}
                selectedIds={['p-1']}
                portfolioColors={mockColors}
                onAdd={vi.fn()}
                onRemove={vi.fn()}
            />,
        );

        expect(screen.queryByTestId('portfolio-detail-page')).toBeNull();

        fireEvent.click(screen.getByText('agent alpha'));
        await waitFor(() => expect(router.latestLocation.pathname).toBe('/portfolios/p-1'));
        expect(screen.getByTestId('portfolio-detail-page')).toHaveTextContent('p-1');
    });

    it('removes the performer from comparison when its X button is pressed, without navigating', async () => {
        const onRemove = vi.fn();
        const { router } = await render(
            <PortfolioComparisonSelector
                availablePortfolios={mockAvailable}
                selectedIds={['p-1']}
                portfolioColors={mockColors}
                onAdd={vi.fn()}
                onRemove={onRemove}
            />,
        );

        const removeButton = screen.getByRole('button', {
            name: /remove agent alpha from comparison/i,
        });
        fireEvent.click(removeButton);

        expect(onRemove).toHaveBeenCalledWith('p-1');
        expect(screen.queryByTestId('portfolio-detail-page')).toBeNull();
        await waitFor(() => expect(router.latestLocation.pathname).toBe('/'));
    });
});
