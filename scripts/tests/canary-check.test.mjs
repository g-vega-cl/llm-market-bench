import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import test from 'node:test';

import {
    evaluateCanaryReport,
    parseArgs,
    runCanary,
} from '../canary-check.mjs';

function startFixtureServer(handler) {
    return new Promise((resolve) => {
        const server = createServer(handler);
        server.listen(0, '127.0.0.1', () => {
            const addr = server.address();
            resolve({
                url: `http://127.0.0.1:${addr.port}`,
                close: () => new Promise((done) => server.close(done)),
            });
        });
    });
}

test('parseArgs parses defaults and overrides', () => {
    const defaults = parseArgs([]);
    assert.equal(defaults.url, 'https://benchify.dev');
    assert.deepEqual(defaults.routes, ['/', '/how-it-works', '/lab', '/llm-logs']);
    assert.equal(defaults.httpOnly, false);

    const custom = parseArgs([
        '--url',
        'http://127.0.0.1:3000',
        '--routes',
        '/,lab',
        '--archive-url',
        'http://127.0.0.1:4000',
        '--http-only',
        '--json',
    ]);
    assert.equal(custom.url, 'http://127.0.0.1:3000');
    assert.deepEqual(custom.routes, ['/', '/lab']);
    assert.equal(custom.archiveUrl, 'http://127.0.0.1:4000');
    assert.equal(custom.httpOnly, true);
    assert.equal(custom.json, true);
});

test('runCanary passes on healthy HTTP routes and archive endpoint', async () => {
    const body = `<!doctype html><html><body><main>${'Benchify live portfolio data '.repeat(12)}</main></body></html>`;
    const web = await startFixtureServer((req, res) => {
        if (req.url === '/' || req.url === '/lab') {
            res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
            res.end(body);
            return;
        }
        res.writeHead(404);
        res.end('Not found');
    });
    const archive = await startFixtureServer((_req, res) => {
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ swagger: '2.0', info: { title: 'PostgREST API' } }));
    });

    try {
        const report = await runCanary({
            ...parseArgs([]),
            url: web.url,
            routes: ['/', '/lab'],
            archiveUrl: archive.url,
            httpOnly: true,
        });
        assert.equal(report.ok, true);
        assert.deepEqual(report.failures, []);
        assert.equal(report.httpChecks.length, 2);
        assert.equal(report.archiveCheck.status, 200);
    } finally {
        await web.close();
        await archive.close();
    }
});

test('runCanary fails on 500 route and PGRST205 archive error', async () => {
    const web = await startFixtureServer((req, res) => {
        if (req.url === '/broken') {
            res.writeHead(500, { 'content-type': 'text/html' });
            res.end('<html><body>Internal Server Error</body></html>');
            return;
        }
        res.writeHead(200, { 'content-type': 'text/html' });
        res.end('<html><body>short</body></html>');
    });
    const archive = await startFixtureServer((_req, res) => {
        res.writeHead(404, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ code: 'PGRST205', message: 'Could not find table in schema cache' }));
    });

    try {
        const report = await runCanary({
            ...parseArgs([]),
            url: web.url,
            routes: ['/broken', '/tiny'],
            archiveUrl: archive.url,
            httpOnly: true,
        });
        assert.equal(report.ok, false);
        assert.ok(report.failures.some((f) => f.includes('/broken') && f.includes('500')));
        assert.ok(report.failures.some((f) => f.includes('/tiny') && f.includes('empty or truncated')));
        assert.ok(report.failures.some((f) => f.includes('PGRST205')));
    } finally {
        await web.close();
        await archive.close();
    }
});

test('evaluateCanaryReport flags browser console, runtime, and 4xx/5xx failures', () => {
    const evaluated = evaluateCanaryReport({
        httpChecks: [{ route: '/', status: 200, bytes: 2048, errorMarkers: [], error: null }],
        browserChecks: [
            {
                route: '/',
                textLength: 500,
                consoleErrors: ['Uncaught hydration mismatch'],
                pageErrors: ['TypeError: cannot read property x'],
                failedRequests: [{ url: 'https://benchify.dev/api/stats', status: 503 }],
            },
        ],
        archiveCheck: null,
    });
    assert.equal(evaluated.ok, false);
    assert.equal(evaluated.failures.length, 3);
});
