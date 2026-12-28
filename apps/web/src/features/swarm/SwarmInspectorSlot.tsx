import { Badge, MetricTile } from '@llm-market-bench/ui-design-system';
import type {
    SwarmBookSummary,
    SwarmLifecycleState,
    SwarmPredictionRow,
    SwarmPromptVariantRow,
} from './types';

const PREDICTOR_LANES = new Set(['daily_spy', 'daily_tlt', 'daily_picks', 'weekly_sector']);

function formatPct(value: number | null | undefined): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '—';
    const sign = value > 0 ? '+' : '';
    return `${sign}${value.toFixed(2)}%`;
}

function formatPValue(value: number | null | undefined): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '—';
    return value.toFixed(4);
}

function formatZScore(value: number | null | undefined): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '—';
    const sign = value > 0 ? '+' : '';
    return `${sign}${value.toFixed(2)}`;
}

export function formatLaneLabel(lane: string): string {
    if (lane === 'live_spy') return 'Live 5m SPY';
    if (lane === 'live_btc') return 'Live 5m BTC';
    if (lane === 'daily_spy') return 'Daily SPY Pred';
    if (lane === 'daily_tlt') return 'Daily TLT Pred';
    if (lane === 'daily_picks') return '3U/3D Picks';
    if (lane === 'weekly_sector') return 'Weekly Sector';
    return 'Daily Portfolio';
}

export function renderLifecycleCell(state: SwarmLifecycleState) {
    if (state === 'graduate_candidate') {
        return (
            <Badge colorScheme="success" variant="soft" size="xs">
                Graduate Candidate
            </Badge>
        );
    }
    if (state === 'frozen_survivor') {
        return (
            <Badge colorScheme="info" variant="soft" size="xs">
                Frozen Survivor
            </Badge>
        );
    }
    if (state === 'culled') {
        return (
            <Badge colorScheme="warning" variant="soft" size="xs">
                Culled
            </Badge>
        );
    }
    return <span className="text-muted">Active</span>;
}

function renderPredictionCallLabel(pred: SwarmPredictionRow): string {
    const payload = pred.payload_json ?? {};
    if (pred.lane === 'daily_picks') {
        const up = Array.isArray(payload.up_tickers) ? payload.up_tickers.join(',') : '';
        const down = Array.isArray(payload.down_tickers) ? payload.down_tickers.join(',') : '';
        return `UP [${up || '—'}] / DOWN [${down || '—'}]`;
    }
    if (pred.lane === 'weekly_sector') {
        const best = typeof payload.best_sector === 'string' ? payload.best_sector : pred.ticker;
        const worst = typeof payload.worst_sector === 'string' ? payload.worst_sector : '—';
        return `LONG ${best} / SHORT ${worst}`;
    }
    return `${pred.ticker} ${pred.direction}`;
}

