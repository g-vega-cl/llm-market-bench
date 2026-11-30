import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from 'vitest';

const REPO_ROOT = join(__dirname, '../../../..');
const DOCKERFILE = join(REPO_ROOT, 'docker/archive/Dockerfile.web');
const COMPOSE = join(REPO_ROOT, 'docker/archive/docker-compose.yml');
const COMPOSE_SECONDARY = join(REPO_ROOT, 'docker/archive/docker-compose.secondary.yml');

const POSTHOG_BUILD_ARGS = ['POSTHOG_API_KEY', 'POSTHOG_PROJECT_ID', 'POSTHOG_HOST'] as const;

test('Dockerfile.web builder stage declares and exports the PostHog source-map build args', () => {
    const content = readFileSync(DOCKERFILE, 'utf8');
    const builderStage = content.slice(
        content.indexOf('AS builder'),
        content.indexOf('AS runtime'),
    );
    expect(builderStage.length).toBeGreaterThan(0);

    for (const name of POSTHOG_BUILD_ARGS) {
        expect(builderStage).toContain(`ARG ${name}`);
        expect(builderStage).toContain(`ENV ${name}=$${name}`);
    }
});

test('docker-compose web-app build forwards the PostHog source-map build args', () => {
    for (const composePath of [COMPOSE, COMPOSE_SECONDARY]) {
        const content = readFileSync(composePath, 'utf8');
        for (const name of POSTHOG_BUILD_ARGS) {
            expect(content).toContain(`${name}: \${${name}:-}`);
        }
    }
});
