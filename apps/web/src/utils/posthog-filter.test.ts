import type { CaptureResult } from 'posthog-js';
import { afterEach, describe, expect, it } from 'vitest';
import {
    isCefSharpScannerException,
    isUnattributableBrowserException,
    posthogBeforeSend,
} from './posthog-filter';

describe('posthog-filter CefSharp scanner detection', () => {
    it('detects CefSharp synthetic exception in $exception_list', () => {
        const event: CaptureResult = {
            uuid: 'test-uuid-1',
            event: '$exception',
            properties: {
                $exception_level: 'error',
                $exception_list: [
                    {
                        type: 'UnhandledRejection',
                        value: 'Non-Error promise rejection captured with value: Object Not Found Matching Id:3, MethodName:update, ParamCount:4',
                    },
                ],
            },
        };

        expect(isCefSharpScannerException(event)).toBe(true);
    });

    it('detects CefSharp synthetic exception in $exception_values', () => {
        const event: CaptureResult = {
            uuid: 'test-uuid-2',
            event: '$exception',
            properties: {
                $exception_level: 'error',
                $exception_values: [
                    'Object Not Found Matching Id:2, MethodName:update, ParamCount:4',
                ],
            },
        };

        expect(isCefSharpScannerException(event)).toBe(true);
    });

    it('detects CefSharp synthetic exception in $exception_message', () => {
        const event: CaptureResult = {
            uuid: 'test-uuid-3',
            event: '$exception',
            properties: {
                $exception_level: 'error',
                $exception_message:
                    'UnhandledRejection: Non-Error promise rejection captured with value: Object Not Found Matching Id:3, MethodName:update, ParamCount:4',
            },
        };

        expect(isCefSharpScannerException(event)).toBe(true);
    });

    it('returns false for standard application exceptions', () => {
        const event: CaptureResult = {
            uuid: 'test-uuid-4',
            event: '$exception',
            properties: {
                $exception_level: 'error',
                $exception_list: [
                    {
                        type: 'TypeError',
                        value: 'Cannot read properties of undefined (reading "map")',
                    },
                ],
            },
        };

        expect(isCefSharpScannerException(event)).toBe(false);
    });

    it('returns false for non-exception events', () => {
        const event: CaptureResult = {
            uuid: 'test-uuid-5',
            event: '$pageview',
            properties: {
                $current_url: 'https://example.com/portfolios',
            },
        };

        expect(isCefSharpScannerException(event)).toBe(false);
    });

    it('returns false for null or malformed events', () => {
        expect(isCefSharpScannerException(null)).toBe(false);
        expect(isCefSharpScannerException(undefined as unknown as CaptureResult)).toBe(false);
        expect(isCefSharpScannerException({} as CaptureResult)).toBe(false);
    });
});

describe('posthogBeforeSend event filtering', () => {
    it('drops CefSharp scanner exception with Id:4 (exact PostHog report signature)', () => {
        const event: CaptureResult = {
            uuid: 'test-uuid-safelinks-id4',
            event: '$exception',
            properties: {
                $exception_level: 'error',
                $exception_list: [
                    {
                        type: 'UnhandledRejection',
                        value: 'Non-Error promise rejection captured with value: Object Not Found Matching Id:4, MethodName:update, ParamCount:4',
                    },
                ],
            },
        };

        const result = posthogBeforeSend(event);

        expect(result).toBeNull();
    });

    it('drops CefSharp scanner exception across different bridge IDs and property layouts', () => {
        const event: CaptureResult = {
            uuid: 'test-uuid-6',
            event: '$exception',
            properties: {
                $exception_level: 'error',
                $exception_list: [
                    {
                        type: 'UnhandledRejection',
                        value: 'Non-Error promise rejection captured with value: Object Not Found Matching Id:3, MethodName:update, ParamCount:4',
                    },
                ],
            },
        };

        const result = posthogBeforeSend(event);

        expect(result).toBeNull();
    });

    it('leaves legitimate application errors intact at error severity', () => {
        const event: CaptureResult = {
            uuid: 'test-uuid-7',
            event: '$exception',
            properties: {
                $exception_level: 'error',
                $exception_list: [
                    {
                        type: 'RangeError',
                        value: 'Invalid array length',
                    },
                ],
            },
        };

        const result = posthogBeforeSend(event);

        expect(result).toEqual(event);
        expect(result?.properties?.$exception_level).toBe('error');
        expect(result?.properties?.$scanner_detected).toBeUndefined();
    });

    it('leaves normal analytics events intact', () => {
        const event: CaptureResult = {
            uuid: 'test-uuid-8',
            event: '$pageview',
            properties: {
                $current_url: 'https://example.com/daily-predictions',
            },
        };

        const result = posthogBeforeSend(event);

        expect(result).toEqual(event);
    });

    it('returns null when input event is null or undefined', () => {
        expect(posthogBeforeSend(null)).toBeNull();
        expect(posthogBeforeSend(undefined as unknown as CaptureResult)).toBeNull();
    });
});

