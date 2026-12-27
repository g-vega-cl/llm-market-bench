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
    absShares: number;
    isShort: boolean;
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
    const absShares = Math.abs(shares);
    const isShort = shares < 0 || portfolio.position_side === 'SHORT';
    const costBasis = portfolio.position_cost_basis || 0;
    const marketValue = Math.abs(portfolio.position_market_value || 0);
    const unrealizedPnl = portfolio.unrealized_pnl || 0;
    const cashPct = totalEquity > 0 ? (cash / totalEquity) * 100 : 100;
    const posPct = totalEquity > 0 ? (marketValue / totalEquity) * 100 : 0;
    const pnlPct =
        costBasis > 0 && absShares > 0 ? (unrealizedPnl / (absShares * costBasis)) * 100 : 0;

    let pnlColor = 'text-muted';
    if (unrealizedPnl > 0) pnlColor = 'text-success';
    else if (unrealizedPnl < 0) pnlColor = 'text-danger';

    return {
        totalEquity,
        cash,
        shares,
        absShares,
        isShort,
        cashPct,
        posPct,
        pnlPct,
        unrealizedPnl,
        pnlColor,
    };
}

export function ConsolePortfolioStrip({
    portfolio,
    ticker = 'SPY',
    label = 'Live Desk Portfolio',
}: ConsolePortfolioStripProps) {
    if (!portfolio) {
        return null;
    }

    const {
        totalEquity,
        cash,
        absShares,
        isShort,
        cashPct,
        posPct,
        pnlPct,
        unrealizedPnl,
        pnlColor,
    } = computeMetrics(portfolio);
    const isCrypto = ticker.includes('/');
    const unitSymbol = isCrypto ? ticker.split('/')[0] : ticker;
    const qtyLabel = formatUnits(absShares, isCrypto);

    return (
        <div
            data-testid="console-portfolio-strip"
            className="paper-slot px-2.5 py-2.5 font-mono text-xs grid grid-cols-[repeat(auto-fit,minmax(min(100%,7rem),1fr))] items-start gap-x-3 gap-y-2"
        >
            <span className="min-w-0 whitespace-nowrap font-sans text-xs font-bold text-accent">
                {label}
            </span>

            <div className="flex min-w-0 flex-col gap-0.5">
                <span className="text-xs text-muted">Equity</span>
                <span className="font-bold text-ink whitespace-nowrap">
                    {formatMoney(totalEquity)}
                </span>
            </div>

            <div className="flex min-w-0 flex-col gap-0.5">
                <span className="text-xs text-muted">Cash</span>
                <span className="text-ink">
                    {formatMoney(cash)} ({cashPct.toFixed(1)}%)
                </span>
            </div>

            <div className="flex min-w-0 flex-col gap-0.5">
                <span className="text-xs text-muted">Position</span>
                {absShares > 0 ? (
                    <span className={`font-bold ${isShort ? 'text-danger' : 'text-ink'}`}>
                        {isShort ? 'SHORT ' : ''}
                        {qtyLabel} {unitSymbol} ({isShort ? '-' : ''}
                        {posPct.toFixed(1)}%&nbsp;alloc)
                    </span>
                ) : (
                    <span className="text-muted">0 {unitSymbol} (100%&nbsp;Cash)</span>
                )}
            </div>

            {absShares > 0 && (
                <div className="flex min-w-0 flex-col gap-0.5">
                    <span className="text-xs text-muted">P&amp;L</span>
                    <span className={`font-bold ${pnlColor}`}>
                        {unrealizedPnl >= 0 ? '+' : ''}
                        {formatMoney(unrealizedPnl)} ({pnlPct >= 0 ? '+' : ''}
                        {pnlPct.toFixed(2)}%)
                    </span>
                </div>
            )}

            <div className="flex min-w-0 flex-col gap-0.5">
                <span className="text-xs text-muted">Target</span>
                <span className="text-ink whitespace-nowrap">25% {unitSymbol} cap</span>
            </div>
        </div>
    );
}
