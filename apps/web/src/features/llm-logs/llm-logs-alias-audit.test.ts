import { describe, expect, it } from 'vitest';
import { buildAliasAudit, isLiveSwarmPurpose } from './llm-logs-alias-audit';
import type { LlmLogEntry } from './llm-logs-types';

function entry(
    id: string,
    purpose: string | null,
    requestedModel = 'auto',
    timestamp = '2026-12-30T23:00:00+00:00',
): LlmLogEntry {
    return {
        id,
        timestamp,
        requested_model: requestedModel,
        routed_provider: 'free-proxy',
        routed_model: 'auto',
        prompt_tokens: 0,
        completion_tokens: 0,
        total_tokens: 0,
        latency_ms: 1,
        status_code: 200,
        failover_chain: [],
        error_message: null,
        client_ip: null,
        user_agent: null,
        purpose,
        prompt_preview: null,
        is_stream: 0,
        usage_available: 0,
        ttft_ms: 0,
        duration_ms: 1,
        stream_completed: 0,
        billing: 'free',
    };
}

describe('buildAliasAudit', () => {
    it('counts live/swarm traffic separately from utility auto-go traffic', () => {
        const audit = buildAliasAudit([
            entry('live-spy', 'live-spy-trader'),
            entry('live-btc', 'live-btc-trader'),
            entry('swarm-btc', 'swarm-live-btc'),
            entry('wiki', 'auto-wiki', 'auto-go'),
            entry('newsletter', 'newsletter-pre-filter', 'auto-go'),
        ]);

        expect(audit.checked).toBe(5);
        expect(audit.total).toBe(5);
        expect(audit.auto).toBe(3);
        expect(audit.autoGo).toBe(2);
        expect(audit.other).toBe(0);
        expect(audit.liveSwarm).toEqual({
            total: 3,
            auto: 3,
            autoGo: 0,
            other: 0,
        });
        expect(audit.violations).toEqual([]);
    });

    it('narrows to the rolling window and excludes stale auto-go', () => {
        const now = new Date('2026-12-30T23:10:00Z');
        const audit = buildAliasAudit(
            [
                entry('old-go', 'live-spy-trader', 'auto-go', '2026-12-30T22:50:00+00:00'),
                entry('fresh-auto', 'live-spy-trader', 'auto', '2026-12-30T23:05:00+00:00'),
            ],
            { windowMinutes: 15, now },
        );

        expect(audit.windowMinutes).toBe(15);
        expect(audit.checked).toBe(1);
        expect(audit.liveSwarm).toEqual({ total: 1, auto: 1, autoGo: 0, other: 0 });
        expect(audit.violations).toEqual([]);
    });

    it('flags live/swarm auto-go while excluding utility auto-go', () => {
        const audit = buildAliasAudit([
            entry('spy-go', 'live-spy-trader', 'auto-go'),
            entry('btc-auto', 'live-btc-trader'),
            entry('swarm-go', 'swarm-live-spy', 'auto-go'),
            entry('wiki-go', 'auto-wiki', 'auto-go'),
        ]);

        expect(audit.liveSwarm).toEqual({
            total: 3,
            auto: 1,
            autoGo: 2,
            other: 0,
        });
        expect(audit.violations.map((entry) => entry.id)).toEqual(['spy-go', 'swarm-go']);
        expect(audit.autoGo).toBe(3);
    });

    it('counts live/swarm calls on other aliases as violations', () => {
        const audit = buildAliasAudit([entry('other', 'live-spy-trader', 'free-auto')]);

        expect(audit.liveSwarm).toEqual({ total: 1, auto: 0, autoGo: 0, other: 1 });
        expect(audit.violations).toHaveLength(1);
        expect(audit.other).toBe(1);
    });

    it('reports no live/swarm calls when only utility auto-go traffic exists', () => {
        const audit = buildAliasAudit([entry('wiki', 'auto-wiki', 'auto-go')]);

        expect(audit.liveSwarm.total).toBe(0);
        expect(audit.violations).toEqual([]);
        expect(audit.autoGo).toBe(1);
    });
});

describe('isLiveSwarmPurpose', () => {
    it('matches live and swarm-live prefixes', () => {
        expect(isLiveSwarmPurpose('live-spy-trader')).toBe(true);
        expect(isLiveSwarmPurpose('live-btc-trader')).toBe(true);
        expect(isLiveSwarmPurpose('swarm-live-spy')).toBe(true);
        expect(isLiveSwarmPurpose('auto-wiki')).toBe(false);
        expect(isLiveSwarmPurpose(null)).toBe(false);
        expect(isLiveSwarmPurpose('')).toBe(false);
    });
});
