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
    traders: {
        tracks: [
            {
                trackId: 'track_openai',
                title: 'GPT Luna',
                models: [{ modelName: 'gpt-6-luna', label: 'GPT Luna', returnPct: 5.5 }],
                variantTag: 'v-openai',
                weekStart: '2026-11-30',
                weekEnd: '2026-12-06',
                changeDescription: 'Added a relative-strength rotation gate.',
                excerpt: 'You are the GPT Luna trader.',
                promptChars: 10648,
                hasActivePrompt: true,
            },
            {
                trackId: 'track_claude',
                title: 'Claude Haiku + DeepSeek',
                models: [
                    { modelName: 'claude-haiku-5-5', label: 'Claude Haiku', returnPct: 2.0 },
                    { modelName: 'deepseek-flash', label: 'DeepSeek', returnPct: -1.0 },
                ],
                variantTag: null,
                weekStart: null,
                weekEnd: null,
                changeDescription: '',
                excerpt: '',
                promptChars: 0,
                hasActivePrompt: false,
            },
        ],
        unavailable: false,
    },
};

describe('PromptsIndexPage', () => {
    it('renders the engine prompts with their domains', () => {
        render(<PromptsIndexPage data={payload} />);
        expect(screen.getByText('System prompts')).toBeInTheDocument();
        expect(screen.getByText('Portfolio agent — baseline prompt constants')).toBeInTheDocument();
        expect(screen.getByText('Daily S&P 500 open-to-close predictor')).toBeInTheDocument();
    });

    it('leads with the AI traders and their per-model returns', () => {
        render(<PromptsIndexPage data={payload} />);
        expect(screen.getByText('AI traders')).toBeInTheDocument();
        expect(screen.getAllByText('GPT Luna').length).toBeGreaterThan(0);
        expect(screen.getByText('Claude Haiku + DeepSeek')).toBeInTheDocument();
        expect(screen.getByText('+5.50%')).toBeInTheDocument();
        expect(screen.getByText('+2.00%')).toBeInTheDocument();
        expect(screen.getByText('-1.00%')).toBeInTheDocument();
        expect(screen.getByText(/added a relative-strength rotation gate/i)).toBeInTheDocument();
        expect(screen.getAllByText(/read the prompt/i).length).toBeGreaterThan(0);
    });

    it('flags a track with no active prompt instead of showing an empty card', () => {
        render(<PromptsIndexPage data={payload} />);
        expect(screen.getByText(/no active prompt/i)).toBeInTheDocument();
    });

    it('says the AI traders could not be read rather than that none exist', () => {
        render(<PromptsIndexPage data={{ traders: { tracks: [], unavailable: true } }} />);
        expect(screen.getByText('AI traders')).toBeInTheDocument();
        expect(screen.getByText(/could not be read right now/i)).toBeInTheDocument();
    });

    it('survives a stale payload whose traders object is missing', () => {
        render(<PromptsIndexPage data={{} as unknown as PromptIndexPayload} />);
        expect(screen.getByText('Prompt library')).toBeInTheDocument();
        expect(screen.getByText('System prompts')).toBeInTheDocument();
    });
});
