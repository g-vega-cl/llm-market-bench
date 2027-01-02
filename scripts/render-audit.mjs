#!/usr/bin/env node
/**
 * Render audit — measures a built page in a real browser and fails on the
 * defects a source-level test cannot see.
 *
 * Why this exists: the comparison chart shipped with ~4px axis labels, a 70px
 * right gutter and 131px of letterboxing that passed tsc, biome, 1801 jsdom
 * tests and Lighthouse. jsdom has no layout engine, so nothing in the suite
 * could render it; a screenshot diff would only have caught it after someone
 * blessed the broken frame as a baseline. This asserts numbers instead.
 *
 * Zero dependencies. Drives the system chromium over raw CDP through Node's
 * built-in WebSocket, so there is no browser download and no lockfile change.
 *
 *   node scripts/render-audit.mjs --serve apps/web
 *   node scripts/render-audit.mjs --url http://127.0.0.1:3129
 *   node scripts/render-audit.mjs --serve apps/web --json
 *
 * Thresholds and their per-route exceptions live in ./render-audit.baseline.json.
 */
import { execFileSync, spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

export const DEFAULTS = {
    routes: ['/'],
    widths: [320, 360, 390, 768, 1280],
    port: 3131,
    // Label floor: a chart's type must stay readable, and 10px is the point
    // below which axis text stops being type and starts being texture.
    minLabelPx: 10,
    // Space the chart reserves between its last plotted point and its own right
    // edge. The pre-fix chart kept 54px of it for a legend the chips printed.
    maxGutterPx: 24,
    // Performance regression ceilings (override per route in render-audit.baseline.json).
    maxLcpMs: 4000,
    maxTransferKb: 1500,
    maxJsTransferKb: 500,
    settleMs: 400,
};

export function parseArgs(argv) {
    const args = { ...DEFAULTS, routes: [...DEFAULTS.routes], widths: [...DEFAULTS.widths] };
    for (let i = 0; i < argv.length; i++) {
        const flag = argv[i];
        const value = () => argv[++i];
        if (flag === '--url') args.url = value();
        else if (flag === '--serve') args.serve = value();
        else if (flag === '--routes') args.routes = value().split(',').filter(Boolean);
        else if (flag === '--widths') args.widths = value().split(',').map(Number);
        else if (flag === '--port') args.port = Number(value());
        else if (flag === '--chrome') args.chrome = value();
        else if (flag === '--json') args.json = true;
        else if (flag === '--baseline') args.baseline = value();
        else if (flag === '--max-lcp-ms') args.maxLcpMs = Number(value());
        else if (flag === '--max-transfer-kb') args.maxTransferKb = Number(value());
        else if (flag === '--max-js-kb') args.maxJsTransferKb = Number(value());
        else if (flag === '--help') args.help = true;
        else throw new Error(`unknown flag: ${flag}`);
    }
    return args;
}

const CHROME_CANDIDATES = [
    '/usr/sbin/chromium-browser',
    '/usr/bin/chromium-browser',
    '/usr/bin/chromium',
    '/usr/bin/google-chrome',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
];

function findChrome(explicit) {
    if (explicit) return explicit;
    const found = CHROME_CANDIDATES.find((path) => existsSync(path));
    if (!found) {
        throw new Error(
            `no chromium found (looked at ${CHROME_CANDIDATES.join(', ')}); pass --chrome <path>`,
        );
    }
    return found;
}

/** Load apps/web/.env (or the repo-root .env) into the child env, unprinted. */
function loadEnv(dir) {
    const env = { ...process.env };
    const candidates = [join(dir, '.env'), join(dir, '../../.env')];

    // A worktree has no env file of its own. Inject the main checkout's values
    // into the child process instead of copying or symlinking the file.
    try {
        const listed = execFileSync('git', ['worktree', 'list', '--porcelain'], {
            cwd: dir,
            encoding: 'utf8',
        });
        const main = listed.match(/^worktree (.*)$/m)?.[1];
        if (main) candidates.push(join(main, 'apps/web/.env'));
    } catch {
        /* not a git checkout: skip */
    }

    for (const candidate of candidates) {
        if (!existsSync(candidate)) continue;
        for (const line of readFileSync(candidate, 'utf8').split('\n')) {
            const trimmed = line.trim();
            if (!trimmed || trimmed.startsWith('#') || !trimmed.includes('=')) continue;
            const [key, ...rest] = trimmed.split('=');
            env[key.trim()] = rest.join('=').trim().replace(/^["']|["']$/g, '');
        }
    }
    return env;
}

async function waitForServer(url, timeoutMs) {
    const deadline = Date.now() + timeoutMs;
    let lastError = 'no response';
    while (Date.now() < deadline) {
        try {
            const res = await fetch(url, { redirect: 'manual' });
            if (res.status === 200) return;
            lastError = `HTTP ${res.status}`;
        } catch (error) {
            lastError = error.message;
        }
        await new Promise((r) => setTimeout(r, 500));
    }
    throw new Error(`server never became ready at ${url} (${lastError})`);
}

async function startServer(dir, port) {
    const cwd = resolve(dir);
    const child = spawn('pnpm', ['start'], {
        cwd,
        env: { ...loadEnv(cwd), PORT: String(port), TERM: 'xterm' },
        stdio: ['ignore', 'pipe', 'pipe'],
        detached: true,
    });
    let log = '';
    child.stdout.on('data', (d) => {
        log += d.toString();
    });
    child.stderr.on('data', (d) => {
        log += d.toString();
    });
    const stop = () => {
        try {
            process.kill(-child.pid, 'SIGKILL');
        } catch {
            /* already gone */
        }
    };
    return { child, stop, log: () => log };
}

async function openBrowser(executable) {
    const userDataDir = mkdtempSync(join(tmpdir(), 'render-audit-'));
    const chrome = spawn(
        executable,
        [
            '--headless=new',
            '--no-sandbox',
            '--disable-gpu',
            '--hide-scrollbars',
            '--window-size=1400,1000',
            `--user-data-dir=${userDataDir}`,
            '--remote-debugging-port=0',
            'about:blank',
        ],
        { stdio: ['ignore', 'pipe', 'pipe'] },
    );

    const wsUrl = await new Promise((res, rej) => {
        let buffered = '';
        const timer = setTimeout(() => rej(new Error('chromium gave no devtools url in 20s')), 20000);
        chrome.stderr.on('data', (chunk) => {
            buffered += chunk.toString();
            const match = buffered.match(/DevTools listening on (ws:\/\/\S+)/);
            if (match) {
                clearTimeout(timer);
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
    socket.addEventListener('message', (event) => {
        const message = JSON.parse(event.data);
        const settle = pending.get(message.id);
        if (settle) {
            pending.delete(message.id);
            settle.reply(message);
        }
    });

    // A dead socket must fail the run instead of parking every promise forever.
    const failAll = (reason) => {
        for (const [, settle] of pending) settle.reject(new Error(reason));
        pending.clear();
    };
    socket.addEventListener('close', () => failAll('devtools socket closed'));
    socket.addEventListener('error', () => failAll('devtools socket errored'));

    const send = (method, params = {}, timeoutMs = 20000) =>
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
        if (reply.result?.exceptionDetails) {
            throw new Error(reply.result.exceptionDetails.exception?.description ?? 'eval failed');
        }
        return reply.result?.result?.value;
    };

    const cleanupProfile = () => {
        try {
            rmSync(userDataDir, { recursive: true, force: true, maxRetries: 3, retryDelay: 50 });
        } catch {
            /* best-effort temp profile cleanup */
        }
    };
    chrome.once('exit', cleanupProfile);

    const close = () => {
        socket.close();
        chrome.kill();
    };

    return { send, evaluate, close };
}

const LCP_OBSERVER_INIT = `(() => {
    window.__renderAuditLcpMs = null;
    try {
        const obs = new PerformanceObserver((list) => {
            const entries = list.getEntries();
            const last = entries[entries.length - 1];
            if (last) window.__renderAuditLcpMs = Math.round(last.startTime);
        });
        obs.observe({ type: 'largest-contentful-paint', buffered: true });
    } catch {
        /* PerformanceObserver unsupported */
    }
})();`;

/**
 * Runs in the page. Everything is measured from the live layout: the chart's
 * own box, the rendered font size of every SVG label (times the viewBox scale,
 * so the number is honest even if a viewBox comes back), the gap between
 * the last plotted point and the card edge, and page perf telemetry (LCP +
 * compressed wire transfer sizes).
 */
const MEASURE = `(() => {
    const doc = document.documentElement;
    const svg = document.querySelector('[data-testid="portfolio-comparison-svg"]');
    const navEntries = performance.getEntriesByType('navigation');
    const resEntries = performance.getEntriesByType('resource');
    const allEntries = [...navEntries, ...resEntries];
    const wireBytes = (entry) => (entry.transferSize > 0 ? entry.transferSize : entry.encodedBodySize || 0);
    const totalBytes = allEntries.reduce((sum, entry) => sum + wireBytes(entry), 0);
    const jsBytes = resEntries
        .filter((entry) => entry.initiatorType === 'script' || /\\.m?js(?:\\?|$)/i.test(entry.name || ''))
        .reduce((sum, entry) => sum + wireBytes(entry), 0);
    const result = {
        overflowX: doc.scrollWidth - doc.clientWidth,
        chartFound: Boolean(svg),
        lcpMs: typeof window.__renderAuditLcpMs === 'number' ? window.__renderAuditLcpMs : null,
        transferKb: Number((totalBytes / 1024).toFixed(1)),
        jsTransferKb: Number((jsBytes / 1024).toFixed(1)),
    };
    if (!svg) return result;

    const rect = svg.getBoundingClientRect();
    const viewBox = svg.viewBox && svg.viewBox.baseVal;
    const scale = viewBox && viewBox.width > 0 ? rect.width / viewBox.width : 1;
    const texts = [...svg.querySelectorAll('text')].filter((t) => (t.textContent || '').trim());
    result.labelCount = texts.length;
    result.minLabelPx = texts.length
        ? Math.min(...texts.map((t) => parseFloat(getComputedStyle(t).fontSize) * scale))
        : null;

    const paths = [...svg.querySelectorAll('path')].filter((p) =>
        (p.getAttribute('d') || '').startsWith('M'),
    );
    const boxes = paths.map((p) => p.getBoundingClientRect()).filter((b) => b.width > 0);
    result.seriesCount = boxes.length;
    // Measured against the drawing box, not the card: the card's own padding is
    // sanctioned, the gutter the chart reserves for itself is what regressed.
    result.gutterPx = boxes.length
        ? Math.round(rect.right - Math.max(...boxes.map((b) => b.right)))
        : null;
    result.frameW = Math.round(rect.width);
    result.frameH = Math.round(rect.height);
    return result;
})()`;

export function loadBaseline(path) {
    const fallback = resolve(process.cwd(), 'scripts/render-audit.baseline.json');
    const file = path ? resolve(path) : fallback;
    if (!existsSync(file)) return { allow: [], file: null };
    const parsed = JSON.parse(readFileSync(file, 'utf8'));
    return { allow: parsed.allow ?? [], file };
}

export function violationsFor(row, args, allow) {
    const problems = [];

    const raise = (metric) =>
        Math.max(
            0,
            ...allow
                .filter((a) => a.route === row.route && a.metric === metric)
                .map((a) => a.limit),
        );

    if (row.overflowX > 0) {
        problems.push(`page scrolls horizontally by ${row.overflowX}px`);
    }

    const lcpLimit = Math.max(args.maxLcpMs, raise('lcpMs'));
    if (typeof row.lcpMs === 'number' && row.lcpMs > lcpLimit) {
        problems.push(`LCP ${row.lcpMs}ms exceeds budget (${lcpLimit}ms)`);
    }

    const transferLimit = Math.max(args.maxTransferKb, raise('transferKb'));
    if (typeof row.transferKb === 'number' && row.transferKb > transferLimit) {
        problems.push(`total transfer ${row.transferKb}KB exceeds budget (${transferLimit}KB)`);
    }

    const jsLimit = Math.max(args.maxJsTransferKb, raise('jsTransferKb'));
    if (typeof row.jsTransferKb === 'number' && row.jsTransferKb > jsLimit) {
        problems.push(`JS transfer ${row.jsTransferKb}KB exceeds budget (${jsLimit}KB)`);
    }

    if (!row.chartFound) {
        problems.push('no comparison chart on the page (data or markup missing)');
        return problems;
    }

    const labelFloor = Math.max(args.minLabelPx, 0);
    if (row.minLabelPx !== null && row.minLabelPx < labelFloor) {
        problems.push(
            `smallest axis label renders at ${row.minLabelPx.toFixed(1)}px (floor ${labelFloor}px)`,
        );
    }

    const gutterLimit = Math.max(args.maxGutterPx, raise('gutterPx'));
    if (row.gutterPx !== null && row.gutterPx > gutterLimit) {
        problems.push(`plot stops ${row.gutterPx}px short of the card edge (limit ${gutterLimit}px)`);
    }

    return problems;
}

function printTable(rows) {
    const head = ['route', 'width', 'frame', 'labels', 'min px', 'gutter', 'overflow', 'lcp', 'xfer', 'js'];
    const body = rows.map((r) => [
        r.route,
        String(r.width),
        r.chartFound ? `${r.frameW}x${r.frameH}` : '—',
        String(r.labelCount ?? '—'),
        r.minLabelPx === null || r.minLabelPx === undefined ? '—' : r.minLabelPx.toFixed(1),
        r.gutterPx === null || r.gutterPx === undefined ? '—' : `${r.gutterPx}px`,
        `${r.overflowX}px`,
        typeof r.lcpMs === 'number' ? `${r.lcpMs}ms` : '—',
        typeof r.transferKb === 'number' ? `${r.transferKb}KB` : '—',
        typeof r.jsTransferKb === 'number' ? `${r.jsTransferKb}KB` : '—',
    ]);
    const widths = head.map((h, i) => Math.max(h.length, ...body.map((b) => b[i].length)));
    const line = (cells) => cells.map((c, i) => c.padEnd(widths[i])).join('  ');
    console.log(line(head));
    console.log(widths.map((w) => '-'.repeat(w)).join('  '));
    body.forEach((cells) => console.log(line(cells)));
}

async function main() {
    const args = parseArgs(process.argv.slice(2));
    if (args.help) {
        console.log(readFileSync(new URL(import.meta.url), 'utf8').split('*/')[0]);
        return;
    }

    const baseline = loadBaseline(args.baseline);
    const server = args.serve ? await startServer(args.serve, args.port) : null;
    const baseUrl = args.url ?? `http://127.0.0.1:${args.port}`;

    try {
        if (server) await waitForServer(`${baseUrl}${args.routes[0]}`, 90000);
        const browser = await openBrowser(findChrome(args.chrome));
        const rows = [];

        try {
            await browser.send('Page.enable');
            await browser.send('Page.addScriptToEvaluateOnNewDocument', {
                source: LCP_OBSERVER_INIT,
            });
            for (const route of args.routes) {
                for (const width of args.widths) {
                    await browser.send('Emulation.setDeviceMetricsOverride', {
                        width,
                        height: 900,
                        deviceScaleFactor: width < 600 ? 2 : 1,
                        mobile: width < 600,
                    });
                    await browser.send('Page.navigate', { url: `${baseUrl}${route}` });

                    let ready = false;
                    for (let attempt = 0; attempt < 80 && !ready; attempt++) {
                        await new Promise((r) => setTimeout(r, 250));
                        ready = await browser.evaluate(
                            "document.readyState === 'complete' && !!document.querySelector('[data-testid=\"portfolio-comparison-svg\"]')",
                        );
                    }
                    await new Promise((r) => setTimeout(r, args.settleMs));

                    const measured = await browser.evaluate(MEASURE);
                    rows.push({ route, width, ...measured });
                }
            }
        } finally {
            browser.close();
        }

        const failures = rows
            .map((row) => ({ row, problems: violationsFor(row, args, baseline.allow) }))
            .filter((entry) => entry.problems.length > 0);

        if (args.json) {
            console.log(JSON.stringify({ rows, failures, baseline: baseline.file }, null, 1));
        } else {
            printTable(rows);
            if (baseline.allow.length > 0) {
                console.log(
                    `\nbaseline: ${baseline.file} (${baseline.allow.length} allowed exception(s))`,
                );
            }
            if (failures.length > 0) {
                console.error('\nVIOLATIONS');
                for (const { row, problems } of failures) {
                    for (const problem of problems) {
                        console.error(`  ${row.route} @ ${row.width}px — ${problem}`);
                    }
                }
            } else {
                console.log('\nrender audit clean');
            }
        }

        if (failures.length > 0) process.exitCode = 1;
    } finally {
        server?.stop();
    }
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
    main().catch((error) => {
        console.error(`render audit failed: ${error.message}`);
        if (error.hint) console.error(error.hint);
        process.exitCode = 2;
    });
}
