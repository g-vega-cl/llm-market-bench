import { createServerFn } from '@tanstack/react-start';
import { formatEasternTime, getEasternDate } from '~/utils/date';
import type { LiveAgentState } from '../components/LiveAgentConsole';
import type {
    CandlestickBar,
    ChartTradeAgent,
    ChartTradeMarker,
} from '../components/SPYCandlestickChart';

export type LiveTraderAction = 'BUY' | 'SELL' | 'SHORT' | 'COVER' | 'HOLD';
export type LiveTraderTradeAction = 'BUY' | 'SELL' | 'SHORT' | 'COVER';

export interface LiveTraderPortfolioSummary {
    owner_id?: string;
    portfolio_id?: string;
    total_equity: number;
    cash_balance: number;
    position_side?: 'LONG' | 'SHORT' | 'FLAT';
    position_shares: number;
    position_cost_basis: number;
    position_market_value: number;
    unrealized_pnl: number;
    realized_pnl: number;
    signal?: string;
    shares?: number;
    status?: string;
}

export interface MarketFeelingRecord {
    market_direction?: string | null;
    why_explanation?: string | null;
    sentiment_label?: string | null;
    sentiment_emoji?: string | null;
    confidence_score?: number | null;
    primary_concern?: string | null;
    secondary_concern?: string | null;
    model_used?: string | null;
    created_at?: string | null;
    trades_summary?: unknown;
}

export type LiveTraderAsset = 'SPY' | 'BTC/USD';

export const LIVE_TRADER_HISTORY_LIMITS: Record<LiveTraderAsset, number> = {
    SPY: 1200,
    'BTC/USD': 1440,
};

export interface TraderTradeWindow {
    startIso: string;
    endIso: string;
}

export const LIVE_TRADER_AGENTS: Record<
    LiveTraderAsset,
    readonly { ownerId: string; agent: ChartTradeAgent }[]
> = {
    SPY: [{ ownerId: 'live-spy-trader', agent: 'auto-go' }],
    'BTC/USD': [
        { ownerId: 'live-btc-trader', agent: 'auto-go' },
        { ownerId: 'live-btc-jev', agent: 'Jev' },
    ],
};

export async function fetchLiveTraderChartTrades(
    asset: LiveTraderAsset,
    tradeWindow?: TraderTradeWindow,
): Promise<ChartTradeMarker[]> {
    const trades: ChartTradeMarker[] = [];
    for (const { ownerId, agent } of LIVE_TRADER_AGENTS[asset]) {
        trades.push(...(await fetchTodayLiveTraderTrades(ownerId, tradeWindow, agent)));
    }
    return trades.sort((a, b) => a.time.localeCompare(b.time));
}

export function mergeBarSnapshot(
    currentBars: CandlestickBar[] | null | undefined,
    snapshotBars: CandlestickBar[] | null | undefined,
    maxBars = 60,
): CandlestickBar[] {
    if (!snapshotBars || snapshotBars.length === 0) {
        return filterLastBars(currentBars, maxBars);
    }
    const byTime = new Map<string, CandlestickBar>();
    for (const bar of currentBars ?? []) {
        byTime.set(bar.time, bar);
    }
    for (const bar of snapshotBars) {
        byTime.set(bar.time, bar);
    }
    const merged = [...byTime.values()].sort((a, b) => a.time.localeCompare(b.time));
    return merged.slice(-maxBars);
}

export function deriveTradeWindow(
    bars: CandlestickBar[] | null | undefined,
): TraderTradeWindow | null {
    if (!bars || bars.length === 0) return null;
    const times = bars
        .map((bar) => new Date(bar.time).getTime())
        .filter((time) => Number.isFinite(time));
    if (times.length === 0) return null;
    const startMs = Math.min(...times);
    const endMs = Math.max(...times) + 59_999;
    return {
        startIso: new Date(startMs).toISOString(),
        endIso: new Date(endMs).toISOString(),
    };
}

export interface JevStanceSnapshot {
    owner_id?: string;
    model_used?: string;
    action: LiveTraderAction;
    conviction: number;
    probabilities?: Record<string, number>;
    thought: string;
    order_id?: string | null;
    alpaca_status?: string | null;
    portfolio?: LiveTraderPortfolioSummary;
}

