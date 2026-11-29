import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { Route } from './how-to-start';

vi.mock('@tanstack/react-router', async (importOriginal) => {
    const actual = await importOriginal<typeof import('@tanstack/react-router')>();
    return {
        ...actual,
        Link: ({ to, children, ...rest }: { to: string; children: React.ReactNode }) => (
            <a href={to} {...rest}>
                {children}
            </a>
        ),
    };
});

const QUESTIONS = [
    'What data do you have?',
    'What are you trading?',
    'Can you run 24/7?',
    'How much capital, and what drawdown stops you?',
    'Do you code?',
    'News or technicals?',
    'What does “learn from its mistakes” mean?',
    'What is your edge?',
];

const EXPECTED_HREFS = [
    '/how-it-works',
    '/leaderboard',
    '/recipes',
    '/disclaimer',
    '/build',
    '/recipes',
    '/memories',
    '/leaderboard',
];

describe('/how-to-start', () => {
    it('renders the hero heading and all eight questions', () => {
        const Component = Route.options.component;
        if (!Component) throw new Error('Component not defined on Route');

        render(<Component />);

        expect(screen.getByText('Start with what you have')).toBeInTheDocument();
        for (const question of QUESTIONS) {
            expect(screen.getByText(question)).toBeInTheDocument();
        }
    });

    it('links every question to a real route', () => {
        const Component = Route.options.component;
        if (!Component) throw new Error('Component not defined on Route');

        render(<Component />);

        const hrefs = screen.getAllByRole('link').map((a) => a.getAttribute('href'));
        for (const expected of EXPECTED_HREFS) {
            expect(hrefs).toContain(expected);
        }
    });

    it('renders the "will not do" guardrails', () => {
        const Component = Route.options.component;
        if (!Component) throw new Error('Component not defined on Route');

        render(<Component />);

        expect(screen.getByText('What this site will not do')).toBeInTheDocument();
        expect(screen.getByText('It will not trade real money. Paper only.')).toBeInTheDocument();
        expect(screen.getByText('Paper only')).toBeInTheDocument();
    });

    it('sets a search-friendly title and description', () => {
        const head = Route.options.head as () => {
            meta: { title?: string; name?: string; content?: string }[];
        };
        const meta = head().meta;
        const title = meta.find((m) => m.title)?.title;
        const description = meta.find((m) => m.name === 'description')?.content;

        expect(title).toBe('How to start with AI trading bots | Benchify');
        expect(description).toMatch(/Eight questions/);
    });
});
