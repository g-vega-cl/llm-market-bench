import { createClient } from '@supabase/supabase-js';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
    DEFAULT_ARCHIVE_DB_URL,
    getDbAdminClient,
    getDbBrowserClient,
    getDbServerClient,
    getPublicArchiveDbConfig,
    setRuntimeArchiveDbConfig,
} from './db';

vi.mock('@supabase/supabase-js', () => ({
    createClient: vi.fn((url, key, options) => ({
        url,
        key,
        options,
    })),
}));

describe('db client (Local PostgREST Archive DB Only)', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        setRuntimeArchiveDbConfig(null);
        delete process.env.ARCHIVE_DB_URL;
        delete process.env.ARCHIVE_DB_ANON_KEY;
        delete process.env.ARCHIVE_DB_SERVICE_ROLE_KEY;
        delete process.env.SUPABASE_URL;
        delete process.env.SUPABASE_ANON_KEY;
        vi.stubEnv('VITE_ARCHIVE_DB_URL', '');
        vi.stubEnv('VITE_ARCHIVE_DB_ANON_KEY', '');
        vi.stubEnv('VITE_SUPABASE_URL', '');
        vi.stubEnv('VITE_SUPABASE_ANON_KEY', '');
    });

    it('should create server db client using ARCHIVE_DB_URL and ARCHIVE_DB_ANON_KEY with auth persistence disabled', () => {
        process.env.ARCHIVE_DB_URL = 'https://benchify-archive-db.clvg.uk';
        process.env.ARCHIVE_DB_ANON_KEY = 'local-anon-jwt';

        getDbServerClient();
        expect(createClient).toHaveBeenCalledWith(
            'https://benchify-archive-db.clvg.uk',
            'local-anon-jwt',
            {
                auth: {
                    persistSession: false,
                    autoRefreshToken: false,
                    detectSessionInUrl: false,
                },
            },
        );
    });

    it('should create browser db client using VITE_ARCHIVE_DB_URL and VITE_ARCHIVE_DB_ANON_KEY with auth persistence disabled', () => {
        vi.stubEnv('VITE_ARCHIVE_DB_URL', 'https://benchify-archive-db.clvg.uk');
        vi.stubEnv('VITE_ARCHIVE_DB_ANON_KEY', 'local-anon-jwt');

        getDbBrowserClient();
        expect(createClient).toHaveBeenCalledWith(
            'https://benchify-archive-db.clvg.uk',
            'local-anon-jwt',
            {
                auth: {
                    persistSession: false,
                    autoRefreshToken: false,
                    detectSessionInUrl: false,
                },
            },
        );
    });

    it('should resolve runtime server env (ARCHIVE_DB_ANON_KEY) when browser client is called during SSR', () => {
        vi.stubGlobal('window', undefined);
        process.env.ARCHIVE_DB_URL = 'https://benchify-archive-db.clvg.uk';
        process.env.ARCHIVE_DB_ANON_KEY = 'runtime-anon-jwt';

        getDbBrowserClient();
        expect(createClient).toHaveBeenCalledWith(
            'https://benchify-archive-db.clvg.uk',
            'runtime-anon-jwt',
            expect.anything(),
        );
        vi.unstubAllGlobals();
    });

    it('should fall back to build-time VITE env during SSR when no runtime env is set', () => {
        vi.stubGlobal('window', undefined);
        vi.stubEnv('VITE_ARCHIVE_DB_ANON_KEY', 'baked-anon-jwt');

        getDbBrowserClient();
        expect(createClient).toHaveBeenCalledWith(
            expect.any(String),
            'baked-anon-jwt',
            expect.anything(),
        );
        vi.unstubAllGlobals();
    });

    it('should throw when missing ARCHIVE_DB_ANON_KEY', () => {
        process.env.ARCHIVE_DB_URL = 'https://benchify-archive-db.clvg.uk';
        expect(() => getDbServerClient()).toThrow(/Missing Archive DB credentials/);
    });

    it('should create server db client with service role key when useServiceRole is true', () => {
        process.env.ARCHIVE_DB_URL = 'https://benchify-archive-db.clvg.uk';
        process.env.ARCHIVE_DB_ANON_KEY = 'local-anon-jwt';
        process.env.ARCHIVE_DB_SERVICE_ROLE_KEY = 'local-service-jwt';

        getDbServerClient({ useServiceRole: true });
        expect(createClient).toHaveBeenCalledWith(
            'https://benchify-archive-db.clvg.uk',
            'local-service-jwt',
            {
                auth: {
                    persistSession: false,
                    autoRefreshToken: false,
                    detectSessionInUrl: false,
                },
            },
        );
    });

    it('should throw when useServiceRole is true but ARCHIVE_DB_SERVICE_ROLE_KEY is missing (no silent anon fallback)', () => {
        process.env.ARCHIVE_DB_URL = 'https://benchify-archive-db.clvg.uk';
        process.env.ARCHIVE_DB_ANON_KEY = 'local-anon-jwt';
        delete process.env.ARCHIVE_DB_SERVICE_ROLE_KEY;
        delete process.env.SUPABASE_SERVICE_ROLE_KEY;

        expect(() => getDbServerClient({ useServiceRole: true })).toThrow(
            /Missing Archive DB service role key/,
        );
    });

    it('should create admin db client using ARCHIVE_DB_URL and ARCHIVE_DB_SERVICE_ROLE_KEY', () => {
        process.env.ARCHIVE_DB_URL = 'https://benchify-archive-db.clvg.uk';
        process.env.ARCHIVE_DB_SERVICE_ROLE_KEY = 'local-service-jwt';

        getDbAdminClient();
        expect(createClient).toHaveBeenCalledWith(
            'https://benchify-archive-db.clvg.uk',
            'local-service-jwt',
            {
                auth: {
                    persistSession: false,
                    autoRefreshToken: false,
                    detectSessionInUrl: false,
                },
            },
        );
    });

    it('should throw when ARCHIVE_DB_SERVICE_ROLE_KEY is missing in getDbAdminClient (ignores legacy SUPABASE_SERVICE_ROLE_KEY)', () => {
        process.env.ARCHIVE_DB_URL = 'https://benchify-archive-db.clvg.uk';
        delete process.env.ARCHIVE_DB_SERVICE_ROLE_KEY;
        process.env.SUPABASE_SERVICE_ROLE_KEY = 'legacy-service-jwt';
        process.env.SUPABASE_ANON_KEY = 'legacy-anon-jwt';

        expect(() => getDbAdminClient()).toThrow(/Missing Archive DB service role key/);
        expect(() => getDbServerClient()).toThrow(/Missing Archive DB credentials/);
    });

    it('should hydrate browser db client from runtime public config when VITE_ARCHIVE_DB_ANON_KEY is absent', () => {
        setRuntimeArchiveDbConfig({
            url: 'https://benchify-archive-db.clvg.uk',
            anonKey: 'ssr-hydrated-anon-jwt',
        });

        getDbBrowserClient();
        expect(createClient).toHaveBeenCalledWith(
            'https://benchify-archive-db.clvg.uk',
            'ssr-hydrated-anon-jwt',
            expect.anything(),
        );
    });

    it('getPublicArchiveDbConfig avoids internal docker/private URLs and service-role keys', () => {
        process.env.ARCHIVE_DB_URL = 'http://archive-proxy:80';
        process.env.ARCHIVE_DB_ANON_KEY = 'public-anon-jwt';
        process.env.ARCHIVE_DB_SERVICE_ROLE_KEY = 'secret-service-role';

        expect(getPublicArchiveDbConfig()).toEqual({
            url: DEFAULT_ARCHIVE_DB_URL,
            anonKey: 'public-anon-jwt',
        });

        process.env.ARCHIVE_DB_URL = 'http://192.168.88.7:3001';
        expect(getPublicArchiveDbConfig().url).toBe(DEFAULT_ARCHIVE_DB_URL);

        process.env.ARCHIVE_DB_URL = 'http://localhost.evil:3001';
        expect(getPublicArchiveDbConfig().url).toBe(DEFAULT_ARCHIVE_DB_URL);
    });
});
