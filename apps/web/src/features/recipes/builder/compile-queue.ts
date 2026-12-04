import { createServerFn } from '@tanstack/react-start';
import { getDbAdminClient } from '~/lib/db';
import recipeCompileJson from '../../../../../../packages/config/recipe-compile.json';
import {
    type BuilderMessage,
    buildConversation,
    MAX_CONVERSATION_MESSAGES,
    sanitizeCompileResult,
    validateBuilderMessages,
} from './compiler';

/**
 * /build compiles are queued, not executed in the request: the edge severs a
 * synchronous server function around 28-30s, and the free provider regularly needs
 * longer. The row is picked up by the recipes daemon (`apps/engine/recipes/runner.py`,
 * 5s poll, MiniPC) which executes the stored request and writes the raw reply.
 *
 * The prompt, capability manifest and all validation stay here in TS — the daemon
 * never knows what a recipe is, so there is nothing to drift.
 */
export const BUILDER_DAILY_LIMIT = 25;
export const GUEST_BUILDER_DAILY_LIMIT = 10;
export const BUILDER_BURST_LIMIT = 5;
export const BUILDER_BURST_WINDOW_MINUTES = 5;
/** Single-flight per-user concurrency lock: 1 active compile at a time. */
export const MAX_PENDING_COMPILES = 1;
// Shared with apps/engine/recipes/worker.py via packages/config/recipe-compile.json.
export const COMPILE_MAX_TOKENS: number = (recipeCompileJson as { compileMaxTokens: number })
    .compileMaxTokens;
/** A queued job this old gets an honest "worker is busy" line in the strip. */
export const QUEUE_SLOW_MS = 60_000;
/** Past this the client gives up, cancels the row and offers Try again. */
export const QUEUE_ABANDON_MS = 300_000;
const MAX_MESSAGES = MAX_CONVERSATION_MESSAGES;
const MAX_JOB_ID_CHARS = 128;
const JOB_COLUMNS = 'id, status, progress_pct, result_json, error_message';

export interface CompileJob {
    id: string;
    status: 'pending' | 'processing' | 'completed' | 'failed' | 'cancelled';
    progress_pct: number | null;
    result_json: { content?: string } | null;
    error_message: string | null;
}

export function builderLimitMessage(): string {
    return `Daily builder limit reached (${BUILDER_DAILY_LIMIT} compiles). Edit an existing recipe or come back tomorrow.`;
}

export function pendingCompilesMessage(): string {
    return MAX_PENDING_COMPILES === 1
        ? 'You already have a compile in flight. Wait for it to finish, then try again.'
        : `You already have ${MAX_PENDING_COMPILES} compiles in flight. Wait for one to finish, then try again.`;
}

export function builderBurstLimitMessage(): string {
    return `Too many build requests (${BUILDER_BURST_LIMIT} in ${BUILDER_BURST_WINDOW_MINUTES} minutes). Wait a few minutes and try again.`;
}

/** Strip copy while a job sits unclaimed; null until it is worth saying. */
export function queuedHint(elapsedMs: number): string | null {
    if (elapsedMs < QUEUE_SLOW_MS) return null;
    // No wall-clock promise here: after a reload the give-up window restarts, so a
    // "cancelled after 5 minutes" line would contradict the clock beside it.
    return 'still queued — the worker is busy.';
}

function validateJobId(value: unknown): string {
    if (typeof value !== 'string') {
        throw new Error('Invalid compile job ID');
    }
    const trimmed = value.trim();
    if (!trimmed || trimmed.length > MAX_JOB_ID_CHARS) {
        throw new Error('Invalid compile job ID');
    }
    return trimmed;
}

/** Build the server-locked LLM request body; the daemon enforces & posts it. */
export function buildCompilePayload(messages: BuilderMessage[], model = 'auto-go') {
    return {
        model,
        temperature: 0.2,
        max_tokens: COMPILE_MAX_TOKENS,
        response_format: { type: 'json_object' as const },
        messages: buildConversation(messages.slice(-MAX_MESSAGES)),
    };
}

export function guestLimitMessage(): string {
    return `Guest daily builder limit reached (${GUEST_BUILDER_DAILY_LIMIT} compiles). Sign in with Google for unlimited builds.`;
}

/** Refusal codes the admission RPC raises, mapped to copy the browser already knows. */
const ADMISSION_REFUSALS: Record<string, () => string> = {
    single_flight: pendingCompilesMessage,
    burst: builderBurstLimitMessage,
    guest_limit: guestLimitMessage,
};

function admissionErrorMessage(error: { code?: string; message?: string }): string {
    const message = error.message ?? '';
    for (const [refusal, copy] of Object.entries(ADMISSION_REFUSALS)) {
        if (message.includes(`builder_refused: ${refusal}`)) return copy();
    }
    return `${error.code ?? 'error'}: ${message}`;
}

