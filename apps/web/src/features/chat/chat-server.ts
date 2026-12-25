import { createServerFn } from '@tanstack/react-start';
import type { CallerIdentity } from '~/shared/auth/caller-identity';
import { chargeGuestChatBudget } from './chat-guest-budget';
import {
    validateDistillMemoryPayload,
    validateFetchMemoriesPayload,
    validateSaveChatMemoryPayload,
} from './chat-memory-validators';
import { EXPOSED_CHAT_READ_TOOLS, executeChatTool, getDatabaseSchemaSummary } from './chat-tools';
import type {
    ChatMemory,
    ChatMessage,
    DistillMemoryRequest,
    DistillMemoryResult,
    SaveChatMemoryRequest,
    ToolTrace,
} from './chat-types';

export type {
    ChatMemory,
    ChatMessage,
    DistillMemoryRequest,
    DistillMemoryResult,
    SaveChatMemoryRequest,
    ToolTrace,
};

const MAX_TOOL_STEPS = 4;

/** Per-completion ceiling so a stalled gateway can fail the turn instead of spinning forever. */
export const LLM_CALL_TIMEOUT_MS = 60_000;
const LLM_CALL_TIMEOUT_MESSAGE =
    'The model gateway took longer than 60 seconds to respond. Please try again.';

/** Per-tool DB query ceiling so a slow PostgREST call cannot stall a chat turn. */
export const TOOL_CALL_TIMEOUT_MS = 15_000;

export const MAX_CHAT_MESSAGES = 40;
export const MAX_CHAT_MESSAGE_CONTENT_LENGTH = 16_000;

/** How long a finished turn stays recoverable by a retry carrying the same request id. */
const CHAT_TURN_TTL_MS = 5 * 60_000;
const CHAT_TURN_MAX_ENTRIES = 200;

const DEFAULT_PROXY_URL = 'https://llm.clvg.uk/v1';
const CHAT_PROXY_MODEL = 'auto-go';
const CHAT_GUEST_PROXY_MODEL = 'free-fast';
export const GUEST_CHAT_DAILY_LIMIT = 15;

function resolveProxyConfig(): { baseUrl: string; apiKey: string } {
    const baseUrl = (process.env.FREE_LLM_PROXY_URL || DEFAULT_PROXY_URL).replace(/\/$/, '');
    const apiKey = process.env.FREE_PROXY_MASTER_KEY || process.env.STRATA_API_KEY || '';
    return { baseUrl, apiKey };
}

function assertProxyConfigured(): void {
    if (!resolveProxyConfig().apiKey) {
        throw new Error('Free LLM proxy authentication is not configured');
    }
}

/** AbortSignal.timeout rejects fetch with a DOMException named TimeoutError (not always an Error). */
function isTimeoutError(err: unknown): boolean {
    return (
        typeof err === 'object' &&
        err !== null &&
        'name' in err &&
        (err as { name?: unknown }).name === 'TimeoutError'
    );
}

async function callProxy(opts: {
    messages: ChatMessage[];
    tools?: typeof EXPOSED_CHAT_READ_TOOLS;
    temperature?: number;
    model?: string;
}): Promise<ChatMessage> {
    const { baseUrl, apiKey } = resolveProxyConfig();
    if (!apiKey) {
        throw new Error('Free LLM proxy authentication is not configured');
    }

    let response: Response;
    try {
        response = await fetch(`${baseUrl}/chat/completions`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                Authorization: `Bearer ${apiKey}`,
                'x-purpose': 'chat',
            },
            body: JSON.stringify({
                model: opts.model ?? CHAT_PROXY_MODEL,
                messages: opts.messages.map((m) => ({
                    role: m.role,
                    content: m.content,
                    name: m.name,
                    tool_call_id: m.tool_call_id,
                    tool_calls: m.tool_calls,
                })),
                ...(opts.tools ? { tools: opts.tools } : {}),
                temperature: opts.temperature ?? 0.7,
            }),
            signal: AbortSignal.timeout(LLM_CALL_TIMEOUT_MS),
        });
    } catch (err) {
        if (isTimeoutError(err)) {
            throw new Error(LLM_CALL_TIMEOUT_MESSAGE);
        }
        throw err;
    }

    if (!response.ok) {
        const errorText = await response.text();
        throw new Error(`Free LLM proxy request failed (${response.status}): ${errorText}`);
    }

    const responseData = (await response.json()) as {
        choices: { message: ChatMessage }[];
    };

    if (!responseData.choices || responseData.choices.length === 0) {
        throw new Error('Invalid response from Free LLM proxy');
    }

    return responseData.choices[0].message;
}

