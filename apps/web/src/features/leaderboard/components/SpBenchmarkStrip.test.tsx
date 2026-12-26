import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { SpBenchmarkStrip } from './SpBenchmarkStrip';

describe('SpBenchmarkStrip', () => {
    it('renders SPY today and week moves with sign and colors', () => {
        render(<SpBenchmarkStrip benchmark={{ todayPct: 2.37, weekPct: -0.22 }} />);

        expect(screen.getByText('S&P 500 Benchmark')).toBeInTheDocument();
        expect(screen.getByText('+2.37%')).toHaveClass('text-success');
        expect(screen.getByText('-0.22%')).toHaveClass('text-danger');
    });
});
