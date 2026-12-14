import {
    Badge,
    Button,
    EmptyState,
    ErrorCard,
    HeroBackground,
    Input,
    Label,
    LoadingBoundary,
    MetricTile,
    resolveAtmospherePhase,
    SceneStage,
    SectionHeading,
    Select,
    Skeleton,
    SubHeading,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@llm-market-bench/ui-design-system';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ScoreCalculation } from '~/features/autoresearch/components/ScoreCalculation';
import { AutoresearchMilestoneCards } from '~/features/daily-predictions/components/AutoresearchMilestoneCards';
import { DailyMetricsOverview } from '~/features/daily-predictions/components/DailyMetricsOverview';
import { DailyScoreBreakdown } from '~/features/daily-predictions/components/DailyScoreBreakdown';
import { HeroPredictionCard } from '~/features/daily-predictions/components/HeroPredictionCard';
import { DailyPredictionsBacktestPage } from '~/features/daily-predictions/pages/DailyPredictionsBacktestPage';
import { LiveAgentConsole } from '~/features/home/components/LiveAgentConsole';
import { HomePage, type HomePageData } from '~/features/home/pages/HomePage';
import { LeaderboardCards } from '~/features/leaderboard/components/LeaderboardCards';
import { LabDirectoryView } from '~/routes/lab';

vi.mock('@tanstack/react-router', async () => {
    const actual = await vi.importActual('@tanstack/react-router');
    return {
        ...actual,
        Link: ({
            to,
            params,
            children,
            className,
        }: {
            to: string;
            params?: Record<string, string>;
            children: React.ReactNode;
            className?: string;
        }) => {
            const href = params?.portfolioId ? to.replace('$portfolioId', params.portfolioId) : to;
            return (
                <a href={href} className={className}>
                    {children}
                </a>
            );
        },
    };
});

describe('Design Standardization: Typography & Box Sizing', () => {
    describe('Typography Standardization (Strict 3 Combinations)', () => {
        it('SectionHeading renders with Tier 1 typography (text-sm font-bold)', () => {
            render(<SectionHeading>Test Heading</SectionHeading>);
            const heading = screen.getByRole('heading', { level: 2, name: /Test Heading/i });
            expect(heading.className).toContain('text-lg');
            expect(heading.className).toContain('font-bold');
            expect(heading.className).not.toContain('text-2xl');
            expect(heading.className).not.toContain('font-black');
        });

        it('Button renders with Tier 2 typography (text-sm font-bold)', () => {
            render(<Button>Click Me</Button>);
            const btn = screen.getByRole('button', { name: 'Click Me' });
            expect(btn.className).toContain('text-sm');
            expect(btn.className).toContain('font-bold');
        });

        it('SubHeading renders with Tier 2 typography (text-sm font-bold)', () => {
            render(<SubHeading>Sub Title</SubHeading>);
            const sub = screen.getByText('Sub Title');
            expect(sub.className).toContain('text-sm');
            expect(sub.className).toContain('font-bold');
            expect(sub.className).not.toContain('text-xl');
        });

        it('Badge renders without arbitrary text-[9px] or text-[10px] escapes', () => {
            render(<Badge size="xs">Tag</Badge>);
            const badge = screen.getByText('Tag');
            expect(badge.className).not.toContain('text-[9px]');
            expect(badge.className).not.toContain('text-[10px]');
            expect(badge.className).toContain('text-sm');
            expect(badge.className).toContain('font-bold');
        });

        it('Badge solid accent enforces high-contrast text and container gap without manual child margins', () => {
            const { container } = render(
                <Badge variant="solid" colorScheme="accent" showDot>
                    NEUTRAL
                </Badge>,
            );
            const badge = container.firstChild as HTMLElement;
            // High contrast check: must use dark Tatami/Trough text, never white
            expect(badge.className).toContain('text-voxel-trough');
            expect(badge.className).not.toContain('text-white');
            // Gap check: must use container gap, no manual margin on dot
            expect(badge.className).toContain('gap-1.5');
            const dot = badge.querySelector('span');
            if (dot) {
                expect(dot.className).not.toContain('mr-1.5');
            }
        });

        it('MetricTile conforms to sharp voxel-trough voxel styling and eliminates rounded-xl and text-[9px]', () => {
            const { container } = render(<MetricTile label="Total Return" value="+12.5%" />);
            const tile = container.firstChild as HTMLElement;
            expect(tile.className).toContain('voxel-trough');
            expect(tile.className).toContain('rounded-none');
            expect(tile.className).not.toContain('rounded-xl');
            expect(tile.className).not.toContain('text-[9px]');

            const label = screen.getByText('Total Return');
            expect(label.className).toContain('text-xs');
            expect(label.className).toContain('font-normal');

            const val = screen.getByText('+12.5%');
            expect(val.className).toContain('text-sm');
            expect(val.className).toContain('font-bold');
            expect(val.className).not.toContain('text-lg');
            expect(val.className).not.toContain('font-black');
        });
        it('LiveAgentConsole renders NEUTRAL market direction within recessed voxel-trough telemetry without badges', () => {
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
            const trough = container.querySelector(
                '[data-testid="console-telemetry-trough"]',
            ) as HTMLElement;
            expect(trough).toBeDefined();
            expect(trough.className).toContain('voxel-trough');
            expect(screen.getByText('NEUTRAL')).toBeInTheDocument();
            expect(screen.getByText('HOLD')).toBeInTheDocument();
            expect(trough.querySelectorAll('.voxel-badge').length).toBe(0);
        });

        it('ErrorCard conforms to voxel geometry rounded-none and Tier 2/3 typography', () => {
            const { container } = render(
                <ErrorCard
                    title="Feed Error"
                    message="Unable to load market feeds"
                    onRetry={() => {}}
                />,
            );
            const card = container.firstChild as HTMLElement;
            expect(card.className).toContain('rounded-none');
            expect(card.className).not.toContain('rounded-xl');

            const title = screen.getByRole('heading', { level: 3, name: /Feed Error/i });
            expect(title.className).toContain('text-sm');
            expect(title.className).toContain('font-bold');

            const msg = screen.getByText('Unable to load market feeds');
            expect(msg.className).toContain('text-xs');
            expect(msg.className).toContain('font-normal');
            expect(msg.className).not.toContain('text-sm');

            const btn = screen.getByRole('button', { name: /Retry/i });
            expect(btn.className).toContain('text-sm');
            expect(btn.className).toContain('font-bold');
            expect(btn.className).not.toContain('rounded-lg');
        });

        it('EmptyState conforms to Tier 1 title, Tier 3 subtitle, and gap-only flow without text-6xl or mb-*', () => {
            const { container } = render(
                <EmptyState
                    emoji="📊"
                    title="No Active Orders"
                    subtitle="There are no pending market executions in this window."
                />,
            );
            const title = screen.getByRole('heading', { level: 2, name: /No Active Orders/i });
            expect(title.className).toContain('text-lg');
            expect(title.className).toContain('font-bold');
            expect(title.className).not.toContain('text-2xl');
            expect(title.className).not.toContain('text-3xl');
            expect(title.className).not.toContain('font-black');
            expect(title.className).not.toMatch(/\bmb-[0-9]+/);

            const subtitle = screen.getByText(
                'There are no pending market executions in this window.',
            );
            expect(subtitle.className).toContain('text-xs');
            expect(subtitle.className).toContain('font-normal');
            expect(subtitle.className).not.toContain('text-base');
            expect(subtitle.className).not.toMatch(/\bmb-[0-9]+/);

            expect(container.innerHTML).not.toContain('text-6xl');
            expect(container.innerHTML).not.toContain('text-7xl');
        });

        it('Input and Select use rounded-none and Label uses Tier 2 text-sm font-bold', () => {
            const { container } = render(
                <div>
                    <Label>Ticker Symbol</Label>
                    <Input placeholder="SPY" />
                    <Select options={['1D', '1W']} />
                </div>,
            );
            const label = screen.getByText('Ticker Symbol');
            expect(label.className).toContain('text-sm');
            expect(label.className).toContain('font-bold');
            expect(label.className).not.toContain('font-semibold');

            const inputWrapper = container.querySelector('input')?.parentElement;
            expect(inputWrapper?.className).toContain('rounded-none');
            expect(inputWrapper?.className).not.toContain('rounded-xl');

            const selectWrapper = container.querySelector('select')?.parentElement;
            expect(selectWrapper?.className).toContain('rounded-none');
            expect(selectWrapper?.className).not.toContain('rounded-xl');
        });

        it('Table primitives enforce data-driven numeric right-alignment and muted inactive row states', () => {
            render(
                <Table>
                    <TableHeader>
                        <TableRow>
                            <TableHead>Ticker</TableHead>
                            <TableHead numeric>Return</TableHead>
                            <TableHead align="right">Drawdown</TableHead>
                        </TableRow>
                    </TableHeader>
                    <TableBody>
                        <TableRow>
                            <TableCell>SPY</TableCell>
                            <TableCell numeric>+12.4%</TableCell>
                            <TableCell align="right">-3.1%</TableCell>
                        </TableRow>
                        <TableRow isInactive data-testid="inactive-row">
                            <TableCell>DEPRECATED_MODEL</TableCell>
                            <TableCell numeric>0.0%</TableCell>
                            <TableCell align="right">0.0%</TableCell>
                        </TableRow>
                    </TableBody>
                </Table>,
            );

            // Numeric headers right-aligned
            const returnHead = screen.getByRole('columnheader', { name: 'Return' });
            expect(returnHead.className).toContain('text-right');

            const drawdownHead = screen.getByRole('columnheader', { name: 'Drawdown' });
            expect(drawdownHead.className).toContain('text-right');

            // Numeric cells right-aligned and tabular
            const returnCell = screen.getByRole('cell', { name: '+12.4%' });
            expect(returnCell.className).toContain('text-right');
            expect(returnCell.className).toContain('font-mono');
            expect(returnCell.className).toContain('tabular-nums');

            const drawdownCell = screen.getByRole('cell', { name: '-3.1%' });
            expect(drawdownCell.className).toContain('text-right');
            expect(drawdownCell.className).toContain('font-mono');
            expect(drawdownCell.className).toContain('tabular-nums');

            // Inactive row muted and non-hoverable
            const inactiveRow = screen.getByTestId('inactive-row');
            expect(inactiveRow).toHaveAttribute('data-inactive', 'true');
            expect(inactiveRow.className).toContain('opacity-60');
            expect(inactiveRow.className).toContain('text-voxel-muted');
            expect(inactiveRow.className).toContain('bg-voxel-trough/30');
            expect(inactiveRow.className).not.toContain('hover:bg-zinc-50/50');
        });
    });

    describe('Box Sizing & Layout Standardization (Equal Grids & Gap-Only Flow)', () => {
        it('HomePage dashboard container enforces equal-height stretched columns and container gap flow', () => {
            const mockData: HomePageData = {
                portfolios: [],
                benchmark: { todayPct: 0.5, weekPct: 1.2 },
            };
            const { container } = render(<HomePage data={mockData} />);
            const dashboard = screen.getByTestId('dashboard');
            expect(dashboard.className).toContain('items-stretch');
            expect(dashboard.className).not.toContain('items-start');

            // Header does not use manual bottom margin, PageLayout owns spacing via gap
            const header = container.querySelector('header');
            expect(header).not.toBeNull();
            expect(header?.className).not.toMatch(/\bmb-[0-9]+/);
        });

        it('LeaderboardCards keeps the three card numbers and leaves idle rows unranked', () => {
            const row = (over: Record<string, unknown>) => ({
                model_name: 'sys-test',
                entity_type: 'system',
                total_equity: 10000,
                return_pct: 0,
                realized_pnl: 0,
                win_rate: 50,
                total_trades: 0,
                average_confidence: null,
                conviction_score: null,
                api_success_rate: 100,
                trading_activity_rate: 0,
                trading_performance_score: 0,
                reasoning_quality_score: null,
                consistency_score: 50,
                up_days: 0,
                active_days: 0,
                composite_score: 0,
                ...over,
            });
            const { container } = render(
                <LeaderboardCards
                    category="all"
                    counts={{ all: 2, llm: 0, system: 2 }}
                    rows={
                        [
                            row({
                                model_name: 'sys-active',
                                portfolio_id: 'p-active',
                                rank: 1,
                                is_active: true,
                                return_pct: 4.03,
                                win_rate: 50,
                                realized_pnl: 0,
                            }),
                            row({
                                model_name: 'sys-idle',
                                portfolio_id: 'p-idle',
                                rank: undefined,
                                is_active: false,
                            }),
                        ] as never
                    }
                    plottedIds={[]}
                    benchmarkTicker="SPY"
                    benchmarkReturnPct={-6.18}
                    currentPage={1}
                    pageSize={10}
                    totalCount={2}
                    sortField="return_pct"
                    sortOrder="desc"
                    onCategoryChange={() => undefined}
                    onSortChange={() => undefined}
                    onPageChange={() => undefined}
                    onTogglePlot={() => undefined}
                />,
            );
            expect(container.textContent).toContain('#1');
            expect(container.textContent).toContain('No trades this window');
            expect(container.textContent).toContain('Realized');
            expect(container.textContent).toContain('vs SPY');
            expect(container.textContent).not.toContain('Win Rate');
            expect(container.textContent).not.toContain('Up Days');
            expect(container.innerHTML).not.toMatch(/min-h-\[/);
        });

        it('DailyMetricsOverview enforces equal-sized items-stretch grid without text-2xl', () => {
            const { container } = render(
                <DailyMetricsOverview
                    accuracyPct="65.4"
                    intradayHitPct="42.0"
                    correctCount={17}
                    totalEvaluated={26}
                    convictionScore="61.4"
                    totalPredictions={50}
                    activePromptTag="variant-v2-active"
                />,
            );
            const grid = container.firstChild as HTMLElement;
            expect(grid.className).toContain('items-stretch');
            expect(grid.className).toContain('grid');
            expect(container.innerHTML).not.toContain('text-2xl');
        });

        it('LabDirectoryView enforces equal-sized category block grid and intrinsic fluid tracks', () => {
            const { container } = render(<LabDirectoryView />);
            const categoryGrid = screen.getByTestId('lab-category-grid');
            expect(categoryGrid.className).toContain('grid');
            expect(categoryGrid.className).toContain('items-stretch');
            expect(categoryGrid.className).not.toContain('items-start');
            expect(categoryGrid.className).toContain('minmax(min(100%,20rem),1fr)');

            // Header does not use manual bottom margin, PageLayout owns spacing via gap
            const header = container.querySelector('header');
            expect(header).not.toBeNull();
            expect(header?.className).not.toMatch(/\bmb-[0-9]+/);
        });

        it('HeroPredictionCard conforms to rounded-none and strict 3-tier typography without text-4xl or mb-*', () => {
            const mockPrediction = {
                id: 'pred-1',
                target_date: '2026-11-03',
                ticker: 'SPY',
                predicted_direction: 'UP' as const,
                confidence: 85,
                expected_return_pct: 1.5,
                rationale: 'Strong momentum and earnings surprises.',
                catalysts: ['FOMC', 'CPI'],
                status: 'pending' as const,
                created_at: '2026-11-03T08:00:00Z',
            };
            const { container } = render(
                <HeroPredictionCard
                    prediction={
                        mockPrediction as unknown as Parameters<
                            typeof HeroPredictionCard
                        >[0]['prediction']
                    }
                />,
            );
            expect(container.innerHTML).not.toContain('text-4xl');
            expect(container.innerHTML).not.toContain('font-black');
            expect(container.innerHTML).not.toContain('rounded-2xl');
            expect(container.innerHTML).not.toMatch(/\bmb-[0-9]+/);
        });

        it('ScoreCalculation conforms to sharp voxel geometry and 3-tier typography without text-3xl', () => {
            const { container } = render(<ScoreCalculation />);
            expect(container.innerHTML).not.toContain('text-3xl');
            expect(container.innerHTML).not.toContain('text-2xl');
            expect(container.innerHTML).not.toContain('rounded-2xl');
            const formulaBlock = container.querySelector('.font-mono');
            expect(formulaBlock?.className).toContain('text-sm');
            expect(formulaBlock?.className).toContain('font-bold');
        });

        it('DailyScoreBreakdown eliminates inline style layout and colors in favor of CSS Grid/Flex and Voxel tokens', () => {
            const mockExp = {
                id: 'exp-1',
                variant_tag: 'test-v1',
                status: 'evaluated' as const,
                prompt_name: 'test-prompt',
                prompt_content: 'test content',
                track_id: 'track_default',
                experiment_type: 'incremental',
                is_backtest: false,
                created_at: '2026-11-01T00:00:00Z',
                week_start: '2026-11-01',
                week_end: '2026-11-07',
                change_description: 'test',
                parent_tag: null,
                research_output: null,
                metrics: {
                    score: 1.42,
                    close_accuracy_pct: 65.4,
                    intraday_hit_pct: 42.0,
                    magnitude_capture_pct: 80.0,
                    mean_brier: 0.185,
                    predictions_evaluated: 10,
                    correct_count: 7,
                    intraday_hit_count: 4,
                },
            };
            const { container } = render(
                <DailyScoreBreakdown
                    experiment={
                        mockExp as unknown as Parameters<
                            typeof DailyScoreBreakdown
                        >[0]['experiment']
                    }
                />,
            );
            // Must not use inline layout style objects or hardcoded hex styling
            expect(container.innerHTML).not.toContain('grid-template-columns');
            expect(container.innerHTML).not.toContain('background: rgb(255, 255, 255)');
            expect(container.innerHTML).not.toContain('border-radius: 10px');
            expect(container.innerHTML).not.toContain('border-radius: 8px');
            // Must use Voxel classes and CSS Grid
            expect(container.querySelector('.voxel-card, .voxel-trough')).not.toBeNull();
            expect(container.innerHTML).not.toContain('text-3xl');
        });

        it('DailyPredictionsBacktestPage eliminates inline styles in favor of design system primitives', () => {
            const { container } = render(
                <DailyPredictionsBacktestPage initialPredictions={[]} experiments={[]} />,
            );
            expect(container.innerHTML).not.toContain('border-bottom: 1px solid');
            expect(container.innerHTML).not.toContain('padding: 12px 8px');
            expect(container.innerHTML).not.toContain('background: rgb(248, 250, 252)');
            expect(container.innerHTML).not.toContain('font-size: 28px');
        });

        it('AutoresearchMilestoneCards eliminates inline color styles in favor of semantic token classes', () => {
            const { container } = render(
                <AutoresearchMilestoneCards experiments={[]} predictions={[]} />,
            );
            expect(container.innerHTML).not.toMatch(/style="[^"]*color:\s*[^;"]+[^"]*"/);
        });
    });

    describe('Voxel Skeleton & Zero-Spinner Loading States', () => {
        it('Skeleton renders sharp rounded-none Voxel trough blocks with reduced-motion pulse and aria-hidden', () => {
            const { container } = render(<Skeleton variant="card" lines={3} />);
            const root = container.firstChild as HTMLElement;
            expect(root).toBeTruthy();
            expect(root.getAttribute('aria-hidden')).toBe('true');
            expect(root.className).toContain('rounded-none');
            expect(root.className).toContain('voxel-trough');
            const bars = root.querySelectorAll('[data-slot="skeleton-line"]');
            expect(bars.length).toBe(3);
            expect((bars[0] as HTMLElement).className).toContain('motion-reduce:animate-none');
        });

        it('LoadingBoundary renders layout-preserving Voxel Skeleton fallback without any spinner SVG', () => {
            const { container } = render(
                <LoadingBoundary isLoading={true} loadingText="Loading feed">
                    <div>Loaded</div>
                </LoadingBoundary>,
            );
            const region = container.firstChild as HTMLElement;
            expect(region.getAttribute('aria-busy')).toBe('true');
            expect(container.querySelector('svg')).toBeNull();
            expect(container.querySelector('.animate-spin')).toBeNull();
            expect(container.querySelector('[data-slot="skeleton"]')).not.toBeNull();
        });

        it('LoadingBoundary supports custom layout-matched skeleton fallback', () => {
            render(
                <LoadingBoundary
                    isLoading={true}
                    fallback={<Skeleton data-testid="custom-feed-skeleton" variant="card" />}
                >
                    <div>Loaded</div>
                </LoadingBoundary>,
            );
            expect(screen.getByTestId('custom-feed-skeleton')).toBeInTheDocument();
        });

        it('Button[isLoading] renders Voxel pixel indicator and aria-busy without animate-spin SVG', () => {
            const { container } = render(<Button isLoading>Submitting</Button>);
            const btn = screen.getByRole('button', { name: /Submitting/i });
            expect(btn).toBeDisabled();
            expect(btn.getAttribute('aria-busy')).toBe('true');
            expect(container.querySelector('svg')).toBeNull();
            expect(container.querySelector('.animate-spin')).toBeNull();
            const indicator = container.querySelector('[data-slot="button-pending-dot"]');
            expect(indicator).not.toBeNull();
            expect((indicator as HTMLElement).className).toContain('animate-pulse');
        });
    });

    describe('Living Scene Backdrops & Atmosphere Foundations', () => {
        it('SceneStage enforces clipped Voxel containment, aria-hidden backdrop, and opaque scrim without blur', () => {
            const { container } = render(
                <SceneStage
                    variant="hero"
                    atmosphere="dusk"
                    motionRole="reactive"
                    scrim="panel"
                    backdrop={<div data-testid="living-backdrop" />}
                >
                    <span>Primary CTA</span>
                </SceneStage>,
            );
            const stage = container.querySelector('[data-slot="scene-stage"]') as HTMLElement;
            expect(stage.className).toContain('overflow-hidden');
            expect(stage.className).toContain('rounded-none');
            expect(stage.className).toContain('scene-atmosphere-dusk');
            expect(stage.getAttribute('data-motion-role')).toBe('reactive');

            const backdrop = container.querySelector('[data-slot="scene-backdrop"]') as HTMLElement;
            expect(backdrop.getAttribute('aria-hidden')).toBe('true');
            expect(backdrop.className).toContain('pointer-events-none');

            const scrim = container.querySelector('[data-slot="scene-scrim"]') as HTMLElement;
            expect(scrim.className).toContain('scene-scrim');
            expect(scrim.className).toContain('voxel-card');
            expect(scrim.className).not.toContain('backdrop-blur');
        });

        it('HeroBackground uses sharp Voxel geometry with zero rounded blur orbs, viewport breakpoints, or inline styles', () => {
            const { container } = render(
                <HeroBackground gradient="electric">
                    <div>Hero Content</div>
                </HeroBackground>,
            );
            const html = container.innerHTML;
            expect(html).not.toContain('rounded-full');
            expect(html).not.toContain('blur-3xl');
            expect(html).not.toContain('md:px-12');
            expect(html).not.toContain('md:py-24');
            expect(html).not.toContain('style="');
            expect(html).not.toContain('electric-blue');
            expect(html).not.toContain('neon-green');
            expect(html).not.toContain('cyber-yellow');
            expect(html).not.toContain('deep-purple');
            expect(container.querySelector('.voxel-dot-matrix')).not.toBeNull();
        });

        it('resolveAtmospherePhase maps US market session timestamps deterministically', () => {
            expect(resolveAtmospherePhase(new Date('2026-01-15T14:30:00Z'))).toBe('daylight');
            expect(resolveAtmospherePhase(new Date('2026-01-15T21:00:00Z'))).toBe('dusk');
        });
    });
});
