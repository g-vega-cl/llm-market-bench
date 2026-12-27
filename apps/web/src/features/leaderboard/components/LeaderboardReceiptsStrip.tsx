import type { DailyLedgerSeal, PortfolioTrustAudit } from '@llm-market-bench/database';
import { Link } from '@tanstack/react-router';

export interface ReceiptsSummary {
    auditedCount: number;
    totalFills: number;
    ledgerMatchPct: number;
    ledgerAllTimeMatchPct: number;
    latestDate: string;
}

/**
 * Aggregate external proof across every audit: how many strategies were audited,
 * how many fills they hold, and what share of those fills the independent
 * third-party ledger matched. Fills weight the match percentage, so a strategy
 * with 300 fills moves it more than one with 3.
 */
export function summarizeReceipts(
    audits: Record<string, PortfolioTrustAudit>,
): ReceiptsSummary | null {
    const entries = Object.values(audits);
    if (entries.length === 0) return null;

    const totalFills = entries.reduce((sum, a) => sum + (a.total_trades ?? 0), 0);
    const weighted = (key: 'alpaca_match_pct' | 'alpaca_all_time_match_pct') =>
        totalFills > 0
            ? entries.reduce((sum, a) => sum + (a[key] ?? 0) * (a.total_trades ?? 0), 0) /
              totalFills
            : entries.reduce((sum, a) => sum + (a[key] ?? 0), 0) / entries.length;
    const ledgerMatchPct = weighted('alpaca_match_pct');
    const ledgerAllTimeMatchPct = weighted('alpaca_all_time_match_pct');
    const latestDate = entries.reduce(
        (latest, a) => (a.as_of_date > latest ? a.as_of_date : latest),
        entries[0]?.as_of_date ?? '',
    );

    return {
        auditedCount: entries.length,
        totalFills,
        ledgerMatchPct,
        ledgerAllTimeMatchPct,
        latestDate,
    };
}

/**
 * The evidence items that sit beside the page title: audited strategies,
 * verified fills, independent ledger match rate, the audit date, and the way to the full
 * ledger. Inline rather than a panel — the header is a bar, not a card.
 */
export function LeaderboardReceiptsStrip({
    audits,
    latestSeal,
}: {
    audits: Record<string, PortfolioTrustAudit>;
    latestSeal?: DailyLedgerSeal | null;
}) {
    const receipts = summarizeReceipts(audits);
    const chainLabel = latestSeal
        ? latestSeal.ots_status === 'CONFIRMED' && latestSeal.btc_block_height
            ? `Base + BTC #${latestSeal.btc_block_height.toLocaleString('en-US')}`
            : `Base anchored · BTC pending`
        : null;

    return (
        <div
            data-testid="receipts-summary"
            className="flex flex-wrap items-center gap-x-3 gap-y-1 pointer-coarse:gap-y-5 text-xs font-normal font-mono text-muted min-w-0"
        >
            {receipts ? (
                <>
                    <span className="paper-slot px-2 py-1 text-ink whitespace-nowrap">
                        {receipts.auditedCount} audited
                    </span>
                    <span className="paper-slot px-2 py-1 whitespace-nowrap">
                        {receipts.totalFills.toLocaleString('en-US')} fills
                    </span>
                    <span className="paper-slot px-2 py-1 whitespace-nowrap">
                        independent ledger {receipts.ledgerMatchPct.toFixed(0)}%
                    </span>
                    <span className="paper-slot px-2 py-1 whitespace-nowrap">
                        since Dec 14 · all-time {receipts.ledgerAllTimeMatchPct.toFixed(0)}%
                    </span>
                    <span className="paper-slot px-2 py-1 whitespace-nowrap">
                        As of {receipts.latestDate}
                    </span>
                </>
            ) : (
                <span className="paper-slot px-2 py-1 whitespace-nowrap">
                    Live SPY audit pending post-close run
                </span>
            )}
            {chainLabel ? (
                <Link
                    to="/audits"
                    className="paper-slot pointer-coarse:relative pointer-coarse:before:absolute pointer-coarse:before:inset-x-0 pointer-coarse:before:-inset-y-2.5 pointer-coarse:before:content-[''] px-2 py-1 text-success hover:underline whitespace-nowrap"
                >
                    {chainLabel}
                </Link>
            ) : null}
            <Link
                to="/audits"
                className="paper-slot pointer-coarse:relative pointer-coarse:before:absolute pointer-coarse:before:inset-x-0 pointer-coarse:before:-inset-y-2.5 pointer-coarse:before:content-[''] px-2 py-1 text-accent hover:underline whitespace-nowrap"
                aria-label="Open the full ledger of audit receipts"
            >
                Ledger receipts ›
            </Link>
        </div>
    );
}
