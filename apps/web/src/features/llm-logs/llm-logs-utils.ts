export function formatTimestamp(iso: string): string {
    if (!iso) return '-';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toISOString().replace('T', ' ').slice(0, 19);
}

export function formatNumber(n: number): string {
    return new Intl.NumberFormat('en-US').format(Math.round(n));
}
