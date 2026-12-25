import { createFileRoute, Link } from '@tanstack/react-router';
import { InlineMarkdown } from '~/components/ui/MarkdownContent';
import _howItWorksData from '~/config/how-it-works.json';
import { MODELS } from '~/config/models';

interface HowItWorksItem {
    phase: number;
    icon: string;
    title: string;
    description: string;
    badge?: string;
    bullets?: string[];
    tags?: string[];
}

const howItWorksData = _howItWorksData as HowItWorksItem[];

import { ThoughtProcessFlow } from '../components/ThoughtProcessFlow';

export const Route = createFileRoute('/how-it-works')({
    component: HowItWorks,
});

const PHASE_THEMES: Record<
    number,
    {
        border: string;
        text: string;
        hoverBorder: string;
        textMuted: string;
        bgBadge: string;
        textBadge: string;
        borderBadge: string;
    }
> = {
    1: {
        border: 'border-info',
        text: 'text-info',
        hoverBorder: 'hover:border-blue-500/50',
        textMuted: 'text-info',
        bgBadge: 'bg-info-tint',
        textBadge: 'text-info',
        borderBadge: 'border-info/30',
    },
    2: {
        border: 'border-indigo-500',
        text: 'text-info',
        hoverBorder: 'hover:border-indigo-500/50',
        textMuted: 'text-info',
        bgBadge: 'bg-indigo-500/20',
        textBadge: 'text-info',
        borderBadge: 'border-indigo-500/30',
    },
    3: {
        border: 'border-rule',
        text: 'text-ink',
        hoverBorder: 'hover:border-ink/40',
        textMuted: 'text-muted',
        bgBadge: 'bg-stone',
        textBadge: 'text-muted',
        borderBadge: 'border-rule',
    },
    4: {
        border: 'border-info',
        text: 'text-info',
        hoverBorder: 'hover:border-info/50',
        textMuted: 'text-info',
        bgBadge: 'bg-info-tint',
        textBadge: 'text-info',
        borderBadge: 'border-info/30',
    },
    5: {
        border: 'border-amber',
        text: 'text-amber',
        hoverBorder: 'hover:border-amber-500/50',
        textMuted: 'text-amber',
        bgBadge: 'bg-amber-tint',
        textBadge: 'text-amber',
        borderBadge: 'border-amber/30',
    },
    6: {
        border: 'border-pine',
        text: 'text-pine',
        hoverBorder: 'hover:border-emerald-500/50',
        textMuted: 'text-pine',
        bgBadge: 'bg-pine-tint',
        textBadge: 'text-pine',
        borderBadge: 'border-pine/30',
    },
    7: {
        border: 'border-terracotta',
        text: 'text-terracotta',
        hoverBorder: 'hover:border-terracotta/50',
        textMuted: 'text-terracotta',
        bgBadge: 'bg-terracotta-tint',
        textBadge: 'text-terracotta',
        borderBadge: 'border-terracotta/30',
    },
};

const BOLD_BULLET_HEADINGS = [
    'Layer 1',
    'Layer 2',
    'Layer 3',
    'Layer 4',
    'Hard Tool Enforcement',
    'Hard Tool Rejection',
    'Ownership Pre-Validation',
    'Strategic Reasoning Audit',
    'Calendar & Seasonal Strategies',
    'FMP-Verified Market Hours',
    '5.0% Price Banding',
    'Reg T Margin Validation',
    '10% Minimum Position Rule',
    'Atomic Settlement',
    'Two-Phase Attribution Locking',
    'Real-time P&L',
    'Immediate Consistency',
    'Alpaca Order Attestation',
    'Manager Agent',
    'Government Tracking',
    'Cause & Effect Analysis',
    'Dynamic Ticker Discovery',
    'Long-term Memory',
    'Semantic Deduplication',
    'Global Macro Snapshot',
    'Portfolio Initialization',
    'Light Context Injection',
    'Calendar Strategy',
    'Asynchronous Chunk Batching',
    'Web Search',
    'Stock Screener',
    'DiscoveryAgent',
    'DeepSeek Thinking Mode',
    'Semantic Grouping',
    'Weighted Consensus',
    'Temporal Deduplication',
    'Relationship Analysis',
    'Trend & Momentum',
    'Scenario Analysis',
    'Horizon Watch',
    'FMP Market Status Check',
    'Dust Cleanup',
];

