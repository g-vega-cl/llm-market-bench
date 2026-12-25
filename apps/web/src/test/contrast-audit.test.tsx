import { readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

/**
 * Site-wide Light-Paper Editorial Contrast & Token Audit.
 *
 * Enforces the single-theme light paper palette (`ground` #FDFCF9, `ink` #1E1B2E):
 *   1. `text-on-ink` / `text-accent-ink` only paired with a dark solid background.
 *   2. Zero retired `voxel-*` classes or legacy ramps (`zinc-*`, `slate-*`, `void-*`,
 *      `steel-*`, `electric-blue-*`, `neon-green-*`, `alert-red-*`, `cyber-yellow-*`, `deep-purple-*`).
 *   3. Zero dark-theme page/card backgrounds (`bg-zinc-900/950`, `bg-slate-900/950`, `bg-black`).
 *   4. Zero undefined shadcn/typo color tokens.
 *   5. Zero `className` color overrides on `<Button>` or `<Badge>`.
 */

const TEST_DIR = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = join(TEST_DIR, '..', '..', '..', '..');
const UIDS = join(REPO_ROOT, 'packages', 'ui-design-system', 'src');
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

function read(f: string): string {
    return readFileSync(f, 'utf8');
}

const DARK_BG_FOR_ON_INK =
    /\bbg-(?:ink|accent|pine|success|terracotta|danger|amber|warning|info|muted)\b(?!\/)/;

const RETIRED_VOXEL_RE =
    /\b(?:voxel-(?:canvas|surface|elevated|trough|bevel-hi|bevel-lo|ink|muted|card|trough|btn|badge|dot-matrix|input)|cedar-ridge|SceneStage|HeroBackground|GlobalBackground)\b/;

const LEGACY_RAMP_RE =
    /\b(?:bg|text|border|ring|divide|fill|stroke|from|via|to|placeholder)-(?:void|steel|electric-blue|neon-green|alert-red|cyber-yellow|deep-purple|zinc|slate)-[0-9a-z-]+\b/;

const DARK_BG_RE =
    /\b(?:hover:)?bg-(?:black|zinc-(?:800|900|950)|slate-(?:800|900|950)|gray-(?:800|900|950)|(?:amber|blue|indigo|teal|purple|violet|rose|red|emerald|cyan|pink)-9[05]0)(?:\b|\/)/;

const UNDEFINED_TOKEN_RE =
    /\b(?:bg-primary|text-primary|text-primary-foreground|text-muted-foreground|text-foreground|hover:text-foreground|bg-card|bg-background|border-border|divide-border|glow-red|scrollbar-thumb-zinc-[0-9]+)\b/;

const TEXT_NON_COLOR_RE =
    /^text-(?:xs|sm|base|lg|xl|2xl|3xl|4xl|5xl|6xl|7xl|left|right|center|justify|start|end|display|mono|sans|serif|wrap|nowrap|balance|pretty|ellipsis|clip)$/;

function nextCursorQuote(ch: string, quote: string | null): string | null {
    if (quote) return ch === quote ? null : quote;
    return ch === "'" || ch === '"' || ch === '`' ? ch : null;
}

function scanTagEnd(text: string, startIndex: number): number | null {
    let brace = 0;
    let quote: string | null = null;
    for (let i = startIndex; i < text.length; i++) {
        const ch = text[i];
        if (ch === '\\') {
            i++;
            continue;
        }
        const wasQuoted = quote !== null;
        quote = nextCursorQuote(ch, quote);
        if (wasQuoted || quote !== null) continue;
        if (ch === '{') brace++;
        else if (ch === '}') brace--;
        else if (ch === '>' && brace === 0) return i;
    }
    return null;
}

function extractJsxTags(text: string, tagName: string): Array<{ line: number; tag: string }> {
    const results: Array<{ line: number; tag: string }> = [];
    const pat = new RegExp(`<${tagName}\\b`, 'g');
    let m: RegExpExecArray | null;
    // biome-ignore lint/suspicious/noAssignInExpressions: scanner loop
    while ((m = pat.exec(text)) !== null) {
        const end = scanTagEnd(text, pat.lastIndex);
        if (end === null) break;
        const line = text.slice(0, m.index).split('\n').length;
        results.push({ line, tag: text.slice(m.index, end + 1) });
        pat.lastIndex = end + 1;
    }
    return results;
}

function advanceInsideQuote(
    tag: string,
    index: number,
    quote: string,
): { nextIndex: number; quote: string | null } {
    const ch = tag[index];
    if (quote === '`' && ch === '$' && tag[index + 1] === '{') {
        return { nextIndex: scanBalancedBraceEnd(tag, index + 1), quote };
    }
    return { nextIndex: index, quote: ch === quote ? null : quote };
}

function scanBalancedBraceEnd(tag: string, openBraceIndex: number): number {
    let depth = 0;
    let quote: string | null = null;
    for (let i = openBraceIndex; i < tag.length; i++) {
        const ch = tag[i];
        if (ch === '\\') {
            i++;
            continue;
        }
        if (quote) {
            const res = advanceInsideQuote(tag, i, quote);
            i = res.nextIndex;
            quote = res.quote;
            continue;
        }
        if (ch === "'" || ch === '"' || ch === '`') {
            quote = ch;
        } else if (ch === '{') {
            depth++;
        } else if (ch === '}') {
            depth--;
            if (depth === 0) return i;
        }
    }
    return tag.length - 1;
}

function extractClassNameProp(tag: string): string {
    const match = /\bclassName\s*=\s*/.exec(tag);
    if (!match) return '';
    const start = match.index + match[0].length;
    const ch = tag[start];
    if (ch === '"' || ch === "'") {
        const end = tag.indexOf(ch, start + 1);
        return end === -1 ? '' : tag.slice(start + 1, end);
    }
    if (ch === '{') {
        const end = scanBalancedBraceEnd(tag, start);
        return tag.slice(start + 1, end);
    }
    return '';
}

function isColorUtilityToken(token: string): boolean {
    if (token.startsWith('text-')) return !TEXT_NON_COLOR_RE.test(token);
    if (token.startsWith('bg-')) return !token.startsWith('bg-gradient-');
    return token !== 'fill-none' && token !== 'fill-current' && token !== 'stroke-current';
}

function findColorTokens(tag: string): string[] {
    const cls = extractClassNameProp(tag);
    if (!cls) return [];
    const tokens = cls.match(/\b(?:bg|text|fill|stroke)-[a-z0-9-]+\b/g) ?? [];
    return tokens.filter(isColorUtilityToken);
}

function collectPrimitiveOverrides(tagName: string): string[] {
    const offenders: string[] = [];
    for (const f of sourceFiles()) {
        for (const { line, tag } of extractJsxTags(read(f), tagName)) {
            const colorTokens = findColorTokens(tag);
            if (colorTokens.length > 0) {
                offenders.push(`${relative(REPO_ROOT, f)}:${line} (${colorTokens.join(' ')})`);
            }
        }
    }
    return offenders;
}

function scanLinesForRegex(pattern: RegExp): string[] {
    const offenders: string[] = [];
    for (const f of sourceFiles()) {
        const lines = read(f).split('\n');
        for (let i = 0; i < lines.length; i++) {
            const m = lines[i].match(pattern);
            if (m) offenders.push(`${relative(REPO_ROOT, f)}:${i + 1} (${m[0]})`);
        }
    }
    return offenders;
}

function findUnbackedOnInkOffenders(): string[] {
    const offenders: string[] = [];
    for (const f of sourceFiles()) {
        const lines = read(f).split('\n');
        for (let i = 0; i < lines.length; i++) {
            const line = lines[i];
            if (!/\b(?:hover:)?text-(?:on-ink|accent-ink)\b/.test(line)) continue;
            const contextText = /\b(?:return|if)\b/.test(line)
                ? line
                : lines.slice(Math.max(0, i - 1), i + 2).join(' ');
            if (!DARK_BG_FOR_ON_INK.test(contextText)) {
                offenders.push(`${relative(REPO_ROOT, f)}:${i + 1}`);
            }
        }
    }
    return offenders;
}

describe('Site-wide Light-Paper Editorial Contrast & Token Audit', () => {
    it('never uses text-on-ink or text-accent-ink without an explicit dark solid background', () => {
        const offenders = findUnbackedOnInkOffenders();
        expect(offenders, `text-on-ink without dark bg:\n${offenders.join('\n')}`).toEqual([]);
    });

    it('contains zero retired voxel-* tokens or Cedar Ridge backdrop symbols', () => {
        const offenders = scanLinesForRegex(RETIRED_VOXEL_RE);
        expect(offenders, `Retired voxel/backdrop tokens:\n${offenders.join('\n')}`).toEqual([]);
    });

    it('contains zero legacy color ramps (zinc, slate, void, steel, neon, electric, alert, cyber, deep-purple)', () => {
        const offenders = scanLinesForRegex(LEGACY_RAMP_RE);
        expect(offenders, `Legacy color ramps:\n${offenders.join('\n')}`).toEqual([]);
    });

    it('contains zero dark-theme surface backgrounds', () => {
        const offenders = scanLinesForRegex(DARK_BG_RE);
        expect(offenders, `Dark backgrounds:\n${offenders.join('\n')}`).toEqual([]);
    });

    it('contains zero undefined shadcn/typo color tokens', () => {
        const offenders = scanLinesForRegex(UNDEFINED_TOKEN_RE);
        expect(offenders, `Undefined tokens:\n${offenders.join('\n')}`).toEqual([]);
    });

    it('never overrides Button colors via className', () => {
        const offenders = collectPrimitiveOverrides('Button');
        expect(
            offenders,
            `<Button> color overrides in className:\n${offenders.join('\n')}`,
        ).toEqual([]);
    });

    it('never overrides Badge colors via className', () => {
        const offenders = collectPrimitiveOverrides('Badge');
        expect(offenders, `<Badge> color overrides in className:\n${offenders.join('\n')}`).toEqual(
            [],
        );
    });
});
