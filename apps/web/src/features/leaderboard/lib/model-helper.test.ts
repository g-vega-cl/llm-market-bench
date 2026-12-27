import { describe, expect, it } from 'vitest';
import { formatUpDays, formatWinRate, getModelDisplayInfo } from './model-helper';

describe('formatUpDays', () => {
    it('renders the raw counts beside the smoothed rate', () => {
        expect(formatUpDays(9, 10, 78.57)).toBe('9/10 · 78.6%');
        expect(formatUpDays(0, 12, 12.5)).toBe('0/12 · 12.5%');
    });

    it('shows 0/0 when no session moved, so the neutral 50% is explainable', () => {
        expect(formatUpDays(0, 0, 50)).toBe('0/0 · 50.0%');
    });

    it('falls back to the bare rate when counts are missing', () => {
        expect(formatUpDays(null, null, 64)).toBe('64.0%');
        expect(formatUpDays(undefined, undefined, 64)).toBe('64.0%');
        expect(formatUpDays(Number.NaN, 4, 64)).toBe('64.0%');
    });
});

describe('getModelDisplayInfo system portfolio names', () => {
    it('keeps the strategy prefix for namespaced Jev daily portfolios', () => {
        expect(getModelDisplayInfo('sys-daily-spy-close-~typesafe/jev-latest').name).toBe(
            'Daily SPY Close Jev',
        );
        expect(getModelDisplayInfo('sys-daily-tlt-close-~typesafe/jev-latest').name).toBe(
            'Daily TLT Close Jev',
        );
    });

    it('leaves other system portfolio names unchanged', () => {
        expect(getModelDisplayInfo('sys-max-pain').name).toBe('Sys Max Pain');
    });

    it('labels the two 24/7 BTC live books as System portfolios', () => {
        const autoGo = getModelDisplayInfo('live-btc-trader');
        expect(autoGo.name).toBe('Live BTC Auto-Go');
        expect(autoGo.categoryLabel).toBe('System');
        expect(autoGo.entityType).toBe('system');

        const jev = getModelDisplayInfo('live-btc-jev');
        expect(jev.name).toBe('Live BTC Jev');
        expect(jev.categoryLabel).toBe('System');
    });
});

describe('getModelDisplayInfo LLM family labels', () => {
    it('names the five version-free slots by family, not by version', () => {
        expect(getModelDisplayInfo('claude-haiku').name).toBe('Claude (haiku)');
        expect(getModelDisplayInfo('gpt-luna').name).toBe('OpenAI (gpt-luna)');
        expect(getModelDisplayInfo('gemini-flash-lite').name).toBe('Gemini (flash-lite)');
        expect(getModelDisplayInfo('deepseek-flash').name).toBe('DeepSeek (flash)');
        expect(getModelDisplayInfo('minimax-flash').name).toBe('MiniMax (flash)');
    });

    it('resolves a model version id to its family slot label and keeps the slot as subtitle', () => {
        expect(getModelDisplayInfo('MiniMax-M3.1-Flash').name).toBe('MiniMax (flash)');
        expect(getModelDisplayInfo('claude-haiku-5-5').name).toBe('Claude (haiku)');
        const info = getModelDisplayInfo('claude-haiku');
        expect(info.subtitle).toBe('claude-haiku');
        expect(info.categoryLabel).toBe('LLM');
        expect(info.entityType).toBe('llm');
    });

    it('keeps a retired version on its legacy label instead of the family slot', () => {
        expect(getModelDisplayInfo('gpt-5.6-luna').name).not.toBe('OpenAI (gpt-luna)');
    });
});

describe('formatWinRate', () => {
    it('keeps the em dash for untraded competitors', () => {
        expect(formatWinRate(null)).toBe('—');
        expect(formatWinRate(58.33)).toBe('58.3%');
    });
});