function buildSystemPrompt(schemaSummary: string): string {
    return `You are Benchify AI, an intelligent financial & market analysis assistant embedded in the LLM Market Bench platform.
You assist authorized users by answering questions, evaluating "Should I invest in this stock?" inquiries (e.g. NVO, NVDA, AAPL), reviewing market sentiment, comparing model trading performance, and retrieving live database records and past memories.

${schemaSummary}

You have access to specialized read-only tools:
- search_memories_and_theses: Search past agent market memories, lessons learned, and causal chains for tickers (e.g. NVO, NVDA) or market themes.
- get_stock_context_and_trades: Retrieve recent agent trades, execution prices, buy/sell theses, and model decisions for a specific stock ticker.
- get_market_sentiment_and_newsletter: Retrieve the latest daily market feeling/sentiment, its rolling AI news synthesis (news_summary), and the latest daily AI briefing.
- get_recent_market_news: Retrieve breaking market-wire headlines and the rolling AI news synthesis from the last 24 hours, including pre-market and overnight items. Use this for pre-market/overnight moves and "why is the market moving" questions.
- get_my_saved_theses: Retrieve the user's personal saved research theses and private market notes from their chat_memories.
- query_database_table: Execute safe read queries against allowlisted read-only PostgreSQL tables, including intraday_market_news.

Always use these tools to pull facts, memory theses, and trade logs from the database before delivering answers. For questions about current or pre-market market moves, call get_recent_market_news before answering. If the news tools return no rows, say the news is unavailable rather than guessing.
Format your responses with clean Markdown, bullet points, and tables where applicable. Be concise, analytical, professional, and clear.

At the very end of your final response to the user, suggest 2-3 concise follow-up research questions or next steps directly relevant to the topic. Output them in this exact format:
<suggested_questions>
["Question 1", "Question 2", "Question 3"]
</suggested_questions>`;
}

function extractQuotedStrings(rawText: string): string[] {
    return [...rawText.matchAll(/"([^"\n\r]+)"/g)]
        .map((m) => m[1].trim())
        .filter((s) => s.length > 0);
}

function parseQuestionsBlock(rawBlock: string): string[] | undefined {
    try {
        const parsed = JSON.parse(rawBlock);
        if (Array.isArray(parsed)) {
            const strings = parsed
                .filter(
                    (item): item is string => typeof item === 'string' && item.trim().length > 0,
                )
                .map((item) => item.trim());
            if (strings.length > 0) return strings;
        }
    } catch {
        // Fall back to regex parsing of quotes
    }

    const extracted = extractQuotedStrings(rawBlock);
    return extracted.length > 0 ? extracted : undefined;
}

export function extractSuggestedQuestions(rawContent: string | null): {
    content: string | null;
    suggested_questions?: string[];
} {
    if (!rawContent) {
        return { content: rawContent, suggested_questions: undefined };
    }

    const tagMatch = /<suggested_questions>([\s\S]*?)<\/suggested_questions>/i.exec(rawContent);
    const partialMatch = !tagMatch ? /<suggested_questions>([\s\S]*)$/i.exec(rawContent) : null;
    const targetBlock = tagMatch?.[1] ?? partialMatch?.[1];

    const suggested_questions = targetBlock ? parseQuestionsBlock(targetBlock.trim()) : undefined;

    const cleanContent = rawContent
        .replace(/<suggested_questions>[\s\S]*?(<\/suggested_questions>|$)/gi, '')
        .trim();

    return {
        content: cleanContent.length > 0 ? cleanContent : rawContent.trim(),
        suggested_questions,
    };
}

async function executeSingleStep(messages: ChatMessage[], model: string): Promise<ChatMessage> {
    return callProxy({ messages, tools: EXPOSED_CHAT_READ_TOOLS, temperature: 0.7, model });
}

function extractOffTopicFlag(rawContent: string | null): {
    content: string | null;
    isOffTopic: boolean;
} {
    if (!rawContent) return { content: rawContent, isOffTopic: false };
    const isOffTopic = /<off_topic>[\s\S]*?<\/off_topic>/i.test(rawContent);
    const content = rawContent.replace(/<off_topic>[\s\S]*?<\/off_topic>/gi, '').trim();
    return { content: content || rawContent, isOffTopic };
}

