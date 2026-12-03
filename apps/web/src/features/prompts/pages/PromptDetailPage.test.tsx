import { render, screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import type { PromptDetail } from '../types';
import { PromptDetailPage } from './PromptDetailPage';

vi.mock('@tanstack/react-router', async (importOriginal) => {
    const actual = await importOriginal<typeof import('@tanstack/react-router')>();
    return {
        ...actual,
        Link: ({ to, children }: { to: string; children: ReactNode }) => (
            <a href={typeof to === 'string' ? to : '#'}>{children}</a>
        ),
        useNavigate: () => vi.fn(),
    };
});

vi.mock('~/features/recipes/api/fork-recipe', () => ({
    forkRecipeFn: vi.fn(),
}));

const prompt: PromptDetail = {
    recipeId: 'bot-1',
    name: 'Headline Panic Fader',
    description: 'Fades panic headlines within 24 hours.',
    isTemplate: false,
    excerpt: 'Fade the panic.',
    promptText: 'Fade the panic. [News]: headlines injected at run time.',
    promptChars: 55,
    blocks: [
        { type: 'prompt', label: 'Strategy' },
        { type: 'news', label: 'News feed' },
        { type: 'output_format', label: 'Output format' },
    ],
    cadence: '5m',
    isLive: true,
};

const ok = { status: 'ok' as const, prompt };

describe('PromptDetailPage', () => {
    it('prints the template with a copy control and says what a live run adds', () => {
        render(<PromptDetailPage result={ok} isSignedIn recipeId="bot-1" />);

        expect(screen.getByText('Headline Panic Fader')).toBeInTheDocument();
        expect(screen.getByText(/Fade the panic/)).toBeInTheDocument();
        expect(
            screen.getByRole('button', { name: /copy prompt to clipboard/i }),
        ).toBeInTheDocument();
        expect(screen.getByText('News feed')).toBeInTheDocument();
        // The page must not claim byte-identical output: the runner emits its own
        // output-format block and injects the portfolio ledger.
        expect(screen.getByText(/assembled prompt \(template\)/i)).toBeInTheDocument();
        expect(screen.getByText(/prepends the portfolio ledger/i)).toBeInTheDocument();
    });

    it('offers a fork into the studio when signed in', () => {
        render(<PromptDetailPage result={ok} isSignedIn recipeId="bot-1" />);
        expect(
            screen.getByRole('button', { name: /fork and edit in studio/i }),
        ).toBeInTheDocument();
    });

    it('asks a signed-out visitor to sign in instead of showing a dead fork button', () => {
        render(<PromptDetailPage result={ok} isSignedIn={false} recipeId="bot-1" />);
        expect(screen.getByRole('button', { name: /sign in to fork/i })).toBeInTheDocument();
    });

    it('explains why a private prompt is not listed', () => {
        render(
            <PromptDetailPage
                result={{ status: 'missing' }}
                isSignedIn={false}
                recipeId="private"
            />,
        );
        expect(screen.getByText(/prompt not available/i)).toBeInTheDocument();
        expect(screen.getByText(/back to the prompt library/i)).toBeInTheDocument();
    });

    it('does not blame the bot when the read itself failed', () => {
        render(
            <PromptDetailPage
                result={{ status: 'unavailable' }}
                isSignedIn={false}
                recipeId="bot-1"
            />,
        );
        expect(screen.getByText(/prompt could not be read/i)).toBeInTheDocument();
        expect(screen.queryByText(/private, archived or removed/i)).not.toBeInTheDocument();
    });
});
