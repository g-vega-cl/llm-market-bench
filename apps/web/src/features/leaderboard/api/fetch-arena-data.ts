import type {
    ArenaPayload,
    ArenaPortfolioMeta,
    ArenaTradeReceipt,
    PortfolioTrustAudit,
    PortfolioTrustHistoryRow,
} from '@llm-market-bench/database';
import { modelForPortfolioSlot } from '~/config/models';
import type { ComparisonPayload } from '~/features/portfolios/api/fetch-portfolios';
import {
    isArchivedPortfolio,
    isContinuousBookOwner,
    isLiveTraderOwner,
} from '~/features/portfolios/lib/config';
import { type DbClient, getDbServerClient } from '~/lib/db';
import {
    ARENA_WINDOW_CALENDAR_DAYS,
    buildExcessReturnSeries,
    buildFallbackArenaPayload,
    compareExcessDesc,
    filterSessionsToCalendarWindow,
} from '../lib/arena-timeline';
import { getArenaPortfolioMeta } from '../lib/model-helper';

const MAX_REASONING_CHARS = 200;
const ARENA_HISTORY_QUERY_LIMIT = 4000;
const ARENA_TRADES_PAGE_SIZE = 1000;
const ARENA_TRADES_MAX_PAGES = 100;
const ARENA_LIVE_TRADES_QUERY_LIMIT = 400;
const IN_FILTER_CHUNK_SIZE = 100;

async function fetchInChunks<T>(
    ids: string[],
    fetcher: (chunk: string[]) => Promise<T[]>,
): Promise<T[]> {
    if (ids.length === 0) return [];
    const chunks: string[][] = [];
    for (let i = 0; i < ids.length; i += IN_FILTER_CHUNK_SIZE) {
        chunks.push(ids.slice(i, i + IN_FILTER_CHUNK_SIZE));
    }
    const batches = await Promise.all(chunks.map(fetcher));
    return batches.flat();
}

interface RawTradeRow {
    id: string;
    portfolio_id: string;
    ticker: string;
    signal: string;
    quantity: number;
    price: number;
    executed_at: string;
    alpaca_status: string | null;
    alpaca_order_id: string | null;
    decision_id: string | null;
    reasoning?: string | null;
}

interface RawDecisionRow {
    id: string;
    trade_id: string | null;
    ticker: string;
    signal: string;
    model_name?: string | null;
    reasoning: string | null;
    created_at: string;
}

interface RawAnchorRow {
    trade_id: string | null;
    tx_hash: string;
    anchor_lag_seconds: number | null;
}

function excerptReasoning(raw: string | null | undefined): string {
    if (!raw) return 'Execution thesis recorded in full portfolio ledger.';
    const compact = raw.replace(/\s+/g, ' ').trim();
    if (compact.length <= MAX_REASONING_CHARS) return compact;
    return `${compact.slice(0, MAX_REASONING_CHARS - 1).trimEnd()}…`;
}

async function fetchTrustHistoryRows(): Promise<PortfolioTrustHistoryRow[]> {
    try {
        const db = getDbServerClient();
        const { data, error } = await db
            // biome-ignore lint/suspicious/noExplicitAny: Table lands with migration 20261214170000
            .from('portfolio_trust_audit_history' as any)
            .select(
                'session_date, portfolio_id, trust_rank, verdict, live_days, days_needed, total_trades, excess_return_pct, p_seq, q_bh, alpaca_match_pct',
            )
            .order('session_date', { ascending: false })
            .order('excess_return_pct', { ascending: false })
            .limit(ARENA_HISTORY_QUERY_LIMIT);

        if (error || !Array.isArray(data)) {
            return [];
        }
        const mapped = (data as unknown as PortfolioTrustHistoryRow[]).map((row) => ({
            ...row,
            session_date: String(row.session_date).slice(0, 10),
            trust_rank: Number(row.trust_rank),
            live_days: Number(row.live_days),
            days_needed: row.days_needed !== null ? Number(row.days_needed) : null,
            total_trades: Number(row.total_trades),
            excess_return_pct: Number(row.excess_return_pct),
            p_seq: Number(row.p_seq),
            q_bh: Number(row.q_bh),
            alpaca_match_pct: Number(row.alpaca_match_pct),
        }));

        // Fail closed when the owner lookup fails or cannot resolve a row's owner.
        const ids = Array.from(new Set(mapped.map((row) => row.portfolio_id).filter(Boolean)));
        const owners = await fetchAllPortfolioOwners(ids);
        if (owners === null) return [];
        const ownerById = new Map(owners.map((o) => [o.id, o.owner_id]));
        return mapped.filter((row) => {
            const owner = ownerById.get(row.portfolio_id);
            return Boolean(owner) && !isArchivedPortfolio(owner ?? null);
        });
    } catch (err) {
        console.error('Error in fetchTrustHistoryRows:', err);
        return [];
    }
}

