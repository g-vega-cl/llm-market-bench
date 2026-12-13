import type { DailyLedgerSeal } from '@llm-market-bench/database';
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { OnchainLedgerSection } from './OnchainLedgerSection';

const mockSeal: DailyLedgerSeal = {
    id: 'seal-1',
    session_date: '2026-12-14',
    seal_kind: 'daily',
    prev_seal_root: 'a'.repeat(64),
    merkle_root: 'b'.repeat(64),
    trade_count: 84,
    attestation_count: 84,
    portfolio_count: 14,
    base_tx_hash: `0x${'cd'.repeat(32)}`,
    base_nonce: 12,
    base_block_number: 901000,
    base_block_timestamp: '2026-12-14T21:15:00Z',
    anchor_address: `0x${'44'.repeat(20)}`,
    ots_status: 'CONFIRMED',
    ots_proof_b64: 'AE9wZW5UaW1lc3RhbXBz',
    btc_block_height: 875000,
    btc_block_time: '2026-12-14T22:30:00Z',
    github_commit_sha: 'abc123',
    sealed_at: '2026-12-14T21:15:05Z',
    upgraded_at: '2026-12-14T22:35:00Z',
};

describe('OnchainLedgerSection', () => {
    it('renders Base address, BTC block confirmation, Basescan link, .ots download, and verify CLI', () => {
        render(<OnchainLedgerSection seals={[mockSeal]} />);
        expect(
            screen.getByText('On-Chain Ledger Anchors (Base + Bitcoin OTS)'),
        ).toBeInTheDocument();
        expect(screen.getByText('BTC #875,000')).toBeInTheDocument();
        expect(screen.getByText('Base tx #12 →')).toHaveAttribute(
            'href',
            `https://basescan.org/tx/${mockSeal.base_tx_hash}`,
        );
        expect(screen.getByText('Download .ots')).toHaveAttribute(
            'download',
            '2026-12-14.json.ots',
        );
        expect(screen.getByText(/python3 verify_ledger\.py/)).toBeInTheDocument();
    });

    it('renders an honest empty state when no seals exist', () => {
        render(<OnchainLedgerSection seals={[]} />);
        expect(screen.getByText('No on-chain daily seals published yet.')).toBeInTheDocument();
        expect(screen.getByText('Genesis anchor pending deploy')).toBeInTheDocument();
    });
});
