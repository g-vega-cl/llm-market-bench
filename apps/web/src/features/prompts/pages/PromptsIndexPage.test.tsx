import { render, screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import type { PromptIndexPayload } from '../types';
import { PromptsIndexPage } from './PromptsIndexPage';

vi.mock('@tanstack/react-router', async (importOriginal) => {
    const actual = await importOriginal<typeof import('@tanstack/react-router')>();
    return {
        ...actual,
        Link: ({ to, children }: { to: string; children: ReactNode }) => (
            <a href={typeof to === 'string' ? to : '#'}>{children}</a>
        ),
    };
});

const payload: PromptIndexPayload = {
    library: {
        templates: [
            {
                recipeId: 'template-1',
                name: 'Quality Value Screener',
                description: 'Fundamentals only.',
                isTemplate: true,
                excerpt: 'Screen for quality at a discount.',
                promptChars: 33,
                blocks: [{ type: 'prompt', label: 'Strategy' }],
            },
        ],
        bots: [
            {
                recipeId: 'bot-1',
                name: 'Headline Panic Fader',
                description: 'Fades panic.',
                isTemplate: false,
                excerpt: 'Fade the panic.',
                promptChars: 14,
                blocks: [{ type: 'prompt', label: 'Strategy' }],
            },
        ],
        listed: 2,
        total: 2,
    },
    libraryUnavailable: false,
    libraryTruncated: false,
    top: {
        rows: [
            {
                recipeId: 'bot-1',
                name: 'Headline Panic Fader',
                returnPct: 12.4,
                consistencyScore: 59.4,
                trades: 42,
                winRate: 55.5,
            },
        ],
        windowDays: 30,
        eligibleCount: 7,
        eligibleKnown: true,
        unavailable: false,
    },
};

describe('PromptsIndexPage', () => {
    it('states the window and the sample size instead of implying a curated podium', () => {
        render(<PromptsIndexPage data={payload} />);

        expect(screen.getByText(/most profitable · 30-day return/i)).toBeInTheDocument();
        expect(
            screen.getByText(
                /top 1 of 7 published bots with activity in the last 30 days, ranked by return/i,
            ),
        ).toBeInTheDocument();
        expect(screen.getByText('+12.40%')).toBeInTheDocument();
    });

    it('lists starter bots and published bots separately', () => {
        render(<PromptsIndexPage data={payload} />);
        expect(screen.getByText('Quality Value Screener')).toBeInTheDocument();
        expect(screen.getAllByText('Headline Panic Fader').length).toBeGreaterThan(0);
        expect(screen.getByText('Starter bots')).toBeInTheDocument();
        expect(screen.getByText('Published bots')).toBeInTheDocument();
    });

    it('renders the engine prompts with their domains', () => {
        render(<PromptsIndexPage data={payload} />);
        expect(screen.getByText('Our own prompts')).toBeInTheDocument();
        expect(screen.getByText('Portfolio agent — baseline prompt constants')).toBeInTheDocument();
        expect(screen.getByText('Daily S&P 500 open-to-close predictor')).toBeInTheDocument();
    });

    it('says the library is unavailable rather than that no bots exist', () => {
        render(
            <PromptsIndexPage
                data={{
                    ...payload,
                    library: { templates: [], bots: [], listed: 0, total: 0 },
                    libraryUnavailable: true,
                }}
            />,
        );
        expect(screen.getByText(/could not be read right now/i)).toBeInTheDocument();
        expect(screen.queryByText(/no published bot yet/i)).not.toBeInTheDocument();
    });

    it('says when the library is capped instead of implying it is whole', () => {
        render(
            <PromptsIndexPage
                data={{
                    ...payload,
                    library: { ...payload.library, total: 250 },
                    libraryTruncated: true,
                }}
            />,
        );
        expect(
            screen.getByText(/showing 2 of 250 matching prompts, newest first/i),
        ).toBeInTheDocument();
    });

    it('claims nothing when the ranking read failed', () => {
        render(
            <PromptsIndexPage
                data={{
                    ...payload,
                    top: {
                        rows: [],
                        windowDays: 30,
                        eligibleCount: 0,
                        eligibleKnown: false,
                        unavailable: true,
                    },
                }}
            />,
        );
        expect(
            screen.getByText(/the live ranking could not be read, so nothing is claimed here/i),
        ).toBeInTheDocument();
    });

    it('survives a stale payload whose arrays are missing', () => {
        render(
            <PromptsIndexPage
                data={
                    {
                        library: {},
                        top: {
                            rows: undefined,
                            windowDays: 30,
                            eligibleCount: 0,
                            eligibleKnown: false,
                            unavailable: false,
                        },
                    } as unknown as PromptIndexPayload
                }
            />,
        );
        expect(screen.getByText(/most profitable · 30-day return/i)).toBeInTheDocument();
    });
});
