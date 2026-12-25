import { getDbAdminClient } from '~/lib/db';

/**
 * Fails closed if the user is currently suspended in `blocked_identities`
 * or if the lookup itself errors.
 */
export async function assertUserNotBlocked(userId: string): Promise<void> {
    const db = getDbAdminClient();
    const { data: blockedRow, error } = await db
        .from('blocked_identities')
        .select('reason, expires_at')
        .eq('kind', 'user_id')
        .eq('identity_hash', userId)
        .maybeSingle();

    if (error) {
        throw new Error('Unable to verify access status. Please try again later.');
    }

    const row = blockedRow as { reason?: string; expires_at?: string | null } | null;
    if (!row) return;
    if (!row.expires_at) {
        throw new Error(row.reason || 'AI access suspended due to repeated abuse.');
    }
    const expiresAt = new Date(row.expires_at).getTime();
    if (Number.isNaN(expiresAt) || expiresAt > Date.now()) {
        throw new Error(row.reason || 'AI access suspended due to repeated abuse.');
    }
}
