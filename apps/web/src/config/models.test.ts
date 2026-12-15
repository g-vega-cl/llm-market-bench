import { describe, expect, it } from 'vitest';
import { isLlmOwnerId, normalizeModelOwnerId } from './models';

describe('normalizeModelOwnerId', () => {
    it('strips provider namespaces, lowercases and normalises separators', () => {
        expect(normalizeModelOwnerId('google/gemini-3.5-flash-lite')).toBe('gemini-3.5-flash-lite');
        expect(normalizeModelOwnerId('MiniMax_M3.1 Flash')).toBe('minimax-m3.1-flash');
        expect(normalizeModelOwnerId('  GPT-6-Luna  ')).toBe('gpt-6-luna');
        expect(normalizeModelOwnerId(null)).toBe('');
    });
});

describe('isLlmOwnerId', () => {
    it('matches only the five MODELS values (namespace- and case-insensitive)', () => {
        expect(isLlmOwnerId('gpt-6-luna')).toBe(true);
        expect(isLlmOwnerId('claude-haiku-5-5')).toBe(true);
        expect(isLlmOwnerId('google/gemini-3.5-flash-lite')).toBe(true);
        expect(isLlmOwnerId('deepseek-flash')).toBe(true);
        expect(isLlmOwnerId('MiniMax-M3.1-Flash')).toBe(true);
    });

    it('classes non-model active owners and legacy ids as System', () => {
        expect(isLlmOwnerId('sys-sector-uncorr-7d')).toBe(false);
        expect(isLlmOwnerId('live-spy-trader')).toBe(false);
        expect(isLlmOwnerId('lin-renko-agent-deepseek-flash')).toBe(false);
        expect(isLlmOwnerId('gpt-5.6-luna')).toBe(false);
        expect(isLlmOwnerId('claude-haiku-4-5')).toBe(false);
        expect(isLlmOwnerId(null)).toBe(false);
    });
});
