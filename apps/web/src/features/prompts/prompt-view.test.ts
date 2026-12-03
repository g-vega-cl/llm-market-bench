import { describe, expect, it } from 'vitest';
import { blocksOf, type PromptSourceRow, toPromptDetail, toPromptSummary } from './prompt-view';

function row(overrides: Partial<PromptSourceRow> = {}): PromptSourceRow {
    return {
        id: 'recipe-1',
        name: 'Headline Panic Fader',
        description: 'Fades panic headlines.',
        cadence: '5m',
        is_template: false,
        is_public: true,
        is_live: true,
        archived_at: null,
        graph_json: {
            version: '2.0-push',
            name: 'Headline Panic Fader',
            description: 'Fades panic headlines.',
            cadence: '5m',
            stages: [
                {
                    id: 'stage-1',
                    selected_tools: [],
                    blocks: [
                        {
                            id: 'block-prompt',
                            type: 'prompt',
                            text: 'Buy weakness when the tape is panicking.',
                        },
                        {
                            id: 'block-news',
                            type: 'news',
                            contains: ['downgrade', 'selloff'],
                            recency_hours: 24,
                        },
                        { id: 'block-format', type: 'output_format' },
                    ],
                },
            ],
        },
        ...overrides,
    };
}

describe('prompt view', () => {
    it('keeps the whole prompt off the index and ships an excerpt instead', () => {
        const summary = toPromptSummary(row());
        expect(summary).not.toBeNull();
        expect(summary?.excerpt).toContain('Buy weakness when the tape is panicking.');
        expect(summary?.excerpt.length).toBeLessThanOrEqual(180);
        expect(summary).not.toHaveProperty('promptText');
        expect(summary?.promptChars).toBeGreaterThan(summary?.excerpt.length ?? 0);
    });

    it('renders the whole template for the detail read', () => {
        const detail = toPromptDetail(row());
        expect(detail?.promptText).toContain('Buy weakness when the tape is panicking.');
        expect(detail?.promptText).toContain('downgrade, selloff');
        expect(detail?.promptText).toContain('REQUIRED OUTPUT FORMAT');
        expect(detail?.promptChars).toBe(detail?.promptText.length);
    });

    it('lists every block once, in reading order', () => {
        const stage = row().graph_json?.stages[0];
        expect(stage).toBeDefined();
        if (!stage) return;
        expect(blocksOf(stage).map((block) => block.label)).toEqual([
            'Strategy',
            'News feed',
            'Output format',
        ]);
    });

    it('carries cadence and live state into the detail shape', () => {
        const detail = toPromptDetail(row());
        expect(detail?.cadence).toBe('5m');
        expect(detail?.isLive).toBe(true);
        expect(detail?.isTemplate).toBe(false);
    });

    it('drops a legacy row whose graph is not one llm stage', () => {
        expect(
            toPromptSummary(
                row({
                    graph_json: {
                        version: '2.0-push',
                        name: 'legacy',
                        cadence: '3h',
                        stages: [],
                    } as unknown as PromptSourceRow['graph_json'],
                }),
            ),
        ).toBeNull();
    });

    it('drops a row whose prompt block is blank', () => {
        expect(
            toPromptSummary(
                row({
                    graph_json: {
                        version: '2.0-push',
                        name: 'empty',
                        cadence: '3h',
                        stages: [{ id: 'stage-1', selected_tools: [], blocks: [] }],
                    },
                }),
            ),
        ).toBeNull();
    });
});
