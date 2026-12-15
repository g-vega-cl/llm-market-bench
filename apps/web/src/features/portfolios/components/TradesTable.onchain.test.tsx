import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { type Trade, TradesTable } from './TradesTable';

function makeTrade(overrides: Partial<Trade> = {}): Trade {
    return {
        id: 't-onchain-1',
        portfolio_id: 'p-1',
        ticker: 'SPY',
        signal: 'BUY',
        quantity: 10,
        price: 500.25,
        total_cost: 5002.5,
        executed_at: '2026-12-14T14:31:00Z',
        alpaca_status: 'FILLED',
        alpaca_order_id: 'ord-1',
        alpaca_submitted_at: '2026-12-14T14:31:01Z',
        alpaca_filled_at: '2026-12-14T14:31:02Z',
        alpaca_note: null,
        model_version: null,
        audit_flag: null,
        audit_note: null,
        decision_id: null,
        idempotency_key: null,
        realized_pnl: null,
        realized_pnl_pct: null,
        reasoning: 'Momentum breakout on SPY.',
        reasoning_trace: null,
        onchain_proof: {
            tx_hash: `0x${'ab'.repeat(32)}`,
            nonce: 9,
            block_timestamp: '2026-12-14T14:31:18Z',
            anchor_lag_seconds: 18,
            is_delayed: false,
            kind: 'trade',
            item_hash: 'c'.repeat(64),
            reasoning_sha256: 'd'.repeat(64),
        },
        ...overrides,
    };
}

describe('TradesTable on-chain proof', () => {
    it('renders live Basescan badge and expands in-flow on-chain proof trough', () => {
        const trade = makeTrade();
        render(<TradesTable trades={[trade]} />);

        const badge = screen.getByText('BASE +18s');
        expect(badge.closest('a')).toHaveAttribute(
            'href',
            `https://basescan.org/tx/${trade.onchain_proof?.tx_hash}`,
        );

        fireEvent.click(screen.getByRole('button', { name: 'Inspect SPY trade' }));
        expect(screen.getByText('On-Chain Anchor (Base)')).toBeInTheDocument();
        expect(screen.getByText('Nonce #9')).toBeInTheDocument();
        expect(screen.getByText(/reasoning_sha256/)).toBeInTheDocument();
    });

    it('honestly labels anchors slower than 60s as BASE DELAYED', () => {
        const trade = makeTrade({
            onchain_proof: {
                tx_hash: `0x${'ef'.repeat(32)}`,
                nonce: 10,
                block_timestamp: '2026-12-14T14:35:00Z',
                anchor_lag_seconds: 240,
                is_delayed: true,
                kind: 'trade',
                item_hash: 'e'.repeat(64),
                reasoning_sha256: null,
            },
        });
        render(<TradesTable trades={[trade]} />);
        expect(screen.getByText('BASE DELAYED +4m')).toBeInTheDocument();
    });
});
