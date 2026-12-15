import type {
    ArenaPayload,
    ArenaPortfolioMeta,
    ArenaTradeReceipt,
    PortfolioTrustAudit,
    PortfolioTrustHistoryRow,
    StrategyTrustVerdict,
} from '@llm-market-bench/database';
import type {
    BenchmarkDataPoint,
    ComparisonPayload,
} from '~/features/portfolios/api/fetch-portfolios';
import { getModelDisplayInfo } from './model-helper';

export interface ArenaSeriesColor {
    stroke: string;
    swatchClass: string;
}

export const ARENA_COLOR_PALETTE: ArenaSeriesColor[] = [
    { stroke: '#68d391', swatchClass: 'bg-success' },
    { stroke: '#f0a830', swatchClass: 'bg-accent' },
    { stroke: '#38bdf8', swatchClass: 'bg-sky-400' },
    { stroke: '#c084fc', swatchClass: 'bg-purple-400' },
    { stroke: '#fb7185', swatchClass: 'bg-rose-400' },
    { stroke: '#2dd4bf', swatchClass: 'bg-teal-400' },
    { stroke: '#facc15', swatchClass: 'bg-yellow-400' },
    { stroke: '#818cf8', swatchClass: 'bg-indigo-400' },
];

export interface ArenaCurveState {
    portfolioId: string;
    name: string;
    trustRank: number | null;
    status: 'active' | 'entering' | 'exiting';
    color: ArenaSeriesColor;
    points: Array<{ date: string; excessPct: number }>;
    latestExcessPct: number | null;
    auditRow: PortfolioTrustHistoryRow | null;
}

export interface ArenaFrame {
    sessionIndex: number;
    totalSessions: number;
    currentDate: string;
    activeTop5: PortfolioTrustHistoryRow[];
    enteringIds: string[];
    exitingIds: string[];
    curves: ArenaCurveState[];
    visibleTrades: ArenaTradeReceipt[];
    hasExactSessionFills: boolean;
    yMin: number;
    yMax: number;
}

export const ARENA_WINDOW_CALENDAR_DAYS = 180;
export const ARENA_MIN_LIVE_DAYS = 60;
export const ARENA_MIN_TRADES = 10;
export const ARENA_MIN_ALPACA_MATCH_PCT = 95;

export interface SpyBenchmarkPoint {
    date: string;
    price: number;
    cumReturnPct: number;
}

export const VERDICT_TIER: Record<StrategyTrustVerdict, number> = {
    PROMOTED: 0,
    'COLLECTING DATA': 1,
    'NO EDGE': 2,
    DECAYING: 3,
};

function compareNumbersDesc(a: number, b: number): number {
    return b - a;
}

export interface TrustRankComparable {
    portfolio_id: string;
    verdict: StrategyTrustVerdict;
    p_seq: number;
    excess_return_pct: number;
    alpaca_match_pct: number;
    live_days: number;
}

/** Shared canonical rank comparator aligned with strategy_trust.rank_trust_cohort. */
export function compareTrustMetrics(a: TrustRankComparable, b: TrustRankComparable): number {
    const tierA = VERDICT_TIER[a.verdict] ?? 4;
    const tierB = VERDICT_TIER[b.verdict] ?? 4;
    return (
        tierA - tierB ||
        a.p_seq - b.p_seq ||
        compareNumbersDesc(a.excess_return_pct, b.excess_return_pct) ||
        compareNumbersDesc(a.alpaca_match_pct, b.alpaca_match_pct) ||
        compareNumbersDesc(a.live_days, b.live_days) ||
        a.portfolio_id.localeCompare(b.portfolio_id)
    );
}

/** Arena cohort gate: 60+ live sessions (~90 calendar days), 10+ trades, >=95% Alpaca receipt match, auditor pass, non-collecting/non-decaying. */
export function isArenaEligible(audit: PortfolioTrustAudit): boolean {
    return (
        audit.live_days >= ARENA_MIN_LIVE_DAYS &&
        audit.total_trades >= ARENA_MIN_TRADES &&
        audit.alpaca_match_pct >= ARENA_MIN_ALPACA_MATCH_PCT &&
        audit.auditor_passed !== false &&
        audit.verdict !== 'COLLECTING DATA' &&
        audit.verdict !== 'DECAYING'
    );
}

export function filterArenaEligibleAudits(
    trustAudits: Record<string, PortfolioTrustAudit>,
): PortfolioTrustAudit[] {
    return Object.values(trustAudits).filter(isArenaEligible);
}

