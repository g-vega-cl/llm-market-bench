import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { SpBenchmarkStrip } from './SpBenchmarkStrip';

describe('SpBenchmarkStrip', () => {
    it('renders SPY today and week moves with consistent two-decimal tabular formatting and no eyebrow chrome', () => {
        const { container } = render(
            <SpBenchmarkStrip benchmark={{ todayPct: 2.37, weekPct: -0.22 }} />,
        );

        const label = screen.getByText('S&P 500 Benchmark');
        expect(label).toBeInTheDocument();
        expect(label.className).not.toContain('uppercase');
        expect(label.className).not.toContain('tracking-wider');
        expect(screen.getByText('+2.37%')).toHaveClass('text-success');
        expect(screen.getByText('-0.22%')).toHaveClass('text-danger');
        expect(container.textContent).not.toContain('|');
    });

    it('formats flat 0% moves as muted 0.00%', () => {
        render(<SpBenchmarkStrip benchmark={{ todayPct: 0, weekPct: -3.04 }} />);

        expect(screen.getByText('0.00%')).toHaveClass('text-muted');
        expect(screen.getByText('-3.04%')).toHaveClass('text-danger');
    });
});
