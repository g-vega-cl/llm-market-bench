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
    /** Number of log rows actually inspected (the current page). */
    checked: number;
    total: number;
    auto: number;
    autoGo: number;
    other: number;
    liveSwarm: AliasAuditCounts;
    /** Live/swarm rows whose requested model is not `auto` (normally auto-go). */
    violations: LlmLogEntry[];
}

export function buildAliasAudit(logs: readonly LlmLogEntry[]): LlmAliasAudit {
    const audit: LlmAliasAudit = {
        checked: logs.length,
        total: logs.length,
        auto: 0,
        autoGo: 0,
        other: 0,
        liveSwarm: { total: 0, auto: 0, autoGo: 0, other: 0 },
        violations: [],
    };

    for (const entry of logs) {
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