/** Keep unique sorted YYYY-MM-DD sessions within the inclusive `windowDays` calendar span ending at the latest session. */
export function filterSessionsToCalendarWindow(
    sessions: string[],
    windowDays: number = ARENA_WINDOW_CALENDAR_DAYS,
): string[] {
    const sorted = Array.from(new Set(sessions.map((d) => d.slice(0, 10)).filter(Boolean))).sort();
    if (sorted.length === 0) return [];
    const latestMs = Date.parse(`${sorted[sorted.length - 1]}T00:00:00Z`);
    if (!Number.isFinite(latestMs)) return sorted;
    const cutoffIso = new Date(latestMs - Math.max(0, windowDays - 1) * 86_400_000)
        .toISOString()
        .slice(0, 10);
    return sorted.filter((d) => d >= cutoffIso);
}

/** Build cumulative SPY return (%) aligned to arena sessions and anchored at 0.00% on the first session. */
export function buildAlignedSpyReturnSeries(
    sessions: string[],
    spySeries: BenchmarkDataPoint[],
): SpyBenchmarkPoint[] {
    if (sessions.length === 0 || spySeries.length === 0) return [];
    const priceByDate = new Map<string, number>();
    for (const pt of spySeries) {
        const iso = pt.date?.slice(0, 10);
        if (iso && Number.isFinite(pt.price) && pt.price > 0) {
            priceByDate.set(iso, pt.price);
        }
    }
    const aligned = sessions
        .map((date) => {
            const price = priceByDate.get(date);
            return price !== undefined ? { date, price } : null;
        })
        .filter((pt): pt is { date: string; price: number } => pt !== null);
    if (aligned.length === 0) return [];
    const basePrice = aligned[0].price;
    return aligned.map((pt) => ({
        date: pt.date,
        price: pt.price,
        cumReturnPct: Math.round(((pt.price - basePrice) / basePrice) * 10000) / 100,
    }));
}

export function rankTrustAudits(audits: PortfolioTrustAudit[]): PortfolioTrustAudit[] {
    return [...audits].sort(compareTrustMetrics);
}

/**
 * Compute active excess return vs SPY (%) for one portfolio over overlapping dates,
 * anchored at 0.00% on the portfolio's first session inside the window.
 */
export function buildExcessReturnSeries(
    performance: Array<{ date: string; totalEquity: number }>,
    spySeries: BenchmarkDataPoint[],
): Array<{ date: string; excessPct: number }> {
    const spyByDate = new Map<string, number>();
    for (const pt of spySeries) {
        if (pt.date && Number.isFinite(pt.price) && pt.price > 0) {
            spyByDate.set(pt.date.slice(0, 10), pt.price);
        }
    }

    const aligned: Array<{ date: string; eq: number; spy: number }> = [];
    for (const pt of performance) {
        const d = pt.date.slice(0, 10);
        const spyPx = spyByDate.get(d);
        if (spyPx && Number.isFinite(pt.totalEquity) && pt.totalEquity > 0) {
            aligned.push({ date: d, eq: pt.totalEquity, spy: spyPx });
        }
    }
    aligned.sort((a, b) => a.date.localeCompare(b.date));
    if (aligned.length === 0) return [];

    const baseEq = aligned[0].eq;
    const baseSpy = aligned[0].spy;
    return aligned.map((row) => {
        const portPct = ((row.eq - baseEq) / baseEq) * 100;
        const spyPct = ((row.spy - baseSpy) / baseSpy) * 100;
        return {
            date: row.date,
            excessPct: Math.round((portPct - spyPct) * 100) / 100,
        };
    });
}

export function assignArenaColors(payload: ArenaPayload): Record<string, ArenaSeriesColor> {
    const orderedIds: string[] = [];
    const seen = new Set<string>();
    // Latest session Top 5 get the primary palette slots first so the settled frame looks crisp.
    for (let i = payload.sessions.length - 1; i >= 0; i--) {
        const rows = payload.dailyTop5[payload.sessions[i]] ?? [];
        for (const row of rows) {
            if (!seen.has(row.portfolio_id)) {
                seen.add(row.portfolio_id);
                orderedIds.push(row.portfolio_id);
            }
        }
    }
    const colors: Record<string, ArenaSeriesColor> = {};
    orderedIds.forEach((id, idx) => {
        colors[id] = ARENA_COLOR_PALETTE[idx % ARENA_COLOR_PALETTE.length];
    });
    return colors;
}

