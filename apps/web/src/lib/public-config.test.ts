import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
    applyRuntimePublicConfig,
    getClientPublicConfig,
    PUBLIC_CONFIG_SCRIPT_ID,
    type PublicRuntimeConfig,
    readInjectedPublicConfig,
    serializePublicConfig,
} from './public-config';
import { getServerPublicConfig } from './public-config.server';

const createClientMock = vi.fn((..._args: unknown[]) => ({ kind: 'archive' }));
vi.mock('@supabase/supabase-js', () => ({
    createClient: (...args: unknown[]) => createClientMock(...args),
}));

const createBrowserClientMock = vi.fn((..._args: unknown[]) => ({ kind: 'auth' }));
vi.mock('@supabase/ssr', () => ({
    createBrowserClient: (...args: unknown[]) => createBrowserClientMock(...args),
}));

const baseConfig: PublicRuntimeConfig = {
    archiveDbUrl: 'https://benchify-archive-db.clvg.uk',
    archiveDbAnonKey: 'archive-anon',
    authUrl: 'https://auth.example.co',
    authAnonKey: 'auth-anon',
    posthogProjectToken: 'phc_test',
    posthogHost: 'https://us.i.posthog.com',
};

function injectConfigScript(text: string) {
    const script = document.createElement('script');
    script.id = PUBLIC_CONFIG_SCRIPT_ID;
    script.type = 'application/json';
    script.textContent = text;
    document.head.appendChild(script);
}

beforeEach(() => {
    createClientMock.mockClear();
    createBrowserClientMock.mockClear();
});

afterEach(() => {
    document.getElementById(PUBLIC_CONFIG_SCRIPT_ID)?.remove();
    applyRuntimePublicConfig(null);
    vi.unstubAllEnvs();
});

describe('public runtime config serialization', () => {
    it('round-trips through the injected JSON script', () => {
        injectConfigScript(serializePublicConfig(baseConfig));

        expect(readInjectedPublicConfig()).toEqual(baseConfig);
    });

    it('escapes script-closing and line-separator characters so inline embedding is safe', () => {
        const hostile: PublicRuntimeConfig = {
            ...baseConfig,
            posthogProjectToken: 'phc_</script><script>alert(1)</script>\u2028\u2029',
        };

        const serialized = serializePublicConfig(hostile);

        expect(serialized.toLowerCase()).not.toContain('</script');
        expect(serialized).not.toContain('\u2028');
        expect(serialized).not.toContain('\u2029');
        expect(JSON.parse(serialized)).toEqual(hostile);
    });

    it('returns null when the injected script is absent, malformed, or incomplete', () => {
        expect(readInjectedPublicConfig()).toBeNull();

        injectConfigScript('{not json');
        expect(readInjectedPublicConfig()).toBeNull();
        document.getElementById(PUBLIC_CONFIG_SCRIPT_ID)?.remove();

        injectConfigScript(JSON.stringify({ archiveDbUrl: baseConfig.archiveDbUrl }));
        expect(readInjectedPublicConfig()).toBeNull();
    });
});

describe('client public config resolution', () => {
    it('prefers the injected script over build-time env', () => {
        vi.stubEnv('VITE_ARCHIVE_DB_URL', 'https://env.example');
        vi.stubEnv('VITE_ARCHIVE_DB_ANON_KEY', 'env-anon');
        injectConfigScript(serializePublicConfig(baseConfig));

        expect(getClientPublicConfig()).toEqual(baseConfig);
    });

    it('falls back to build-time VITE env when no script is present', () => {
        vi.stubEnv('VITE_ARCHIVE_DB_URL', 'https://env.example');
        vi.stubEnv('VITE_ARCHIVE_DB_ANON_KEY', 'env-anon');
        vi.stubEnv('VITE_SUPABASE_AUTH_URL', 'https://env-auth.example');
        vi.stubEnv('VITE_SUPABASE_AUTH_ANON_KEY', 'env-auth-anon');
        vi.stubEnv('VITE_PUBLIC_POSTHOG_PROJECT_TOKEN', 'phc_env');
        vi.stubEnv('VITE_PUBLIC_POSTHOG_HOST', '');

        expect(getClientPublicConfig()).toEqual({
            archiveDbUrl: 'https://env.example',
            archiveDbAnonKey: 'env-anon',
            authUrl: 'https://env-auth.example',
            authAnonKey: 'env-auth-anon',
            posthogProjectToken: 'phc_env',
            posthogHost: 'https://us.i.posthog.com',
        });
    });

    it('hydrates browser archive and auth clients from the injected config', async () => {
        vi.stubEnv('VITE_ARCHIVE_DB_ANON_KEY', '');
        vi.stubEnv('VITE_ARCHIVE_DB_URL', '');
        vi.stubEnv('VITE_SUPABASE_AUTH_URL', '');
        vi.stubEnv('VITE_SUPABASE_AUTH_ANON_KEY', '');
        const { getDbBrowserClient } = await import('~/lib/db');
        const { getAuthBrowserClient } = await import('~/lib/auth-client');
        injectConfigScript(serializePublicConfig(baseConfig));

        applyRuntimePublicConfig(getClientPublicConfig());
        getDbBrowserClient();
        getAuthBrowserClient();

        expect(createClientMock).toHaveBeenCalledWith(
            baseConfig.archiveDbUrl,
            baseConfig.archiveDbAnonKey,
            expect.anything(),
        );
        expect(createBrowserClientMock).toHaveBeenCalledWith(
            baseConfig.authUrl,
            baseConfig.authAnonKey,
        );
    });
});

describe('server public config', () => {
    it('builds the public config from runtime env with PostHog defaults', () => {
        vi.stubEnv('VITE_ARCHIVE_DB_URL', '');
        vi.stubEnv('VITE_ARCHIVE_DB_ANON_KEY', '');
        vi.stubEnv('VITE_SUPABASE_AUTH_URL', '');
        vi.stubEnv('VITE_SUPABASE_AUTH_ANON_KEY', '');
        vi.stubEnv('ARCHIVE_DB_URL', 'https://benchify-archive-db.clvg.uk');
        vi.stubEnv('ARCHIVE_DB_ANON_KEY', 'server-archive-anon');
        vi.stubEnv('SUPABASE_AUTH_URL', 'https://auth.example.co');
        vi.stubEnv('SUPABASE_AUTH_ANON_KEY', 'server-auth-anon');
        vi.stubEnv('VITE_PUBLIC_POSTHOG_PROJECT_TOKEN', '');
        vi.stubEnv('PUBLIC_POSTHOG_PROJECT_TOKEN', 'phc_runtime');
        vi.stubEnv('VITE_PUBLIC_POSTHOG_HOST', '');
        vi.stubEnv('PUBLIC_POSTHOG_HOST', '');

        expect(getServerPublicConfig()).toEqual({
            archiveDbUrl: 'https://benchify-archive-db.clvg.uk',
            archiveDbAnonKey: 'server-archive-anon',
            authUrl: 'https://auth.example.co',
            authAnonKey: 'server-auth-anon',
            posthogProjectToken: 'phc_runtime',
            posthogHost: 'https://us.i.posthog.com',
        });
    });
});