function PromptAutoresearchSection({
    isFrozenBaseline,
    activePrompt,
    promptHistory,
}: {
    isFrozenBaseline: boolean;
    activePrompt: SwarmPromptVariantRow | null;
    promptHistory: SwarmPromptVariantRow[];
}) {
    return (
        <div data-testid="swarm-prompt-section" className="flex flex-col gap-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="type-label-sm text-muted">Active Prompt and Autoresearch</span>
                {activePrompt ? (
                    <span className="type-mono-sm text-muted">
                        {activePrompt.variant_tag} · {activePrompt.experiment_type} · Z{' '}
                        {formatZScore(activePrompt.score_z)}
                    </span>
                ) : null}
            </div>

            {activePrompt ? (
                <>
                    {activePrompt.selected_prompt_blocks.length > 0 ? (
                        <div className="flex flex-wrap gap-1.5">
                            {activePrompt.selected_prompt_blocks.map((block) => (
                                <Badge key={block} colorScheme="info" variant="soft" size="xs">
                                    {block}
                                </Badge>
                            ))}
                        </div>
                    ) : null}

                    {activePrompt.change_description ? (
                        <p className="type-body-sm text-ink">{activePrompt.change_description}</p>
                    ) : null}

                    {activePrompt.research_insight ? (
                        <p className="type-body-sm text-muted">
                            Insight: {activePrompt.research_insight}
                        </p>
                    ) : null}

                    <pre className="bg-surface border border-rule rounded p-3 max-h-64 overflow-y-auto whitespace-pre-wrap break-words type-mono-sm text-ink">
                        {activePrompt.prompt_content}
                    </pre>
                </>
            ) : isFrozenBaseline ? (
                <p className="type-body-sm text-muted">
                    Frozen control running the hardcoded baseline CORE_ANALYSIS_SYSTEM_PROMPT
                    without autoresearch mutations.
                </p>
            ) : (
                <p className="type-body-sm text-muted">
                    No active prompt variant stored yet. Seeded automatically on the next swarm run
                    or Sunday autoresearch pass.
                </p>
            )}

            {promptHistory.length > 0 ? (
                <div className="flex flex-col divide-y divide-rule border border-rule rounded bg-surface">
                    {promptHistory.map((row) => (
                        <div
                            key={row.variant_tag}
                            className="px-3 py-2 flex flex-wrap items-baseline justify-between gap-2"
                        >
                            <div className="flex flex-col gap-0.5 min-w-0">
                                <span className="type-mono-sm text-ink">
                                    {row.variant_tag}
                                    {row.parent_tag ? ` <- ${row.parent_tag}` : ''}
                                </span>
                                {row.change_description ? (
                                    <span className="type-body-sm text-muted">
                                        {row.change_description}
                                    </span>
                                ) : null}
                            </div>
                            <span className="type-mono-sm text-muted shrink-0">
                                {row.status} · {row.experiment_type} · Z {formatZScore(row.score_z)}
                                {row.excess_return_pct !== null
                                    ? ` · ${formatPct(row.excess_return_pct)}`
                                    : ''}
                            </span>
                        </div>
                    ))}
                </div>
            ) : null}
        </div>
    );
}