async function executeToolWithTimeout(
    toolName: string,
    parsedArgs: Record<string, unknown>,
    toolDb: unknown,
    userId?: string,
): Promise<{ result: string; trace: ToolTrace }> {
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
        return await Promise.race([
            executeChatTool(toolName, parsedArgs, toolDb, userId),
            new Promise<never>((_, reject) => {
                timer = setTimeout(() => {
                    reject(
                        new Error(
                            `Tool '${toolName}' timed out after ${Math.round(TOOL_CALL_TIMEOUT_MS / 1000)} seconds`,
                        ),
                    );
                }, TOOL_CALL_TIMEOUT_MS);
            }),
        ]);
    } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        return {
            result: JSON.stringify({ error: message }),
            trace: {
                tool_name: toolName,
                summary: `Tool '${toolName}' timed out or failed`,
            },
        };
    } finally {
        if (timer !== undefined) clearTimeout(timer);
    }
}

async function processToolCalls(
    assistantMsg: ChatMessage,
    messagesToSend: ChatMessage[],
    publicDb: unknown,
    adminDb: unknown,
    accumulatedTraces: ToolTrace[],
    userId?: string,
): Promise<void> {
    if (!assistantMsg.tool_calls) return;

    for (const tc of assistantMsg.tool_calls) {
        let parsedArgs: Record<string, unknown> = {};
        try {
            const rawParsed: unknown = JSON.parse(tc.function.arguments || '{}');
            if (rawParsed && typeof rawParsed === 'object' && !Array.isArray(rawParsed)) {
                parsedArgs = rawParsed as Record<string, unknown>;
            }
        } catch {
            parsedArgs = {};
        }

        const toolDb = tc.function.name === 'get_my_saved_theses' ? adminDb : publicDb;
        const { result, trace } = await executeToolWithTimeout(
            tc.function.name,
            parsedArgs,
            toolDb,
            userId,
        );
        accumulatedTraces.push(trace);

        messagesToSend.push({
            role: 'tool',
            tool_call_id: tc.id,
            name: tc.function.name,
            content: result,
        });
    }
}

type StrikeHandler = (params: {
    actorKey: string;
    surface: 'chat' | 'build';
    reason: string;
}) => Promise<{ strikes24h: number; blocked: boolean }>;

/** Records an off-topic answer as a strike and refuses once the caller is suspended. */
async function settleAnswer(
    assistantMsg: ChatMessage,
    traces: ToolTrace[],
    caller: CallerIdentity,
    onStrike?: StrikeHandler,
): Promise<ChatMessage> {
    const { content: noOffTopic, isOffTopic } = extractOffTopicFlag(assistantMsg.content);
    const { content, suggested_questions } = extractSuggestedQuestions(noOffTopic);

    if (isOffTopic && onStrike) {
        const strike = await onStrike({
            actorKey: caller.ownerKey,
            surface: 'chat',
            reason: 'off_topic',
        });
        if (strike.blocked) {
            throw new Error('Access suspended due to repeated off-topic or jailbreak prompts.');
        }
    }

    return {
        ...assistantMsg,
        content: content ?? '',
        suggested_questions,
        tool_traces: traces.length > 0 ? traces : undefined,
    };
}

/** Fallback reply when the tool budget runs out: inspects only current-turn messages. */
function buildExhaustedMessage(turnMessages: ChatMessage[]): {
    message: ChatMessage;
    fromAssistant: boolean;
} {
    for (let idx = turnMessages.length - 1; idx >= 0; idx -= 1) {
        const msg = turnMessages[idx];
        if (msg.role === 'assistant' && msg.content) {
            return {
                message: { ...msg, tool_calls: undefined, content: msg.content },
                fromAssistant: true,
            };
        }
    }
    const lastTool = [...turnMessages].reverse().find((msg) => msg.role === 'tool' && msg.content);
    const fallback = lastTool?.content || 'Completed database analysis and memory lookup.';
    return { message: { role: 'assistant', content: fallback }, fromAssistant: false };
}

