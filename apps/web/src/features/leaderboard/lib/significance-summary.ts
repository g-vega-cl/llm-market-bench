import type { PortfolioTrustAudit } from '@llm-market-bench/database';
import { ARENA_MIN_LIVE_DAYS, ARENA_MIN_TRADES } from './arena-timeline';

export interface SignificanceSummary {
    auditedCount: number;
    promotedCount: number;
    best: {
        excessReturnPct: number;
        beta: number;
        pSeq: number;
        qBh: number;
        liveDays: number;
        daysNeeded: number | null;
    };
}

export interface SignificanceLines {
    count: string;
    best: string;
}

function isFiniteNumber(value: unknown): value is number {
    return typeof value === 'number' && Number.isFinite(value);
}

/**
 * Read-only summary of the materialised trust audits: how many books clear the
 * promotion bar, and the strongest candidate (lowest peek-safe p_seq). Every
 * number is a stored column; nothing is recomputed here.
 */
export function summarizeSignificance(
    audits: Record<string, PortfolioTrustAudit>,
): SignificanceSummary | null {
    const entries = Object.values(audits).filter(
        (audit): audit is PortfolioTrustAudit => audit != null && typeof audit === 'object',
    );
    if (entries.length === 0) return null;

    const promotedCount = entries.filter((audit) => audit.verdict === 'PROMOTED').length;
    const eligible = entries.filter(
        (audit) =>
            isFiniteNumber(audit.p_seq) &&
            isFiniteNumber(audit.excess_return_pct) &&
            isFiniteNumber(audit.capm_beta) &&
            isFiniteNumber(audit.q_bh),
    );
    if (eligible.length === 0) return null;

    const best = [...eligible].sort((a, b) => {
        if (a.p_seq !== b.p_seq) return a.p_seq - b.p_seq;
        if (a.excess_return_pct !== b.excess_return_pct) {
            return b.excess_return_pct - a.excess_return_pct;
        }
        const aDays = isFiniteNumber(a.live_days) ? a.live_days : 0;
        const bDays = isFiniteNumber(b.live_days) ? b.live_days : 0;
        if (aDays !== bDays) return bDays - aDays;
        if (a.portfolio_id === b.portfolio_id) return 0;
        return a.portfolio_id < b.portfolio_id ? -1 : 1;
    })[0];

    return {
        auditedCount: entries.length,
        promotedCount,
        best: {
            excessReturnPct: best.excess_return_pct,
            beta: best.capm_beta,
            pSeq: best.p_seq,
            qBh: best.q_bh,
            liveDays: isFiniteNumber(best.live_days) ? best.live_days : 0,
            daysNeeded:
                isFiniteNumber(best.days_needed) && best.days_needed > 0 ? best.days_needed : null,
        },
    };
}

function formatSignedPct(value: number): string {
    const rounded = Math.round(value * 10) / 10;
    const sign = rounded >= 0 ? '+' : '-';
    return `${sign}${Math.abs(rounded).toFixed(1)}%`;
}

function formatBeta(value: number): string {
    const rounded = Math.round(value * 100) / 100;
    return (rounded === 0 ? 0 : rounded).toFixed(2);
}

export interface NextVerdictCandidate {
    portfolioId: string;
    liveDays: number;
    totalTrades: number;
    ledgerMatchPct: number;
    sessionsShort: number;
    tradesShort: number;
}

export interface NextVerdictSummary {
    auditedCount: number;
    collectingCount: number;
    next: NextVerdictCandidate | null;
}

/**
 * Distance to the verdict gate for the collecting cohort: the nearest
 * `COLLECTING DATA` book by missing gate counts (60 sessions, 10 trades).
 * Reads stored columns only; never projects `days_needed`.
 */
export function summarizeNextVerdict(
    audits: Record<string, PortfolioTrustAudit>,
): NextVerdictSummary | null {
    const entries = Object.values(audits).filter(
        (audit): audit is PortfolioTrustAudit => audit != null && typeof audit === 'object',
    );
    if (entries.length === 0) return null;

    const collecting = entries.filter((audit) => audit.verdict === 'COLLECTING DATA');
    if (collecting.length === 0) {
        return { auditedCount: entries.length, collectingCount: 0, next: null };
    }

    const candidates: NextVerdictCandidate[] = collecting.map((audit) => {
        const liveDays = isFiniteNumber(audit.live_days) ? Math.max(0, audit.live_days) : 0;
        const totalTrades = isFiniteNumber(audit.total_trades)
            ? Math.max(0, audit.total_trades)
            : 0;
        return {
            portfolioId: audit.portfolio_id,
            liveDays,
            totalTrades,
            ledgerMatchPct: isFiniteNumber(audit.alpaca_match_pct) ? audit.alpaca_match_pct : 0,
            sessionsShort: Math.max(0, ARENA_MIN_LIVE_DAYS - liveDays),
            tradesShort: Math.max(0, ARENA_MIN_TRADES - totalTrades),
        };
    });
    candidates.sort(
        (a, b) =>
            a.sessionsShort + a.tradesShort - (b.sessionsShort + b.tradesShort) ||
            b.liveDays - a.liveDays ||
            b.ledgerMatchPct - a.ledgerMatchPct ||
            a.portfolioId.localeCompare(b.portfolioId),
    );

    return {
        auditedCount: entries.length,
        collectingCount: collecting.length,
        next: candidates[0],
    };
}

export function formatNextVerdictGap(
    next: Pick<NextVerdictCandidate, 'sessionsShort' | 'tradesShort'>,
): string {
    const parts: string[] = [];
    if (next.sessionsShort > 0) {
        parts.push(`${next.sessionsShort} ${next.sessionsShort === 1 ? 'session' : 'sessions'}`);
    }
    if (next.tradesShort > 0) {
        parts.push(`${next.tradesShort} ${next.tradesShort === 1 ? 'trade' : 'trades'}`);
    }
    return parts.length > 0 ? `in ${parts.join(' + ')}` : 'due';
}

export function formatLedgerMatchPct(value: number): string {
    if (!Number.isFinite(value)) return '0%';
    const rounded = Math.round(value * 10) / 10;
    return `${rounded.toFixed(1).replace(/\.0$/, '')}%`;
}

export function formatSignificanceLines(summary: SignificanceSummary): SignificanceLines {
    const horizon = summary.best.daysNeeded
        ? `${summary.best.liveDays}/${summary.best.daysNeeded} sessions`
        : `${summary.best.liveDays} sessions`;
    return {
        count: `${summary.promotedCount} of ${summary.auditedCount} pass the promotion bar`,
        best: `Best of ${summary.auditedCount}: ${formatSignedPct(summary.best.excessReturnPct)} vs SPY · β ${formatBeta(summary.best.beta)} · p-seq ${summary.best.pSeq.toFixed(3)} · q-BH ${summary.best.qBh.toFixed(3)} · ${horizon}`,
    };
}
