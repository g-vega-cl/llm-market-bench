#!/usr/bin/env node
/**
 * Post-deploy canary check — verifies live routes return 200 with clean SSR HTML,
 * zero browser console/runtime/4xx-5xx errors (via system Chromium CDP), and
 * optional PostgREST archive health with zero PGRST205 schema-cache errors.
 *
 * Zero dependencies. Uses Node built-in fetch + WebSocket over raw CDP.
 *
 *   node scripts/canary-check.mjs
 *   node scripts/canary-check.mjs --url https://benchify.dev --archive-url https://benchify-archive-db.clvg.uk
 *   node scripts/canary-check.mjs --url http://127.0.0.1:3000 --http-only --json
 */
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const BROWSER_UA =
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';

const CHROME_CANDIDATES = [
    '/usr/sbin/chromium-browser',
    '/usr/bin/chromium-browser',
    '/usr/bin/chromium',
    '/usr/bin/google-chrome',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
];

const ERROR_MARKERS = ['__vite_error__', 'Internal Server Error', 'PGRST205'];
const MIN_HTML_BYTES = 200;

export const DEFAULTS = {
    url: 'https://benchify.dev',
    routes: ['/', '/how-it-works', '/lab', '/llm-logs'],
    archiveUrl: null,
    archivePath: '/',
    httpOnly: false,
    requireBrowser: false,
    chrome: null,
    timeoutMs: 15000,
    settleMs: 500,
    json: false,
    help: false,
};

export function parseArgs(argv) {
    const args = { ...DEFAULTS, routes: [...DEFAULTS.routes] };
    for (let i = 0; i < argv.length; i++) {
        const flag = argv[i];
        const value = () => argv[++i];
        if (flag === '--url') args.url = value().replace(/\/+$/, '');
        else if (flag === '--routes') {
            args.routes = value()
                .split(',')
                .filter(Boolean)
                .map((r) => (r.startsWith('/') ? r : `/${r}`));
        } else if (flag === '--archive-url') args.archiveUrl = value().replace(/\/+$/, '');
        else if (flag === '--archive-path') args.archivePath = value();
        else if (flag === '--http-only') args.httpOnly = true;
        else if (flag === '--require-browser') args.requireBrowser = true;
        else if (flag === '--chrome') args.chrome = value();
        else if (flag === '--timeout-ms') args.timeoutMs = Number(value());
        else if (flag === '--settle-ms') args.settleMs = Number(value());
        else if (flag === '--json') args.json = true;
        else if (flag === '--help') args.help = true;
        else throw new Error(`unknown flag: ${flag}`);
    }
    return args;
}

function findChrome(explicit) {
    if (explicit) return existsSync(explicit) ? explicit : null;
    return CHROME_CANDIDATES.find((candidate) => existsSync(candidate)) ?? null;
}

async function fetchWithTimeout(url, timeoutMs) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    const started = Date.now();
    try {
        const res = await fetch(url, {
            headers: { 'user-agent': BROWSER_UA, accept: 'text/html,application/json,*/*' },
            redirect: 'follow',
            signal: controller.signal,
        });
        const body = await res.text();
        return {
            status: res.status,
            bytes: Buffer.byteLength(body, 'utf8'),
            elapsedMs: Date.now() - started,
            body,
            error: null,
        };
    } catch (err) {
        return {
            status: 0,
            bytes: 0,
            elapsedMs: Date.now() - started,
            body: '',
            error: err.message,
        };
    } finally {
        clearTimeout(timer);
    }
}

async function probeHttpRoute(baseUrl, route, timeoutMs) {
    const res = await fetchWithTimeout(`${baseUrl}${route}`, timeoutMs);
    const errorMarkers = ERROR_MARKERS.filter((marker) => res.body.includes(marker));
    return {
        route,
        status: res.status,
        bytes: res.bytes,
        elapsedMs: res.elapsedMs,
        errorMarkers,
        error: res.error,
    };
}

