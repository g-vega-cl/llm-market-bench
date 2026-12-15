import modelsConfig from '@repo/config/models.json';
import { describe, expect, it } from 'vitest';
import {
    isLlmOwnerId,
    modelForPortfolioSlot,
    normalizeModelOwnerId,
    PORTFOLIO_MODELS,
    portfolioSlotForModel,
} from './models';

describe('normalizeModelOwnerId', () => {
    it('strips provider namespaces, lowercases and normalises separators', () => {
        expect(normalizeModelOwnerId('google/gemini-3.5-flash-lite')).toBe('gemini-3.5-flash-lite');
        expect(normalizeModelOwnerId('MiniMax_M3.1 Flash')).toBe('minimax-m3.1-flash');
        expect(normalizeModelOwnerId('  GPT-6-Luna  ')).toBe('gpt-6-luna');
        expect(normalizeModelOwnerId(null)).toBe('');
    });
});

describe('isLlmOwnerId', () => {
    it('matches only the five version-free portfolio slots (namespace- and case-insensitive)', () => {
        expect(isLlmOwnerId('claude-haiku')).toBe(true);
        expect(isLlmOwnerId('gpt-luna')).toBe(true);
        expect(isLlmOwnerId('gemini-flash-lite')).toBe(true);
        expect(isLlmOwnerId('deepseek-flash')).toBe(true);
        expect(isLlmOwnerId('minimax-flash')).toBe(true);
        expect(isLlmOwnerId('  GPT-Luna ')).toBe(true);
    });

    it('classes model version ids, non-model owners and legacy ids as System', () => {
        expect(isLlmOwnerId('gpt-6-luna')).toBe(false);
        expect(isLlmOwnerId('claude-haiku-5-5')).toBe(false);
        expect(isLlmOwnerId('google/gemini-3.5-flash-lite')).toBe(false);
        expect(isLlmOwnerId('MiniMax-M3.1-Flash')).toBe(false);
        expect(isLlmOwnerId('sys-sector-uncorr-7d')).toBe(false);
        expect(isLlmOwnerId('live-spy-trader')).toBe(false);
        expect(isLlmOwnerId('lin-renko-agent-deepseek-flash')).toBe(false);
        expect(isLlmOwnerId('gpt-5.6-luna')).toBe(false);
        expect(isLlmOwnerId('claude-haiku-4-5')).toBe(false);
        expect(isLlmOwnerId(null)).toBe(false);
    });
});

describe('PORTFOLIO_MODELS', () => {
    it('mirrors the engine config map slot -> current model id', () => {
        const configMap = (modelsConfig as { PORTFOLIO_MODELS: Record<string, string> })
            .PORTFOLIO_MODELS;
        expect(PORTFOLIO_MODELS).toEqual(configMap);
    });

    it('keeps the five family slots', () => {
        expect(Object.keys(PORTFOLIO_MODELS).sort()).toEqual([
            'claude-haiku',
            'deepseek-flash',
            'gemini-flash-lite',
            'gpt-luna',
            'minimax-flash',
        ]);
    });

    it('resolves slots and model version ids to their family slot', () => {
        expect(portfolioSlotForModel('claude-haiku')).toBe('claude-haiku');
        expect(portfolioSlotForModel('claude-haiku-5-5')).toBe('claude-haiku');
        expect(portfolioSlotForModel('google/gemini-3.5-flash-lite')).toBe('gemini-flash-lite');
        expect(portfolioSlotForModel('MiniMax-M3.1-Flash')).toBe('minimax-flash');
        expect(portfolioSlotForModel('minimax-flash')).toBe('minimax-flash');
        expect(portfolioSlotForModel('gpt-5.6-luna')).toBeUndefined();
        expect(portfolioSlotForModel(null)).toBeUndefined();
    });

    it('maps slots (and version ids) to the current model version', () => {
        expect(modelForPortfolioSlot('minimax-flash')).toBe('MiniMax-M3.1-Flash');
        expect(modelForPortfolioSlot('MiniMax-M3.1-Flash')).toBe('MiniMax-M3.1-Flash');
        expect(modelForPortfolioSlot('sys-max-pain')).toBeUndefined();
    });
});
