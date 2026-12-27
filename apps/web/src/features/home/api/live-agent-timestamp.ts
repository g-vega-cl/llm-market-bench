const ISO_TIMESTAMP_PATTERN = /^\d{4}-\d{2}-\d{2}T/;

export function parseIsoTimestampMs(value?: string | null): number | null {
    if (!value || !ISO_TIMESTAMP_PATTERN.test(value)) return null;
    const parsed = Date.parse(value);
    return Number.isFinite(parsed) ? parsed : null;
}

export function pickLatestIsoTimestamp(
    previous?: string,
    ...candidates: Array<string | undefined>
): string | undefined {
    let best = previous;
    let bestMs = parseIsoTimestampMs(previous);
    for (const candidate of candidates) {
        const candidateMs = parseIsoTimestampMs(candidate);
        if (candidateMs !== null && (bestMs === null || candidateMs > bestMs)) {
            best = candidate;
            bestMs = candidateMs;
        }
    }
    return best;
}
