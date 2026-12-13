import type { DailyLedgerSeal } from '@llm-market-bench/database';

const GITHUB_LEDGER_URL = 'https://github.com/g-vega-cl/llm-market-bench/tree/ledger';
const GITHUB_RAW_LEDGER_URL = 'https://raw.githubusercontent.com/g-vega-cl/llm-market-bench/ledger';

function manifestFilePath(seal: DailyLedgerSeal): string {
    if (seal.seal_kind === 'genesis' || seal.session_date === 'genesis') {
        return 'genesis.json';
    }
    const year = seal.session_date.slice(0, 4);
    return `daily/${year}/${seal.session_date}.json`;
}

function otsStatusLabel(seal: DailyLedgerSeal): { label: string; className: string } {
    if (seal.ots_status === 'CONFIRMED' && seal.btc_block_height) {
        return {
            label: `BTC #${seal.btc_block_height.toLocaleString('en-US')}`,
            className: 'text-success',
        };
    }
    return { label: 'PENDING BTC', className: 'text-accent' };
}

/**
 * In-flow on-chain ledger proof panel for /audits.
 * Displays the dedicated Base EOA address, chained daily Bitcoin OTS seals,
 * direct Basescan links, downloadable .ots proofs, and the zero-dep CLI verifier command.
 */
export function OnchainLedgerSection({ seals }: { seals: DailyLedgerSeal[] }) {
    const anchorAddress = seals.find((s) => s.anchor_address)?.anchor_address ?? null;
    const latest = seals[0] ?? null;
    const sampleManifest = latest ? manifestFilePath(latest) : 'daily/2026/2026-12-14.json';
    const sampleTx = latest?.base_tx_hash ?? '<BASE_TX_HASH>';
    const sampleAddress = anchorAddress ?? '<BASE_ANCHOR_ADDRESS>';

    return (
        <div className="flex flex-col gap-4 min-w-0">
            <div className="voxel-trough flex flex-col gap-2 p-4 min-w-0">
                <div className="flex flex-wrap items-baseline justify-between gap-2 min-w-0">
                    <span className="text-sm font-bold text-voxel-ink">
                        On-Chain Ledger Anchors (Base + Bitcoin OTS)
                    </span>
                    <a
                        href={GITHUB_LEDGER_URL}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-xs font-normal font-mono text-accent hover:underline whitespace-nowrap"
                    >
                        GitHub ledger branch →
                    </a>
                </div>
                <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-xs font-normal font-mono text-voxel-muted min-w-0">
                    <span className="whitespace-nowrap">Chain: Base (8453) + Bitcoin OTS</span>
                    {anchorAddress ? (
                        <a
                            href={`https://basescan.org/address/${anchorAddress}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-voxel-ink hover:underline break-all"
                        >
                            EOA {anchorAddress}
                        </a>
                    ) : (
                        <span className="whitespace-nowrap">Genesis anchor pending deploy</span>
                    )}
                </div>
                <pre className="bg-voxel-canvas p-3 text-xs font-normal font-mono text-voxel-ink whitespace-pre-wrap break-words">
                    {`python3 verify_ledger.py --manifest ${sampleManifest} --ots ${sampleManifest}.ots --base-tx ${sampleTx} --anchor-address ${sampleAddress} --check-btc`}
                </pre>
            </div>

            {seals.length === 0 ? (
                <p className="text-xs font-normal text-voxel-muted">
                    No on-chain daily seals published yet.
                </p>
            ) : (
                <ul className="flex flex-col gap-4 min-w-0">
                    {seals.map((seal) => {
                        const status = otsStatusLabel(seal);
                        const relPath = manifestFilePath(seal);
                        return (
                            <li
                                key={seal.id}
                                className="voxel-trough flex flex-col gap-2 p-4 min-w-0"
                            >
                                <div className="flex flex-wrap items-baseline justify-between gap-2 min-w-0">
                                    <span className="text-sm font-bold font-mono text-voxel-ink whitespace-nowrap">
                                        {seal.seal_kind === 'genesis'
                                            ? 'GENESIS SNAPSHOT'
                                            : seal.session_date}
                                    </span>
                                    <span
                                        className={`text-sm font-bold font-mono whitespace-nowrap ${status.className}`}
                                    >
                                        {status.label}
                                    </span>
                                </div>
                                <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-xs font-normal font-mono text-voxel-muted min-w-0">
                                    <span className="whitespace-nowrap">
                                        {seal.trade_count} trades
                                    </span>
                                    <span className="whitespace-nowrap">
                                        {seal.attestation_count} receipts
                                    </span>
                                    <span className="whitespace-nowrap">
                                        {seal.portfolio_count} portfolios
                                    </span>
                                    <span className="break-all">
                                        root {seal.merkle_root.slice(0, 16)}…
                                    </span>
                                </div>
                                <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-xs font-normal font-mono min-w-0">
                                    {seal.base_tx_hash ? (
                                        <a
                                            href={`https://basescan.org/tx/${seal.base_tx_hash}`}
                                            target="_blank"
                                            rel="noopener noreferrer"
                                            className="text-accent hover:underline whitespace-nowrap"
                                        >
                                            Base tx #{seal.base_nonce ?? '?'} →
                                        </a>
                                    ) : null}
                                    <a
                                        href={`${GITHUB_RAW_LEDGER_URL}/${relPath}`}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        className="text-voxel-ink hover:underline whitespace-nowrap"
                                    >
                                        Manifest JSON
                                    </a>
                                    {seal.ots_proof_b64 ? (
                                        <a
                                            href={`data:application/octet-stream;base64,${seal.ots_proof_b64}`}
                                            download={`${seal.session_date}.json.ots`}
                                            className="text-voxel-ink hover:underline whitespace-nowrap"
                                        >
                                            Download .ots
                                        </a>
                                    ) : null}
                                </div>
                            </li>
                        );
                    })}
                </ul>
            )}
        </div>
    );
}