function computeWindowYBounds(payload: ArenaPayload): { yMin: number; yMax: number } {
    let minVal = -4;
    let maxVal = 4;
    for (const pts of Object.values(payload.excessSeries)) {
        for (const pt of pts) {
            if (Number.isFinite(pt.excessPct)) {
                if (pt.excessPct < minVal) minVal = pt.excessPct;
                if (pt.excessPct > maxVal) maxVal = pt.excessPct;
            }
        }
    }
    const pad = Math.max(2, Math.ceil((maxVal - minVal) * 0.12));
    return {
        yMin: Math.floor(minVal - pad),
        yMax: Math.ceil(maxVal + pad),
    };
}

function buildCurveItem(
    payload: ArenaPayload,
    row: PortfolioTrustHistoryRow,
    currentDate: string,
    status: 'active' | 'entering' | 'exiting',
    color: ArenaSeriesColor,
): ArenaCurveState {
    const pts = (payload.excessSeries[row.portfolio_id] ?? []).filter(
        (pt) => pt.date <= currentDate,
    );
    const meta = payload.portfolios[row.portfolio_id];
    const fallbackExcess = status === 'exiting' ? null : row.excess_return_pct;
    return {
        portfolioId: row.portfolio_id,
        name: meta?.name ?? row.portfolio_id.slice(0, 8),
        trustRank: status === 'exiting' ? null : row.trust_rank,
        status,
        color,
        points: pts,
        latestExcessPct: pts.length > 0 ? pts[pts.length - 1].excessPct : fallbackExcess,
        auditRow: row,
    };
}

function selectVisibleTrades(
    trades: ArenaTradeReceipt[],
    scopeIds: Set<string>,
    tapeMode: 'playhead' | 'latest',
    currentDate: string,
    selectedPortfolioId: string | null,
): ArenaTradeReceipt[] {
    return trades
        .filter((tr) => {
            if (!scopeIds.has(tr.portfolio_id)) return false;
            if (selectedPortfolioId && tr.portfolio_id !== selectedPortfolioId) return false;
            return tapeMode === 'latest' || tr.executed_at.slice(0, 10) <= currentDate;
        })
        .sort((a, b) => b.executed_at.localeCompare(a.executed_at))
        .slice(0, 12);
}

export function buildArenaFrame(
    payload: ArenaPayload,
    rawSessionIndex: number,
    tapeMode: 'playhead' | 'latest',
    selectedPortfolioId: string | null,
): ArenaFrame {
    const totalSessions = payload.sessions.length;
    if (totalSessions === 0) {
        return {
            sessionIndex: 0,
            totalSessions: 0,
            currentDate: '',
            activeTop5: [],
            enteringIds: [],
            exitingIds: [],
            curves: [],
            visibleTrades: [],
            hasExactSessionFills: false,
            yMin: -6,
            yMax: 6,
        };
    }

    const sessionIndex = Math.max(0, Math.min(rawSessionIndex, totalSessions - 1));
    const currentDate = payload.sessions[sessionIndex];
    const prevDate = sessionIndex > 0 ? payload.sessions[sessionIndex - 1] : null;
    const latestDate = payload.sessions[totalSessions - 1];

    const activeTop5 = [...(payload.dailyTop5[currentDate] ?? [])].sort(
        (a, b) => a.trust_rank - b.trust_rank,
    );
    const prevTop5 = prevDate ? (payload.dailyTop5[prevDate] ?? []) : [];
    const latestTop5 = payload.dailyTop5[latestDate] ?? [];

    const activeIds = new Set(activeTop5.map((r) => r.portfolio_id));
    const prevIds = new Set(prevTop5.map((r) => r.portfolio_id));
    const enteringIds = prevDate
        ? activeTop5.filter((r) => !prevIds.has(r.portfolio_id)).map((r) => r.portfolio_id)
        : [];
    const exitingRows = prevDate ? prevTop5.filter((r) => !activeIds.has(r.portfolio_id)) : [];
    const exitingIds = exitingRows.map((r) => r.portfolio_id);

    const colors = assignArenaColors(payload);
    const activeCurves = activeTop5.map((row) =>
        buildCurveItem(
            payload,
            row,
            currentDate,
            enteringIds.includes(row.portfolio_id) ? 'entering' : 'active',
            colors[row.portfolio_id] ?? ARENA_COLOR_PALETTE[0],
        ),
    );
    const exitingCurves = exitingRows.map((row) =>
        buildCurveItem(
            payload,
            row,
            currentDate,
            'exiting',
            colors[row.portfolio_id] ?? ARENA_COLOR_PALETTE[0],
        ),
    );

    const scopeIds =
        tapeMode === 'latest'
            ? new Set(latestTop5.map((r) => r.portfolio_id))
            : new Set(activeTop5.map((r) => r.portfolio_id));
    const visibleTrades = selectVisibleTrades(
        payload.trades,
        scopeIds,
        tapeMode,
        currentDate,
        selectedPortfolioId,
    );
    const hasExactSessionFills =
        tapeMode === 'latest'
            ? visibleTrades.length > 0
            : visibleTrades.some((tr) => tr.executed_at.slice(0, 10) === currentDate);
    const { yMin, yMax } = computeWindowYBounds(payload);

    return {
        sessionIndex,
        totalSessions,
        currentDate,
        activeTop5,
        enteringIds,
        exitingIds,
        curves: [...activeCurves, ...exitingCurves],
        visibleTrades,
        hasExactSessionFills,
        yMin,
        yMax,
    };
}

