import type { DailyLedgerSeal } from '@llm-market-bench/database';
import { getDbServerClient } from '~/lib/db';

const SEAL_LIMIT = 30;

/**
 * Read pre-materialized Base + Bitcoin OpenTimestamps daily seals written by the engine.
 * Degrades cleanly to [] if the table is not yet populated or unreachable.
 */
export async function fetchDailyLedgerSeals(): Promise<DailyLedgerSeal[]> {
    try {
        const db = getDbServerClient();
        const { data, error } = await db
            // biome-ignore lint/suspicious/noExplicitAny: Table lands with migration 20261214000000
            .from('daily_ledger_seals' as any)
            .select(
                'id, session_date, seal_kind, prev_seal_root, merkle_root, trade_count, attestation_count, portfolio_count, base_tx_hash, base_nonce, base_block_number, base_block_timestamp, anchor_address, ots_status, ots_proof_b64, btc_block_height, btc_block_time, github_commit_sha, sealed_at, upgraded_at',
            )
            .order('sealed_at', { ascending: false })
            .limit(SEAL_LIMIT);

        if (error) {
            console.error('Error in fetchDailyLedgerSeals:', error);
            return [];
        }
        return (data ?? []) as unknown as DailyLedgerSeal[];
    } catch (err) {
        console.error('Unexpected error in fetchDailyLedgerSeals:', err);
        return [];
    }
}