/**
 * Admits one compile. Postgres does the whole admission — single-flight, burst window,
 * guest metering and the queue insert — in one transaction
 * (`enqueue_builder_compile`, migration 20261203180000), because charging in the web
 * layer first spent a guest compile on requests that were then refused, and lost the
 * charge entirely when a concurrent submit won the single-flight race.
 */
export async function enqueueCompile(
    userId: string,
    messages: BuilderMessage[],
    isGuest = false,
): Promise<string> {
    const validatedMessages = validateBuilderMessages(messages);
    const db = getDbAdminClient();
    const model = isGuest ? 'free-auto' : 'auto-go';

    const { data, error } = await db.rpc('enqueue_builder_compile', {
        p_user_id: userId,
        p_is_guest: isGuest,
        p_provider: isGuest ? 'free-llm-proxy' : 'auto-go',
        p_model: model,
        p_payload: buildCompilePayload(validatedMessages, model),
        p_guest_limit: GUEST_BUILDER_DAILY_LIMIT,
        p_burst_limit: BUILDER_BURST_LIMIT,
        p_burst_window_ms: BUILDER_BURST_WINDOW_MINUTES * 60_000,
    });

    if (error) throw new Error(admissionErrorMessage(error));
    if (typeof data !== 'string' || !data) throw new Error('Compile queue returned no job id');
    return data;
}

export async function readCompileJob(jobId: string, userId: string): Promise<CompileJob | null> {
    const validJobId = validateJobId(jobId);
    const db = getDbAdminClient();
    const { data, error } = await db
        .from('recipe_execution_queue')
        .select(JOB_COLUMNS)
        .eq('id', validJobId)
        .eq('user_id', userId)
        .eq('mode', 'compile')
        .maybeSingle();

    if (error) throw new Error(`${error.code ?? 'error'}: ${error.message}`);
    const row = (data as CompileJob | null) ?? null;
    if (!row) return null;

    if (row.status === 'completed' && typeof row.result_json?.content === 'string') {
        const sanitized = sanitizeCompileResult(row.result_json.content);
        return {
            ...row,
            result_json: { content: JSON.stringify(sanitized) },
        };
    }
    return row;
}

export const enqueueCompileFn = createServerFn({ method: 'POST' })
    .validator(
        (
            d: unknown,
        ): {
            messages: BuilderMessage[];
            turnstileToken?: string | null;
            fingerprint?: string | null;
        } => {
            if (!d || typeof d !== 'object') {
                throw new Error('Invalid builder request');
            }
            const obj = d as {
                messages?: unknown;
                turnstileToken?: string | null;
                fingerprint?: string | null;
            };
            return {
                messages: validateBuilderMessages(obj.messages),
                turnstileToken: obj.turnstileToken ?? null,
                fingerprint: obj.fingerprint ?? null,
            };
        },
    )
    .handler(async ({ data: { messages, turnstileToken, fingerprint } }) => {
        const { callerOwnerId, resolveCallerIdentity } = await import(
            '~/shared/auth/caller-identity'
        );
        const caller = await resolveCallerIdentity({ turnstileToken, fingerprint });
        return {
            jobId: await enqueueCompile(callerOwnerId(caller), messages, caller.kind === 'guest'),
        };
    });

export const fetchCompileJobFn = createServerFn({ method: 'GET' })
    .validator((d: unknown): { jobId: string } => {
        if (!d || typeof d !== 'object') {
            throw new Error('Invalid compile job ID');
        }
        return {
            jobId: validateJobId((d as { jobId?: unknown }).jobId),
        };
    })
    .handler(async ({ data: { jobId } }) => {
        const { callerOwnerId, resolveCallerIdentity } = await import(
            '~/shared/auth/caller-identity'
        );
        const caller = await resolveCallerIdentity();
        return readCompileJob(jobId, callerOwnerId(caller));
    });

/**
 * Cancel a job the user gave up waiting for. Only a row still `pending` is touched,
 * so a worker that already claimed it keeps its result; this just frees the cap.
 */
export async function cancelCompile(jobId: string, userId: string): Promise<void> {
    const validJobId = validateJobId(jobId);
    const db = getDbAdminClient();
    const { error } = await db
        .from('recipe_execution_queue')
        .update({ status: 'cancelled', cancelled_at: new Date().toISOString() })
        .eq('id', validJobId)
        .eq('user_id', userId)
        .eq('mode', 'compile')
        .eq('status', 'pending');
    if (error) {
        throw new Error(`${error.code ?? 'error'}: ${error.message}`);
    }
}

export const cancelCompileFn = createServerFn({ method: 'POST' })
    .validator((d: unknown): { jobId: string } => {
        if (!d || typeof d !== 'object') {
            throw new Error('Invalid compile job ID');
        }
        return {
            jobId: validateJobId((d as { jobId?: unknown }).jobId),
        };
    })
    .handler(async ({ data: { jobId } }) => {
        const { callerOwnerId, resolveCallerIdentity } = await import(
            '~/shared/auth/caller-identity'
        );
        const caller = await resolveCallerIdentity();
        await cancelCompile(jobId, callerOwnerId(caller));
        return { cancelled: true };
    });
