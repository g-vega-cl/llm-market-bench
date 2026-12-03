import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { CopyPromptButton } from './CopyPromptButton';

function stubClipboard(writeText: () => Promise<void>) {
    Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText },
    });
}

describe('CopyPromptButton', () => {
    afterEach(() => {
        vi.restoreAllMocks();
        Reflect.deleteProperty(navigator, 'clipboard');
    });

    it('copies the prompt and reports success in place', async () => {
        const writeText = vi.fn().mockResolvedValue(undefined);
        stubClipboard(writeText);

        render(<CopyPromptButton text="Buy NVDA on the open." />);
        fireEvent.click(screen.getByRole('button', { name: /copy prompt to clipboard/i }));

        expect(writeText).toHaveBeenCalledWith('Buy NVDA on the open.');
        await waitFor(() => expect(screen.getByRole('button')).toHaveTextContent('Copied'));
        // Assistive tech hears the result even though the visible label is inside
        // a button whose accessible name stays the static action.
        expect(screen.getByRole('status')).toHaveTextContent('Prompt copied');
    });

    it('surfaces a denied clipboard instead of pretending it copied', async () => {
        stubClipboard(vi.fn().mockRejectedValue(new Error('denied')));

        render(<CopyPromptButton text="anything" />);
        fireEvent.click(screen.getByRole('button', { name: /copy prompt to clipboard/i }));

        await waitFor(() => expect(screen.getByRole('button')).toHaveTextContent('Copy failed'));
        expect(screen.getByRole('status')).toHaveTextContent('Copy failed');
    });

    it('renders one decorative icon without an accessible name of its own', () => {
        const { container } = render(<CopyPromptButton text="x" />);
        const svg = container.querySelector('svg');
        expect(svg).not.toBeNull();
        expect(svg?.getAttribute('aria-hidden')).toBe('true');
        expect(svg?.querySelector('title')).toBeNull();
    });
});
