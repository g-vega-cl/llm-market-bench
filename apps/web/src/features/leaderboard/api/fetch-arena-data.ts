import type {
    ArenaPayload,
    ArenaPortfolioMeta,
    ArenaTradeReceipt,
    PortfolioTrustAudit,
    PortfolioTrustHistoryRow,
} from '@llm-market-bench/database';
import type { ComparisonPayload } from '~/features/portfolios/api/fetch-portfolios';
import { getDbServerClient } from '~/lib/db';
import {
    buildExcessReturnSeries,
    buildFallbackArenaPayload,
    rankTrustAudits,
} from '../lib/arena-timeline';
import { getModelDisplayInfo } from '../lib/model-helper';

const ARENA_HISTORY_SESSIONS = 90;
const MAX_REASONING_CHARS = 200;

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
            .lte('trust_rank', 5)
            .order('session_date', { ascending: false })
            .order('trust_rank', { ascending: true })
            .limit(ARENA_HISTORY_SESSIONS * 5);

        if (error || !Array.isArray(data)) {
            return [];
        }
        return (data as unknown as PortfolioTrustHistoryRow[]).map((row) => ({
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
    const normOwner = ownerId.toLowerCase();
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

function toArenaTradeReceipt(
    t: RawTradeRow,
    ownerId: string,
    reasons: DecisionIndex,
    anchors: Map<string, RawAnchorRow>,
): ArenaTradeReceipt {
    const rawReason = resolveReasoningForTrade(t, ownerId, reasons);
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

async function fetchArenaTradeReceipts(
    portfolioIds: string[],
    sinceDate: string,
    portfolios: Record<string, ArenaPortfolioMeta>,
): Promise<ArenaTradeReceipt[]> {
    if (portfolioIds.length === 0) return [];
    try {
        const db = getDbServerClient();
        let tradesQuery = db
            .from('trades')
            .select(
                'id, portfolio_id, ticker, signal, quantity, price, executed_at, alpaca_status, alpaca_order_id, decision_id',
            )
            .in('portfolio_id', portfolioIds);

        if (sinceDate) {
            tradesQuery = tradesQuery.gte('executed_at', `${sinceDate}T00:00:00Z`);
        }

        const { data: rawTrades, error: tradesErr } = await tradesQuery
            .order('executed_at', { ascending: false })
            .limit(400);
        if (tradesErr || !Array.isArray(rawTrades) || rawTrades.length === 0) {
            return [];
        }

        const trades = rawTrades as unknown as RawTradeRow[];
        const tradeIds = trades.map((t) => t.id);
        const tickers = Array.from(new Set(trades.map((t) => t.ticker).filter(Boolean)));
        const decisionIds = Array.from(
            new Set(trades.map((t) => t.decision_id).filter((id): id is string => Boolean(id))),
        );

        const [decByIdRes, decByTradeRes, decByTickerRes, anchorRes] = await Promise.all([
            decisionIds.length > 0
                ? db
                      .from('decisions')
                      .select('id, trade_id, ticker, signal, model_name, reasoning, created_at')
                      .in('id', decisionIds)
                : Promise.resolve({ data: [], error: null }),
            db
                .from('decisions')
                .select('id, trade_id, ticker, signal, model_name, reasoning, created_at')
                .in('trade_id', tradeIds),
            tickers.length > 0
                ? db
                      .from('decisions')
                      .select('id, trade_id, ticker, signal, model_name, reasoning, created_at')
                      .in('ticker', tickers)
                      .order('created_at', { ascending: false })
                      .limit(250)
                : Promise.resolve({ data: [], error: null }),
            db
                // biome-ignore lint/suspicious/noExplicitAny: Table lands with migration 20261214000000
                .from('ledger_anchor_items' as any)
                .select('trade_id, tx_hash, anchor_lag_seconds')
                .in('trade_id', tradeIds),
        ]);

        const reasons = indexDecisionReasonings(
            (decByIdRes.data ?? []) as unknown as RawDecisionRow[],
            (decByTradeRes.data ?? []) as unknown as RawDecisionRow[],
            (decByTickerRes.data ?? []) as unknown as RawDecisionRow[],
        );
        const anchors = indexAnchors((anchorRes.data ?? []) as unknown as RawAnchorRow[]);
        return trades.map((t) =>
            toArenaTradeReceipt(t, portfolios[t.portfolio_id]?.owner_id ?? '', reasons, anchors),
        );
    } catch (err) {
        console.error('Error in fetchArenaTradeReceipts:', err);
        return [];
    }
}

function groupDailyTop5(historyRows: PortfolioTrustHistoryRow[]): {
    sessions: string[];
    dailyTop5: Record<string, PortfolioTrustHistoryRow[]>;
    unionIds: string[];
} {
    const grouped: Record<string, PortfolioTrustHistoryRow[]> = {};
    for (const row of historyRows) {
        const list = grouped[row.session_date] ?? [];
        if (list.length < 5) {
            list.push(row);
            grouped[row.session_date] = list;
        }
    }

    const sessions = Object.keys(grouped).sort().slice(-ARENA_HISTORY_SESSIONS);
    const dailyTop5: Record<string, PortfolioTrustHistoryRow[]> = {};
    const unionSet = new Set<string>();
    for (const sessionDate of sessions) {
        const rows = (grouped[sessionDate] ?? []).sort((a, b) => a.trust_rank - b.trust_rank);
        dailyTop5[sessionDate] = rows;
        for (const row of rows) unionSet.add(row.portfolio_id);
    }
    return { sessions, dailyTop5, unionIds: Array.from(unionSet) };
}

async function fetchAllPortfolioOwners(
    ids: string[],
): Promise<Array<{ id: string; owner_id: string }>> {
    if (ids.length === 0) return [];
    try {
        const db = getDbServerClient();
        const { data, error } = await db.from('portfolios').select('id, owner_id').in('id', ids);
        if (error || !Array.isArray(data)) return [];
        return data as unknown as Array<{ id: string; owner_id: string }>;
    } catch (err) {
        console.error('Error in fetchAllPortfolioOwners:', err);
        return [];
    }
}

function buildPortfolioMeta(
    comparison: ComparisonPayload | undefined,
    dbPortfolios: Array<{ id: string; owner_id: string }>,
): Record<string, ArenaPortfolioMeta> {
    const portfolios: Record<string, ArenaPortfolioMeta> = {};
    for (const row of dbPortfolios) {
        if (!row.id || !row.owner_id) continue;
        const info = getModelDisplayInfo(row.owner_id);
        portfolios[row.id] = {
            portfolio_id: row.id,
            owner_id: row.owner_id,
            name: info.name,
            entity_type: info.entityType,
            category_label: info.categoryLabel,
        };
    }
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
    return portfolios;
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
        return buildExcessReturnSeries(windowedPerf, spySeries);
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
    const auditIds = Object.keys(trustAudits);
    const [historyRows, dbPortfolios] = await Promise.all([
        fetchTrustHistoryRows(),
        fetchAllPortfolioOwners(auditIds),
    ]);
    const portfolios = buildPortfolioMeta(comparison, dbPortfolios);

    if (historyRows.length === 0) {
        const top5Ids = rankTrustAudits(Object.values(trustAudits))
            .slice(0, 5)
            .map((a) => a.portfolio_id);
        const spyDates = (comparison?.benchmarkData?.SPY ?? [])
            .map((p) => p.date.slice(0, 10))
            .sort();
        const sinceDate = spyDates.slice(-ARENA_HISTORY_SESSIONS)[0] ?? '';
        const trades = await fetchArenaTradeReceipts(top5Ids, sinceDate, portfolios);
        const fallback = buildFallbackArenaPayload({ comparison, trustAudits, trades });
        return { ...fallback, portfolios: { ...portfolios, ...fallback.portfolios } };
    }

    const { sessions, dailyTop5, unionIds } = groupDailyTop5(historyRows);
    const excessSeries: Record<string, Array<{ date: string; excessPct: number }>> = {};
    for (const pid of unionIds) {
        excessSeries[pid] = buildSeriesForPortfolio(pid, comparison, sessions, dailyTop5);
    }

    const trades = await fetchArenaTradeReceipts(unionIds, sessions[0] ?? '', portfolios);
    return { sessions, dailyTop5, excessSeries, trades, portfolios };
}
