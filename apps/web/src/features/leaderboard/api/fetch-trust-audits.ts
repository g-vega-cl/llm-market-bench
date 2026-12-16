import type { PortfolioTrustAudit } from '@llm-market-bench/database';
import { isArchivedPortfolio } from '~/features/portfolios/lib/config';
import { getDbServerClient } from '~/lib/db';

const TRUST_AUDIT_COLUMNS = [
    'portfolio_id',
    'as_of_date',
    'computed_at',
    'verdict',
    'verdict_reason',
    'live_days',
    'days_needed',
    'total_trades',
    'last_trade_at',
    'portfolio_return_pct',
    'spy_return_pct',
    'excess_return_pct',
    'max_drawdown_pct',
    'info_ratio',
    'capm_alpha_annualized',
    'capm_beta',
    'p_hac',
    'p_boot',
    'p_seq',
    'q_bh',
    'p_holm',
    'cohort_size',
    'is_decaying',
    'cusum_z',
    'rolling_60d_excess_pct',
    'up_day_excess_bps',
    'down_day_excess_bps',
    'alpaca_match_pct',
    'alpaca_all_time_match_pct',
    'auditor_passed',
    'auditor_checked_at',
].join(', ');

export function filterOutArchivedAudits(
    audits: Record<string, PortfolioTrustAudit>,
    ownerById: Record<string, string>,
): Record<string, PortfolioTrustAudit> {
    const out: Record<string, PortfolioTrustAudit> = {};
    for (const [portfolioId, audit] of Object.entries(audits)) {
        const ownerId = ownerById[portfolioId];
        // Fail closed: an audit whose owner we cannot resolve is not proven active.
        if (!ownerId || isArchivedPortfolio(ownerId)) continue;
        out[portfolioId] = audit;
    }
    return out;
}

export async function fetchTrustAudits(): Promise<Record<string, PortfolioTrustAudit>> {
    try {
        const db = getDbServerClient();
        const { data, error } = await db
            .from('portfolio_trust_audits')
            .select(TRUST_AUDIT_COLUMNS)
            .limit(200);

        if (error) {
            console.error('Error in fetchTrustAudits:', error);
            return {};
        }

        const audits: Record<string, PortfolioTrustAudit> = {};
        for (const row of (data ?? []) as unknown as PortfolioTrustAudit[]) {
            if (row && typeof row.portfolio_id === 'string') {
                audits[row.portfolio_id] = row;
            }
        }

        const auditIds = Object.keys(audits);
        if (auditIds.length === 0) return audits;

        const { data: portfolioRows, error: portfoliosError } = await db
            .from('portfolios')
            .select('id, owner_id')
            .in('id', auditIds);
        if (portfoliosError || !Array.isArray(portfolioRows)) {
            // Fail closed like an audits fetch error: without owners we cannot hide archived rows.
            console.error('Error loading portfolio owners for trust audits:', portfoliosError);
            return {};
        }

        const ownerById: Record<string, string> = {};
        for (const row of portfolioRows as unknown as Array<{ id: string; owner_id: string }>) {
            if (row && typeof row.id === 'string' && typeof row.owner_id === 'string') {
                ownerById[row.id] = row.owner_id;
            }
        }
        return filterOutArchivedAudits(audits, ownerById);
    } catch (err) {
        console.error('Unexpected error in fetchTrustAudits:', err);
        return {};
    }
}