export async function handleChatMessage(
    payload: {
        messages: ChatMessage[];
        turnstileToken?: string | null;
        fingerprint?: string | null;
    },
    caller: CallerIdentity = {
        kind: 'user',
        userId: 'user-1',
        ownerKey: 'user:user-1',
        email: null,
    },
    onStrike?: StrikeHandler,
): Promise<ChatMessage> {
    const { getDbAdminClient, getDbServerClient } = await import('~/lib/db');
    const callerId = caller.kind === 'user' ? caller.userId : caller.guestId;

    assertProxyConfigured();

    const publicDb = getDbServerClient();
    const adminDb = getDbAdminClient();
    if (caller.kind === 'guest') {
        await chargeGuestChatBudget(adminDb, caller.guestId, GUEST_CHAT_DAILY_LIMIT);
    }

    const model = caller.kind === 'guest' ? CHAT_GUEST_PROXY_MODEL : CHAT_PROXY_MODEL;
    const schemaSummary = await getDatabaseSchemaSummary(publicDb);
    const systemPrompt = buildSystemPrompt(schemaSummary);

    const messagesToSend: ChatMessage[] = [
        { role: 'system', content: systemPrompt },
        ...payload.messages,
    ];
    const turnStartIdx = messagesToSend.length;

    const accumulatedTraces: ToolTrace[] = [];

    for (let step = 0; step < MAX_TOOL_STEPS; step++) {
        const assistantMsg = await executeSingleStep(messagesToSend, model);
        messagesToSend.push(assistantMsg);

        if (assistantMsg.tool_calls?.length) {
            await processToolCalls(
                assistantMsg,
                messagesToSend,
                publicDb,
                adminDb,
                accumulatedTraces,
                callerId,
            );
            continue;
        }

        return settleAnswer(assistantMsg, accumulatedTraces, caller, onStrike);
    }

    const exhausted = buildExhaustedMessage(messagesToSend.slice(turnStartIdx));
    if (!exhausted.fromAssistant) {
        return {
            ...exhausted.message,
            tool_traces: accumulatedTraces.length > 0 ? accumulatedTraces : undefined,
        };
    }
    return settleAnswer(exhausted.message, accumulatedTraces, caller, onStrike);
}

export interface ChatTurnPayload {
    messages: ChatMessage[];
    /** Client-generated id for one user turn; a retry reuses it to attach to the running job. */
    requestId?: string;
    turnstileToken?: string | null;
    fingerprint?: string | null;
}

interface ChatTurn {
    promise: Promise<ChatMessage>;
    settledAt: number | null;
}

const chatTurns = new Map<string, ChatTurn>();

function pruneTurnMap(turns: Map<string, { settledAt: number | null }>, now: number): void {
    for (const [key, turn] of turns) {
        if (turn.settledAt !== null && now - turn.settledAt > CHAT_TURN_TTL_MS) {
            turns.delete(key);
        }
    }
    if (turns.size <= CHAT_TURN_MAX_ENTRIES) return;
    // Evict oldest settled turns only; never drop an in-flight promise.
    for (const [key, turn] of turns) {
        if (turns.size <= CHAT_TURN_MAX_ENTRIES) break;
        if (turn.settledAt !== null) {
            turns.delete(key);
        }
    }
}

function pruneChatTurns(now: number): void {
    pruneTurnMap(chatTurns, now);
}

/** Test hook verifying pruneTurnMap never evicts in-flight turns. */
export function pruneChatTurnsForTest(
    turns: Map<string, { promise: Promise<unknown>; settledAt: number | null }>,
    now: number,
): void {
    pruneTurnMap(turns, now);
}

export function validateChatTurnPayload(raw: unknown): ChatTurnPayload {
    if (typeof raw !== 'object' || raw === null) {
        throw new Error('Invalid chat payload: expected an object.');
    }
    const input = raw as Record<string, unknown>;
    if (!Array.isArray(input.messages) || input.messages.length === 0) {
        throw new Error('Invalid chat payload: messages must be a non-empty array.');
    }
    if (input.messages.length > MAX_CHAT_MESSAGES) {
        throw new Error(`Invalid chat payload: at most ${MAX_CHAT_MESSAGES} messages are allowed.`);
    }
    const messages: ChatMessage[] = input.messages.map((item, idx) => {
        if (typeof item !== 'object' || item === null) {
            throw new Error(`Invalid message at index ${idx}: expected an object.`);
        }
        const msg = item as Record<string, unknown>;
        if (msg.role !== 'user' && msg.role !== 'assistant') {
            throw new Error(
                `Invalid message role at index ${idx}: only user and assistant roles are allowed.`,
            );
        }
        if (typeof msg.content !== 'string') {
            throw new Error(`Invalid message content at index ${idx}: expected a string.`);
        }
        if (msg.content.length > MAX_CHAT_MESSAGE_CONTENT_LENGTH) {
            throw new Error(
                `Message content at index ${idx} exceeds ${MAX_CHAT_MESSAGE_CONTENT_LENGTH} characters.`,
            );
        }
        return {
            role: msg.role,
            content: msg.content,
            ...(typeof msg.id === 'string' ? { id: msg.id } : {}),
        };
    });

    return {
        messages,
        ...(typeof input.requestId === 'string' ? { requestId: input.requestId } : {}),
        ...(typeof input.turnstileToken === 'string' || input.turnstileToken === null
            ? { turnstileToken: input.turnstileToken }
            : {}),
        ...(typeof input.fingerprint === 'string' || input.fingerprint === null
            ? { fingerprint: input.fingerprint }
            : {}),
    };
}

