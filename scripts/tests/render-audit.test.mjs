import assert from 'node:assert/strict';
import test from 'node:test';

import {
    DEFAULTS,
    parseArgs,
    violationsFor,
} from '../render-audit.mjs';

test('parseArgs includes performance budget defaults and overrides', () => {
    const defaults = parseArgs([]);
    assert.equal(defaults.maxLcpMs, DEFAULTS.maxLcpMs);
    assert.equal(defaults.maxTransferKb, DEFAULTS.maxTransferKb);
    assert.equal(defaults.maxJsTransferKb, DEFAULTS.maxJsTransferKb);
    assert.ok(defaults.maxLcpMs > 0);
    assert.ok(defaults.maxTransferKb > 0);
    assert.ok(defaults.maxJsTransferKb > 0);

    const custom = parseArgs([
        '--max-lcp-ms',
        '2500',
        '--max-transfer-kb',
        '900',
        '--max-js-kb',
        '350',
    ]);
    assert.equal(custom.maxLcpMs, 2500);
    assert.equal(custom.maxTransferKb, 900);
    assert.equal(custom.maxJsTransferKb, 350);
});

test('violationsFor flags LCP, transfer size, and JS bundle budget regressions', () => {
    const args = parseArgs(['--max-lcp-ms', '2500', '--max-transfer-kb', '1000', '--max-js-kb', '400']);
    const cleanRow = {
        route: '/',
        width: 1280,
        overflowX: 0,
        chartFound: true,
        minLabelPx: 11,
        gutterPx: 20,
        lcpMs: 1200,
        transferKb: 420.5,
        jsTransferKb: 180.2,
    };
    assert.deepEqual(violationsFor(cleanRow, args, []), []);

    const regressedRow = {
        ...cleanRow,
        lcpMs: 3100,
        transferKb: 1250.4,
        jsTransferKb: 512.0,
    };
    const problems = violationsFor(regressedRow, args, []);
    assert.equal(problems.length, 3);
    assert.ok(problems.some((p) => p.includes('LCP')));
    assert.ok(problems.some((p) => p.includes('total transfer')));
    assert.ok(problems.some((p) => p.includes('JS transfer')));
});

test('violationsFor respects per-route baseline overrides for perf budgets', () => {
    const args = parseArgs(['--max-lcp-ms', '2500', '--max-transfer-kb', '1000', '--max-js-kb', '400']);
    const row = {
        route: '/',
        width: 360,
        overflowX: 0,
        chartFound: true,
        minLabelPx: 11,
        gutterPx: 20,
        lcpMs: 3200,
        transferKb: 1150,
        jsTransferKb: 480,
    };
    const allow = [
        { route: '/', metric: 'lcpMs', limit: 3500, reason: 'mobile emulation allowance' },
        { route: '/', metric: 'transferKb', limit: 1200, reason: 'chart payload' },
        { route: '/', metric: 'jsTransferKb', limit: 500, reason: 'chart bundle' },
    ];
    assert.deepEqual(violationsFor(row, args, allow), []);
});

test('violationsFor ignores null perf metrics when unavailable', () => {
    const args = parseArgs([]);
    const row = {
        route: '/',
        width: 1280,
        overflowX: 0,
        chartFound: true,
        minLabelPx: 12,
        gutterPx: 16,
        lcpMs: null,
        transferKb: null,
        jsTransferKb: null,
    };
    assert.deepEqual(violationsFor(row, args, []), []);
});
