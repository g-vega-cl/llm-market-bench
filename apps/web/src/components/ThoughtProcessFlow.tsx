import { Button } from '@llm-market-bench/ui-design-system';
import type React from 'react';
import { useState } from 'react';

interface Step {
    id: number;
    title: string;
    tag: string;
    description: string;
    details: React.ReactNode;
}

export function ThoughtProcessFlow() {
    const [activeStep, setActiveStep] = useState(0);

    const steps: Step[] = [
        {
            id: 0,
            title: 'Phase 1: Ingestion',
            tag: '01',
            description: 'The engine receives a raw newsletter and cleans it for processing.',
            details: (
                <div className="flex flex-col gap-4">
                    <div className="flex flex-col gap-1">
                        <span className="text-xs font-normal text-voxel-muted">
                            Raw Input (Gmail)
                        </span>
                        <div className="p-3 rounded-none bg-voxel-trough border border-voxel-bevel-hi text-xs font-normal font-mono text-voxel-muted overflow-x-auto">
                            {'<html>'}... Breaking: Tesla (TSLA) Q4 deliveries exceed all analyst
                            expectations. Elon Musk hints at new AI factory in Texas. [AD: Buy the
                            best mattresses here!] ...{'</html>'}
                        </div>
                    </div>
                    <div className="flex flex-col gap-1">
                        <span className="text-xs font-normal text-success">
                            Gemini De-advertised Output
                        </span>
                        <div className="p-3 rounded-none bg-voxel-trough border border-success/40 text-xs font-normal font-mono text-success">
                            Tesla (TSLA) Q4 deliveries exceeded expectations. High probability of
                            positive earnings impact.
                        </div>
                    </div>
                </div>
            ),
        },
        {
            id: 1,
            title: 'Phase 2: RAG Retrieval',
            tag: '02',
            description:
                'The engine queries pgvector for historical context using Gemini embeddings.',
            details: (
                <div className="flex flex-col gap-2">
                    <span className="text-xs font-normal text-info">
                        Top pgvector Matches (Similarity {'>'} 0.85)
                    </span>
                    <div className="p-3 rounded-none bg-voxel-trough border-l-2 border-info text-xs font-normal text-voxel-ink">
                        <span className="text-info font-bold">[MARKET EVENT]</span> Oct 2024: TSLA
                        Q3 earnings beat led to 12% price surge over 5 days.
                    </div>
                    <div className="p-3 rounded-none bg-voxel-trough border-l-2 border-info text-xs font-normal text-voxel-ink">
                        <span className="text-info font-bold">[LESSON LEARNED]</span> "Avoid TSLA
                        during trade war rhetoric even with delivery beats." (Manager Agent, Dec
                        2024)
                    </div>
                </div>
            ),
        },
        {
            id: 2,
            title: 'Phase 3: LLM Analysis',
            tag: '03',
            description: 'Claude analyzes the data and calls live market tools.',
            details: (
                <div className="flex flex-col gap-4">
                    <div className="flex flex-col gap-2">
                        <span className="text-xs font-normal text-accent">
                            Provider: Anthropic / Claude
                        </span>
                        <div className="p-3 rounded-none bg-voxel-trough border border-voxel-bevel-hi italic text-xs font-normal text-voxel-ink">
                            "The Q4 delivery beat is a strong catalyst. Based on historical context
                            from Oct 2024, I expect momentum. Calling tool to verify current
                            liquidity..."
                        </div>
                    </div>
                    <div className="flex items-center gap-3 p-2 rounded-none bg-voxel-trough border border-info/40 text-xs font-normal font-mono text-info">
                        <span className="w-2 h-2 shrink-0 rounded-none bg-info" />
                        <span>
                            get_stock_quote(ticker: "TSLA") →{' '}
                            <span className="font-bold">$248.50</span> (Mkt Cap: $789B)
                        </span>
                    </div>
                    <div className="p-2 px-3 rounded-none bg-voxel-trough text-success text-sm font-bold text-center border border-success/40">
                        SIGNAL: BUY | CONFIDENCE: 88%
                    </div>
                </div>
            ),
        },
        {
            id: 3,
            title: 'Phase 4: Skeptical Audit',
            tag: '04',
            description: "A skeptic audits the decision to ensure it's not a hallucination.",
            details: (
                <div className="flex flex-col gap-4">
                    <div className="flex flex-col gap-2">
                        <span className="text-xs font-normal text-warning">
                            Audit SOP: "Silver to our Gold"
                        </span>
                        <div className="p-3 rounded-none bg-voxel-trough border border-voxel-bevel-hi text-xs font-normal text-voxel-ink">
                            "Signal verified. However, volatility is high (IV: 45%). Checking
                            alternative sector plays to hedge risk..."
                        </div>
                    </div>
                    <div className="flex items-center gap-3 p-2 rounded-none bg-voxel-trough border border-warning/40 text-xs font-normal font-mono text-warning">
                        <span className="w-2 h-2 shrink-0 rounded-none bg-warning" />
                        <span>
                            get_sector_alternatives(ticker: "TSLA") →{' '}
                            <span className="font-bold">RIVN, LCID</span>
                        </span>
                    </div>
                    <div className="p-2 px-3 rounded-none bg-voxel-trough text-info text-sm font-bold text-center border border-info/40">
                        STATUS: APPROVED (ADJUSTED ALLOCATION: 5% → 3%)
                    </div>
                </div>
            ),
        },
        {
            id: 4,
            title: 'Phase 5: Trade Execution',
            tag: '05',
            description: 'The engine validates margin and commits the trade to the ledger.',
            details: (
                <div className="flex flex-col gap-4">
                    <div className="grid grid-cols-2 gap-2 text-xs font-normal font-mono uppercase">
                        <div className="p-2 bg-voxel-trough border border-voxel-bevel-hi rounded-none">
                            Reg T Check: <span className="text-success font-bold">Passed</span>
                        </div>
                        <div className="p-2 bg-voxel-trough border border-voxel-bevel-hi rounded-none">
                            Margin Check: <span className="text-success font-bold">Passed</span>
                        </div>
                    </div>
                    <div className="p-4 rounded-none bg-voxel-trough border border-success/40 flex flex-col gap-2">
                        <div className="flex flex-wrap justify-between items-center gap-2">
                            <span className="text-success text-sm font-bold">TRADE EXECUTED</span>
                            <span className="text-xs font-normal font-mono text-voxel-muted">
                                ID: tr_8a92f2
                            </span>
                        </div>
                        <div className="text-sm font-bold font-mono text-voxel-ink">BUY TSLA</div>
                        <div className="text-xs font-normal text-voxel-muted">
                            40 shares @ $248.50 | Total: $9,940.00
                        </div>
                        <div className="pt-3 border-t border-voxel-bevel-hi text-xs font-normal text-voxel-muted italic">
                            Attribution Locked: Decision reasoning linked to Trade ID.
                        </div>
                    </div>
                </div>
            ),
        },
    ];

    const current = steps[activeStep] ?? steps[0];

    return (
        <section className="py-8 px-6 rounded-none bg-voxel-surface border border-voxel-bevel-hi">
            <div className="max-w-4xl mx-auto flex flex-col gap-8">
                <div className="text-center flex flex-col gap-2">
                    <h2 className="text-sm font-bold uppercase tracking-wider text-voxel-ink">
                        Deep Dive: Follow a Single Thought
                    </h2>
                    <p className="text-voxel-muted text-xs font-normal">
                        Click through the data flow of a TSLA trade generated by Benchify.
                    </p>
                </div>

                <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,8rem),1fr))] gap-4 items-stretch">
                    {steps.map((step, idx) => (
                        <Button
                            key={step.id}
                            variant={activeStep === idx ? 'solid' : 'outline'}
                            colorScheme={activeStep === idx ? 'accent' : 'neutral'}
                            className="flex-col p-4 rounded-none"
                            onClick={() => setActiveStep(idx)}
                        >
                            <span className="text-xs font-normal font-mono">{step.tag}</span>
                            <span className="text-sm font-bold uppercase text-center">
                                Step {idx + 1}
                            </span>
                        </Button>
                    ))}
                </div>

                <div className="flex flex-wrap gap-6 items-start min-w-0">
                    <div className="flex-1 basis-56 min-w-0 flex flex-col gap-2">
                        <span className="text-accent font-mono text-sm font-bold uppercase">
                            {current.title}
                        </span>
                        <h3 className="text-sm font-bold text-voxel-ink leading-tight">
                            {current.description}
                        </h3>
                        <div className="flex flex-wrap gap-2 pt-2">
                            {steps.map((step, idx) => (
                                <div
                                    key={step.id}
                                    className={`w-1.5 h-1.5 rounded-none ${
                                        idx === activeStep ? 'bg-accent' : 'bg-voxel-bevel-hi'
                                    }`}
                                />
                            ))}
                        </div>
                    </div>
                    <div className="flex-[2] basis-80 min-w-0 p-6 rounded-none bg-voxel-trough border border-voxel-bevel-hi flex flex-col gap-4">
                        {current.details}
                    </div>
                </div>

                <div className="flex flex-wrap justify-between items-center gap-4 border-t border-voxel-bevel-hi pt-6">
                    <Button
                        variant="outline"
                        colorScheme="neutral"
                        className="px-6 py-2 text-sm font-bold"
                        disabled={activeStep === 0}
                        onClick={() => setActiveStep((prev) => Math.max(0, prev - 1))}
                    >
                        ← Prev
                    </Button>
                    <div className="flex gap-1.5">
                        {steps.map((step, idx) => (
                            <div
                                key={step.id}
                                className={`h-2 transition-all duration-200 rounded-none ${
                                    activeStep === idx ? 'bg-accent w-6' : 'bg-voxel-bevel-hi w-2'
                                }`}
                            />
                        ))}
                    </div>
                    <Button
                        variant="solid"
                        colorScheme="accent"
                        className="px-6 py-2 text-sm font-bold"
                        disabled={activeStep === steps.length - 1}
                        onClick={() =>
                            setActiveStep((prev) => Math.min(steps.length - 1, prev + 1))
                        }
                    >
                        Next →
                    </Button>
                </div>
            </div>
        </section>
    );
}
