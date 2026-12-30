import type { LlmLogEntry } from './llm-logs-types';

const LIVE_SWARM_PREFIXES = ['live-', 'swarm-live-'] as const;

/**
 * Purpose prefixes for the live trader daemons and the live swarm lanes.
 * Utility flows legitimately use `auto-go` (newsletter cleaning, wiki lint, etc.),
 * so they are intentionally excluded from this audit.
 */
export function isLiveSwarmPurpose(purpose: string | null | undefined): boolean {
    const normalized = (purpose ?? '').trim();
    return LIVE_SWARM_PREFIXES.some((prefix) => normalized.startsWith(prefix));
}

export interface AliasAuditCounts {
    total: number;
    auto: number;
    autoGo: number;
    other: number;
}

export interface LlmAliasAudit {
    /** Number of log rows actually inspected (the current page, optionally narrowed to a window). */
    checked: number;
    /** Rolling audit window in minutes; null means the whole current page. */
    windowMinutes: number | null;
    total: number;
    auto: number;
    autoGo: number;
    other: number;
    liveSwarm: AliasAuditCounts;
    /** Live/swarm rows whose requested model is not `auto` (normally auto-go). */
    violations: LlmLogEntry[];
}

export interface AliasAuditOptions {
    windowMinutes?: number;
    now?: Date;
}

function isInWindow(entry: LlmLogEntry, cutoff: number | null): boolean {
    if (cutoff === null) return true;
    const timestamp = Date.parse(entry.timestamp);
    return Number.isFinite(timestamp) && timestamp >= cutoff;
}

// biome-ignore lint/complexity/noExcessiveCognitiveComplexity: window filter plus three-way alias buckets
export function buildAliasAudit(
    logs: readonly LlmLogEntry[],
    options: AliasAuditOptions = {},
): LlmAliasAudit {
    const { windowMinutes, now = new Date() } = options;
    const cutoff = windowMinutes === undefined ? null : now.getTime() - windowMinutes * 60_000;
    const windowLogs = cutoff === null ? logs : logs.filter((entry) => isInWindow(entry, cutoff));

    const audit: LlmAliasAudit = {
        checked: windowLogs.length,
        windowMinutes: windowMinutes ?? null,
        total: windowLogs.length,
        auto: 0,
        autoGo: 0,
        other: 0,
        liveSwarm: { total: 0, auto: 0, autoGo: 0, other: 0 },
        violations: [],
    };

    for (const entry of windowLogs) {
        if (entry.requested_model === 'auto') audit.auto += 1;
        else if (entry.requested_model === 'auto-go') audit.autoGo += 1;
        else audit.other += 1;

        if (isLiveSwarmPurpose(entry.purpose)) {
            const live = audit.liveSwarm;
            live.total += 1;
            if (entry.requested_model === 'auto') live.auto += 1;
            else if (entry.requested_model === 'auto-go') live.autoGo += 1;
            else live.other += 1;
            if (entry.requested_model !== 'auto') audit.violations.push(entry);
        }
    }

    return audit;
}
