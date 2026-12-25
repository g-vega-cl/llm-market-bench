import {
    Badge,
    Button,
    Card,
    EmptyState,
    Input,
    PageLayout,
    SectionHeading,
} from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import { useMemo, useState } from 'react';
import type { CompanySummaryItem } from '../api/fetch-companies';

interface CompaniesPageProps {
    initialCompanies: CompanySummaryItem[];
}

export function CompaniesPage({ initialCompanies }: CompaniesPageProps) {
    const [searchQuery, setSearchQuery] = useState('');
    const [verdictFilter, setVerdictFilter] = useState<'all' | 'bullish' | 'neutral' | 'bearish'>(
        'all',
    );

    const filteredCompanies = useMemo(() => {
        return initialCompanies.filter((company) => {
            const matchesQuery =
                !searchQuery ||
                company.ticker.toLowerCase().includes(searchQuery.toLowerCase()) ||
                company.company_name.toLowerCase().includes(searchQuery.toLowerCase()) ||
                company.sector?.toLowerCase().includes(searchQuery.toLowerCase());

            const matchesVerdict =
                verdictFilter === 'all' || company.latest_verdict === verdictFilter;

            return matchesQuery && matchesVerdict;
        });
    }, [initialCompanies, searchQuery, verdictFilter]);

    return (
        <PageLayout maxWidth="xl">
            <div className="flex flex-col gap-6">
                {/* Header */}
                <div className="flex flex-col gap-2 border-b border-rule pb-6">
                    <div className="flex items-center gap-2">
                        <Link
                            to="/generated-newsletters"
                            className="text-xs font-normal text-info hover:underline inline-flex items-center gap-1"
                        >
                            ← Back to Daily Newsletters
                        </Link>
                    </div>
                    <SectionHeading>Company Intelligence & Research Dossiers</SectionHeading>
                    <p className="text-xs font-normal text-muted max-w-2xl">
                        Deep-dive institutional research evaluating stocks and sectors spotlighted
                        in Benchify's daily briefings. Every dossier includes valuation, Warren
                        Buffett economic moat audits, options volatility, and falsification rules.
                    </p>
                </div>

                {/* Filters & Search Controls */}
                <div className="flex flex-wrap items-center justify-between gap-4">
                    <div className="flex-1 basis-72 min-w-0">
                        <Input
                            placeholder="Search by ticker, name, or sector (e.g. NVDA, SMH)..."
                            value={searchQuery}
                            onChange={(e) => setSearchQuery(e.target.value)}
                        />
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                        {(['all', 'bullish', 'neutral', 'bearish'] as const).map((filter) => (
                            <Button
                                key={filter}
                                type="button"
                                size="sm"
                                variant={verdictFilter === filter ? 'solid' : 'outline'}
                                colorScheme={verdictFilter === filter ? 'accent' : 'neutral'}
                                onClick={() => setVerdictFilter(filter)}
                                className="uppercase"
                            >
                                {filter}
                            </Button>
                        ))}
                    </div>
                </div>

                {/* Grid of Company Cards */}
                {filteredCompanies.length === 0 ? (
                    <EmptyState
                        title="No companies found"
                        subtitle={
                            searchQuery
                                ? `No research dossier matching "${searchQuery}". You can look up any ticker directly.`
                                : 'No company research reports generated yet. Briefing mentions will populate here automatically.'
                        }
                    />
                ) : (
                    <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-4">
                        {filteredCompanies.map((c) => {
                            const isBull = c.latest_verdict === 'bullish';
                            const isBear = c.latest_verdict === 'bearish';
                            const verdictColor = isBull
                                ? 'bg-pine-tint text-pine border-pine/30'
                                : isBear
                                  ? 'bg-terracotta-tint text-terracotta border-terracotta/30'
                                  : 'bg-amber-tint text-amber border-amber/30';

                            return (
                                <Link
                                    key={c.ticker}
                                    to="/companies/$ticker"
                                    params={{ ticker: c.ticker }}
                                    className="group block"
                                >
                                    <Card
                                        variant="default"
                                        className="h-full flex flex-col justify-between p-4 transition-transform group-hover:-translate-y-0.5 border border-rule group-hover:border-info/40"
                                    >
                                        <div className="flex flex-col gap-3">
                                            {/* Ticker & Verdict Row */}
                                            <div className="flex items-center justify-between gap-2">
                                                <div className="flex items-center gap-2 min-w-0">
                                                    <span className="text-sm font-bold text-ink group-hover:text-info transition-colors">
                                                        {c.ticker}
                                                    </span>
                                                    {c.is_sector_etf && (
                                                        <Badge variant="soft" size="sm">
                                                            ETF
                                                        </Badge>
                                                    )}
                                                </div>
                                                <span
                                                    className={`px-2 py-0.5 text-sm font-bold uppercase border rounded ${verdictColor}`}
                                                >
                                                    {c.latest_verdict} {c.latest_conviction}%
                                                </span>
                                            </div>

                                            {/* Company Name */}
                                            <p className="text-sm font-bold text-ink truncate">
                                                {c.company_name}
                                            </p>

                                            {/* Sector & Stats */}
                                            {c.sector && (
                                                <p className="text-sm font-normal text-muted truncate">
                                                    Sector: {c.sector}
                                                </p>
                                            )}
                                        </div>

                                        {/* Bottom Meta Row */}
                                        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-rule pt-3 text-sm font-normal text-muted">
                                            <span>
                                                {c.spot_price_at_report !== null
                                                    ? `$${c.spot_price_at_report.toFixed(2)}`
                                                    : 'Price N/A'}
                                            </span>
                                            <span>
                                                {c.mention_count > 1
                                                    ? `${c.mention_count} briefings`
                                                    : c.formatted_date}
                                            </span>
                                        </div>
                                    </Card>
                                </Link>
                            );
                        })}
                    </div>
                )}
            </div>
        </PageLayout>
    );
}
