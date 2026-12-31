import { Badge, Card, MetricTile, SectionHeading } from '@llm-market-bench/ui-design-system';
import type { LlmAliasAudit } from './llm-logs-alias-audit';
import { formatNumber, formatTimestamp } from './llm-logs-utils';

export function LlmAliasAuditCard({ audit }: { audit: LlmAliasAudit }) {
    const showAlert = audit.violations.length > 0;
    const otherAliases = audit.liveSwarm.other > 0;
    const windowLabel = audit.windowMinutes
        ? `last ${audit.windowMinutes} minutes`
        : 'current page';

    return (
        <Card className="p-4 flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
                <SectionHeading>Live / Swarm Alias Audit</SectionHeading>
                <span className="text-xs font-normal text-muted font-mono tabular-nums">
                    {windowLabel}: {audit.checked} calls
                </span>
            </div>

            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,12rem),1fr))] gap-4 items-stretch">
                <MetricTile label="Live/Swarm Calls" value={formatNumber(audit.liveSwarm.total)} />
                <MetricTile label="auto" value={formatNumber(audit.liveSwarm.auto)} />
                <MetricTile label="non-auto" value={formatNumber(audit.liveSwarm.autoGo)} />
                <MetricTile label="Other aliases" value={formatNumber(audit.liveSwarm.other)} />
            </div>

            {showAlert ? (
                <div className="flex flex-col gap-2 rounded border border-danger/40 bg-danger/5 p-3 text-xs">
                    <p className="font-semibold text-danger">
                        <Badge variant="soft" colorScheme="danger">
                            ALERT
                        </Badge>{' '}
                        {audit.liveSwarm.autoGo} live/swarm call(s) on non-auto
                        {otherAliases ? `; ${audit.liveSwarm.other} on another alias` : ''}.
                    </p>
                    <ul className="flex flex-col gap-1 font-mono">
                        {audit.violations.slice(0, 5).map((entry) => (
                            <li key={entry.id}>
                                {formatTimestamp(entry.timestamp)} · {entry.requested_model} ·{' '}
                                {entry.purpose ?? 'unscoped'}
                            </li>
                        ))}
                    </ul>
                    {audit.violations.length > 5 && (
                        <p className="text-muted">
                            +{audit.violations.length - 5} more violation
                            {audit.violations.length === 6 ? '' : 's'}
                        </p>
                    )}
                </div>
            ) : (
                <p className="text-xs text-muted">
                    {audit.liveSwarm.total === 0
                        ? `No live/swarm calls in the ${windowLabel}; utility non-auto calls are not counted.`
                        : `All live/swarm calls in the ${windowLabel} are using auto.`}
                </p>
            )}
        </Card>
    );
}
