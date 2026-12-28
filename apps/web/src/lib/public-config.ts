import { setRuntimeAuthConfig } from '~/lib/auth-client';
import { setRuntimeArchiveDbConfig } from '~/lib/db';

export const PUBLIC_CONFIG_SCRIPT_ID = 'benchify-public-config';
export const DEFAULT_POSTHOG_HOST = 'https://us.i.posthog.com';

export interface PublicRuntimeConfig {
    archiveDbUrl: string;
    archiveDbAnonKey: string;
    authUrl: string;
    authAnonKey: string;
    posthogProjectToken: string;
    posthogHost: string;
}

const CONFIG_KEYS = [
    'archiveDbUrl',
    'archiveDbAnonKey',
    'authUrl',
    'authAnonKey',
    'posthogProjectToken',
    'posthogHost',
] as const;

/**
 * Serialize the public runtime config for inline embedding in a
 * `<script type="application/json">` element. `<` is escaped so a value can
 * never close the script element, and JS line separators are escaped for
 * safe parsing in every engine.
 */
export function serializePublicConfig(config: PublicRuntimeConfig): string {
    return JSON.stringify(config)
        .replace(/</g, '\\u003c')
        .replace(/\u2028/g, '\\u2028')
        .replace(/\u2029/g, '\\u2029');
}

function parsePublicConfig(raw: string): PublicRuntimeConfig | null {
    let parsed: unknown;
    try {
        parsed = JSON.parse(raw);
    } catch {
        return null;
    }
    if (!parsed || typeof parsed !== 'object') return null;
    const record = parsed as Record<string, unknown>;
    const config = {} as PublicRuntimeConfig;
    for (const key of CONFIG_KEYS) {
        const value = record[key];
        if (typeof value !== 'string') return null;
        config[key] = value;
    }
    config.posthogHost = config.posthogHost || DEFAULT_POSTHOG_HOST;
    return config;
}

/**
 * Read the public runtime config embedded in the SSR document. Returns null on
 * the server, when the script is absent, or when its body is malformed.
 */
export function readInjectedPublicConfig(): PublicRuntimeConfig | null {
    if (typeof document === 'undefined') return null;
    const element = document.getElementById(PUBLIC_CONFIG_SCRIPT_ID);
    const raw = element?.textContent;
    if (!raw) return null;
    return parsePublicConfig(raw);
}

function envFallbackPublicConfig(): PublicRuntimeConfig {
    return {
        archiveDbUrl: import.meta.env.VITE_ARCHIVE_DB_URL || '',
        archiveDbAnonKey: import.meta.env.VITE_ARCHIVE_DB_ANON_KEY || '',
        authUrl: import.meta.env.VITE_SUPABASE_AUTH_URL || '',
        authAnonKey: import.meta.env.VITE_SUPABASE_AUTH_ANON_KEY || '',
        posthogProjectToken: import.meta.env.VITE_PUBLIC_POSTHOG_PROJECT_TOKEN || '',
        posthogHost: import.meta.env.VITE_PUBLIC_POSTHOG_HOST || DEFAULT_POSTHOG_HOST,
    };
}

export function getClientPublicConfig(): PublicRuntimeConfig {
    return readInjectedPublicConfig() ?? envFallbackPublicConfig();
}

/**
 * Apply public runtime config to the browser Supabase clients. No-op during
 * SSR and when no config is supplied (which clears any previous runtime values).
 */
export function applyRuntimePublicConfig(config: PublicRuntimeConfig | null | undefined): void {
    if (typeof window === 'undefined') return;
    if (!config) {
        setRuntimeArchiveDbConfig(null);
        setRuntimeAuthConfig(null);
        return;
    }
    setRuntimeArchiveDbConfig({
        url: config.archiveDbUrl,
        anonKey: config.archiveDbAnonKey,
    });
    setRuntimeAuthConfig({
        url: config.authUrl,
        anonKey: config.authAnonKey,
    });
}
