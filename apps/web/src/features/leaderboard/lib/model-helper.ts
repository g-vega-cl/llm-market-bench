import type {
    ArenaPortfolioMeta,
    LeaderboardEntityType,
    LLMLeaderboardRow,
} from '@llm-market-bench/database';
import { legacyModelLabel } from '~/config/model-aliases';
import { isLlmOwnerId, portfolioSlotForModel } from '~/config/models';
import { portfolioLabel } from '~/features/home/lib/portfolio-label';
import { getSystemPortfolioSubtitle, isSystemPortfolio } from '~/features/portfolios/lib/config';

export const modelDisplayConfig: Record<
    string,
    {
        name: string;
        color: string;
        bgColor: string;
        gradient: 'electric' | 'success' | 'alert' | 'catalyst' | 'ai';
    }
> = {
    'gpt-luna': {
        name: 'OpenAI (gpt-luna)',
        color: 'text-pine',
        bgColor: 'bg-pine',
        gradient: 'success',
    },
    'claude-haiku': {
        name: 'Claude (haiku)',
        color: 'text-amber',
        bgColor: 'bg-amber',
        gradient: 'catalyst',
    },
    'gemini-flash-lite': {
        name: 'Gemini (flash-lite)',
        color: 'text-info',
        bgColor: 'bg-info',
        gradient: 'electric',
    },
    'deepseek-flash': {
        name: 'DeepSeek (flash)',
        color: 'text-muted',
        bgColor: 'bg-muted',
        gradient: 'ai',
    },
    'minimax-flash': {
        name: 'MiniMax (flash)',
        color: 'text-terracotta',
        bgColor: 'bg-terracotta',
        gradient: 'catalyst',
    },
};

export interface LeaderboardDisplayInfo {
    name: string;
    subtitle: string;
    entityType: LeaderboardEntityType;
    categoryLabel: 'LLM' | 'System' | 'User Bot';
    badgeColor: 'accent' | 'warning' | 'info' | 'neutral';
    color: string;
    bgColor: string;
    gradient: 'electric' | 'success' | 'alert' | 'catalyst' | 'ai';
}

function formatFallbackOwnerName(ownerId: string): string {
    const cleanName = ownerId.split('/').pop() || ownerId;
    return cleanName.replace(/-/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

const CONTINUOUS_BOOK_LABELS: Record<string, string> = {
    'live-btc-trader': 'Live BTC Auto-Go',
    'live-btc-jev': 'Live BTC Jev',
};

export function getModelDisplayInfo(ownerId: string | null | undefined): LeaderboardDisplayInfo {
    if (!ownerId) {
        return {
            name: 'Unknown',
            subtitle: '',
            entityType: 'llm',
            categoryLabel: 'LLM',
            badgeColor: 'neutral',
            color: 'text-muted',
            bgColor: 'bg-muted',
            gradient: 'electric',
        };
    }

    const continuousBookLabel = CONTINUOUS_BOOK_LABELS[ownerId.trim().toLowerCase()];
    if (continuousBookLabel) {
        return {
            name: continuousBookLabel,
            subtitle: ownerId,
            entityType: 'system',
            categoryLabel: 'System',
            badgeColor: 'warning',
            color: 'text-accent',
            bgColor: 'bg-amber',
            gradient: 'catalyst',
        };
    }

    if (isSystemPortfolio(ownerId)) {
        const subtitle = getSystemPortfolioSubtitle(ownerId) || ownerId;
        return {
            // Namespaced ids (`sys-daily-spy-close-~typesafe/jev-latest`) would
            // collapse to just the model segment under formatFallbackOwnerName,
            // making the SPY and TLT Jev portfolios indistinguishable. Keep the
            // strategy prefix for those; leave plain `sys-*` names untouched.
            name: ownerId.includes('/')
                ? portfolioLabel(ownerId)
                : formatFallbackOwnerName(ownerId),
            subtitle,
            entityType: 'system',
            categoryLabel: 'System',
            badgeColor: 'warning',
            color: 'text-accent',
            bgColor: 'bg-amber',
            gradient: 'catalyst',
        };
    }

    const legacy = legacyModelLabel(ownerId);
    if (legacy) {
        return {
            name: legacy,
            subtitle: ownerId,
            entityType: 'llm',
            categoryLabel: 'LLM',
            badgeColor: 'accent',
            color: 'text-muted',
            bgColor: 'bg-muted',
            gradient: 'electric',
        };
    }

    const slot = portfolioSlotForModel(ownerId);
    const matchedConfig = slot ? modelDisplayConfig[slot] : undefined;
    if (matchedConfig) {
        return {
            ...matchedConfig,
            subtitle: ownerId,
            entityType: 'llm',
            categoryLabel: 'LLM',
            badgeColor: 'accent',
        };
    }

    return {
        name: formatFallbackOwnerName(ownerId),
        subtitle: ownerId,
        entityType: 'llm',
        categoryLabel: 'LLM',
        badgeColor: 'accent',
        color: 'text-muted',
        bgColor: 'bg-muted',
        gradient: 'electric',
    };
}

export function getLeaderboardDisplayInfo(row: LLMLeaderboardRow): LeaderboardDisplayInfo {
    if (row.entity_type === 'system' || isSystemPortfolio(row.model_name)) {
        return getModelDisplayInfo(row.model_name);
    }

    return getModelDisplayInfo(row.model_name);
}

/**
 * Arena meta for one portfolio: only the five `PORTFOLIO_MODELS` slot owner ids are `LLM`; every
 * other owner (including `live-spy-trader` and `lin-renko-agent-deepseek-flash`) is `System`.
 */
export function getArenaPortfolioMeta(portfolioId: string, ownerId: string): ArenaPortfolioMeta {
    const info = getModelDisplayInfo(ownerId);
    const isLlm = isLlmOwnerId(ownerId);
    return {
        portfolio_id: portfolioId,
        owner_id: ownerId,
        name: info.name,
        entity_type: isLlm ? 'llm' : 'system',
        category_label: isLlm ? 'LLM' : 'System',
    };
}

export function formatWinRate(winRate: number | null | undefined): string {
    if (winRate === null || winRate === undefined || !Number.isFinite(winRate)) {
        return '—';
    }
    return `${winRate.toFixed(1)}%`;
}

/**
 * Consistency is a Laplace-smoothed up-day rate, so the bare percentage hides
 * its sample size. Render the counts next to it (`9/10 · 78.6%`) so the column
 * reads as "how often did the equity line close green", not "how stable is it".
 */
export function formatUpDays(
    upDays: number | null | undefined,
    activeDays: number | null | undefined,
    consistencyScore: number,
): string {
    const percent = `${consistencyScore.toFixed(1)}%`;
    if (
        upDays === null ||
        upDays === undefined ||
        activeDays === null ||
        activeDays === undefined ||
        !Number.isFinite(upDays) ||
        !Number.isFinite(activeDays)
    ) {
        return percent;
    }
    return `${upDays}/${activeDays} · ${percent}`;
}