describe('posthog-filter recovered chunk exceptions', () => {
    afterEach(() => {
        window.sessionStorage.removeItem('benchify:last_chunk_reload_ts');
        window.sessionStorage.removeItem('benchify:chunk_reload_count');
    });

    it('drops a chunk error already recovered by the reload circuit breaker', () => {
        window.sessionStorage.setItem('benchify:last_chunk_reload_ts', String(Date.now()));
        const event: CaptureResult = {
            uuid: 'chunk-1',
            event: '$exception',
            properties: {
                $exception_level: 'error',
                $exception_list: [
                    {
                        type: 'TypeError',
                        value: 'Failed to fetch dynamically imported module: https://benchify.dev/assets/index-abc.js',
                    },
                ],
            },
        };

        expect(posthogBeforeSend(event)).toBeNull();
    });

    it('drops a chunk error explicitly tagged by the catch boundary', () => {
        window.sessionStorage.setItem('benchify:last_chunk_reload_ts', String(Date.now()));
        const event: CaptureResult = {
            uuid: 'chunk-2',
            event: '$exception',
            properties: {
                $exception_level: 'error',
                chunk_error: true,
                auto_reloaded: true,
                $exception_list: [
                    { type: 'TypeError', value: 'Importing a module script failed.' },
                ],
            },
        };

        expect(posthogBeforeSend(event)).toBeNull();
    });

    it('keeps a chunk error when no reload was claimed', () => {
        const event: CaptureResult = {
            uuid: 'chunk-3',
            event: '$exception',
            properties: {
                $exception_level: 'error',
                $exception_list: [
                    {
                        type: 'TypeError',
                        value: 'Failed to fetch dynamically imported module: https://benchify.dev/assets/index-abc.js',
                    },
                ],
            },
        };

        expect(posthogBeforeSend(event)).toEqual(event);
    });

    it('keeps unrelated errors even when a reload was recently claimed', () => {
        window.sessionStorage.setItem('benchify:last_chunk_reload_ts', String(Date.now()));
        const event: CaptureResult = {
            uuid: 'chunk-4',
            event: '$exception',
            properties: {
                $exception_level: 'error',
                $exception_list: [
                    {
                        type: 'TypeError',
                        value: 'Cannot read properties of undefined (reading "map")',
                    },
                ],
            },
        };

        expect(posthogBeforeSend(event)).toEqual(event);
    });
});

describe('posthog-filter unattributable browser exceptions', () => {
    const exceptionEvent = (list: Array<{ type: string; value: string }>): CaptureResult => ({
        uuid: 'unattributable',
        event: '$exception',
        properties: { $exception_level: 'error', $exception_list: list },
    });

    it('drops a synthetic "Script error." with no attributable frame', () => {
        const event = exceptionEvent([{ type: 'Error', value: 'Script error.' }]);

        expect(isUnattributableBrowserException(event)).toBe(true);
        expect(posthogBeforeSend(event)).toBeNull();
    });

    it('drops a browser wallet provider TypeError on window.ethereum', () => {
        const event = exceptionEvent([
            {
                type: 'TypeError',
                value: "undefined is not an object (evaluating 'window.ethereum.selectedAddress = undefined')",
            },
        ]);

        expect(isUnattributableBrowserException(event)).toBe(true);
        expect(posthogBeforeSend(event)).toBeNull();
    });

    it('drops a wallet provider ReferenceError', () => {
        const event = exceptionEvent([
            { type: 'ReferenceError', value: "Can't find variable: window.ethereum" },
        ]);

        expect(posthogBeforeSend(event)).toBeNull();
    });

    it('keeps our own TypeError about window.ethereum, because only injected wallets throw this shape', () => {
        // Same value, but a non-wallet error type: the filter must not become a
        // blanket "drop anything mentioning ethereum" rule.
        const event = exceptionEvent([
            { type: 'RangeError', value: 'window.ethereum is not available' },
        ]);

        expect(isUnattributableBrowserException(event)).toBe(false);
        expect(posthogBeforeSend(event)).toEqual(event);
    });

    it('keeps an application error chained after a script error', () => {
        const event = exceptionEvent([
            { type: 'Error', value: 'Script error.' },
            { type: 'TypeError', value: 'Cannot read properties of undefined (reading "map")' },
        ]);

        expect(isUnattributableBrowserException(event)).toBe(false);
        expect(posthogBeforeSend(event)).toEqual(event);
    });
});
