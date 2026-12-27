import type { StrategyTrustVerdict } from '@llm-market-bench/database';
import { Skeleton } from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import * as React from 'react';
import { useChartFrameSize } from '~/features/portfolios/lib/use-chart-frame-size';
import { VERDICT_LABEL } from '../lib/arena-timeline';

export const PLOT_HEIGHT = 140;
export const PAD_X = 24;
export const DOT_RADIUS = 6;
export const COMPACT_DOT_RADIUS = 5;
export const MIN_DOT_SPACING = 14.5;
export const COMPACT_DOT_SPACING = 12;
const COMPACT_WIDTH_THRESHOLD = 480;
const MIN_Y = 30;
const MAX_Y = 104;
const CENTER_Y = 67;
const PINE_INK = '#166534';
const TERRACOTTA_INK = '#b8371f';

export interface CohortDotItem {
    portfolioId: string;
    name: string;
    categoryLabel: 'LLM' | 'System' | 'User Bot';
    excessReturnPct: number;
    liveDays: number;
    verdict: StrategyTrustVerdict;
    isEligible: boolean;
}

export interface CohortDomain {
    min: number;
    max: number;
}

export interface PlacedCohortDot extends CohortDotItem {
    cx: number;
    cy: number;
}

export interface CohortDistributionSummary {
    total: number;
    beatingCount: number;
    medianExcessPct: number | null;
    leaderId: string | null;
}

function formatSignedPct(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return '—';
    const normalized = Math.abs(value) < 0.005 ? 0 : value;
    return `${normalized >= 0 ? '+' : ''}${normalized.toFixed(2)}%`;
}

function formatAxisTick(value: number): string {
    if (!Number.isFinite(value)) return '—';
    const normalized = Math.abs(value) < 0.05 ? 0 : value;
    const text = Number.isInteger(normalized) ? `${normalized}` : normalized.toFixed(1);
    return normalized > 0 ? `+${text}%` : `${text}%`;
}

/** Linear domain always spanning 0.0% (SPY) with breathing room at both edges. */
export function computeCohortDomain(values: number[]): CohortDomain {
    const finite = values.filter(Number.isFinite);
    if (finite.length === 0) return { min: -2, max: 2 };

    const rawMin = Math.min(0, ...finite);
    const rawMax = Math.max(0, ...finite);
    const rawSpan = Math.max(4, rawMax - rawMin);
    const edgePad = Math.max(1, rawSpan * 0.08);
    const zeroPad = Math.max(1, rawSpan * 0.12);

    const minBound = rawMin === 0 ? -zeroPad : rawMin - edgePad;
    const maxBound = rawMax === 0 ? zeroPad : rawMax + edgePad;
    const step = rawSpan < 6 ? 0.5 : 1;

    return {
        min: Math.floor(minBound / step) * step,
        max: Math.ceil(maxBound / step) * step,
    };
}

function minDistanceToPlaced(cx: number, y: number, nearby: PlacedCohortDot[]): number {
    let best = Number.POSITIVE_INFINITY;
    for (const dot of nearby) {
        const d = Math.hypot(cx - dot.cx, y - dot.cy);
        if (d < best) best = d;
    }
    return best;
}

function findNonCollidingY(
    cx: number,
    placed: PlacedCohortDot[],
    preferUpper: boolean,
    minSpacing: number,
): number {
    const nearby = placed.filter((dot) => Math.abs(dot.cx - cx) < minSpacing);
    if (nearby.length === 0) return CENTER_Y;

    const candidates: number[] = [CENTER_Y];
    for (const dot of nearby) {
        const dx = cx - dot.cx;
        const dy = Math.sqrt(Math.max(0, minSpacing * minSpacing - dx * dx)) + 0.1;
        const above = dot.cy - dy;
        const below = dot.cy + dy;
        if (above >= MIN_Y && above <= MAX_Y) candidates.push(above);
        if (below >= MIN_Y && below <= MAX_Y) candidates.push(below);
    }

    const valid = candidates.filter((y) => minDistanceToPlaced(cx, y, nearby) >= minSpacing - 0.05);
    if (valid.length > 0) {
        valid.sort((a, b) => {
            const diff = Math.abs(a - CENTER_Y) - Math.abs(b - CENTER_Y);
            if (Math.abs(diff) > 0.05) return diff;
            return preferUpper ? a - b : b - a;
        });
        return valid[0];
    }

    // Fallback when a dense vertical tie fills [MIN_Y, MAX_Y]: stay inside bounds cleanly.
    let bestY = CENTER_Y;
    let bestClearance = -1;
    for (let y = MIN_Y; y <= MAX_Y; y += 2) {
        const clearance = minDistanceToPlaced(cx, y, nearby);
        if (clearance > bestClearance) {
            bestClearance = clearance;
            bestY = y;
        }
    }
    return bestY;
}