function PredictorScoreSection({ book }: { book: SwarmBookSummary }) {
    const { recentPredictions, predictionSummary } = book;
    return (
        <div data-testid="swarm-predictions-section" className="flex flex-col gap-3">
            <span className="type-label-sm text-muted">Predictor Calls and Accuracy</span>
            {predictionSummary ? (
                <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,9rem),1fr))] gap-3">
                    <MetricTile
                        label="Total Calls"
                        value={predictionSummary.totalCalls}
                        className="bg-surface"
                    />
                    <MetricTile
                        label="Settled"
                        value={predictionSummary.settledCount}
                        className="bg-surface"
                    />
                    <MetricTile
                        label="Hit Rate"
                        value={
                            predictionSummary.hitRatePct !== null
                                ? `${predictionSummary.hitRatePct.toFixed(1)}%`
                                : '—'
                        }
                        className="bg-surface"
                    />
                    <MetricTile
                        label="Avg Brier"
                        value={formatPValue(predictionSummary.avgBrier)}
                        className="bg-surface"
                    />
                </div>
            ) : null}

            {recentPredictions.length === 0 ? (
                <p className="type-body-sm text-muted">
                    No isolated predictions logged yet for this predictor slot.
                </p>
            ) : (
                <div className="flex flex-col divide-y divide-rule border border-rule rounded bg-surface">
                    {recentPredictions.map((pred) => (
                        <div
                            key={pred.id}
                            className="px-3 py-2 flex flex-wrap items-baseline justify-between gap-2"
                        >
                            <div className="flex flex-wrap items-center gap-2 min-w-0">
                                <span className="type-mono-sm text-ink">
                                    {renderPredictionCallLabel(pred)}
                                </span>
                                {pred.is_correct === true ? (
                                    <Badge colorScheme="success" variant="soft" size="xs">
                                        Hit
                                    </Badge>
                                ) : pred.is_correct === false ? (
                                    <Badge colorScheme="danger" variant="soft" size="xs">
                                        Miss
                                    </Badge>
                                ) : null}
                            </div>
                            <span className="type-mono-sm text-muted shrink-0">
                                {pred.target_date} · {Number(pred.confidence).toFixed(0)}% conf ·{' '}
                                {pred.status}
                                {pred.actual_return_pct !== null
                                    ? ` · ${formatPct(pred.actual_return_pct)}`
                                    : ''}
                                {pred.brier_score !== null
                                    ? ` · Brier ${formatPValue(pred.brier_score)}`
                                    : ''}
                            </span>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}

export function SwarmInspectorSlot({ book }: { book: SwarmBookSummary }) {
    const { slot, trust, recentTurns, activePrompt, promptHistory } = book;
    const isPredictor = PREDICTOR_LANES.has(slot.lane);

    return (
        <div
            data-testid="swarm-inspector-slot"
            className="bg-stone border border-rule rounded p-4 flex flex-col gap-4"
        >
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-rule pb-3">
                <div className="flex flex-col gap-0.5 min-w-0">
                    <h3 className="type-title text-ink">{slot.display_name}</h3>
                    <span className="type-mono-sm text-muted">
                        {slot.owner_id} · {formatLaneLabel(slot.lane)} · Epoch {slot.epoch_number} ·
                        Batch {slot.stagger_batch}
                    </span>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                    {renderLifecycleCell(slot.lifecycle_state)}
                    {slot.active_variant_tag ? (
                        <span className="type-mono-sm text-muted">
                            Prompt {slot.active_variant_tag}
                        </span>
                    ) : null}
                </div>
            </div>

            <div className="flex flex-col gap-1">
                <span className="type-label-sm text-muted">Frozen Mandate Charter</span>
                <p className="type-body-sm text-ink">{slot.charter}</p>
            </div>

            {trust ? (
                <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,9rem),1fr))] gap-3">
                    <MetricTile
                        label="CAPM Alpha (Ann.)"
                        value={formatPct(trust.capm_alpha_annualized)}
                        className="bg-surface"
                    />
                    <MetricTile
                        label="Sequential p"
                        value={formatPValue(trust.p_seq)}
                        className="bg-surface"
                    />
                    <MetricTile
                        label="Swarm Holm/BH q"
                        value={formatPValue(trust.q_bh)}
                        className="bg-surface"
                    />
                    <MetricTile
                        label="Max Drawdown"
                        value={`${trust.max_drawdown_pct.toFixed(2)}%`}
                        className="bg-surface"
                    />
                    <MetricTile
                        label="Live Days / Trades"
                        value={`${trust.live_days}d / ${trust.total_trades}`}
                        className="bg-surface"
                    />
                </div>
            ) : (
                <p className="type-body-sm text-muted">
                    No post-close shadow trust audit recorded yet. Audits accumulate in an isolated
                    swarm Holm/BH cohort separate from the 32 homepage books.
                </p>
            )}

            {trust?.verdict_reason ? (
                <p className="type-body-sm text-muted">Verdict note: {trust.verdict_reason}</p>
            ) : null}

            <PromptAutoresearchSection
                isFrozenBaseline={slot.role === 'mirror' && !slot.mirrored_track_id}
                activePrompt={activePrompt}
                promptHistory={promptHistory}
            />

            {isPredictor ? <PredictorScoreSection book={book} /> : null}

            <div className="flex flex-col gap-2">
                <span className="type-label-sm text-muted">Recent Isolated Turns</span>
                {recentTurns.length === 0 ? (
                    <p className="type-body-sm text-muted">
                        No swarm turns executed yet for this slot.
                    </p>
                ) : (
                    <div className="flex flex-col divide-y divide-rule border border-rule rounded bg-surface">
                        {recentTurns.map((turn) => (
                            <div
                                key={turn.id}
                                className="px-3 py-2 flex flex-wrap items-baseline justify-between gap-2"
                            >
                                <div className="flex flex-col gap-0.5 min-w-0">
                                    <span className="type-body-sm text-ink">
                                        {turn.summary ??
                                            `${turn.decisions_count} decisions, ${turn.trades_executed} trades`}
                                    </span>
                                    {turn.error_message ? (
                                        <span className="type-body-sm text-terracotta">
                                            {turn.error_message}
                                        </span>
                                    ) : null}
                                </div>
                                <span className="type-mono-sm text-muted shrink-0">
                                    {turn.session_date} · {turn.status} · {turn.tool_calls_count}{' '}
                                    tools
                                    {turn.tool_failures_count > 0
                                        ? ` (${turn.tool_failures_count} err)`
                                        : ''}
                                </span>
                            </div>
                        ))}
                    </div>
                )}
            </div>
        </div>
    );
}
