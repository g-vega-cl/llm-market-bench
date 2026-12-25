import { Badge, Button, Card, ConfidenceBar } from '@llm-market-bench/ui-design-system';
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

describe('Button, Badge, Card, and ConfidenceBar Editorial Compliance', () => {
    it('verifies solid neutral Button uses stone fill and ink text', () => {
        const { container } = render(
            <Button colorScheme="neutral" variant="solid">
                Test Solid
            </Button>,
        );
        const button = container.querySelector('button');
        expect(button).toBeInTheDocument();
        expect(button?.className).toContain('bg-stone');
        expect(button?.className).toContain('text-ink');
        expect(button?.className).toContain('hover:bg-parchment');
        expect(button?.className).not.toContain('dark:');
    });

    it('verifies outline neutral Button uses a hairline rule border and muted text', () => {
        const { container } = render(
            <Button colorScheme="neutral" variant="outline">
                Test Outline
            </Button>,
        );
        const button = container.querySelector('button');
        expect(button?.className).toContain('border-rule');
        expect(button?.className).toContain('hover:text-ink');
        expect(button?.className).not.toContain('dark:');
    });

    it('verifies soft neutral Badge uses stone surface and muted text', () => {
        const { container } = render(
            <Badge colorScheme="neutral" variant="soft">
                Normal
            </Badge>,
        );
        const badge = container.querySelector('span');
        expect(badge?.className).toContain('bg-stone');
        expect(badge?.className).toContain('text-muted');
        expect(badge?.className).not.toContain('dark:');
    });

    it('verifies Card defaults to flat editorial paper surface (rounded and border-rule)', () => {
        const { container } = render(<Card>Editorial Block</Card>);
        const card = container.firstElementChild;
        expect(card?.className).toContain('rounded');
        expect(card?.className).toContain('bg-surface');
        expect(card?.className).toContain('border-rule');
    });

    it('verifies ConfidenceBar renders 10 discrete segments', () => {
        render(<ConfidenceBar label="Confidence" value={76} />);
        const segments = screen.getAllByTestId('confidence-segment');
        expect(segments).toHaveLength(10);
        const filled = segments.filter((el) => el.getAttribute('data-filled') === 'true');
        expect(filled).toHaveLength(8);
        expect(screen.getByText('76%')).toBeInTheDocument();
    });
});