interface DecisionIndex {
    byDecisionId: Map<string, string>;
    byTradeId: Map<string, string>;
    byTicker: Map<
        string,
        Array<{ signal: string; modelName: string; reasoning: string; ts: number }>
    >;
}

function indexByTicker(
    rows: RawDecisionRow[],
): Map<string, Array<{ signal: string; modelName: string; reasoning: string; ts: number }>> {
    const byTicker = new Map<
        string,
        Array<{ signal: string; modelName: string; reasoning: string; ts: number }>
    >();
    for (const row of rows) {
        if (!row.ticker || !row.reasoning) continue;
        const list = byTicker.get(row.ticker) ?? [];
        list.push({
            signal: row.signal,
            modelName: (row.model_name ?? '').toLowerCase(),
            reasoning: row.reasoning,
            ts: new Date(row.created_at).getTime(),
        });
        byTicker.set(row.ticker, list);
    }
    return byTicker;
}

function indexDecisionReasonings(
    byIdRows: RawDecisionRow[],
    byTradeRows: RawDecisionRow[],
    byTickerRows: RawDecisionRow[],
): DecisionIndex {
    const byDecisionId = new Map<string, string>();
    const byTradeId = new Map<string, string>();
    for (const row of byIdRows) {
        if (row.id && row.reasoning) byDecisionId.set(row.id, row.reasoning);
        if (row.trade_id && row.reasoning) byTradeId.set(row.trade_id, row.reasoning);
    }
    for (const row of byTradeRows) {
        if (row.trade_id && row.reasoning) byTradeId.set(row.trade_id, row.reasoning);
    }
    return { byDecisionId, byTradeId, byTicker: indexByTicker(byTickerRows) };
}

function resolveReasoningForTrade(
    t: RawTradeRow,
    ownerId: string,
    reasons: DecisionIndex,
): string | undefined {
    const direct =
        (t.decision_id ? reasons.byDecisionId.get(t.decision_id) : undefined) ??
        reasons.byTradeId.get(t.id);
    if (direct) return direct;
    const normOwner = (modelForPortfolioSlot(ownerId) ?? ownerId).toLowerCase();
    const candidates = reasons.byTicker.get(t.ticker) ?? [];
    if (!normOwner || candidates.length === 0) return undefined;
    const tradeTs = new Date(t.executed_at).getTime();
    const nearMatch = candidates.find(
        (c) =>
            c.signal === t.signal &&
            c.modelName === normOwner &&
            Math.abs(c.ts - tradeTs) < 24 * 60 * 60 * 1000,
    );
    return nearMatch?.reasoning;
}

function indexAnchors(rows: RawAnchorRow[]): Map<string, RawAnchorRow> {
    const map = new Map<string, RawAnchorRow>();
    for (const row of rows) {
        if (row.trade_id && !map.has(row.trade_id)) {
            map.set(row.trade_id, row);
        }
    }
    return map;
}

function cleanTradeSnapshotReasoning(raw: string | null | undefined): string | null {
    if (typeof raw !== 'string') return null;
    const trimmed = raw.trim();
    if (!trimmed || trimmed.startsWith('session-')) return null;
    return trimmed;
}

function toArenaTradeReceipt(
    t: RawTradeRow,
    ownerId: string,
    reasons: DecisionIndex,
    anchors: Map<string, RawAnchorRow>,
): ArenaTradeReceipt {
    const rawReason =
        cleanTradeSnapshotReasoning(t.reasoning) ?? resolveReasoningForTrade(t, ownerId, reasons);
    const anchor = anchors.get(t.id);
    const lag = anchor?.anchor_lag_seconds;
    return {
        id: t.id,
        portfolio_id: t.portfolio_id,
        ticker: t.ticker,
        signal: t.signal,
        quantity: Number(t.quantity),
        price: Number(t.price),
        executed_at: t.executed_at,
        alpaca_status: t.alpaca_status,
        alpaca_order_id: t.alpaca_order_id,
        base_tx_hash: anchor?.tx_hash ?? null,
        anchor_lag_seconds: lag !== null && lag !== undefined ? Number(lag) : null,
        reasoning_excerpt: excerptReasoning(rawReason),
    };
}

