import { describe, expect, it } from 'vitest';
import { catalogPromptText, entryModelLabels, findCatalogPrompt, PROMPT_CATALOG } from './catalog';

describe('prompt catalogue', () => {
    it('exposes every engine prompt with non-empty sections', () => {
        expect(PROMPT_CATALOG.length).toBeGreaterThanOrEqual(5);
        expect(new Set(PROMPT_CATALOG.map((entry) => entry.slug)).size).toBe(PROMPT_CATALOG.length);
        for (const entry of PROMPT_CATALOG) {
            expect(entry.sections.length).toBeGreaterThan(0);
            for (const section of entry.sections) {
                expect(section.text.trim().length).toBeGreaterThan(0);
            }
            expect(entry.charCount).toBe(catalogPromptText(entry).length);
        }
    });

    it('names the models each prompt actually runs on, as vendor labels', () => {
        for (const entry of PROMPT_CATALOG) {
            const labels = entryModelLabels(entry);
            expect(labels.length).toBeGreaterThan(0);
            for (const label of labels) {
                expect(label).toMatch(/^[A-Za-z]+$/);
            }
        }
        const labelsFor = (slug: string) =>
            entryModelLabels(findCatalogPrompt(slug) ?? PROMPT_CATALOG[0]);
        expect(labelsFor('daily-spy-predictor')).toEqual(['DeepSeek', 'MiniMax', 'Jev']);
        expect(labelsFor('max-pain-options')).toEqual(['Jev']);
        expect(labelsFor('portfolio-core-analysis')).toHaveLength(5);
    });

    it('calls the portfolio entry what it is: baseline constants', () => {
        const entry = findCatalogPrompt('portfolio-core-analysis');
        expect(entry?.title).toMatch(/baseline/i);
        expect(entry?.runtimeNote).toMatch(/factory/i);
    });

    it('keeps the frozen and mutable sections of the portfolio prompt separate', () => {
        const entry = findCatalogPrompt('portfolio-core-analysis');
        expect(entry).not.toBeNull();
        expect(entry?.sections.map((section) => section.label)).toEqual([
            'Constraints (frozen)',
            'Strategy (mutable)',
            'Output format (frozen)',
        ]);
    });

    it('returns null for an unknown slug', () => {
        expect(findCatalogPrompt('no-such-prompt')).toBeNull();
    });
});
