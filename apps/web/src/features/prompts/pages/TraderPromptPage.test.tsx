import { render, screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import type { TraderPromptDetail } from '../types';
import { TraderPromptPage } from './TraderPromptPage';

vi.mock('@tanstack/react-router', async (importOriginal) => {
    const actual = await importOriginal<typeof import('@tanstack/react-router')>();
    return {
        ...actual,
        Link: ({ to, children }: { to: string; children: ReactNode }) => (
            <a href={typeof to === 'string' ? to : '#'}>{children}</a>
        ),
    };
});

const prompt: TraderPromptDetail = {
    trackId: 'track_openai',
    title: 'GPT Luna',
    models: [{ modelName: 'gpt-6-luna', label: 'GPT Luna', returnPct: 5.5 }],
    variantTag: 'v-openai',
    weekStart: '2026-11-30',
    weekEnd: '2026-12-06',
    changeDescription: 'Added a relative-strength rotation gate.',
    excerpt: 'You are the GPT Luna trader.',
    promptChars: 42,
    hasActivePrompt: true,
    promptText: 'You are the GPT Luna trader. Full tuned prompt body.',
};

describe('TraderPromptPage', () => {
    it('renders the full tuned prompt with its models and change note', () => {
        render(<TraderPromptPage result={{ status: 'ok', prompt }} />);
        expect(screen.getAllByText('GPT Luna').length).toBeGreaterThan(0);
        expect(screen.getByText(/30d \+5\.50%/)).toBeInTheDocument();
        expect(screen.getByText(/added a relative-strength rotation gate/i)).toBeInTheDocument();
        expect(screen.getByText(/full tuned prompt body/i)).toBeInTheDocument();
        expect(screen.getByText('Copy prompt')).toBeInTheDocument();
    });

    it('flags a track with no active prompt instead of an empty block', () => {
        render(
            <TraderPromptPage
                result={{
                    status: 'ok',
                    prompt: { ...prompt, hasActivePrompt: false, promptText: '', promptChars: 0 },
                }}
            />,
        );
        expect(screen.getByText(/no active prompt/i)).toBeInTheDocument();
        expect(screen.queryByText('Copy prompt')).not.toBeInTheDocument();
    });

    it('says the prompt could not be read on a failed read', () => {
        render(<TraderPromptPage result={{ status: 'unavailable' }} />);
        expect(screen.getByText(/could not be read/i)).toBeInTheDocument();
    });

    it('says the track is not available on an unknown track', () => {
        render(<TraderPromptPage result={{ status: 'missing' }} />);
        expect(screen.getByText(/not available/i)).toBeInTheDocument();
    });
});
