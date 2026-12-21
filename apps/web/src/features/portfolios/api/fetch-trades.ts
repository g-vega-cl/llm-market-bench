import type { OnchainAnchorProof, TradeWithReasoning } from '@llm-market-bench/database';
import { getDbServerClient } from '~/lib/db';

export const TRADE_PAGE_SIZE = 500;
const MAX_TRADE_PAGES = 100;
const DECISION_IN_CHUNK_SIZE = 100;
const TRADE_SCALAR_COLUMNS =
    'id, portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, realized_pnl_pct, executed_at, alpaca_status, alpaca_order_id, alpaca_submitted_at, alpaca_filled_at, alpaca_note, audit_flag, audit_note, decision_id, idempotency_key, model_version, reasoning, reasoning_source';

type FetchedTrade = Omit<TradeWithReasoning, 'executed_at' | 'reasoning_trace'> & {
    executed_at: string;
    reasoning_source?: string | null;
};

interface DecisionRecord {
    id: string;
    ticker: string;
    signal: string;
    reasoning: string;
    trade_id: string | null;
    created_at: string;
    metadata: unknown;
}

async function fetchPortfolioTradePages(portfolioId: string): Promise<FetchedTrade[]> {
    const db = getDbServerClient();
    const trades: FetchedTrade[] = [];
    let from = 0;

    for (let pageIdx = 0; pageIdx < MAX_TRADE_PAGES; pageIdx++) {
        const { data: page, error: pageError } = await db
            .from('trades')
            .select(TRADE_SCALAR_COLUMNS)
            .eq('portfolio_id', portfolioId)
            .order('executed_at', { ascending: false })
            .order('id', { ascending: false })
            .range(from, from + TRADE_PAGE_SIZE - 1);

        if (pageError) throw pageError;
        if (!page || page.length === 0) break;

        trades.push(...(page as unknown as FetchedTrade[]));
        if (page.length < TRADE_PAGE_SIZE) break;
        from += TRADE_PAGE_SIZE;
    }

    return trades;
}

async function fetchAllAnchorItems(
    portfolioId: string,
): Promise<Array<OnchainAnchorProof & { trade_id?: string | null }>> {
    const db = getDbServerClient();
    const rows: Array<OnchainAnchorProof & { trade_id?: string | null }> = [];
    let anchorFrom = 0;

    for (let pageIdx = 0; pageIdx < 100; pageIdx++) {
        const { data: page, error: anchorErr } = await db
            // biome-ignore lint/suspicious/noExplicitAny: Table lands with migration 20261214000000
            .from('ledger_anchor_items' as any)
            .select(
                'trade_id, tx_hash, nonce, block_timestamp, anchor_lag_seconds, is_delayed, kind, item_hash, reasoning_sha256',
            )
            .eq('portfolio_id', portfolioId)
            .order('executed_at', { ascending: false })
            .order('id', { ascending: false })
            .range(anchorFrom, anchorFrom + TRADE_PAGE_SIZE - 1);
        if (anchorErr || !Array.isArray(page) || page.length === 0) break;
        rows.push(...(page as unknown as Array<OnchainAnchorProof & { trade_id?: string | null }>));
        if (page.length < TRADE_PAGE_SIZE) break;
        anchorFrom += TRADE_PAGE_SIZE;
    }

    return rows;
}

function buildAnchorMap(
    anchorRows: Array<OnchainAnchorProof & { trade_id?: string | null }>,
): Map<string, OnchainAnchorProof> {
    const anchorByTradeId = new Map<string, OnchainAnchorProof>();
    for (const raw of anchorRows) {
        if (raw.trade_id && !anchorByTradeId.has(raw.trade_id)) {
            anchorByTradeId.set(raw.trade_id, {
                tx_hash: raw.tx_hash,
                nonce: raw.nonce,
                block_timestamp: raw.block_timestamp,
                anchor_lag_seconds: raw.anchor_lag_seconds,
                is_delayed: raw.is_delayed,
                kind: raw.kind,
                item_hash: raw.item_hash,
                reasoning_sha256: raw.reasoning_sha256 ?? null,
            });
        }
    }
    return anchorByTradeId;
}

const UNLINKED_REASONING = 'Reasoning not linked to this specific trade record.';
const OPS_MARKER_PREFIX = 'session-';

function cleanStoredReasoning(value: unknown): string | null {
    if (typeof value !== 'string') return null;
    const trimmed = value.trim();
    if (!trimmed || trimmed.startsWith(OPS_MARKER_PREFIX)) return null;
    return trimmed;
}

function indexDecisions(decisions: DecisionRecord[]) {
    const decisionsById = new Map<string, DecisionRecord>();
    const decisionsByTradeId = new Map<string, DecisionRecord>();

    for (const d of decisions) {
        decisionsById.set(d.id, d);
        if (d.trade_id) {
            decisionsByTradeId.set(d.trade_id, d);
        }
    }

    return { decisionsById, decisionsByTradeId };
}