async function fetchArenaTradePage(
    db: DbClient,
    ids: string[],
    sinceDate: string,
    from: number,
    to: number,
): Promise<RawTradeRow[] | null> {
    let tradesQuery = db
        .from('trades')
        .select(
            'id, portfolio_id, ticker, signal, quantity, price, executed_at, alpaca_status, alpaca_order_id, decision_id, reasoning',
        )
        .in('portfolio_id', ids);

    if (sinceDate) {
        tradesQuery = tradesQuery.gte('executed_at', `${sinceDate}T00:00:00Z`);
    }

    const { data, error } = await tradesQuery
        .order('executed_at', { ascending: false })
        .order('id', { ascending: false })
        .range(from, to);
    if (error || !Array.isArray(data)) return null;
    return data as unknown as RawTradeRow[];
}

async function fetchArenaTradeReceipts(
    portfolioIds: string[],
    sinceDate: string,
    portfolios: Record<string, ArenaPortfolioMeta>,
): Promise<ArenaTradeReceipt[]> {
    if (portfolioIds.length === 0) return [];
    try {
        const db = getDbServerClient();
        const queryTrades = async (
            ids: string[],
            maxRows: number | null,
        ): Promise<RawTradeRow[]> => {
            if (ids.length === 0) return [];
            const rows: RawTradeRow[] = [];
            const target = maxRows ?? Number.POSITIVE_INFINITY;
            for (
                let pageIdx = 0;
                pageIdx < ARENA_TRADES_MAX_PAGES && rows.length < target;
                pageIdx++
            ) {
                const pageSize = Math.min(ARENA_TRADES_PAGE_SIZE, target - rows.length);
                const page = await fetchArenaTradePage(
                    db,
                    ids,
                    sinceDate,
                    rows.length,
                    rows.length + pageSize - 1,
                );
                if (page === null) return [];
                rows.push(...page);
                if (page.length < pageSize) break;
            }
            return rows;
        };

        // High-frequency live-trader fills would otherwise consume the whole
        // row cap and starve the LLM/system trades in the default tape.
        const liveIds: string[] = [];
        const nonLiveIds: string[] = [];
        for (const id of portfolioIds) {
            if (isLiveTraderOwner(portfolios[id]?.owner_id ?? null)) liveIds.push(id);
            else nonLiveIds.push(id);
        }
        const [nonLiveTrades, liveTrades] = await Promise.all([
            queryTrades(nonLiveIds, null),
            queryTrades(liveIds, ARENA_LIVE_TRADES_QUERY_LIMIT),
        ]);
        const trades = [...nonLiveTrades, ...liveTrades];
        if (trades.length === 0) {
            return [];
        }
        const tradeIds = trades.map((t) => t.id);
        const tickers = Array.from(new Set(trades.map((t) => t.ticker).filter(Boolean)));
        const decisionIds = Array.from(
            new Set(trades.map((t) => t.decision_id).filter((id): id is string => Boolean(id))),
        );

        const [decByIdRows, decByTradeRows, decByTickerRes, anchorRows] = await Promise.all([
            fetchInChunks(decisionIds, async (chunk) => {
                const { data } = await db
                    .from('decisions')
                    .select('id, trade_id, ticker, signal, model_name, reasoning, created_at')
                    .in('id', chunk);
                return (data ?? []) as unknown as RawDecisionRow[];
            }),
            fetchInChunks(tradeIds, async (chunk) => {
                const { data } = await db
                    .from('decisions')
                    .select('id, trade_id, ticker, signal, model_name, reasoning, created_at')
                    .in('trade_id', chunk);
                return (data ?? []) as unknown as RawDecisionRow[];
            }),
            tickers.length > 0
                ? db
                      .from('decisions')
                      .select('id, trade_id, ticker, signal, model_name, reasoning, created_at')
                      .in('ticker', tickers)
                      .order('created_at', { ascending: false })
                      .limit(250)
                : Promise.resolve({ data: [], error: null }),
            fetchInChunks(tradeIds, async (chunk) => {
                const { data } = await db
                    // biome-ignore lint/suspicious/noExplicitAny: Table lands with migration 20261214000000
                    .from('ledger_anchor_items' as any)
                    .select('trade_id, tx_hash, anchor_lag_seconds')
                    .in('trade_id', chunk);
                return (data ?? []) as unknown as RawAnchorRow[];
            }),
        ]);

        const reasons = indexDecisionReasonings(
            decByIdRows,
            decByTradeRows,
            (decByTickerRes.data ?? []) as unknown as RawDecisionRow[],
        );
        const anchors = indexAnchors(anchorRows);
        return trades.map((t) =>
            toArenaTradeReceipt(t, portfolios[t.portfolio_id]?.owner_id ?? '', reasons, anchors),
        );
    } catch (err) {
        console.error('Error in fetchArenaTradeReceipts:', err);
        return [];
    }
}