export interface IntradayPayload {
    buys?: number;
    sells?: number;
    action?: LiveTraderAction;
    technicals?: { vwap: number; rsi_14: number; trend: string };
    memories_consulted?: string[];
    bars?: CandlestickBar[];
    portfolio?: LiveTraderPortfolioSummary;
    jev_stance?: JevStanceSnapshot | null;
}

export function filterLastBars(
    bars: CandlestickBar[] | null | undefined,
    maxBars = 60,
): CandlestickBar[] {
    if (!bars || !Array.isArray(bars)) return [];
    return bars.slice(-maxBars);
}

export function mergeIncomingBar(
    currentBars: CandlestickBar[] | null | undefined,
    incomingBar: CandlestickBar | null | undefined,
    maxBars = 60,
): CandlestickBar[] {
    if (!incomingBar) return currentBars ? [...currentBars] : [];
    if (!currentBars || currentBars.length === 0) return [incomingBar];

    const last = currentBars[currentBars.length - 1];

    // Same minute: mutate/update forming candle in place
    if (incomingBar.time === last.time) {
        const updated: CandlestickBar = {
            time: last.time,
            open: last.open,
            high: Math.max(last.high, incomingBar.high),
            low: Math.min(last.low, incomingBar.low),
            close: incomingBar.close,
            volume: Math.max(last.volume, incomingBar.volume),
        };
        return [...currentBars.slice(0, -1), updated];
    }

    // New minute: roll over, append, and maintain maxBars window
    if (incomingBar.time > last.time) {
        return filterLastBars([...currentBars, incomingBar], maxBars);
    }

    // Stale or older timestamp: keep existing tape
    return [...currentBars];
}

function observedFixedHoliday(year: number, month: number, day: number): string {
    const dt = new Date(Date.UTC(year, month - 1, day));
    const dow = dt.getUTCDay();
    if (dow === 6) dt.setUTCDate(dt.getUTCDate() - 1);
    else if (dow === 0) dt.setUTCDate(dt.getUTCDate() + 1);
    return dt.toISOString().slice(0, 10);
}

function nthWeekdayOfMonth(year: number, month: number, weekday: number, n: number): string {
    const firstDow = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
    const offset = (weekday - firstDow + 7) % 7;
    const day = 1 + offset + (n - 1) * 7;
    return `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
}

function lastWeekdayOfMonth(year: number, month: number, weekday: number): string {
    const lastDay = new Date(Date.UTC(year, month, 0));
    const offset = (lastDay.getUTCDay() - weekday + 7) % 7;
    const day = lastDay.getUTCDate() - offset;
    return `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
}

function goodFridayDate(year: number): string {
    const a = year % 19;
    const b = Math.floor(year / 100);
    const c = year % 100;
    const d = Math.floor(b / 4);
    const e = b % 4;
    const f = Math.floor((b + 8) / 25);
    const g = Math.floor((b - f + 1) / 3);
    const h = (19 * a + b - d - g + 15) % 30;
    const i = Math.floor(c / 4);
    const k = c % 4;
    const l = (32 + 2 * e + 2 * i - h - k) % 7;
    const m = Math.floor((a + 11 * h + 22 * l) / 451);
    const month = Math.floor((h + l - 7 * m + 114) / 31);
    const day = ((h + l - 7 * m + 114) % 31) + 1;
    const easter = new Date(Date.UTC(year, month - 1, day));
    easter.setUTCDate(easter.getUTCDate() - 2);
    return easter.toISOString().slice(0, 10);
}

export function isNyseHoliday(dateKey: string): boolean {
    const year = Number(dateKey.slice(0, 4));
    const holidays = new Set([
        observedFixedHoliday(year, 1, 1),
        observedFixedHoliday(year + 1, 1, 1),
        nthWeekdayOfMonth(year, 1, 1, 3),
        nthWeekdayOfMonth(year, 2, 1, 3),
        goodFridayDate(year),
        lastWeekdayOfMonth(year, 5, 1),
        observedFixedHoliday(year, 6, 19),
        observedFixedHoliday(year, 7, 4),
        nthWeekdayOfMonth(year, 9, 1, 1),
        nthWeekdayOfMonth(year, 11, 4, 4),
        observedFixedHoliday(year, 12, 25),
    ]);
    return holidays.has(dateKey);
}

