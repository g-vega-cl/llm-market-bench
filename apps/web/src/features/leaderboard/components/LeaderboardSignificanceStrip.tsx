import type { PortfolioTrustAudit } from '@llm-market-bench/database';
import { formatSignificanceLines, summarizeSignificance } from '../lib/significance-summary';

/**
 * The statistical half of the evidence band: how many audited books clear the
 * promotion bar, and the strongest candidate's excess, beta, p-seq, q-BH and
 * session horizon. All values come from the materialised trust audit rows.
 */
export function LeaderboardSignificanceStrip({
    audits,
}: {
    audits: Record<string, PortfolioTrustAudit>;
}) {
    const summary = summarizeSignificance(audits);
    if (!summary) return null;
    const lines = formatSignificanceLines(summary);

    return (
        <div
            data-testid="significance-summary"
            className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs font-normal font-mono text-voxel-muted min-w-0"
        >
            <span className="voxel-trough px-2 py-1 text-voxel-ink">{lines.count}</span>
            <span className="voxel-trough px-2 py-1">{lines.best}</span>
        </div>
    );
}
