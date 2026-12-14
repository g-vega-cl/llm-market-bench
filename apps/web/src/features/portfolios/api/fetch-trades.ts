import type { OnchainAnchorProof, TradeWithReasoning } from '@llm-market-bench/database';
import { getDbServerClient } from '~/lib/db';

export const TRADE_PAGE_SIZE = 500;

type FetchedTrade = Omit<TradeWithReasoning, 'executed_at'> & { executed_at: string };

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

    while (true) {
        const { data: page, error: pageError } = await db
            .from('trades')
            .select('*')
            .eq('portfolio_id', portfolioId)
            .order('executed_at', { ascending: false })
            .order('id', { ascending: false })
            .range(from, from + TRADE_PAGE_SIZE - 1);

        if (pageError) throw pageError;
        if (!page || page.length === 0) break;

        trades.push(...(page as FetchedTrade[]));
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

function indexDecisions(decisions: DecisionRecord[]) {
    const decisionsById = new Map<string, DecisionRecord>();
    const decisionsByTradeId = new Map<string, DecisionRecord>();
    const decisionsByTicker = new Map<string, (DecisionRecord & { timestamp: number })[]>();

    for (const d of decisions) {
        decisionsById.set(d.id, d);
        if (d.trade_id) {
            decisionsByTradeId.set(d.trade_id, d);
        }

        let arr = decisionsByTicker.get(d.ticker);
        if (!arr) {
            arr = [];
            decisionsByTicker.set(d.ticker, arr);
        }
        arr.push({
            ...d,
            timestamp: new Date(d.created_at).getTime(),
        });
    }

    return { decisionsById, decisionsByTradeId, decisionsByTicker };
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

    const tradeTime = new Date(trade.executed_at).getTime();
    const tickerDecisions = index.decisionsByTicker.get(trade.ticker) || [];
    const proximity = tickerDecisions.find(
        (d) => d.signal === trade.signal && Math.abs(d.timestamp - tradeTime) < 24 * 60 * 60 * 1000,
    );
    if (proximity) return proximity;

    return tickerDecisions.length > 0 ? tickerDecisions[0] : null;
}

export async function fetchTrades(portfolioId: string): Promise<TradeWithReasoning[]> {
    const trades = await fetchPortfolioTradePages(portfolioId);
    if (trades.length === 0) return [];

    const db = getDbServerClient();
    const tickers = Array.from(new Set(trades.map((t) => t.ticker)));
    const [decRes, anchorRows] = await Promise.all([
        db
            .from('decisions')
            .select('id, ticker, signal, reasoning, trade_id, created_at, metadata')
            .in('ticker', tickers)
            .order('created_at', { ascending: false })
            .limit(200),
        fetchAllAnchorItems(portfolioId),
    ]);

    const { data: decisions, error: decError } = decRes;
    if (decError) throw decError;

    const anchorByTradeId = buildAnchorMap(anchorRows);
    if (!decisions) {
        return trades.map((trade) => ({
            ...trade,
            onchain_proof: anchorByTradeId.get(trade.id) ?? null,
            reasoning: 'Reasoning not linked to this specific trade record.',
        }));
    }

    const index = indexDecisions(decisions as DecisionRecord[]);
    return trades.map((trade) => {
        const matched = matchDecisionForTrade(trade, index);
        return {
            ...trade,
            onchain_proof: anchorByTradeId.get(trade.id) ?? null,
            reasoning: matched?.reasoning || 'Reasoning not linked to this specific trade record.',
            metadata: (matched?.metadata as TradeWithReasoning['metadata']) ?? null,
        };
    });
}
