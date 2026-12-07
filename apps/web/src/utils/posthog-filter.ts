import type { CaptureResult } from 'posthog-js';
import { isDynamicChunkError } from './chunk-reload';

/**
 * Checks whether an incoming PostHog event represents a synthetic CefSharp unhandled rejection
 * produced when Microsoft 365 Defender / Outlook "Safe Links" crawlers dispose host objects.
 */
export function isCefSharpScannerException(event: CaptureResult | null | undefined): boolean {
    if (!event || event.event !== '$exception' || !event.properties) {
        return false;
    }

    const { $exception_list, $exception_values, $exception_message } = event.properties;

    const matchesSignature = (text: unknown): boolean => {
        if (typeof text !== 'string') return false;
        return text.includes('Object Not Found Matching Id') && text.includes('MethodName:');
    };

    if (Array.isArray($exception_list)) {
        if (
            $exception_list.some((item) => {
                if (typeof item === 'string') return matchesSignature(item);
                return (
                    matchesSignature(item?.value) ||
                    matchesSignature(item?.type) ||
                    matchesSignature(item?.stack)
                );
            })
        ) {
            return true;
        }
    }

    if (Array.isArray($exception_values)) {
        if (
            $exception_values.some((item) => {
                if (typeof item === 'string') return matchesSignature(item);
                return matchesSignature(item?.value) || matchesSignature(item?.type);
            })
        ) {
            return true;
        }
    }

    if (matchesSignature($exception_message)) {
        return true;
    }

    try {
        const serialized = JSON.stringify(event.properties);
        if (matchesSignature(serialized)) {
            return true;
        }
    } catch {
        // Safe fallback in case of circular references
    }

    return false;
}

/**
 * Exceptions the browser itself refuses to make attributable.
 *
 * `Script error.` is what `window.onerror` reports for a script that failed
 * without CORS headers — always a third-party or extension-injected script, and
 * the event carries no frames. Brave's built-in wallet also patches
 * `window.ethereum` into every page and throws from its own script, surfacing as
 * `undefined is not an object (evaluating 'window.ethereum…')`.
 *
 * Neither can be fixed here and both drown the error feed, so they are dropped
 * at the SDK. Every entry must match, so a real error chained after one of these
 * still ships.
 */
const SCRIPT_ERROR_VALUE = /^script error\.?$/i;
const WALLET_PROVIDER_VALUE = /window\.ethereum/;

export function isUnattributableBrowserException(event: CaptureResult | null | undefined): boolean {
    if (!event || event.event !== '$exception' || !event.properties) return false;
    const list = event.properties.$exception_list;
    if (!Array.isArray(list) || list.length === 0) return false;

    return list.every((item) => {
        if (!item || typeof item !== 'object') return false;
        const value = typeof item.value === 'string' ? item.value : '';
        if (SCRIPT_ERROR_VALUE.test(value)) return true;
        const type = typeof item.type === 'string' ? item.type : '';
        return (
            (type === 'TypeError' || type === 'ReferenceError') && WALLET_PROVIDER_VALUE.test(value)
        );
    });
}

const CHUNK_RELOAD_TS_KEY = 'benchify:last_chunk_reload_ts';
const CHUNK_RELOAD_WINDOW_MS = 60_000;

/**
 * True when the chunk-reload circuit breaker has claimed a reload in the current
 * cooldown window, meaning a dynamic-import failure has already been (or is being)
 * recovered by a page reload.
 */
function chunkReloadClaimedRecently(): boolean {
    if (typeof sessionStorage === 'undefined') return false;
    try {
        const raw = sessionStorage.getItem(CHUNK_RELOAD_TS_KEY);
        if (raw === null || raw === '') return false;
        const ts = Number(raw);
        if (!Number.isFinite(ts) || ts < 0) return false;
        return Date.now() - ts <= CHUNK_RELOAD_WINDOW_MS;
    } catch {
        return false;
    }
}

/**
 * Extract every human-readable string from an exception event so a chunk-load
 * failure message can be found regardless of which PostHog property it landed in.
 */
function exceptionTexts(event: CaptureResult): string[] {
    const props = event.properties;
    const collect = (item: unknown): string[] => {
        if (typeof item === 'string') return [item];
        if (item && typeof item === 'object') {
            const candidate = (item as { value?: unknown }).value;
            return typeof candidate === 'string' ? [candidate] : [String(item)];
        }
        return [];
    };
    const listTexts: string[] = [];
    if (Array.isArray(props.$exception_list)) {
        for (const item of props.$exception_list) {
            listTexts.push(...collect(item));
        }
    }
    const valueTexts: string[] = [];
    if (Array.isArray(props.$exception_values)) {
        for (const item of props.$exception_values) {
            valueTexts.push(...collect(item));
        }
    }
    const messageText =
        typeof props.$exception_message === 'string' ? [props.$exception_message] : [];
    return [...listTexts, ...valueTexts, ...messageText];
}

function isRecoveredChunkError(event: CaptureResult): boolean {
    const props = event.properties;
    if (!props) return false;

    // Explicit tag set by the DefaultCatchBoundary when a chunk error was auto-reloaded.
    if (props.chunk_error === true) return true;

    // A dynamic-import / chunk-load failure message anywhere in the exception payload.
    return exceptionTexts(event).some((text) => isDynamicChunkError(text));
}

/**
 * PostHog before_send lifecycle handler.
 * Completely drops synthetic CefSharp crawler exceptions and chunk-load errors that the
 * chunk-reload circuit breaker has already recovered, preventing duplicate telemetry issues.
 */
export function posthogBeforeSend(event: CaptureResult | null | undefined): CaptureResult | null {
    if (!event) return null;

    if (isCefSharpScannerException(event)) {
        return null;
    }

    if (isUnattributableBrowserException(event)) {
        return null;
    }

    if (isRecoveredChunkError(event) && chunkReloadClaimedRecently()) {
        return null;
    }

    return event;
}