async function probeArchive(archiveUrl, archivePath, timeoutMs) {
    const path = archivePath.startsWith('/') ? archivePath : `/${archivePath}`;
    const res = await fetchWithTimeout(`${archiveUrl}${path}`, timeoutMs);
    return {
        url: `${archiveUrl}${path}`,
        status: res.status,
        elapsedMs: res.elapsedMs,
        hasPgrst205: res.body.includes('PGRST205'),
        error: res.error,
    };
}

async function openBrowser(executable) {
    const userDataDir = mkdtempSync(join(tmpdir(), 'canary-check-'));
    const cleanupProfile = () => {
        try {
            rmSync(userDataDir, { recursive: true, force: true, maxRetries: 3, retryDelay: 50 });
        } catch {
            /* best-effort temp profile cleanup */
        }
    };
    const chrome = spawn(
        executable,
        [
            '--headless=new',
            '--no-sandbox',
            '--disable-gpu',
            '--hide-scrollbars',
            '--window-size=1280,900',
            `--user-data-dir=${userDataDir}`,
            '--remote-debugging-port=0',
            'about:blank',
        ],
        { stdio: ['ignore', 'pipe', 'pipe'] },
    );
    chrome.once('exit', cleanupProfile);

    const wsUrl = await new Promise((res, rej) => {
        let buffered = '';
        const timer = setTimeout(() => rej(new Error('chromium gave no devtools url in 20s')), 20000);
        const onEarlyExit = (code, signal) => {
            clearTimeout(timer);
            rej(new Error(`chromium exited before devtools ready (code=${code}, signal=${signal})`));
        };
        chrome.once('exit', onEarlyExit);
        chrome.stderr.on('data', (chunk) => {
            buffered += chunk.toString();
            const match = buffered.match(/DevTools listening on (ws:\/\/\S+)/);
            if (match) {
                clearTimeout(timer);
                chrome.off('exit', onEarlyExit);
                res(match[1]);
            }
        });
    });

    const targets = await (await fetch(`http://127.0.0.1:${new URL(wsUrl).port}/json/list`)).json();
    const page = targets.find((t) => t.type === 'page');
    const socket = new WebSocket(page.webSocketDebuggerUrl);
    await new Promise((res) => socket.addEventListener('open', res, { once: true }));

    let seq = 0;
    const pending = new Map();
    const listeners = new Set();

    socket.addEventListener('message', (event) => {
        const message = JSON.parse(event.data);
        if (message.id) {
            const settle = pending.get(message.id);
            if (settle) {
                pending.delete(message.id);
                settle.reply(message);
            }
            return;
        }
        for (const fn of listeners) fn(message);
    });

    const failAll = (reason) => {
        for (const [, settle] of pending) settle.reject(new Error(reason));
        pending.clear();
    };
    socket.addEventListener('close', () => failAll('devtools socket closed'));
    socket.addEventListener('error', () => failAll('devtools socket errored'));

    const send = (method, params = {}, timeoutMs = 15000) =>
        new Promise((res, rej) => {
            const id = ++seq;
            const timer = setTimeout(() => {
                pending.delete(id);
                rej(new Error(`${method} timed out after ${timeoutMs}ms`));
            }, timeoutMs);
            pending.set(id, {
                reply: (message) => {
                    clearTimeout(timer);
                    res(message);
                },
                reject: (error) => {
                    clearTimeout(timer);
                    rej(error);
                },
            });
            socket.send(JSON.stringify({ id, method, params }));
        });

    const evaluate = async (expression) => {
        const reply = await send('Runtime.evaluate', {
            expression,
            returnByValue: true,
            awaitPromise: true,
        });
        return reply.result?.result?.value;
    };

    const close = () => {
        socket.close();
        chrome.kill();
    };

    return { send, evaluate, onEvent: (fn) => listeners.add(fn), offEvent: (fn) => listeners.delete(fn), close };
}

