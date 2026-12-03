import { useEffect, useRef } from 'react';

declare global {
    interface Window {
        turnstile?: {
            render: (
                container: HTMLElement,
                options: {
                    sitekey: string;
                    size?: 'normal' | 'compact' | 'invisible';
                    callback?: (token: string) => void;
                    'expired-callback'?: () => void;
                    'error-callback'?: () => void;
                },
            ) => string;
            remove: (widgetId: string) => void;
        };
    }
}

const TURNSTILE_SCRIPT_ID = 'cf-turnstile-script';
const TURNSTILE_SCRIPT_SRC =
    'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';

/**
 * Renders a Cloudflare Turnstile widget when `siteKey` is configured.
 * Emits tokens to `onToken` and degrades to a no-op when `siteKey` is empty.
 */
export function TurnstileChallenge({
    siteKey,
    onToken,
}: {
    siteKey?: string;
    onToken: (token: string | null) => void;
}) {
    const containerRef = useRef<HTMLDivElement | null>(null);
    const widgetIdRef = useRef<string | null>(null);

    useEffect(() => {
        if (!siteKey || typeof window === 'undefined' || !containerRef.current) {
            return;
        }

        let cancelled = false;
        const mountWidget = () => {
            if (cancelled || !containerRef.current || !window.turnstile) return;
            if (widgetIdRef.current) return;
            widgetIdRef.current = window.turnstile.render(containerRef.current, {
                sitekey: siteKey,
                size: 'invisible',
                callback: (token) => onToken(token),
                'expired-callback': () => onToken(null),
                'error-callback': () => onToken(null),
            });
        };

        if (window.turnstile) {
            mountWidget();
        } else {
            let script = document.getElementById(TURNSTILE_SCRIPT_ID) as HTMLScriptElement | null;
            if (!script) {
                script = document.createElement('script');
                script.id = TURNSTILE_SCRIPT_ID;
                script.src = TURNSTILE_SCRIPT_SRC;
                script.async = true;
                script.defer = true;
                document.head.appendChild(script);
            }
            script.addEventListener('load', mountWidget);
            return () => {
                cancelled = true;
                script?.removeEventListener('load', mountWidget);
                if (widgetIdRef.current && window.turnstile) {
                    window.turnstile.remove(widgetIdRef.current);
                    widgetIdRef.current = null;
                }
            };
        }

        return () => {
            cancelled = true;
            if (widgetIdRef.current && window.turnstile) {
                window.turnstile.remove(widgetIdRef.current);
                widgetIdRef.current = null;
            }
        };
    }, [siteKey, onToken]);

    if (!siteKey) return null;
    return <div ref={containerRef} className="sr-only" aria-hidden="true" />;
}
