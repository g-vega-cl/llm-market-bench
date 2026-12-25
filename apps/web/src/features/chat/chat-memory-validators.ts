import type { DistillMemoryRequest, SaveChatMemoryRequest } from './chat-types';

const MAX_MEMORY_CONTENT_LENGTH = 16_000;
const MAX_QUERY_LENGTH = 2_000;

export function validateDistillMemoryPayload(raw: unknown): DistillMemoryRequest {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
        throw new Error('Invalid distill memory payload.');
    }
    const obj = raw as Record<string, unknown>;
    const assistantResponse =
        typeof obj.assistantResponse === 'string' ? obj.assistantResponse.trim() : '';
    if (!assistantResponse) {
        throw new Error('Assistant response is required.');
    }
    if (assistantResponse.length > MAX_MEMORY_CONTENT_LENGTH) {
        throw new Error('Assistant response exceeds maximum length.');
    }
    const userQuery =
        typeof obj.userQuery === 'string' ? obj.userQuery.slice(0, MAX_QUERY_LENGTH) : '';
    const customInstruction =
        typeof obj.customInstruction === 'string'
            ? obj.customInstruction.trim().slice(0, MAX_QUERY_LENGTH) || undefined
            : undefined;
    return { userQuery, assistantResponse, customInstruction };
}

export function validateSaveChatMemoryPayload(raw: unknown): SaveChatMemoryRequest {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
        throw new Error('Invalid save memory payload.');
    }
    const obj = raw as Record<string, unknown>;
    const thesis = typeof obj.thesis === 'string' ? obj.thesis.trim() : '';
    if (!thesis) {
        throw new Error('Thesis content is required');
    }
    if (thesis.length > MAX_MEMORY_CONTENT_LENGTH) {
        throw new Error('Thesis content exceeds maximum length.');
    }
    if (obj.ticker !== undefined && obj.ticker !== null && typeof obj.ticker !== 'string') {
        throw new Error('Invalid ticker value.');
    }
    const ticker =
        typeof obj.ticker === 'string' ? obj.ticker.trim().toUpperCase() || undefined : undefined;
    if (obj.tags !== undefined && !Array.isArray(obj.tags)) {
        throw new Error('Tags must be an array of strings.');
    }
    const tags = Array.isArray(obj.tags)
        ? obj.tags
              .filter((t): t is string => typeof t === 'string' && t.trim().length > 0)
              .map((t) => t.trim().slice(0, 64))
              .slice(0, 20)
        : [];
    const rawScore = obj.importance_score;
    const importance_score =
        typeof rawScore === 'number' && Number.isFinite(rawScore)
            ? Math.max(1, Math.min(10, Math.round(rawScore)))
            : 7;
    const sourceQuery =
        typeof obj.sourceQuery === 'string'
            ? obj.sourceQuery.trim().slice(0, MAX_QUERY_LENGTH) || undefined
            : undefined;
    return { ticker, thesis, tags, importance_score, sourceQuery };
}

export function validateFetchMemoriesPayload(raw: unknown): { ticker?: string } {
    if (raw === undefined || raw === null) return {};
    if (typeof raw !== 'object' || Array.isArray(raw)) {
        throw new Error('Invalid memories filter payload.');
    }
    const obj = raw as Record<string, unknown>;
    if (obj.ticker === undefined || obj.ticker === null) return {};
    if (typeof obj.ticker !== 'string') {
        throw new Error('Invalid ticker filter.');
    }
    const trimmed = obj.ticker.trim().toUpperCase();
    return trimmed ? { ticker: trimmed } : {};
}