async function probeBrowserRoutes(executable, baseUrl, routes, timeoutMs, settleMs) {
    const browser = await openBrowser(executable);
    const results = [];
    try {
        await browser.send('Page.enable');
        await browser.send('Runtime.enable');
        await browser.send('Network.enable');
        await browser.send('Log.enable');

        for (const route of routes) {
            const consoleErrors = [];
            const pageErrors = [];
            const failedRequests = [];
            let resolveLoad = null;
            const loadFired = new Promise((res) => {
                resolveLoad = res;
            });

            const listener = (msg) => {
                if (msg.method === 'Page.loadEventFired') {
                    resolveLoad?.();
                } else if (msg.method === 'Runtime.exceptionThrown') {
                    const details = msg.params?.exceptionDetails;
                    pageErrors.push(details?.exception?.description || details?.text || 'uncaught exception');
                } else if (msg.method === 'Runtime.consoleAPICalled' && msg.params?.type === 'error') {
                    const text = (msg.params.args || []).map((a) => a.value ?? a.description ?? '').join(' ').trim();
                    consoleErrors.push(text || 'console.error');
                } else if (msg.method === 'Log.entryAdded' && msg.params?.entry?.level === 'error') {
                    consoleErrors.push(msg.params.entry.text || 'browser log error');
                } else if (msg.method === 'Network.responseReceived') {
                    const status = msg.params?.response?.status ?? 0;
                    const url = msg.params?.response?.url ?? '';
                    if (status >= 400) failedRequests.push({ url, status });
                }
            };

            browser.onEvent(listener);
            try {
                const navReply = await browser.send('Page.navigate', { url: `${baseUrl}${route}` }, timeoutMs);
                const navErr = navReply.result?.errorText;
                if (navErr) {
                    pageErrors.push(`navigation failed: ${navErr}`);
                    results.push({ route, textLength: 0, consoleErrors, pageErrors, failedRequests });
                    continue;
                }
                let loadTimer = null;
                const loaded = await Promise.race([
                    loadFired.then(() => true),
                    new Promise((r) => {
                        loadTimer = setTimeout(() => r(false), timeoutMs);
                    }),
                ]);
                if (loadTimer !== null) clearTimeout(loadTimer);
                if (!loaded) {
                    pageErrors.push(`navigation timed out after ${timeoutMs}ms waiting for Page.loadEventFired`);
                }
                await new Promise((r) => setTimeout(r, settleMs));
                const textLength = Number(
                    (await browser.evaluate('document.body ? document.body.innerText.trim().length : 0')) ?? 0,
                );
                results.push({ route, textLength, consoleErrors, pageErrors, failedRequests });
            } finally {
                browser.offEvent(listener);
            }
        }
    } finally {
        browser.close();
    }
    return results;
}

export function evaluateCanaryReport({ httpChecks = [], browserChecks = [], archiveCheck = null }) {
    const failures = [];

    for (const check of httpChecks) {
        if (check.error) {
            failures.push(`HTTP ${check.route} failed: ${check.error}`);
            continue;
        }
        if (check.status !== 200) {
            failures.push(`HTTP ${check.route} returned ${check.status} (expected 200)`);
        }
        if (check.bytes < MIN_HTML_BYTES) {
            failures.push(`HTTP ${check.route} returned empty or truncated body (${check.bytes}B < ${MIN_HTML_BYTES}B)`);
        }
        if (check.errorMarkers?.length) {
            failures.push(`HTTP ${check.route} contained error marker(s): ${check.errorMarkers.join(', ')}`);
        }
    }

    for (const check of browserChecks) {
        if (check.textLength <= 0) {
            failures.push(`Browser ${check.route} rendered empty document body`);
        }
        for (const err of check.pageErrors || []) {
            failures.push(`Browser ${check.route} runtime error: ${err}`);
        }
        for (const err of check.consoleErrors || []) {
            failures.push(`Browser ${check.route} console error: ${err}`);
        }
        for (const req of check.failedRequests || []) {
            failures.push(`Browser ${check.route} network ${req.status}: ${req.url}`);
        }
    }

    if (archiveCheck) {
        if (archiveCheck.error) {
            failures.push(`Archive DB probe (${archiveCheck.url}) failed: ${archiveCheck.error}`);
        } else {
            if (archiveCheck.status !== 200) {
                failures.push(`Archive DB probe (${archiveCheck.url}) returned ${archiveCheck.status} (expected 200)`);
            }
            if (archiveCheck.hasPgrst205) {
                failures.push(`Archive DB probe (${archiveCheck.url}) reported PGRST205 schema cache mismatch`);
            }
        }
    }

    return { ok: failures.length === 0, failures };
}

