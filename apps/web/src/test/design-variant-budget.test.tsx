import { readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

/**
 * Editorial Design Variant Budget enforcement.
 *
 *   - Button / Badge / Card expose at most two variants.
 *   - Zero dark: variants, zero text-white, zero backdrop-blur.
 *   - Zero banned font weights (light/extrabold/black) or oversized escapes.
 *   - Zero ad-hoc raw <button> elements in apps/web.
 *   - Zero decorative emojis, marketing buzzwords, fake pulse/ping/live-dot.
 *   - Zero new thick left accent stripes (border-l-2/4/8).
 */

const TEST_DIR = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = join(TEST_DIR, '..', '..', '..', '..');
const UIDS = join(REPO_ROOT, 'packages', 'ui-design-system', 'src');
const CONFIG = join(REPO_ROOT, 'packages', 'config');
const WEB = join(REPO_ROOT, 'apps', 'web', 'src');

const SKIP_DIRS = new Set([
    'node_modules',
    'dist',
    'coverage',
    'build',
    '.scratch',
    '.git',
    '.netlify',
]);

function walk(dir: string): string[] {
    const out: string[] = [];
    for (const entry of readdirSync(dir)) {
        if (SKIP_DIRS.has(entry)) continue;
        const full = join(dir, entry);
        if (statSync(full).isDirectory()) out.push(...walk(full));
        else out.push(full);
    }
    return out;
}

function sourceFiles(): string[] {
    return [...walk(UIDS), ...walk(WEB)].filter(
        (f) =>
            (f.endsWith('.tsx') || f.endsWith('.ts')) &&
            !f.includes('.test.') &&
            !f.includes('.stories.') &&
            !f.endsWith('.d.ts'),
    );
}

function sourceAndConfigFiles(): string[] {
    return [...walk(UIDS), ...walk(CONFIG), ...walk(WEB)].filter(
        (f) =>
            (f.endsWith('.tsx') || f.endsWith('.ts') || f.endsWith('.json')) &&
            !f.includes('.test.') &&
            !f.includes('.stories.') &&
            !f.endsWith('.d.ts'),
    );
}

function read(f: string): string {
    return readFileSync(f, 'utf8');
}

describe('Editorial Design Variant Budget (max two variants per component)', () => {
    describe('Primitives expose at most two variants', () => {
        const cases: Array<[string, string]> = [
            ['Button', join(UIDS, 'primitives', 'Button.tsx')],
            ['Badge', join(UIDS, 'primitives', 'Badge.tsx')],
            ['Card', join(UIDS, 'primitives', 'Card.tsx')],
        ];

        it.each(cases)('%s variant union is at most two members', (_name, file) => {
            const text = read(file);
            const match = text.match(/variant\?:\s*([^;]+);/);
            expect(match, `${_name} must declare a variant prop`).toBeTruthy();
            const members = (match?.[1] ?? '')
                .split('|')
                .map((s) => s.trim().replace(/^'|'$/g, ''))
                .filter(Boolean);
            expect(
                members.length,
                `${_name} exposes ${members.length} variants`,
            ).toBeLessThanOrEqual(2);
        });
    });

    describe('No legacy decorative props', () => {
        it('SectionHeading no longer exposes a gradient prop', () => {
            expect(read(join(UIDS, 'patterns', 'SectionHeading.tsx'))).not.toMatch(/gradient\?:/);
        });

        it('Button no longer exposes gradient or rounded props', () => {
            const text = read(join(UIDS, 'primitives', 'Button.tsx'));
            expect(text).not.toMatch(/gradient\?:/);
            expect(text).not.toMatch(/rounded\?:/);
        });

        it('Badge no longer exposes radius or severity props', () => {
            const text = read(join(UIDS, 'primitives', 'Badge.tsx'));
            expect(text).not.toMatch(/radius\?:/);
            expect(text).not.toMatch(/severity\?:/);
        });

        it('EmptyState and SubHeading no longer expose emoji or uppercase props', () => {
            expect(read(join(UIDS, 'patterns', 'EmptyState.tsx'))).not.toMatch(/emoji\?:/);
            expect(read(join(UIDS, 'patterns', 'SubHeading.tsx'))).not.toMatch(/uppercase\?:/);
        });
    });

    describe('Zero legacy theme residue in source', () => {
        const banned = [
            { label: 'dark: variant', re: /\bdark:/ },
            { label: 'text-white', re: /\btext-white\b/ },
            { label: 'backdrop-blur', re: /\bbackdrop-blur/ },
            { label: 'font-light/extrabold/black', re: /\bfont-(light|extrabold|black)\b/ },
            { label: 'arbitrary tiny text-[9px]/[10px]', re: /\btext-\[(?:9|10)px\]/ },
            { label: 'oversized text-5xl..7xl', re: /\btext-(?:5xl|6xl|7xl)\b/ },
            {
                label: 'CSS/Tailwind gradients',
                re: /\bbg-(?:gradient|linear|radial)-|(?:linear|radial)-gradient\(/,
            },
            {
                label: 'drop-shadow or shadow-* utilities',
                re: /\bdrop-shadow\b|\bshadow-(?:2xs|xs|sm|md|lg|xl|2xl|inner|none|\[)/,
            },
            {
                label: 'undefined scrollbar classes (use app.css default or .scrollbar-hide)',
                re: /\bscrollbar-(?:thin|none)\b/,
            },
        ];

        for (const { label, re } of banned) {
            it(`contains zero ${label}`, () => {
                const offenders = sourceFiles()
                    .filter((f) => re.test(read(f)))
                    .map((f) => relative(REPO_ROOT, f));
                expect(offenders, `${label} found in: ${offenders.join(', ')}`).toEqual([]);
            });
        }
    });

    describe('Zero ad-hoc raw <button> elements in apps/web', () => {
        it('every button renders through a design-system primitive', () => {
            const offenders = sourceFiles()
                .filter((f) => f.startsWith(WEB))
                .filter((f) => /<button\b/.test(read(f)))
                .map((f) => relative(REPO_ROOT, f));
            expect(offenders, `raw <button> found in: ${offenders.join(', ')}`).toEqual([]);
        });
    });

    describe('Motivated UI & Anti-Slop Guards', () => {
        it('contains zero decorative emojis in UI source or config', () => {
            const emojiRe = /(?![↗▶▼▲◀↕])\p{Extended_Pictographic}|[\u{1F1E6}-\u{1F1FF}]|\u20E3/u;
            const offenders = sourceAndConfigFiles()
                .filter((f) => emojiRe.test(read(f)))
                .map((f) => relative(REPO_ROOT, f));
            expect(offenders, `decorative emojis found in: ${offenders.join(', ')}`).toEqual([]);
        });

        it('restricts animate-pulse to approved loading or live-streaming states and bans animate-ping and .live-dot', () => {
            const approvedPulseFiles = new Set([
                'packages/ui-design-system/src/primitives/Button.tsx',
                'packages/ui-design-system/src/primitives/Skeleton.tsx',
                'apps/web/src/features/autoresearch/components/daily-score/DailyAuditLedger.tsx',
                'apps/web/src/features/chat/ChatInterface.tsx',
                'apps/web/src/features/concepts/components/ConceptMap.tsx',
                'apps/web/src/features/home/components/LiveAgentConsole.tsx',
                'apps/web/src/features/memories/components/ChainMemorySwitcher.tsx',
                'apps/web/src/features/memories/pages/EventChainPage.tsx',
            ]);
            const pulseOffenders = sourceFiles()
                .filter((f) => /\banimate-pulse\b/.test(read(f)))
                .map((f) => relative(REPO_ROOT, f))
                .filter((rel) => !approvedPulseFiles.has(rel));
            expect(
                pulseOffenders,
                `unmotivated animate-pulse found in: ${pulseOffenders.join(', ')}`,
            ).toEqual([]);

            const pingOffenders = sourceFiles()
                .filter((f) => /\banimate-ping\b/.test(read(f)))
                .map((f) => relative(REPO_ROOT, f));
            expect(pingOffenders, `animate-ping found in: ${pingOffenders.join(', ')}`).toEqual([]);

            const liveDotOffenders = [
                ...sourceFiles(),
                ...walk(join(WEB, 'styles')).filter((f) => f.endsWith('.css')),
            ]
                .filter((f) => /\b(live-dot|pulse-live)\b/.test(read(f)))
                .map((f) => relative(REPO_ROOT, f));
            expect(
                liveDotOffenders,
                `circular pulsing live-dot found in: ${liveDotOffenders.join(', ')}`,
            ).toEqual([]);
        });

        it('contains zero startup marketing buzzwords in UI copy', () => {
            const buzzwordRe =
                /(?<![-\w])(supercharg\w*|unleash\w*|unlock\w*|elevat(?:e|es|ing)|streamlin\w*|empower\w*|cutting-edge|next-generation|command center)\b/i;
            const offenders = sourceAndConfigFiles()
                .filter((f) => buzzwordRe.test(read(f)))
                .map((f) => relative(REPO_ROOT, f));
            expect(offenders, `marketing buzzwords found in: ${offenders.join(', ')}`).toEqual([]);
        });

        it('bans new thick left accent stripes (border-l-2/4/8) outside legacy allowlist', () => {
            const legacyLeftAccentFiles = new Set([
                'apps/web/src/components/ThoughtProcessFlow.tsx',
                'apps/web/src/components/ui/markdown-blocks.tsx',
                'apps/web/src/features/autoresearch/components/PromptChanges.tsx',
                'apps/web/src/features/autoresearch/components/daily-score/DailyAuditLedger.tsx',
                'apps/web/src/features/daily-predictions/components/DailyScoreBreakdown.tsx',
                'apps/web/src/features/home/components/ConsoleQueueCard.tsx',
                'apps/web/src/features/memories/pages/EventChainPage.tsx',
                'apps/web/src/features/reasoning/components/FormattedContent.tsx',
                'apps/web/src/features/reasoning/components/HumanFriendlyPrompt.tsx',
                'apps/web/src/features/reasoning/pages/ReasoningPage.tsx',
            ]);
            const leftStripeOffenders = sourceFiles()
                .filter((f) => /\bborder-l-(?:2|4|8)\b/.test(read(f)))
                .map((f) => relative(REPO_ROOT, f))
                .filter((rel) => !legacyLeftAccentFiles.has(rel));
            expect(
                leftStripeOffenders,
                `new border-l-2/4/8 left accent stripes found in: ${leftStripeOffenders.join(', ')}`,
            ).toEqual([]);
        });

        it('bans curly quotes, pilcrows, generic button labels, and // 01 eyebrows', () => {
            const stripComments = (source: string) =>
                source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:])\/\/.*$/gm, '$1');

            const unusualCharOffenders = sourceFiles()
                .filter((f) => /[“”’¶]/.test(stripComments(read(f))))
                .map((f) => relative(REPO_ROOT, f));
            expect(
                unusualCharOffenders,
                `curly quotes or pilcrows found in: ${unusualCharOffenders.join(', ')}`,
            ).toEqual([]);

            const genericButtonOffenders = sourceFiles()
                .filter((f) => />\s*(?:Submit|OK|Confirm|Click here)\s*</i.test(read(f)))
                .map((f) => relative(REPO_ROOT, f));
            expect(
                genericButtonOffenders,
                `generic button label found in: ${genericButtonOffenders.join(', ')}`,
            ).toEqual([]);

            const eyebrowOffenders = sourceFiles()
                .filter((f) => /\/\/\s*0[1-9]\b/.test(stripComments(read(f))))
                .map((f) => relative(REPO_ROOT, f));
            expect(
                eyebrowOffenders,
                `decorative // 01 eyebrow found in: ${eyebrowOffenders.join(', ')}`,
            ).toEqual([]);
        });
    });
});