export function isRegularMarketHours(date = new Date()): boolean {
    const parts = new Intl.DateTimeFormat('en-US', {
        timeZone: 'America/New_York',
        weekday: 'short',
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
    }).formatToParts(date);

    const get = (type: string) => parts.find((p) => p.type === type)?.value ?? '';
    const weekday = get('weekday');
    if (weekday === 'Sat' || weekday === 'Sun') return false;

    const dateKey = `${get('year')}-${get('month')}-${get('day')}`;
    if (isNyseHoliday(dateKey)) return false;

    const hour = Number(get('hour')) % 24;
    const minute = Number(get('minute'));
    const totalMinutes = hour * 60 + minute;
    // US regular market hours: 9:30 AM (570) to 4:00 PM (960) ET
    return totalMinutes >= 570 && totalMinutes < 960;
}

export function buildAgentState(
    feeling: MarketFeelingRecord | null,
    payload: IntradayPayload | null,
): LiveAgentState {
    const rawAction = payload?.action;
    const action = rawAction || ((payload?.buys ?? 0) > (payload?.sells ?? 0) ? 'BUY' : 'HOLD');

    return {
        action: action as LiveTraderAction,
        conviction: feeling?.confidence_score ?? 75,
        thought: feeling?.why_explanation || 'Scanning intraday tape and evaluating risk.',
        marketDirection:
            (feeling?.market_direction as 'BULLISH' | 'BEARISH' | 'NEUTRAL') || 'NEUTRAL',
        sentimentLabel: feeling?.sentiment_label || 'Active Surveillance',
        modelUsed: feeling?.model_used || 'Strata Orca',
        lastUpdated: feeling?.created_at ? formatEasternTime(feeling.created_at) : undefined,
        timestamp: feeling?.created_at || undefined,
        technicals: payload?.technicals,
        memoriesConsulted:
            payload?.memories_consulted ||
            (feeling?.primary_concern ? [feeling.primary_concern] : []),
        portfolio: payload?.portfolio,
        jevStance: payload?.jev_stance ?? undefined,
    };
}

export async function fetchLiveTraderBarHistory(
    ticker: LiveTraderAsset,
    limit = LIVE_TRADER_HISTORY_LIMITS[ticker],
): Promise<CandlestickBar[]> {
    try {
        const { getDbServerClient } = await import('~/lib/db');
        const db = getDbServerClient();
        const { data, error } = await db
            .from('live_trader_bars')
            .select('bar_time, open, high, low, close, volume')
            .eq('ticker', ticker)
            .order('bar_time', { ascending: false })
            .limit(limit);

        if (error || !data) return [];

        return data
            .map((row) => ({
                time: String(row.bar_time),
                open: Number(row.open),
                high: Number(row.high),
                low: Number(row.low),
                close: Number(row.close),
                volume: Number(row.volume),
            }))
            .filter((bar) => Number.isFinite(bar.open) && Number.isFinite(bar.close))
            .reverse();
    } catch {
        return [];
    }
}

export async function fetchLatestIntradayBars(
    marketFeeling: MarketFeelingRecord | null,
    ticker: LiveTraderAsset = 'SPY',
): Promise<CandlestickBar[]> {
    const historyLimit = LIVE_TRADER_HISTORY_LIMITS[ticker];
    const historyBars = await fetchLiveTraderBarHistory(ticker, historyLimit);
    if (historyBars.length > 0) return historyBars;

    const directPayload = (marketFeeling?.trades_summary as IntradayPayload | null) ?? null;
    const directBars = filterLastBars(directPayload?.bars, historyLimit);
    if (directBars.length > 0) return directBars;

    try {
        const { getDbServerClient } = await import('~/lib/db');
        const db = getDbServerClient();
        const { data } = await db
            .from('market_feeling')
            .select('trades_summary')
            .eq('ticker', ticker)
            .not('trades_summary->bars', 'is', null)
            .order('created_at', { ascending: false })
            .limit(1);

        const fallbackPayload = data?.[0]?.trades_summary as IntradayPayload | null;
        return filterLastBars(fallbackPayload?.bars, historyLimit);
    } catch {
        return [];
    }
}

export interface LiveTapeSnapshot {
    ticker?: LiveTraderAsset;
    bars: CandlestickBar[];
    agentState: LiveAgentState | null;
    isMarketOpen: boolean;
    trades?: ChartTradeMarker[];
}

let cachedLiveSpyTraderPortfolioId: string | null = null;

