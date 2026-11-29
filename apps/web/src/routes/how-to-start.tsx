import { Badge, Card, PageLayout } from '@llm-market-bench/ui-design-system';
import { createFileRoute, Link } from '@tanstack/react-router';
import { seo } from '~/lib/seo';

interface StartQuestion {
    number: number;
    question: string;
    answer: string;
    linkLabel: string;
    linkTo: string;
}

const QUESTIONS: StartQuestion[] = [
    {
        number: 1,
        question: 'What data do you have?',
        answer: 'Prices, news, both. Real-time or delayed end-of-day. Your bot can only reason over what you can pipe in. If you have delayed bars, build for that and say so.',
        linkLabel: 'See what the engine reads',
        linkTo: '/how-it-works',
    },
    {
        number: 2,
        question: 'What are you trading?',
        answer: 'Equities, crypto, options, FX. Each has different hours and data. US equities during market hours is the simplest place to start.',
        linkLabel: 'See asset coverage',
        linkTo: '/leaderboard',
    },
    {
        number: 3,
        question: 'Can you run 24/7?',
        answer: 'A bot that sleeps when you close the laptop misses the open. An always-on server is the baseline, not a luxury.',
        linkLabel: 'See live bots',
        linkTo: '/recipes',
    },
    {
        number: 4,
        question: 'How much capital, and what drawdown stops you?',
        answer: 'Paper first. Pick a number that lets you sleep through a bad day. Write down the drawdown that makes you pull the plug before you start, not after.',
        linkLabel: 'Read the disclaimer',
        linkTo: '/disclaimer',
    },
    {
        number: 5,
        question: 'Do you code?',
        answer: 'You need to deploy, manage API keys, and debug a failing cron job. If you don’t, start from a starter recipe with no infra and build up.',
        linkLabel: 'Build from one sentence',
        linkTo: '/build',
    },
    {
        number: 6,
        question: 'News or technicals?',
        answer: 'Pick one or both. If news, name your source and how it reaches the bot in real time. If technicals, name the timeframe.',
        linkLabel: 'See recipe blocks',
        linkTo: '/recipes',
    },
    {
        number: 7,
        question: 'What does “learn from its mistakes” mean?',
        answer: 'Memory of past trades and outcomes, prompt tweaks after losses, or full retraining. Pick the one you will actually maintain.',
        linkLabel: 'See memory and reasoning',
        linkTo: '/memories',
    },
    {
        number: 8,
        question: 'What is your edge?',
        answer: 'Why would an LLM beat a moving-average crossover or buy-and-hold? If you don’t have an answer, that is the thing to prove, not claim.',
        linkLabel: 'See the receipts',
        linkTo: '/leaderboard',
    },
];

const WONT_DO = [
    'It will not trade real money. Paper only.',
    'It will not promise returns. The leaderboard shows sample size, date range, and the failures.',
    'It will not hide the prompt. Every recipe shows the exact prompt and tool calls.',
];

export const Route = createFileRoute('/how-to-start')({
    head: () => ({
        meta: [
            ...seo({
                title: 'How to start with AI trading bots | Benchify',
                description:
                    'Eight questions decide whether an AI trading bot fits your setup. Answer them honestly, then check the receipts on the leaderboard and decide if the edge is real.',
            }),
        ],
    }),
    component: HowToStartPage,
});

function HowToStartPage() {
    return (
        <div className="min-h-screen bg-voxel-canvas text-voxel-ink">
            <PageLayout maxWidth="lg" className="flex flex-col gap-8">
                <header className="flex flex-col gap-3 pb-4 border-b-2 border-voxel-bevel-hi">
                    <h1 className="text-sm font-bold text-voxel-ink uppercase tracking-wider">
                        Start with what you have
                    </h1>
                    <p className="text-xs font-normal text-voxel-muted max-w-prose">
                        Eight questions decide whether an AI trading bot fits your setup. Answer
                        them honestly, then look at the receipts on this site and decide if the edge
                        is real.
                    </p>
                    <div className="flex flex-wrap items-center gap-4">
                        <Link
                            to="/recipes"
                            className="voxel-btn inline-flex items-center px-4 py-2 text-sm font-bold bg-accent text-voxel-trough hover:bg-accent-hover"
                        >
                            Browse starter recipes →
                        </Link>
                        <Link
                            to="/personality"
                            className="text-xs font-normal text-voxel-muted underline underline-offset-4 hover:text-accent"
                        >
                            or take the investing style test
                        </Link>
                    </div>
                </header>

                <section className="flex flex-col gap-4">
                    <h2 className="text-sm font-bold text-voxel-ink flex items-center gap-2.5 uppercase tracking-wider">
                        <span
                            className="w-3 h-6 rounded-none shrink-0 bg-accent"
                            aria-hidden="true"
                        />
                        The eight questions
                    </h2>
                    <div className="flex flex-col gap-3">
                        {QUESTIONS.map((item) => (
                            <div
                                key={item.number}
                                className="flex flex-wrap items-start gap-3 p-3 rounded-none bg-voxel-trough border-2 border-voxel-bevel-lo"
                            >
                                <span className="inline-flex items-center justify-center w-7 h-7 shrink-0 rounded-none bg-accent text-voxel-trough text-sm font-bold">
                                    {item.number}
                                </span>
                                <div className="flex flex-1 basis-72 min-w-0 flex-col gap-1">
                                    <span className="text-sm font-bold text-voxel-ink">
                                        {item.question}
                                    </span>
                                    <span className="text-xs font-normal text-voxel-muted">
                                        {item.answer}
                                    </span>
                                    <Link
                                        to={item.linkTo}
                                        className="text-xs font-normal text-accent underline underline-offset-4 hover:text-accent-hover"
                                    >
                                        {item.linkLabel} →
                                    </Link>
                                </div>
                            </div>
                        ))}
                    </div>
                </section>

                <section className="flex flex-col gap-4">
                    <h2 className="text-sm font-bold text-voxel-ink flex items-center gap-2.5 uppercase tracking-wider">
                        <span
                            className="w-3 h-6 rounded-none shrink-0 bg-accent"
                            aria-hidden="true"
                        />
                        What this site will not do
                    </h2>
                    <Card padding="md" className="flex flex-col gap-2">
                        {WONT_DO.map((line) => (
                            <div
                                key={line}
                                className="flex items-start gap-2 text-xs font-normal text-voxel-muted"
                            >
                                <span
                                    className="mt-1 w-2 h-2 shrink-0 rounded-none bg-danger"
                                    aria-hidden="true"
                                />
                                <span>{line}</span>
                            </div>
                        ))}
                        <div className="flex flex-wrap items-center gap-3 pt-2">
                            <Badge colorScheme="accent" variant="soft" size="sm">
                                Paper only
                            </Badge>
                            <Link
                                to="/build"
                                className="voxel-btn inline-flex items-center px-4 py-2 text-sm font-bold bg-accent text-voxel-trough hover:bg-accent-hover"
                            >
                                Start building →
                            </Link>
                        </div>
                    </Card>
                </section>
            </PageLayout>
        </div>
    );
}
