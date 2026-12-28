import { getPublicAuthConfig } from '~/lib/auth';
import { getPublicArchiveDbConfig } from '~/lib/db';
import { DEFAULT_POSTHOG_HOST, type PublicRuntimeConfig } from '~/lib/public-config';

/**
 * Build the public (browser-safe) runtime config from server env. Called from
 * the root route's server-side `beforeLoad`; the result is embedded in the SSR
 * document and dehydrated into the client router context.
 */
export function getServerPublicConfig(): PublicRuntimeConfig {
    const archiveConfig = getPublicArchiveDbConfig();
    const authConfig = getPublicAuthConfig();
    return {
        archiveDbUrl: archiveConfig.url,
        archiveDbAnonKey: archiveConfig.anonKey,
        authUrl: authConfig.url,
        authAnonKey: authConfig.anonKey,
        posthogProjectToken:
            process.env.VITE_PUBLIC_POSTHOG_PROJECT_TOKEN ||
            process.env.PUBLIC_POSTHOG_PROJECT_TOKEN ||
            '',
        posthogHost:
            process.env.VITE_PUBLIC_POSTHOG_HOST ||
            process.env.PUBLIC_POSTHOG_HOST ||
            DEFAULT_POSTHOG_HOST,
    };
}
