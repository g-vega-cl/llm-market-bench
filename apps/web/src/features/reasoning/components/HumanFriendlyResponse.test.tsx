import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { HumanFriendlyResponse } from './HumanFriendlyResponse';

describe('HumanFriendlyResponse — uses design system', () => {
    it('tab buttons use DS Button component', () => {
        const mockResponse = { analysis: 'test', confidence: 0.9 };
        render(<HumanFriendlyResponse response={mockResponse} />);

        const buttons = screen.getAllByRole('button');
        expect(buttons.length).toBeGreaterThanOrEqual(2);

        for (const btn of buttons) {
            expect(btn.className).toContain('inline-flex');
            expect(btn.className).toContain('font-medium');
        }
    });

    it('renders raw JSON copy button using DS Button when response is not an object', () => {
        render(<HumanFriendlyResponse response="not an object" />);

        const buttons = screen.getAllByRole('button');
        expect(buttons.length).toBeGreaterThanOrEqual(1);

        for (const btn of buttons) {
            expect(btn.className).toContain('inline-flex');
            expect(btn.className).toContain('font-medium');
        }
    });

    it('guards missing or rejecting clipboard API when copying raw JSON', async () => {
        const originalClipboard = navigator.clipboard;
        Object.defineProperty(navigator, 'clipboard', {
            configurable: true,
            value: undefined,
        });
        render(<HumanFriendlyResponse response={{ ok: true }} />);
        expect(() =>
            fireEvent.click(screen.getByRole('button', { name: 'Copy JSON' })),
        ).not.toThrow();

        const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
        const rejectWrite = vi.fn().mockRejectedValue(new Error('Permission denied'));
        Object.defineProperty(navigator, 'clipboard', {
            configurable: true,
            value: { writeText: rejectWrite },
        });
        fireEvent.click(screen.getByRole('button', { name: 'Copy JSON' }));
        await Promise.resolve();
        expect(rejectWrite).toHaveBeenCalledTimes(1);
        errorSpy.mockRestore();

        Object.defineProperty(navigator, 'clipboard', {
            configurable: true,
            value: originalClipboard,
        });
    });
});