/**
 * Runs one user turn at most once per (caller, requestId).
 *
 * A dropped browser connection closes the HTTP response but does not cancel this promise
 * (the gateway calls carry no request signal), so a retry that reuses the requestId
 * attaches to the job already in flight — or collects an answer that finished after the
 * socket died — instead of paying for a second run of the tool loop.
 */
export function sendChatTurnOnce(
    payload: ChatTurnPayload,
    caller: CallerIdentity = {
        kind: 'user',
        userId: 'user-1',
        ownerKey: 'user:user-1',
        email: null,
    },
    onStrike?: StrikeHandler,
): Promise<ChatMessage> {
    const requestId = payload.requestId?.trim().slice(0, 128);
    if (!requestId) return handleChatMessage(payload, caller, onStrike);

    const now = Date.now();
    pruneChatTurns(now);

    const key = `${caller.ownerKey}:${requestId}`;
    const existing = chatTurns.get(key);
    if (existing) return existing.promise;

    const turn: ChatTurn = {
        promise: handleChatMessage(payload, caller, onStrike),
        settledAt: null,
    };
    chatTurns.set(key, turn);
    turn.promise.then(
        () => {
            turn.settledAt = Date.now();
        },
        () => {
            // A failed turn is not recoverable — let the next attempt start fresh.
            if (chatTurns.get(key) === turn) chatTurns.delete(key);
        },
    );
    return turn.promise;
}

function parseJsonFromText<T>(text: string): T | null {
    try {
        return JSON.parse(text) as T;
    } catch {
        const jsonMatch = text.match(/```(?:json)?\s*([\s\S]*?)\s*```/i);
        if (jsonMatch) {
            try {
                return JSON.parse(jsonMatch[1]) as T;
            } catch {
                // Continue
            }
        }
        const objMatch = text.match(/\{[\s\S]*\}/);
        if (objMatch) {
            try {
                return JSON.parse(objMatch[0]) as T;
            } catch {
                // Continue
            }
        }
    }
    return null;
}

export async function handleDistillChatMemory(
    payload: DistillMemoryRequest,
    caller: CallerIdentity = {
        kind: 'user',
        userId: 'user-1',
        ownerKey: 'user:user-1',
        email: null,
    },
): Promise<DistillMemoryResult> {
    const model = caller.kind === 'guest' ? CHAT_GUEST_PROXY_MODEL : CHAT_PROXY_MODEL;

    assertProxyConfigured();

    const systemPrompt = `You are a quantitative research editor for LLM Market Bench.
Your job is to distill a financial research exchange into a high-density, actionable market thesis for private memory storage.
Extract:
- ticker: Uppercase stock ticker symbol (e.g. NVO, NVDA) if discussed, or omit/null if macro/generic.
- thesis: Exactly 1 to 3 factual, standalone, self-contained sentences stating the catalyst, mechanism, and trading implication. No conversational filler or lead-ins.
- tags: Array of 2 to 5 relevant topic tags.
- importance_score: Integer from 1 to 10 evaluating signal strength (default 7 or 8).

Return ONLY a valid JSON object with keys: "ticker", "thesis", "tags", "importance_score".`;

    const userPrompt = `User Query: "${payload.userQuery || 'General market inquiry'}"
Assistant Response:
"""
${payload.assistantResponse}
"""${payload.customInstruction ? `\n\nAdditional refinement instruction from user: ${payload.customInstruction}` : ''}

Distill into JSON:`;

    const responseData = await callProxy({
        messages: [
            { role: 'system', content: systemPrompt },
            { role: 'user', content: userPrompt },
        ],
        temperature: 0.2,
        model,
    });

    const rawContent = responseData.content?.trim() || '{}';
    const parsed = parseJsonFromText<{
        ticker?: string;
        thesis?: string;
        tags?: string[];
        importance_score?: number;
    }>(rawContent);

    const parsedTicker =
        typeof parsed?.ticker === 'string' ? parsed.ticker.trim().toUpperCase() : '';
    const parsedThesis = typeof parsed?.thesis === 'string' ? parsed.thesis.trim() : '';
    const parsedTags = Array.isArray(parsed?.tags)
        ? parsed.tags
              .filter((t): t is string => typeof t === 'string' && t.trim().length > 0)
              .map((t) => t.trim())
        : [];
    const parsedScore =
        typeof parsed?.importance_score === 'number' && Number.isFinite(parsed.importance_score)
            ? Math.max(1, Math.min(10, Math.round(parsed.importance_score)))
            : 7;

    return {
        ticker: parsedTicker || undefined,
        thesis: parsedThesis || rawContent,
        tags: parsedTags,
        importance_score: parsedScore,
    };
}