/** Deterministic symmetric beeswarm layout along the horizontal excess-vs-SPY axis. */
export function layoutCohortDots(
    items: CohortDotItem[],
    svgWidth: number,
): { dots: PlacedCohortDot[]; domain: CohortDomain; zeroX: number; dotRadius: number } {
    const finiteItems = items.filter((item) => Number.isFinite(item.excessReturnPct));
    const domain = computeCohortDomain(finiteItems.map((item) => item.excessReturnPct));
    const plotW = Math.max(80, svgWidth - PAD_X * 2);
    const span = Math.max(1e-6, domain.max - domain.min);
    const xForValue = (v: number): number => PAD_X + ((v - domain.min) / span) * plotW;
    const isCompact = svgWidth < COMPACT_WIDTH_THRESHOLD;
    const dotRadius = isCompact ? COMPACT_DOT_RADIUS : DOT_RADIUS;
    const minSpacing = isCompact ? COMPACT_DOT_SPACING : MIN_DOT_SPACING;

    const sorted = [...finiteItems].sort(
        (a, b) =>
            a.excessReturnPct - b.excessReturnPct || a.portfolioId.localeCompare(b.portfolioId),
    );

    const placed: PlacedCohortDot[] = [];
    for (let idx = 0; idx < sorted.length; idx++) {
        const item = sorted[idx];
        const cx = xForValue(item.excessReturnPct);
        const cy = findNonCollidingY(cx, placed, idx % 2 === 0, minSpacing);
        placed.push({ ...item, cx, cy });
    }

    return {
        dots: placed,
        domain,
        zeroX: xForValue(0),
        dotRadius,
    };
}

export function summarizeCohortDistribution(items: CohortDotItem[]): CohortDistributionSummary {
    const finite = items.filter((item) => Number.isFinite(item.excessReturnPct));
    if (finite.length === 0) {
        return { total: 0, beatingCount: 0, medianExcessPct: null, leaderId: null };
    }

    const sortedValues = finite.map((i) => i.excessReturnPct).sort((a, b) => a - b);
    const mid = Math.floor(sortedValues.length / 2);
    const medianExcessPct =
        sortedValues.length % 2 === 1
            ? sortedValues[mid]
            : (sortedValues[mid - 1] + sortedValues[mid]) / 2;

    const leader = [...finite].sort(
        (a, b) =>
            b.excessReturnPct - a.excessReturnPct ||
            Number(b.isEligible) - Number(a.isEligible) ||
            a.portfolioId.localeCompare(b.portfolioId),
    )[0];

    return {
        total: finite.length,
        beatingCount: finite.filter((i) => i.excessReturnPct >= 0).length,
        medianExcessPct,
        leaderId: leader?.portfolioId ?? null,
    };
}

