import { getDbServerClient } from '~/lib/db';

export interface FrontierTheme {
    id: string;
    portfolio_id: string;
    theme_name: string;
    thesis: string;
    catalysts: string;
    rubric_score: number;
    status: string;
    tickers: string[];
    created_at?: string;
    updated_at?: string;
}

export async function fetchFrontierThemes(portfolioId: string): Promise<FrontierTheme[]> {
    const db = getDbServerClient();
    try {
        const { data, error } = await db
            .from('frontier_themes')
            .select('*')
            .eq('portfolio_id', portfolioId)
            .eq('status', 'active')
            .order('rubric_score', { ascending: false });

        if (error) {
            return [];
        }
        return (data as FrontierTheme[]) || [];
    } catch {
        return [];
    }
}

export interface FutureForce {
    id: string;
    portfolio_id?: string;
    force_title: string;
    archetype: string;
    thesis: string;
    catalyst_event: string;
    horizon_months: number;
    target_date?: string | null;
    invalidation_triggers: string;
    transmission_mechanism?: string | null;
    tickers: string[];
    conviction_score: number;
    status: string;
    invalidation_reason?: string | null;
    audited_at?: string | null;
    created_at?: string;
    updated_at?: string;
}

export async function fetchFutureForces(portfolioId?: string): Promise<FutureForce[]> {
    const db = getDbServerClient();
    try {
        let query = db
            .from('future_forces')
            .select('*')
            .in('status', ['active', 'pending_liquidation']);

        if (portfolioId) {
            query = query.eq('portfolio_id', portfolioId);
        }

        const { data, error } = await query.order('conviction_score', { ascending: false });

        if (error) {
            return [];
        }
        return (data as FutureForce[]) || [];
    } catch {
        return [];
    }
}