export function buildFallbackArenaPayload({
    comparison,
    trustAudits,
    trades,
}: {
    comparison: ComparisonPayload | undefined;
    trustAudits: Record<string, PortfolioTrustAudit>;
    trades: ArenaTradeReceipt[];
}): ArenaPayload {
    const spySeries = comparison?.benchmarkData?.SPY ?? [];
    const sessions = filterSessionsToCalendarWindow(
        spySeries.map((pt) => pt.date.slice(0, 10)),
        ARENA_WINDOW_CALENDAR_DAYS,
    );
    const ranked = rankTrustAudits(filterArenaEligibleAudits(trustAudits));
    const top5 = ranked.slice(0, 5);

    const portfolios: Record<string, ArenaPortfolioMeta> = {};
    const compById = new Map((comparison?.portfolios ?? []).map((p) => [p.portfolioId, p]));
    for (const p of comparison?.portfolios ?? []) {
        const info = getModelDisplayInfo(p.ownerId);
        portfolios[p.portfolioId] = {
            portfolio_id: p.portfolioId,
            owner_id: p.ownerId,
            name: info.name,
            entity_type: info.entityType,
            category_label: info.categoryLabel,
        };
    }

    const windowStart = sessions[0] ?? '';
    const excessSeries: Record<string, Array<{ date: string; excessPct: number }>> = {};
    for (const audit of top5) {
        const comp = compById.get(audit.portfolio_id);
        if (!comp) continue;
        const windowedPerf = windowStart
            ? comp.performance.filter((pt) => pt.date.slice(0, 10) >= windowStart)
            : comp.performance;
        excessSeries[audit.portfolio_id] = buildExcessReturnSeries(windowedPerf, spySeries);
    }

    const earliestCurveDate = Object.values(excessSeries)
        .map((pts) => pts[0]?.date)
        .filter((d): d is string => Boolean(d))
        .sort()[0];
    const trimmedSessions = earliestCurveDate
        ? sessions.filter((d) => d >= earliestCurveDate)
        : sessions;

    const dailyTop5: Record<string, PortfolioTrustHistoryRow[]> = {};
    for (const sessionDate of trimmedSessions) {
        const rowsForDay: PortfolioTrustHistoryRow[] = [];
        top5.forEach((audit, idx) => {
            const pts = excessSeries[audit.portfolio_id] ?? [];
            const firstDate = pts[0]?.date;
            if (firstDate && firstDate > sessionDate) return;
            const latestPt = [...pts].reverse().find((pt) => pt.date <= sessionDate);
            rowsForDay.push({
                session_date: sessionDate,
                portfolio_id: audit.portfolio_id,
                trust_rank: idx + 1,
                verdict: audit.verdict,
                live_days: audit.live_days,
                days_needed: audit.days_needed,
                total_trades: audit.total_trades,
                excess_return_pct: latestPt?.excessPct ?? audit.excess_return_pct,
                p_seq: audit.p_seq,
                q_bh: audit.q_bh,
                alpaca_match_pct: audit.alpaca_match_pct,
            });
        });
        dailyTop5[sessionDate] = rowsForDay;
    }

    return {
        sessions: trimmedSessions,
        dailyTop5,
        excessSeries,
        trades,
        portfolios,
    };
}
