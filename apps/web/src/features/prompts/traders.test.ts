import { describe, expect, it } from 'vitest';
import { modelLabel, resolveTraderTrack, TRADER_TRACKS } from './traders';

describe('trader track catalogue', () => {
    it('lists the three active tracks in display order with their models', () => {
        expect(TRADER_TRACKS.map((track) => track.trackId)).toEqual([
            'track_openai',
            'track_claude',
            'track_default',
        ]);
        expect(TRADER_TRACKS[0]).toMatchObject({
            title: 'GPT Luna',
            models: ['gpt-6-luna'],
        });
        expect(TRADER_TRACKS[1].models).toEqual(['claude-haiku-5-5', 'deepseek-flash']);
        expect(TRADER_TRACKS[2].models).toEqual(['gemini-3.5-flash-lite', 'MiniMax-M3.1-Flash']);
    });

    it('resolves every model to a vendor label, never a raw id', () => {
        for (const track of TRADER_TRACKS) {
            for (const model of track.models) {
                expect(modelLabel(model)).toMatch(/^[A-Za-z]/);
                expect(modelLabel(model)).not.toBe(model);
            }
        }
        expect(modelLabel('gpt-6-luna')).toBe('GPT Luna');
        expect(modelLabel('claude-haiku-5-5')).toBe('Claude Haiku');
        expect(modelLabel('deepseek-flash')).toBe('DeepSeek');
        expect(modelLabel('MiniMax-M3.1-Flash')).toBe('MiniMax');
        expect(modelLabel('gemini-3.5-flash-lite')).toBe('Gemini');
    });

    it('resolves a known track and rejects an unknown one', () => {
        expect(resolveTraderTrack('track_claude')?.title).toBe('Claude Haiku + DeepSeek');
        expect(resolveTraderTrack('track_openai')?.models).toEqual(['gpt-6-luna']);
        expect(resolveTraderTrack('no-such-track')).toBeNull();
        expect(resolveTraderTrack('system')).toBeNull();
    });
});