function matchDecisionForTrade(
    trade: FetchedTrade,
    index: ReturnType<typeof indexDecisions>,
): DecisionRecord | null {
    if (trade.decision_id) {
        const direct = index.decisionsById.get(trade.decision_id);
        if (direct) return direct;
    }

    const byTradeId = index.decisionsByTradeId.get(trade.id);
    if (byTradeId) return byTradeId;

    return null;
}

async function fetchPickReasoningMap(
    db: ReturnType<typeof getDbServerClient>,
    basketIds: string[],
): Promise<Map<string, string>> {
    const pickMap = new Map<string, string>();
    if (basketIds.length === 0) return pickMap;
    const { data, error } = await db
        .from('daily_stock_picks')
        .select('basket_id, ticker, reasoning')
        .in('basket_id', basketIds)
        .limit(500);
    if (error || !Array.isArray(data)) return pickMap;
    for (const row of data as Array<{
        basket_id?: string | null;
        ticker?: string | null;
        reasoning?: string | null;
    }>) {
        const text = cleanStoredReasoning(row.reasoning);
        if (row.basket_id && row.ticker && text) {
            pickMap.set(`${row.basket_id}:${row.ticker.toUpperCase()}`, text);
        }
    }
    return pickMap;
}

async function fetchDecisionsInChunks(
    db: ReturnType<typeof getDbServerClient>,
    column: 'id' | 'trade_id',
    ids: string[],
): Promise<DecisionRecord[]> {
    if (ids.length === 0) return [];
    const chunks: string[][] = [];
    for (let i = 0; i < ids.length; i += DECISION_IN_CHUNK_SIZE) {
        chunks.push(ids.slice(i, i + DECISION_IN_CHUNK_SIZE));
    }
    const results = await Promise.all(
        chunks.map(async (chunk) => {
            const { data, error } = await db
                .from('decisions')
                .select('id, ticker, signal, reasoning, trade_id, created_at, metadata')
                .in(column, chunk)
                .limit(DECISION_IN_CHUNK_SIZE);
            if (error) throw error;
            return (data ?? []) as DecisionRecord[];
        }),
    );
    return results.flat();
}

export async function fetchTrades(portfolioId: string): Promise<TradeWithReasoning[]> {
    const trades = await fetchPortfolioTradePages(portfolioId);
    if (trades.length === 0) return [];

    const db = getDbServerClient();
    const missingTrades = trades.filter((t) => cleanStoredReasoning(t.reasoning) === null);
    const decisionLookupTrades = trades.filter(
        (t) =>
            cleanStoredReasoning(t.reasoning) === null ||
            (Boolean(t.decision_id) && t.reasoning_source !== 'stock_pick'),
    );
    const missingDecisionIds = Array.from(
        new Set(missingTrades.map((t) => t.decision_id).filter((id): id is string => Boolean(id))),
    );
    const lookupDecisionIds = Array.from(
        new Set(
            decisionLookupTrades
                .map((t) => t.decision_id)
                .filter((id): id is string => Boolean(id)),
        ),
    );
    const lookupTradeIds = Array.from(new Set(decisionLookupTrades.map((t) => t.id)));

    const [decByIdRows, decByTradeRows, anchorRows] = await Promise.all([
        fetchDecisionsInChunks(db, 'id', lookupDecisionIds),
        fetchDecisionsInChunks(db, 'trade_id', lookupTradeIds),
        fetchAllAnchorItems(portfolioId),
    ]);

    const index = indexDecisions([...decByIdRows, ...decByTradeRows]);
    const unresolvedBasketIds = missingDecisionIds.filter((id) => !index.decisionsById.has(id));
    const pickMap = await fetchPickReasoningMap(db, unresolvedBasketIds);
    const anchorByTradeId = buildAnchorMap(anchorRows);

    return trades.map((trade) => {
        const stored = cleanStoredReasoning(trade.reasoning);
        const matched =
            stored === null || (trade.decision_id && trade.reasoning_source !== 'stock_pick')
                ? matchDecisionForTrade(trade, index)
                : null;
        const pickReason =
            stored === null && !matched && trade.decision_id
                ? (pickMap.get(`${trade.decision_id}:${trade.ticker.toUpperCase()}`) ?? null)
                : null;
        return {
            ...trade,
            reasoning_trace: null,
            onchain_proof: anchorByTradeId.get(trade.id) ?? null,
            reasoning:
                stored ??
                cleanStoredReasoning(matched?.reasoning) ??
                pickReason ??
                UNLINKED_REASONING,
            metadata: (matched?.metadata as TradeWithReasoning['metadata']) ?? null,
        };
    });
}