export async function handleSaveChatMemory(
    payload: SaveChatMemoryRequest,
    caller: CallerIdentity = {
        kind: 'user',
        userId: 'user-1',
        ownerKey: 'user:user-1',
        email: null,
    },
): Promise<ChatMemory> {
    const { getDbAdminClient } = await import('~/lib/db');
    const callerId = caller.kind === 'user' ? caller.userId : caller.guestId;

    const thesis = payload.thesis?.trim();
    if (!thesis) {
        throw new Error('Thesis content is required');
    }

    const db = getDbAdminClient();
    const { data: inserted, error: insertError } = await db
        .from('chat_memories')
        .insert({
            user_id: callerId,
            ticker: payload.ticker ? payload.ticker.trim().toUpperCase() : null,
            thesis,
            tags: payload.tags || [],
            importance_score: payload.importance_score ?? 7,
            source_query: payload.sourceQuery || null,
        })
        .select()
        .single();

    if (insertError) {
        throw new Error(
            `Failed to save chat memory: ${insertError.message || String(insertError)}`,
        );
    }

    return inserted as ChatMemory;
}

export async function handleFetchMyChatMemories(
    payload: {
        ticker?: string;
    } = {},
    caller: CallerIdentity = {
        kind: 'user',
        userId: 'user-1',
        ownerKey: 'user:user-1',
        email: null,
    },
): Promise<ChatMemory[]> {
    const { getDbAdminClient } = await import('~/lib/db');
    const callerId = caller.kind === 'user' ? caller.userId : caller.guestId;

    const db = getDbAdminClient();
    let query = db.from('chat_memories').select('*').eq('user_id', callerId);

    if (typeof payload?.ticker === 'string' && payload.ticker.trim()) {
        query = query.eq('ticker', payload.ticker.trim().toUpperCase());
    }

    const { data: records, error: fetchError } = await query.order('created_at', {
        ascending: false,
    });

    if (fetchError) {
        throw new Error(
            `Failed to fetch chat memories: ${fetchError.message || String(fetchError)}`,
        );
    }

    return (records || []) as ChatMemory[];
}

export function requireSignedInCaller(caller: CallerIdentity): CallerIdentity {
    if (caller.kind !== 'user') {
        throw new Error('Authentication required: sign in with Google to use chat.');
    }
    return caller;
}

export const sendChatMessageFn = createServerFn({ method: 'POST' })
    .validator((d: unknown) => validateChatTurnPayload(d))
    .handler(async ({ data }) => {
        const { recordAbuseStrike, resolveSignedInCaller } = await import(
            '~/shared/auth/caller-identity'
        );
        const caller = await resolveSignedInCaller();
        return sendChatTurnOnce(data, caller, recordAbuseStrike);
    });

export const distillChatMemoryFn = createServerFn({ method: 'POST' })
    .validator((d: unknown) => validateDistillMemoryPayload(d))
    .handler(async ({ data }) => {
        const { resolveSignedInCaller } = await import('~/shared/auth/caller-identity');
        const caller = await resolveSignedInCaller();
        return handleDistillChatMemory(data, caller);
    });

export const saveChatMemoryFn = createServerFn({ method: 'POST' })
    .validator((d: unknown) => validateSaveChatMemoryPayload(d))
    .handler(async ({ data }) => {
        const { resolveSignedInCaller } = await import('~/shared/auth/caller-identity');
        const caller = await resolveSignedInCaller();
        return handleSaveChatMemory(data, caller);
    });

export const fetchMyChatMemoriesFn = createServerFn({ method: 'GET' })
    .validator((d: unknown) => validateFetchMemoriesPayload(d))
    .handler(async ({ data }) => {
        const { resolveSignedInCaller } = await import('~/shared/auth/caller-identity');
        const caller = await resolveSignedInCaller();
        return handleFetchMyChatMemories(data, caller);
    });