function CohortDotMarker({
    dot,
    dotRadius,
    isSelected,
    onSelect,
}: {
    dot: PlacedCohortDot;
    dotRadius: number;
    isSelected: boolean;
    onSelect: (portfolioId: string) => void;
}) {
    const ink = dot.excessReturnPct >= 0 ? PINE_INK : TERRACOTTA_INK;
    const handleKeyDown = (event: React.KeyboardEvent<SVGGElement>) => {
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            onSelect(dot.portfolioId);
        }
    };

    return (
        <g
            data-testid={`cohort-dot-${dot.portfolioId}`}
            data-portfolio-id={dot.portfolioId}
            data-selected={isSelected ? 'true' : 'false'}
            data-eligible={dot.isEligible ? 'true' : 'false'}
            role="option"
            tabIndex={0}
            aria-selected={isSelected}
            aria-label={`${dot.name}, ${formatSignedPct(dot.excessReturnPct)} vs SPY, ${VERDICT_LABEL[dot.verdict]}`}
            className="cursor-pointer focus:outline-none"
            onClick={() => onSelect(dot.portfolioId)}
            onFocus={() => onSelect(dot.portfolioId)}
            onKeyDown={handleKeyDown}
        >
            <circle cx={dot.cx} cy={dot.cy} r={14} fill="transparent" />
            <circle
                data-dot-marker="true"
                cx={dot.cx}
                cy={dot.cy}
                r={dot.isEligible ? dotRadius : dotRadius - 0.75}
                fill={dot.isEligible ? ink : '#ffffff'}
                stroke={dot.isEligible ? '#ffffff' : ink}
                strokeWidth={dot.isEligible ? 1.5 : 1.75}
            />
        </g>
    );
}

function CohortReadoutBar({ item }: { item: CohortDotItem }) {
    const isPos = item.excessReturnPct >= 0;
    const sessionLabel = item.liveDays === 1 ? 'session' : 'sessions';

    return (
        <div
            data-testid="cohort-dot-readout"
            className="paper-slot px-3 py-2 min-h-11 flex flex-wrap items-center gap-x-4 gap-y-1 min-w-0 font-mono text-xs font-normal"
        >
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 min-w-0">
                <span className="font-sans text-sm font-semibold text-ink truncate">
                    {item.name}
                </span>
                <span className="text-muted whitespace-nowrap">{item.categoryLabel}</span>
                <span
                    className={`tabular-nums whitespace-nowrap ${
                        isPos ? 'text-success' : 'text-danger'
                    }`}
                >
                    {formatSignedPct(item.excessReturnPct)} vs SPY
                </span>
                <span className="text-muted tabular-nums whitespace-nowrap">
                    {item.liveDays} {sessionLabel} · {VERDICT_LABEL[item.verdict]}
                </span>
            </div>
            <Link
                to="/portfolios/$portfolioId"
                params={{ portfolioId: item.portfolioId }}
                className="pointer-coarse:relative pointer-coarse:before:absolute pointer-coarse:before:inset-x-0 pointer-coarse:before:-inset-y-3.5 pointer-coarse:before:content-[''] text-xs font-normal text-ink hover:text-accent hover:underline whitespace-nowrap"
            >
                Open dossier ›
            </Link>
        </div>
    );
}

interface CohortDistributionPlotProps {
    items: CohortDotItem[];
    selectedPortfolioId: string | null;
    onSelectPortfolio: (portfolioId: string) => void;
}