export const fetchLiveIntradayTape = createServerFn({ method: 'GET' })
    .validator((input?: { ticker?: string }) => {
        const raw = (input?.ticker ?? 'SPY').toUpperCase();
        const ticker: LiveTraderAsset =
            raw === 'BTC' || raw === 'BTC/USD' || raw === 'BTCUSD' ? 'BTC/USD' : 'SPY';
        return { ticker };
    })
    .handler(async ({ data: input }): Promise<LiveTapeSnapshot> => {
        const ticker: LiveTraderAsset = input?.ticker ?? 'SPY';
        const ownerId = ticker === 'BTC/USD' ? 'live-btc-trader' : 'live-spy-trader';
        const isOpen = ticker === 'BTC/USD' ? true : isRegularMarketHours();
        try {
            const { getDbServerClient } = await import('~/lib/db');
            const db = getDbServerClient();
            const { data } = await db
                .from('market_feeling')
                .select(
                    'market_direction, why_explanation, sentiment_label, sentiment_emoji, confidence_score, primary_concern, secondary_concern, model_used, created_at, trades_summary',
                )
                .eq('ticker', ticker)
                .eq('owner_id', ownerId)
                .not('trades_summary->bars', 'is', null)
                .order('created_at', { ascending: false })
                .limit(1);

            const feeling = (data?.[0] as MarketFeelingRecord | undefined) ?? null;
            const payload = (feeling?.trades_summary as IntradayPayload | null) ?? null;
            const historyBars = await fetchLiveTraderBarHistory(ticker);
            const bars =
                historyBars.length > 0
                    ? historyBars
                    : filterLastBars(payload?.bars, LIVE_TRADER_HISTORY_LIMITS[ticker]);
            const agentState = feeling ? buildAgentState(feeling, payload) : null;

            const trades = await fetchLiveTraderChartTrades(
                ticker,
                deriveTradeWindow(bars) ?? undefined,
            );

            return {
                ticker,
                bars,
                agentState,
                isMarketOpen: isOpen,
                trades,
            };
        } catch {
            return {
                ticker,
                bars: [],
                agentState: null,
                isMarketOpen: isOpen,
                trades: [],
            };
        }
    });

export async function fetchTodayLiveTraderTrades(
    ownerId = 'live-spy-trader',
    sessionDateOrWindow?: string | TraderTradeWindow,
    agent?: ChartTradeAgent,
): Promise<ChartTradeMarker[]> {
    try {
        const { getDbServerClient } = await import('~/lib/db');
        const db = getDbServerClient();

        let portfolioId = cachedLiveSpyTraderPortfolioId;
        if (!portfolioId || ownerId !== 'live-spy-trader') {
            const { data: portData } = await db
                .from('portfolios')
                .select('id')
                .eq('owner_id', ownerId)
                .limit(1);
            portfolioId = portData?.[0]?.id ?? null;
            if (ownerId === 'live-spy-trader' && portfolioId) {
                cachedLiveSpyTraderPortfolioId = portfolioId;
            }
        }

        if (!portfolioId) return [];

        const baseQuery = db
            .from('trades')
            .select('id, executed_at, signal, price, quantity')
            .eq('portfolio_id', portfolioId);
        const scopedQuery =
            typeof sessionDateOrWindow === 'object'
                ? baseQuery
                      .gte('executed_at', sessionDateOrWindow.startIso)
                      .lte('executed_at', sessionDateOrWindow.endIso)
                : baseQuery.gte(
                      'executed_at',
                      `${sessionDateOrWindow || getEasternDate()}T00:00:00-05:00`,
                  );
        const { data: tradesData, error } = await scopedQuery.order('executed_at', {
            ascending: true,
        });

        if (error || !tradesData) return [];

        const resolvedAgent: ChartTradeAgent =
            agent ?? (ownerId === 'live-btc-jev' ? 'Jev' : 'auto-go');

        return tradesData.map((t) => {
            const rawSig = t.signal?.toUpperCase();
            const action: LiveTraderTradeAction =
                rawSig === 'BUY' || rawSig === 'SELL' || rawSig === 'SHORT' || rawSig === 'COVER'
                    ? rawSig
                    : 'SELL';
            return {
                id: t.id,
                time: t.executed_at,
                action,
                price: Number(t.price),
                shares: Number(t.quantity),
                agent: resolvedAgent,
            };
        });
    } catch {
        return [];
    }
}