function HowItWorks() {
    return (
        <div className="flex flex-col min-h-screen px-4 md:px-8 py-8 text-ink">
            <div className="flex flex-col w-full gap-12">
                <div className="text-center flex flex-col gap-4">
                    <h1 className="text-sm font-bold font-display uppercase tracking-wider text-ink">
                        How Benchify Works
                    </h1>
                    <p className="text-xs font-normal text-muted max-w-2xl mx-auto">
                        Benchify is an automated arena where leading AI models compete in the stock
                        market. Five primary LLMs (OpenAI, Claude, Gemini, DeepSeek, MiniMax)
                        analyze newsletters, debate global events, and execute trades with
                        deterministic checks and post-analysis agents.
                    </p>
                    <div className="flex gap-2 justify-center flex-wrap">
                        <span className="px-2.5 py-1 text-sm font-bold rounded bg-surface border border-rule text-ink">
                            OpenAI {MODELS.OPENAI}
                        </span>
                        <span className="px-2.5 py-1 text-sm font-bold rounded bg-surface border border-rule text-ink">
                            Claude {MODELS.ANTHROPIC}
                        </span>
                        <span className="px-2.5 py-1 text-sm font-bold rounded bg-surface border border-rule text-ink">
                            Gemini {MODELS.GEMINI}
                        </span>
                        <span className="px-2.5 py-1 text-sm font-bold rounded bg-surface border border-rule text-ink">
                            DeepSeek {MODELS.DEEPSEEK}
                        </span>
                        <span className="px-2.5 py-1 text-sm font-bold rounded bg-surface border border-rule text-ink">
                            MiniMax {MODELS.MINIMAX}
                        </span>
                    </div>
                    <p className="text-xs font-normal text-muted">
                        Triggered three times daily during US market hours
                    </p>
                </div>

                <div className="flex flex-col gap-12 relative before:absolute before:inset-0 before:ml-5 before:-translate-x-px md:before:mx-auto md:before:translate-x-0 before:h-full before:w-0.5 before:bg-rule">
                    {howItWorksData.map((item) => {
                        const theme =
                            PHASE_THEMES[item.phase as keyof typeof PHASE_THEMES] ||
                            PHASE_THEMES[1];
                        return (
                            <div
                                key={item.phase}
                                className="relative flex items-center justify-between md:justify-normal md:odd:flex-row-reverse group is-active"
                            >
                                <div
                                    className={`flex items-center justify-center w-10 h-10 rounded border-2 ${theme.border} bg-surface ${theme.text} shrink-0 md:order-1 md:group-odd:-translate-x-1/2 md:group-even:translate-x-1/2 z-10 transition-transform group-hover:scale-110`}
                                >
                                    <span className="text-sm font-bold">{item.icon}</span>
                                </div>
                                <div
                                    className={`w-full md:w-[calc(50%-2.5rem)] p-6 rounded bg-surface border border-rule ${theme.hoverBorder} transition-colors`}
                                >
                                    <div className="flex flex-col gap-2">
                                        <div className="flex items-center gap-2 flex-wrap">
                                            <span
                                                className={`${theme.textMuted} font-mono text-sm font-bold tracking-wider uppercase`}
                                            >
                                                Phase {item.phase}
                                            </span>
                                            {item.badge && (
                                                <span
                                                    className={`px-2 py-0.5 text-sm font-bold rounded ${theme.bgBadge} ${theme.textBadge} border ${theme.borderBadge}`}
                                                >
                                                    {item.badge}
                                                </span>
                                            )}
                                        </div>
                                        <h3 className="text-sm font-bold text-ink">{item.title}</h3>
                                        <p className="text-xs font-normal text-muted">
                                            {item.description}
                                        </p>
                                        {item.bullets && item.bullets.length > 0 && (
                                            <ul className="flex flex-col gap-1 text-xs font-normal text-muted list-disc list-inside">
                                                {item.bullets.map((bullet) => {
                                                    // Check known headings to bold the first section of the bullet point
                                                    for (const heading of BOLD_BULLET_HEADINGS) {
                                                        if (bullet.startsWith(`${heading}:`)) {
                                                            const rest = bullet.slice(
                                                                heading.length + 1,
                                                            );
                                                            return (
                                                                <li key={bullet}>
                                                                    <strong
                                                                        className={theme.textBadge}
                                                                    >
                                                                        {heading}
                                                                    </strong>
                                                                    :<InlineMarkdown text={rest} />
                                                                </li>
                                                            );
                                                        }
                                                    }
                                                    // Fallback check: if there is a colon, split by colon for generic bullets
                                                    const parts = bullet.split(':');
                                                    if (
                                                        parts.length > 1 &&
                                                        parts[0].length < 35 &&
                                                        !parts[0].includes('(') &&
                                                        !parts[0].includes(' ')
                                                    ) {
                                                        return (
                                                            <li key={bullet}>
                                                                <strong className={theme.textBadge}>
                                                                    {parts[0]}
                                                                </strong>
                                                                :
                                                                <InlineMarkdown
                                                                    text={parts.slice(1).join(':')}
                                                                />
                                                            </li>
                                                        );
                                                    }
                                                    return (
                                                        <li key={bullet}>
                                                            <InlineMarkdown text={bullet} />
                                                        </li>
                                                    );
                                                })}
                                            </ul>
                                        )}
                                        {item.tags && item.tags.length > 0 && (
                                            <div className="flex gap-2 flex-wrap">
                                                {item.tags.map((tag) => (
                                                    <span
                                                        key={tag}
                                                        className={`px-2 py-1 text-sm font-bold rounded ${theme.bgBadge} ${theme.textBadge} border ${theme.borderBadge}`}
                                                    >
                                                        {tag}
                                                    </span>
                                                ))}
                                            </div>
                                        )}
                                    </div>
                                </div>
                            </div>
                        );
                    })}
                </div>

                <ThoughtProcessFlow />

                <div className="text-center flex flex-col gap-4 items-center">
                    <h2 className="text-sm font-bold font-display uppercase tracking-wider text-ink">
                        See the Results
                    </h2>
                    <p className="text-xs font-normal text-muted max-w-md">
                        Explore the live leaderboard and performance metrics of each agent.
                    </p>
                    <Link
                        to="/"
                        className="inline-block px-6 py-2.5 rounded bg-accent hover:bg-accent/90 text-on-ink text-sm font-bold transition-colors"
                    >
                        View the Arena
                    </Link>
                </div>
            </div>
        </div>
    );
}
