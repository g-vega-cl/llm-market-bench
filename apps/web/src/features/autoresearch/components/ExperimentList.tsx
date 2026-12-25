import type { PromptExperiment } from '@llm-market-bench/database';
import {
    Badge,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@llm-market-bench/ui-design-system';
import { signToneOrMuted } from '~/lib/sign-tone';
import { isExperimentColdStart } from '../utils/coldStart';
import { formatTrackLabel } from './TrackTabs';

interface ExperimentListProps {
    experiments: PromptExperiment[];
    onSelect: (experiment: PromptExperiment) => void;
    selectedId?: string;
}

function formatStableDate(dateStr: string): string {
    if (!dateStr) return 'N/A';
    const parts = dateStr.split('T')[0].split('-');
    if (parts.length === 3) {
        const year = parts[0];
        const monthStr = parts[1];
        const dayStr = parts[2];
        const months = [
            'Jan',
            'Feb',
            'Mar',
            'Apr',
            'May',
            'Jun',
            'Jul',
            'Aug',
            'Sep',
            'Oct',
            'Nov',
            'Dec',
        ];
        const monthIndex = parseInt(monthStr, 10) - 1;
        if (monthIndex >= 0 && monthIndex < 12) {
            const day = parseInt(dayStr, 10);
            return `${months[monthIndex]} ${day}, ${year}`;
        }
    }
    const date = new Date(dateStr);
    return date.toLocaleDateString('en-US', {
        timeZone: 'America/New_York',
        month: 'short',
        day: 'numeric',
        year: 'numeric',
    });
}

export function ExperimentList({ experiments, onSelect, selectedId }: ExperimentListProps) {
    return (
        <Table>
            <TableHeader>
                <TableRow isHoverable={false}>
                    <TableHead>Variant</TableHead>
                    <TableHead>Track</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Score</TableHead>
                    <TableHead>Period</TableHead>
                    <TableHead>Status</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {experiments.map((exp) => {
                    const score = exp.metrics?.score ?? 'N/A';
                    const isSelected = selectedId === exp.id;

                    return (
                        <TableRow
                            key={exp.id}
                            onClick={() => onSelect(exp)}
                            className={isSelected ? 'bg-voxel-elevated' : 'cursor-pointer'}
                        >
                            <TableCell className="font-mono">
                                <div className="flex items-center gap-2">
                                    <span>{exp.variant_tag}</span>
                                    {(exp.research_output as { selected_tools?: string[] })
                                        ?.selected_tools && (
                                        <Badge
                                            colorScheme="accent"
                                            variant="soft"
                                            className="px-1.5 py-0 font-sans tracking-wide"
                                        >
                                            Pull
                                        </Badge>
                                    )}
                                </div>
                            </TableCell>
                            <TableCell>
                                <div className="flex items-center gap-1.5 flex-wrap">
                                    <Badge
                                        colorScheme="accent"
                                        variant="soft"
                                        className="whitespace-nowrap"
                                    >
                                        {formatTrackLabel(exp.track_id)}
                                    </Badge>
                                    {isExperimentColdStart(exp) && (
                                        <Badge
                                            colorScheme="warning"
                                            variant="soft"
                                            className="whitespace-nowrap"
                                        >
                                            From 0
                                        </Badge>
                                    )}
                                </div>
                            </TableCell>

                            <TableCell tone="muted">{exp.experiment_type}</TableCell>
                            <TableCell tone={signToneOrMuted(score)}>{score}</TableCell>
                            <TableCell tone="muted">
                                {formatStableDate(exp.week_start)} -{' '}
                                {formatStableDate(exp.week_end)}
                            </TableCell>
                            <TableCell>
                                <StatusLabel status={exp.status} />
                            </TableCell>
                        </TableRow>
                    );
                })}
            </TableBody>
        </Table>
    );
}

function StatusLabel({ status }: { status: string }) {
    switch (status) {
        case 'active':
            return <span className="text-xs font-normal text-success">Active</span>;
        case 'baseline':
            return <span className="text-xs font-normal text-accent">Baseline</span>;
        case 'saved':
        case 'kept':
            return <span className="text-xs font-normal text-voxel-muted">Saved</span>;
        case 'discarded':
            return <span className="text-xs font-normal text-voxel-muted">Discarded</span>;
        case 'crashed':
            return (
                <Badge colorScheme="danger" variant="soft">
                    Crashed
                </Badge>
            );
        default:
            return <span className="text-xs font-normal text-voxel-muted">{status}</span>;
    }
}
