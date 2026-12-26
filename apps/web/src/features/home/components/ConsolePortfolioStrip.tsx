import type { LiveTraderPortfolioSummary } from '../api/fetch-intraday-tape';

export interface ConsolePortfolioStripProps {
    portfolio?: LiveTraderPortfolioSummary | null;
    ticker?: string;
    label?: string;
}

function formatMoney(val: number) {
    const sign = val < 0 ? '-' : '';
    return `${sign}$${Math.abs(val).toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    })}`;
}

function formatUnits(qty: number, isFractional: boolean): string {
    if (!isFractional && Number.isInteger(qty)) {
        return String(qty);
    }
    return Number(qty.toFixed(6)).toString();
}

interface ComputedMetrics {
    totalEquity: number;
    cash: number;
    shares: number;
    cashPct: number;
    posPct: number;
    pnlPct: number;
    unrealizedPnl: number;
    pnlColor: string;
}

function computeMetrics(portfolio: LiveTraderPortfolioSummary): ComputedMetrics {
    const totalEquity = portfolio.total_equity || 10000;
    const cash = portfolio.cash_balance || 10000;
    const shares = portfolio.position_shares || 0;
    const costBasis = portfolio.position_cost_basis || 0;
    const marketValue = portfolio.position_market_value || 0;
    const unrealizedPnl = portfolio.unrealized_pnl || 0;
    const cashPct = totalEquity > 0 ? (cash / totalEquity) * 100 : 100;
    const posPct = totalEquity > 0 ? (marketValue / totalEquity) * 100 : 0;
    const pnlPct = costBasis > 0 && shares > 0 ? (unrealizedPnl / (shares * costBasis)) * 100 : 0;

    let pnlColor = 'text-muted';
    if (unrealizedPnl > 0) pnlColor = 'text-success';
    else if (unrealizedPnl < 0) pnlColor = 'text-danger';

    return { totalEquity, cash, shares, cashPct, posPct, pnlPct, unrealizedPnl, pnlColor };
}

export function ConsolePortfolioStrip({
    portfolio,
    ticker = 'SPY',
    label = 'Live Desk Portfolio',
}: ConsolePortfolioStripProps) {
    if (!portfolio) {
        return null;
    }

    const { totalEquity, cash, shares, cashPct, posPct, pnlPct, unrealizedPnl, pnlColor } =
        computeMetrics(portfolio);
    const isCrypto = ticker.includes('/');
    const unitSymbol = isCrypto ? ticker.split('/')[0] : ticker;
    const qtyLabel = formatUnits(shares, isCrypto);

    return (
        <div
            data-testid="console-portfolio-strip"
            className="paper-slot p-3 flex flex-col gap-2 font-mono text-xs"
        >
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-rule pb-1.5">
                <span className="text-sm font-bold uppercase tracking-wider text-accent">
                    {label}
                </span>
                <span className="text-muted">Target: 20% {unitSymbol} Cap</span>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                <div className="flex items-center gap-1.5">
                    <span className="text-muted">EQUITY:</span>
                    <span className="font-bold text-ink text-sm">{formatMoney(totalEquity)}</span>
                </div>

                <div className="flex items-center gap-1.5">
                    <span className="text-muted">CASH:</span>
                    <span className="text-ink">
                        {formatMoney(cash)} ({cashPct.toFixed(1)}%)
                    </span>
                </div>

                <div className="flex items-center gap-1.5">
                    <span className="text-muted">POSITION:</span>
                    {shares > 0 ? (
                        <span className="font-bold text-ink">
                            {qtyLabel} {unitSymbol} ({posPct.toFixed(1)}% alloc)
                        </span>
                    ) : (
                        <span className="text-muted">0 {unitSymbol} (100% Cash)</span>
                    )}
                </div>

                {shares > 0 && (
                    <div className="flex items-center gap-1.5">
                        <span className="text-muted">P&amp;L:</span>
                        <span className={`font-bold ${pnlColor}`}>
                            {unrealizedPnl >= 0 ? '+' : ''}
                            {formatMoney(unrealizedPnl)} ({pnlPct >= 0 ? '+' : ''}
                            {pnlPct.toFixed(2)}%)
                        </span>
                    </div>
                )}
            </div>
        </div>
    );
}