function groupDailyByExcess(historyRows: PortfolioTrustHistoryRow[]): {
    sessions: string[];
    dailyTop5: Record<string, PortfolioTrustHistoryRow[]>;
    unionIds: string[];
} {
    const grouped: Record<string, PortfolioTrustHistoryRow[]> = {};
    for (const row of historyRows) {
        const list = grouped[row.session_date] ?? [];
        list.push(row);
        grouped[row.session_date] = list;
    }

    const sessions = filterSessionsToCalendarWindow(
        Object.keys(grouped),
        ARENA_WINDOW_CALENDAR_DAYS,
    );
    const dailyTop5: Record<string, PortfolioTrustHistoryRow[]> = {};
    const unionSet = new Set<string>();
    for (const sessionDate of sessions) {
        const sorted = [...(grouped[sessionDate] ?? [])].sort(compareExcessDesc);
        const ranked = sorted.map((row, idx) => ({
            ...row,
            trust_rank: idx + 1,
        }));
        dailyTop5[sessionDate] = ranked;
        for (const row of ranked) unionSet.add(row.portfolio_id);
    }
    return { sessions, dailyTop5, unionIds: Array.from(unionSet) };
}

async function fetchAllPortfolioOwners(
    ids: string[],
): Promise<Array<{ id: string; owner_id: string }> | null> {
    if (ids.length === 0) return [];
    try {
        const db = getDbServerClient();
        const { data, error } = await db.from('portfolios').select('id, owner_id').in('id', ids);
        if (error || !Array.isArray(data)) return null;
        return data as unknown as Array<{ id: string; owner_id: string }>;
    } catch (err) {
        console.error('Error in fetchAllPortfolioOwners:', err);
        return null;
    }
}

function buildPortfolioMeta(
    comparison: ComparisonPayload | undefined,
    dbPortfolios: Array<{ id: string; owner_id: string }>,
): Record<string, ArenaPortfolioMeta> {
    const portfolios: Record<string, ArenaPortfolioMeta> = {};
    const verifiedOwners = new Map<string, string>();
    for (const row of dbPortfolios) {
        if (!row.id || !row.owner_id || isArchivedPortfolio(row.owner_id)) continue;
        verifiedOwners.set(row.id, row.owner_id);
        portfolios[row.id] = getArenaPortfolioMeta(row.id, row.owner_id);
    }
    for (const p of comparison?.portfolios ?? []) {
        if (!p.portfolioId || !p.ownerId || isArchivedPortfolio(p.ownerId)) continue;
        const dbOwner = verifiedOwners.get(p.portfolioId);
        if (!dbOwner) continue;
        portfolios[p.portfolioId] = getArenaPortfolioMeta(p.portfolioId, dbOwner);
    }
    return portfolios;
}

function archivedPortfolioIds(rows: Array<{ id: string; owner_id: string }>): Set<string> {
    const ids = new Set<string>();
    for (const row of rows) {
        if (row.id && row.owner_id && isArchivedPortfolio(row.owner_id)) ids.add(row.id);
    }
    return ids;
}

function dropArchivedAudits(
    trustAudits: Record<string, PortfolioTrustAudit>,
    archivedIds: Set<string>,
): Record<string, PortfolioTrustAudit> {
    if (archivedIds.size === 0) return trustAudits;
    const out: Record<string, PortfolioTrustAudit> = {};
    for (const [portfolioId, audit] of Object.entries(trustAudits)) {
        if (!archivedIds.has(portfolioId)) out[portfolioId] = audit;
    }
    return out;
}

function stripArchivedFromPayload(payload: ArenaPayload, archivedIds: Set<string>): ArenaPayload {
    if (archivedIds.size === 0) return payload;
    const dailyTop5: Record<string, PortfolioTrustHistoryRow[]> = {};
    for (const [date, rows] of Object.entries(payload.dailyTop5)) {
        dailyTop5[date] = rows.filter((row) => !archivedIds.has(row.portfolio_id));
    }
    const excessSeries = Object.fromEntries(
        Object.entries(payload.excessSeries).filter(([id]) => !archivedIds.has(id)),
    );
    const portfolios = Object.fromEntries(
        Object.entries(payload.portfolios).filter(([id]) => !archivedIds.has(id)),
    );
    return {
        ...payload,
        dailyTop5,
        excessSeries,
        portfolios,
        trades: payload.trades.filter((trade) => !archivedIds.has(trade.portfolio_id)),
    };
}

