import { cn } from '../lib/cn';

export interface ConfidenceBarProps {
    label: string;
    value: number;
    colorScheme?: 'accent' | 'success' | 'danger' | 'info' | 'warning';
    textStyle?: 'default' | 'hero';
    className?: string;
}

const segmentBg: Record<string, string> = {
    accent: 'bg-ink',
    success: 'bg-pine',
    danger: 'bg-terracotta',
    info: 'bg-info',
    warning: 'bg-amber',
};

const SEGMENT_INDICES = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9] as const;

export function ConfidenceBar({
    label,
    value,
    colorScheme = 'accent',
    textStyle = 'default',
    className,
}: ConfidenceBarProps) {
    const clampedValue = Math.max(0, Math.min(100, value));
    const filledSegments = Math.round(clampedValue / 10);
    const activeColorClass = segmentBg[colorScheme] ?? segmentBg.accent;
    const isHero = textStyle === 'hero';

    return (
        <div className={cn('flex items-center gap-2', className)}>
            <span className={cn('text-xs font-medium', isHero ? 'text-ink' : 'text-muted')}>
                {label}
            </span>
            <div className="grid grid-cols-10 gap-0.5 rounded-sm border border-rule bg-stone p-1 flex-1 min-w-24 max-w-36">
                {SEGMENT_INDICES.map((idx) => {
                    const isFilled = idx < filledSegments;
                    return (
                        <span
                            key={idx}
                            data-testid="confidence-segment"
                            data-filled={isFilled ? 'true' : 'false'}
                            className={cn(
                                'h-2 rounded-sm transition-colors',
                                isFilled ? activeColorClass : 'bg-rule',
                            )}
                        />
                    );
                })}
            </div>
            <span className="text-xs font-medium font-mono tabular-nums text-ink">
                {clampedValue}%
            </span>
        </div>
    );
}