export async function runCanary(args) {
    const httpChecks = [];
    for (const route of args.routes) {
        httpChecks.push(await probeHttpRoute(args.url, route, args.timeoutMs));
    }

    let browserChecks = [];
    let browserSkippedReason = null;
    if (!args.httpOnly) {
        const chrome = findChrome(args.chrome);
        if (!chrome) {
            if (args.requireBrowser) {
                throw new Error(`no chromium binary found; pass --chrome <path> or --http-only`);
            }
            browserSkippedReason = 'chromium binary not found';
        } else {
            browserChecks = await probeBrowserRoutes(
                chrome,
                args.url,
                args.routes,
                args.timeoutMs,
                args.settleMs,
            );
        }
    }

    const archiveCheck = args.archiveUrl
        ? await probeArchive(args.archiveUrl, args.archivePath, args.timeoutMs)
        : null;

    const { ok, failures } = evaluateCanaryReport({ httpChecks, browserChecks, archiveCheck });
    return {
        ok,
        url: args.url,
        httpChecks,
        browserChecks,
        browserSkippedReason,
        archiveCheck,
        failures,
    };
}

function printSummary(report) {
    console.log(`Canary target: ${report.url}`);
    for (const h of report.httpChecks) {
        const mark =
            h.status === 200 && !h.error && h.bytes >= MIN_HTML_BYTES && h.errorMarkers.length === 0 ? 'OK' : 'FAIL';
        console.log(`  [HTTP ${mark}] ${h.route} status=${h.status} bytes=${h.bytes} ${h.elapsedMs}ms`);
    }
    for (const b of report.browserChecks) {
        const errs = b.consoleErrors.length + b.pageErrors.length + b.failedRequests.length;
        const mark = errs === 0 && b.textLength > 0 ? 'OK' : 'FAIL';
        console.log(
            `  [CDP  ${mark}] ${b.route} text=${b.textLength}ch consoleErr=${b.consoleErrors.length} pageErr=${b.pageErrors.length} net4xx5xx=${b.failedRequests.length}`,
        );
    }
    if (report.browserSkippedReason) {
        console.log(`  [CDP SKIP] ${report.browserSkippedReason}`);
    }
    if (report.archiveCheck) {
        const a = report.archiveCheck;
        const mark = a.status === 200 && !a.hasPgrst205 && !a.error ? 'OK' : 'FAIL';
        console.log(`  [ARCH ${mark}] ${a.url} status=${a.status} pgrst205=${a.hasPgrst205} ${a.elapsedMs}ms`);
    }
    if (report.failures.length > 0) {
        console.error('\nCANARY FAILURES');
        for (const failure of report.failures) console.error(`  - ${failure}`);
    } else {
        console.log('\ncanary clean');
    }
}

async function main() {
    const args = parseArgs(process.argv.slice(2));
    if (args.help) {
        console.log(readFileSync(new URL(import.meta.url), 'utf8').split('*/')[0]);
        return;
    }
    const report = await runCanary(args);
    if (args.json) {
        console.log(JSON.stringify(report, null, 2));
    } else {
        printSummary(report);
    }
    if (!report.ok) process.exitCode = 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
    main().catch((error) => {
        console.error(`canary check failed: ${error.message}`);
        process.exitCode = 2;
    });
}