export function CohortDistributionPlot({
    items,
    selectedPortfolioId,
    onSelectPortfolio,
}: CohortDistributionPlotProps) {
    const { frameRef, size } = useChartFrameSize();
    const finiteItems = React.useMemo(
        () => items.filter((item) => Number.isFinite(item.excessReturnPct)),
        [items],
    );
    const summary = React.useMemo(() => summarizeCohortDistribution(finiteItems), [finiteItems]);
    const isMeasured = size.width > 120;
    const svgWidth = size.width;

    const layout = React.useMemo(
        () => (isMeasured ? layoutCohortDots(finiteItems, svgWidth) : null),
        [isMeasured, finiteItems, svgWidth],
    );

    if (finiteItems.length === 0) return null;

    const selectedItem =
        finiteItems.find((item) => item.portfolioId === selectedPortfolioId) ??
        finiteItems.find((item) => item.portfolioId === summary.leaderId) ??
        finiteItems[0];

    const selectedDot =
        layout?.dots.find((dot) => dot.portfolioId === selectedItem.portfolioId) ?? null;

    const clampedSpyLabelX = layout
        ? Math.max(PAD_X + 32, Math.min(svgWidth - PAD_X - 32, layout.zeroX))
        : 0;
    const showZeroBottomTick =
        layout !== null && layout.zeroX - PAD_X >= 44 && svgWidth - PAD_X - layout.zeroX >= 44;

    return (
        <div
            data-testid="cohort-distribution-card"
            className="paper-card p-4 flex flex-col gap-3 min-w-0"
        >
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 min-w-0 font-mono text-xs font-normal">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 min-w-0 tabular-nums">
                    <span className="text-ink whitespace-nowrap">
                        {summary.beatingCount} of {summary.total} beating SPY
                    </span>
                    <span className="text-muted whitespace-nowrap">
                        · Median {formatSignedPct(summary.medianExcessPct)}
                    </span>
                </div>
                <div className="flex items-center gap-4 text-muted whitespace-nowrap">
                    <span className="inline-flex items-center gap-1.5">
                        <svg viewBox="0 0 12 12" className="w-3 h-3 shrink-0" aria-hidden="true">
                            <circle cx={6} cy={6} r={4.5} fill="#166534" />
                        </svg>
                        <span>Eligible</span>
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                        <svg viewBox="0 0 12 12" className="w-3 h-3 shrink-0" aria-hidden="true">
                            <circle
                                cx={6}
                                cy={6}
                                r={4}
                                fill="#ffffff"
                                stroke="#166534"
                                strokeWidth={1.75}
                            />
                        </svg>
                        <span>Collecting</span>
                    </span>
                </div>
            </div>

            <div ref={frameRef} className="w-full min-w-0">
                {layout ? (
                    <svg
                        data-testid="cohort-distribution-svg"
                        width={svgWidth}
                        height={PLOT_HEIGHT}
                        viewBox={`0 0 ${svgWidth} ${PLOT_HEIGHT}`}
                        className="w-full block select-none"
                        role="img"
                        aria-label={`Cohort excess return distribution vs SPY: ${summary.beatingCount} of ${summary.total} portfolios beating SPY`}
                    >
                        <line
                            x1={PAD_X}
                            y1={CENTER_Y}
                            x2={svgWidth - PAD_X}
                            y2={CENTER_Y}
                            stroke="#e5e0d5"
                            strokeWidth={1}
                        />
                        <line
                            data-testid="cohort-spy-line"
                            x1={layout.zeroX}
                            y1={22}
                            x2={layout.zeroX}
                            y2={114}
                            stroke="#1e1b2e"
                            strokeWidth={1.75}
                            strokeDasharray="4 4"
                        />
                        <text
                            x={clampedSpyLabelX}
                            y={14}
                            textAnchor="middle"
                            fill="#1e1b2e"
                            fontFamily="JetBrains Mono, monospace"
                            fontSize={12}
                        >
                            SPY 0.0%
                        </text>

                        <g role="listbox" aria-label="Audited portfolios vs SPY">
                            {layout.dots.map((dot) => (
                                <CohortDotMarker
                                    key={dot.portfolioId}
                                    dot={dot}
                                    dotRadius={layout.dotRadius}
                                    isSelected={dot.portfolioId === selectedItem.portfolioId}
                                    onSelect={onSelectPortfolio}
                                />
                            ))}
                        </g>

                        {selectedDot ? (
                            <circle
                                data-testid="cohort-selection-ring"
                                cx={selectedDot.cx}
                                cy={selectedDot.cy}
                                r={layout.dotRadius + 3.5}
                                fill="none"
                                stroke="#1e1b2e"
                                strokeWidth={1.75}
                                pointerEvents="none"
                            />
                        ) : null}

                        <text
                            x={PAD_X}
                            y={130}
                            textAnchor="start"
                            fill="#5c586e"
                            fontFamily="JetBrains Mono, monospace"
                            fontSize={12}
                        >
                            {formatAxisTick(layout.domain.min)}
                        </text>
                        {showZeroBottomTick ? (
                            <text
                                x={layout.zeroX}
                                y={130}
                                textAnchor="middle"
                                fill="#5c586e"
                                fontFamily="JetBrains Mono, monospace"
                                fontSize={12}
                            >
                                0%
                            </text>
                        ) : null}
                        <text
                            x={svgWidth - PAD_X}
                            y={130}
                            textAnchor="end"
                            fill="#5c586e"
                            fontFamily="JetBrains Mono, monospace"
                            fontSize={12}
                        >
                            {formatAxisTick(layout.domain.max)}
                        </text>
                    </svg>
                ) : (
                    <Skeleton variant="block" className="w-full h-[140px]" />
                )}
            </div>

            <CohortReadoutBar item={selectedItem} />
        </div>
    );
}
