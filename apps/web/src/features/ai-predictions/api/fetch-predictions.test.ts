import { beforeEach, describe, expect, it, vi } from 'vitest';
import { type DbClient, getDbServerClient } from '~/lib/db';
import { fetchAIPredictions, fetchPredictorExperiments } from './fetch-predictions';

vi.mock('~/lib/db', () => ({
    getDbServerClient: vi.fn(),
}));

describe('fetch-predictions (TDD)', () => {
    const mockChain = {
        from: vi.fn().mockReturnThis(),
        select: vi.fn().mockReturnThis(),
        eq: vi.fn().mockReturnThis(),
        order: vi.fn().mockResolvedValue({ data: [], error: null }),
    };

    beforeEach(() => {
        vi.clearAllMocks();
        vi.mocked(getDbServerClient).mockReturnValue(mockChain as unknown as DbClient);
    });

    it('fetchAIPredictions queries sector_predictions ordered by created_at desc', async () => {
        const mockPredictions = [{ id: '1', predicted_sector: 'XLK' }];
        mockChain.order.mockResolvedValueOnce({ data: mockPredictions, error: null });

        const result = await fetchAIPredictions();

        expect(getDbServerClient).toHaveBeenCalled();
        expect(mockChain.from).toHaveBeenCalledWith('sector_predictions');
        expect(mockChain.select).toHaveBeenCalledWith('*');
        expect(mockChain.order).toHaveBeenCalledWith('created_at', { ascending: false });
        expect(result).toEqual(mockPredictions);
    });

    it('fetchPredictorExperiments queries prompt_experiments scoped to SECTOR_PREDICTOR_PROMPT', async () => {
        const mockExperiments = [{ id: '2', prompt_name: 'SECTOR_PREDICTOR_PROMPT' }];
        mockChain.order.mockResolvedValueOnce({ data: mockExperiments, error: null });

        const result = await fetchPredictorExperiments();

        expect(getDbServerClient).toHaveBeenCalled();
        expect(mockChain.from).toHaveBeenCalledWith('prompt_experiments');
        expect(mockChain.eq).toHaveBeenCalledWith('prompt_name', 'SECTOR_PREDICTOR_PROMPT');
        expect(mockChain.order).toHaveBeenCalledWith('created_at', { ascending: false });
        expect(result).toEqual(mockExperiments);
    });
});