function buildSeriesForPortfolio(
    pid: string,
    comparison: ComparisonPayload | undefined,
    sessions: string[],
    dailyTop5: Record<string, PortfolioTrustHistoryRow[]>,
): Array<{ date: string; excessPct: number }> {
    const comp = (comparison?.portfolios ?? []).find((p) => p.portfolioId === pid);
    const spySeries = comparison?.benchmarkData?.SPY ?? [];
    const windowStart = sessions[0] ?? '';
    if (comp && spySeries.length > 0) {
        const windowedPerf = windowStart
            ? comp.performance.filter((pt) => pt.date.slice(0, 10) >= windowStart)
            : comp.performance;
        return buildExcessReturnSeries(
            windowedPerf,
            spySeries,
            isContinuousBookOwner(comp.ownerId),
        );
    }
    return sessions
        .map((d) => {
            const found = (dailyTop5[d] ?? []).find((r) => r.portfolio_id === pid);
            return found ? { date: d, excessPct: found.excess_return_pct } : null;
        })
        .filter((pt): pt is { date: string; excessPct: number } => pt !== null);
}

export async function fetchArenaPayload({
    comparison,
    trustAudits,
}: {
    comparison: ComparisonPayload | undefined;
    trustAudits: Record<string, PortfolioTrustAudit>;
}): Promise<ArenaPayload> {
    const allIds = Array.from(
        new Set([
            ...Object.keys(trustAudits),
            ...(comparison?.portfolios ?? []).map((p) => p.portfolioId).filter(Boolean),
        ]),
    );
    const dbPortfolios = await fetchAllPortfolioOwners(allIds);
    if (dbPortfolios === null) {
        // Fail closed: without owners we cannot prove which portfolios are archived.
        return { sessions: [], dailyTop5: {}, excessSeries: {}, trades: [], portfolios: {} };
    }
    const archivedIds = archivedPortfolioIds(dbPortfolios);
    const ownerById = new Map(dbPortfolios.map((o) => [o.id, o.owner_id]));
    const activeAudits = dropArchivedAudits(trustAudits, archivedIds);
    const portfolios = buildPortfolioMeta(comparison, dbPortfolios);

    // Primary path: plot ALL non-archived portfolios from `comparison` verified in `portfolios`.
    // Fail closed if a portfolio id is missing from the DB owner lookup.
    const spySeries = comparison?.benchmarkData?.SPY ?? [];
    const activeComparisonPortfolios = (comparison?.portfolios ?? []).filter((p) => {
        if (!p.portfolioId || !p.ownerId || p.performance.length === 0) return false;
        const dbOwner = ownerById.get(p.portfolioId);
        return (
            Boolean(dbOwner) &&
            !isArchivedPortfolio(dbOwner ?? null) &&
            !isArchivedPortfolio(p.ownerId)
        );
    });
    if (comparison && spySeries.length > 0 && activeComparisonPortfolios.length > 0) {
        const filteredComparison: ComparisonPayload = {
            ...comparison,
            portfolios: activeComparisonPortfolios,
        };
        const base = buildFallbackArenaPayload({
            comparison: filteredComparison,
            trustAudits: activeAudits,
            trades: [],
        });
        const sinceDate = base.sessions[0] ?? '';
        const tradePortfolioIds = Object.keys(base.excessSeries);
        const trades = await fetchArenaTradeReceipts(tradePortfolioIds, sinceDate, portfolios);
        return stripArchivedFromPayload(
            { ...base, trades, portfolios: { ...portfolios, ...base.portfolios } },
            archivedIds,
        );
    }

    // Fallback when comparison series are unavailable: load trust history rows without trust gating.
    const historyRows = await fetchTrustHistoryRows();
    if (historyRows.length === 0) {
        return stripArchivedFromPayload(
            { sessions: [], dailyTop5: {}, excessSeries: {}, trades: [], portfolios },
            archivedIds,
        );
    }

    const { sessions, dailyTop5, unionIds } = groupDailyByExcess(historyRows);
    const excessSeries: Record<string, Array<{ date: string; excessPct: number }>> = {};
    for (const pid of unionIds) {
        excessSeries[pid] = buildSeriesForPortfolio(pid, comparison, sessions, dailyTop5);
    }

    const trades = await fetchArenaTradeReceipts(unionIds, sessions[0] ?? '', portfolios);
    return stripArchivedFromPayload(
        { sessions, dailyTop5, excessSeries, trades, portfolios },
        archivedIds,
    );
}
