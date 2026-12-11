import { PORTFOLIO_COLORS } from './chart-colors';

export interface TooltipData {
    date: string;
    portfolioValues: { ownerId: string; value: number; color: string }[];
    benchmarkValue?: number;
    benchmarkTicker?: string;
    x: number;
    y: number;
}

export interface ChartLine {
    date: Date;
    value: number;
    portfolioId?: string;
    ticker?: string;
    color?: string;
}

/**
 * Series colour is positional: the chart paints `activeData` in its own order
 * (curve return, not selection order), so a legend that names a colour has to
 * ask for the same mapping instead of assuming the order the reader picked in.
 */
export function assignPortfolioColors(portfolioIds: string[]): Record<string, string> {
    const colors: Record<string, string> = {};
    portfolioIds.forEach((portfolioId, index) => {
        colors[portfolioId] = PORTFOLIO_COLORS[index % PORTFOLIO_COLORS.length];
    });
    return colors;
}
