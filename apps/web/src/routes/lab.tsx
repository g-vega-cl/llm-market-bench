import { Card, PageLayout, SectionHeading } from '@llm-market-bench/ui-design-system';
import { createFileRoute, Link } from '@tanstack/react-router';
import { seo } from '~/lib/seo';

export interface LabLinkItem {
    to: string;
    label: string;
    description: string;
}

export interface LabCategory {
    id: string;
    title: string;
    subtitle: string;
    items: LabLinkItem[];
}

export const LAB_CATEGORIES: LabCategory[] = [
    {
        id: 'research-engines',
        title: 'Research & Prediction Engines',
        subtitle: 'Autonomous prompt evolution, backtest harnesses, and sector forecasting',
        items: [
            {
                to: '/autoresearch',
                label: 'Auto-Research',
                description:
                    'Double-ratchet tournament loop where LLMs mutate and test trading prompts.',
            },
            {
                to: '/daily-predictions',
                label: 'Daily Predictor',
                description: 'Next-session S&P 500 directional forecasts and calibration scoring.',
            },
            {
                to: '/ai-predictions',
                label: 'AI Sector Predictions',
                description:
                    'Multi-horizon conviction calls on semiconductor and AI infrastructure tickers.',
            },
            {
                to: '/autoresearch-backtest',
                label: 'Backtests',
                description:
                    'Historical replay telemetry for prompt blocks and tournament generations.',
            },
            {
                to: '/daily-predictions-backtest',
                label: 'Daily Backtest',
                description: 'Walk-forward validation of daily market direction predictors.',
            },
            {
                to: '/renko',
                label: 'LIN Renko Agent',
                description: 'Brick-based momentum and noise-filtered price action sandbox.',
            },
        ],
    },
    {
        id: 'cognition-telemetry',
        title: 'Cognition & Market Telemetry',
        subtitle: 'Episodic memory banks, decision traces, concept graphs, and dispatches',
        items: [
            {
                to: '/memories',
                label: 'Memories',
                description:
                    'Episodic lessons, macro events, and post-trade reflections stored by agents.',
            },
            {
                to: '/reasoning',
                label: 'Reasoning',
                description:
                    'Step-by-step tool calls and chain-of-thought logs from pre-market sessions.',
            },
            {
                to: '/concepts',
                label: 'Concepts',
                description:
                    'Semantic cluster map of macro themes and recurring market narratives.',
            },
            {
                to: '/cause-and-effect',
                label: 'Cause & Effect',
                description:
                    'Causal attribution chains linking macro catalysts to portfolio trades.',
            },
            {
                to: '/generated-newsletters',
                label: 'Newsletters',
                description:
                    'Synthesized daily market dispatches and morning intelligence briefings.',
            },
            {
                to: '/companies',
                label: 'Companies',
                description:
                    'Institutional deep-dive research dossiers and verdicts on stocks and sectors.',
            },
            {
                to: '/chat',
                label: 'AI Chat Gateway',
                description:
                    'Interactive terminal for querying agent memories and live portfolio state.',
            },
        ],
    },
    {
        id: 'audits-archives',
        title: 'Audits, Benchmarks & Retired Archives',
        subtitle: 'Execution verification, regime barometers, methodology, and retired models',
        items: [
            {
                to: '/live-trader',
                label: 'Live Trader',
                description:
                    '24/7 autonomous SPY tape, active agent portfolios, and the S&P 500 benchmark.',
            },
            {
                to: '/',
                label: 'Audited Strategies',
                description:
                    'Live LLM and systematic portfolios ranked on return, win rate, and realized P&L against SPY.',
            },
            {
                to: '/market-overview',
                label: 'Market Overview',
                description:
                    'Cross-asset macro indicators, sector breadth, and volatility telemetry.',
            },
            {
                to: '/barometer-audit',
                label: 'Barometer Audit',
                description: 'Historical S&P 500 regime classification and breadth audit trail.',
            },
            {
                to: '/audits',
                label: 'Audits',
                description:
                    'System integrity checks, execution slippage logs, and pipeline health.',
            },
            {
                to: '/how-it-works',
                label: 'How it Works',
                description:
                    'Architectural overview of the autonomous benchmark and capital rules.',
            },
            {
                to: '/retired-agents',
                label: 'Retired Agents',
                description: 'Archive of frozen portfolios from agents no longer trading.',
            },
        ],
    },
];

export const Route = createFileRoute('/lab')({
    head: () => ({
        meta: [
            ...seo({
                title: 'Lab Directory | Benchify',
                description:
                    'Index of experimental research modules, telemetry views, audits, and retired agent portfolios.',
            }),
        ],
    }),
    component: LabRouteComponent,
});

function LabRouteComponent() {
    return <LabDirectoryView />;
}

export function LabDirectoryView() {
    return (
        <div className="min-h-screen bg-ground text-ink">
            <PageLayout maxWidth="xl" className="flex flex-col gap-8">
                <header className="flex flex-col gap-3">
                    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-rule pb-2 font-mono text-xs text-muted tabular-nums">
                        <span>benchify.dev · Lab Index</span>
                        <span>3 Sections · 20 Modules</span>
                    </div>
                    <div className="flex flex-col gap-2 border-b-2 border-ink pb-4">
                        <h1 className="type-display text-ink">Lab & Experimental Directory</h1>
                        <p className="type-body-sm text-muted max-w-2xl">
                            Direct access to research modules, telemetry inspectors, audits, and
                            archived models alongside the core benchmark.
                        </p>
                    </div>
                </header>

                <div
                    data-testid="lab-category-grid"
                    className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,20rem),1fr))] gap-6 items-stretch"
                >
                    {LAB_CATEGORIES.map((category) => (
                        <Card
                            key={category.id}
                            padding="none"
                            className="h-full min-w-0 flex flex-col overflow-hidden"
                        >
                            <div className="bg-stone border-b border-rule px-5 py-4 flex flex-col gap-1">
                                <SectionHeading>{category.title}</SectionHeading>
                                <p className="type-body-sm text-muted">{category.subtitle}</p>
                            </div>

                            <div className="flex flex-col divide-y divide-rule flex-1">
                                {category.items.map((item) => (
                                    <Link
                                        key={item.to}
                                        to={item.to}
                                        className="flex items-start justify-between gap-3 px-5 py-3.5 bg-surface hover:bg-parchment transition-colors duration-100 group"
                                    >
                                        <div className="flex flex-col gap-0.5 min-w-0">
                                            <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                                                <span className="text-sm font-semibold text-ink group-hover:underline">
                                                    {item.label}
                                                </span>
                                                <span className="font-mono text-xs text-muted">
                                                    {item.to}
                                                </span>
                                            </div>
                                            <p className="type-body-sm text-muted">
                                                {item.description}
                                            </p>
                                        </div>
                                        <span
                                            aria-hidden="true"
                                            className="font-mono text-xs text-muted shrink-0 pt-0.5"
                                        >
                                            ›
                                        </span>
                                    </Link>
                                ))}
                            </div>
                        </Card>
                    ))}
                </div>
            </PageLayout>
        </div>
    );
}
