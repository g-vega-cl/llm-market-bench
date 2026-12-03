/**
 * Collects a lightweight, non-invasive browser signal string for guest abuse
 * correlation (hashed server-side into `fp_hash`). Never used as a sole
 * identity key; only paired with Turnstile + signed `bfy_guest` cookie + `ip_hash`.
 */
export function collectClientFingerprint(): string | null {
    if (typeof window === 'undefined' || typeof navigator === 'undefined') {
        return null;
    }
    try {
        const parts = [
            navigator.userAgent || '',
            navigator.language || '',
            String(navigator.hardwareConcurrency ?? ''),
            String(window.screen?.width ?? ''),
            String(window.screen?.height ?? ''),
            String(window.screen?.colorDepth ?? ''),
            Intl.DateTimeFormat().resolvedOptions().timeZone || '',
        ];
        return parts.join('|');
    } catch {
        return null;
    }
}
