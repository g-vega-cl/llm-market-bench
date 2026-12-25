type AdminDb = Awaited<ReturnType<typeof import('~/lib/db').getDbAdminClient>>;

async function tryReserveGuestBudgetStep(
    db: AdminDb,
    guestId: string,
    usageDay: string,
    dailyLimit: number,
    limitError: Error,
): Promise<boolean> {
    const { data: usageRow, error: readError } = await db
        .from('guest_daily_usage')
        .select('chat_messages')
        .eq('guest_id', guestId)
        .eq('usage_day', usageDay)
        .maybeSingle();
    if (readError) {
        throw new Error('Unable to verify guest chat allowance. Please try again.');
    }

    const used = Number((usageRow as { chat_messages?: number } | null)?.chat_messages ?? 0);
    if (used >= dailyLimit) {
        throw limitError;
    }

    if (!usageRow) {
        const { error: insertError } = await db.from('guest_daily_usage').insert({
            guest_id: guestId,
            usage_day: usageDay,
            chat_messages: 1,
            updated_at: new Date().toISOString(),
        });
        if (!insertError) return true;
        if (insertError.code === '23505') return false;
        throw new Error('Unable to update guest chat usage. Please try again.');
    }

    const { data: updatedRows, error: updateError } = await db
        .from('guest_daily_usage')
        .update({
            chat_messages: used + 1,
            updated_at: new Date().toISOString(),
        })
        .eq('guest_id', guestId)
        .eq('usage_day', usageDay)
        .eq('chat_messages', used)
        .select('chat_messages');
    if (updateError) {
        throw new Error('Unable to update guest chat usage. Please try again.');
    }
    return Array.isArray(updatedRows) && updatedRows.length > 0;
}

/**
 * Atomically charges one guest message against today's allowance with
 * compare-and-swap updates, refusing at the ceiling and failing closed on DB errors.
 */
export async function chargeGuestChatBudget(
    db: AdminDb,
    guestId: string,
    dailyLimit: number,
): Promise<void> {
    const usageDay = new Date().toISOString().slice(0, 10);
    const limitError = new Error(
        `Guest daily chat limit reached (${dailyLimit} messages). Sign in with Google for unlimited chat.`,
    );

    for (let attempt = 0; attempt < 4; attempt += 1) {
        if (await tryReserveGuestBudgetStep(db, guestId, usageDay, dailyLimit, limitError)) return;
    }
    throw new Error('Guest chat usage was busy. Please try again.');
}
