import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { FormattedGeneratedNewsletter } from '../api/fetch-generated-newsletters';
import { GeneratedNewslettersPage } from './GeneratedNewslettersPage';

vi.mock('@tanstack/react-router', () => ({
    // biome-ignore lint/suspicious/noExplicitAny: test mock
    Link: ({ children, to, params }: any) => (
        <a
            href={
                typeof to === 'string' && params?.ticker ? to.replace('$ticker', params.ticker) : to
            }
        >
            {children}
        </a>
    ),
}));

const mockNewsletters: FormattedGeneratedNewsletter[] = [
    {
        id: 'gn-1',
        title: 'Morning Market Pulse: Tech Surge & Fed Signals',
        summary: 'Tech stocks rally on AI hardware momentum while Fed signals rate stability.',
        content: 'Markets opened on a bullish footing today, propelled by massive momentum.',
        bullet_points: ['NVIDIA & AMD hit fresh highs', 'Fed signals rate stability'],
        session: 'open',
        read_time_minutes: 3,
        source_count: 3,
        formatted_time: '09:15 ET',
        created_at: '2026-08-06T09:15:00Z',
        formattedDate: 'August 6, 2026',
        displayTime: '09:15 ET',
    },
    {
        id: 'gn-2',
        title: 'Evening Market Close: Late Session Reversal',
        summary: 'Markets closed slightly lower following afternoon profit taking.',
        content: 'The afternoon session saw mild consolidation across broad indexes.',
        bullet_points: ['Profit taking in mega-cap tech', 'Yields remain flat'],
        session: 'close',
        read_time_minutes: 3,
        source_count: 4,
        formatted_time: '17:00 ET',
        created_at: '2026-08-06T17:00:00Z',
        formattedDate: 'August 6, 2026',
        displayTime: '17:00 ET',
    },
];

describe('GeneratedNewslettersPage', () => {
    it('renders heading and empty state when no newsletters are provided', () => {
        render(<GeneratedNewslettersPage initialNewsletters={[]} />);
        expect(screen.getByText('Daily Market Intelligence Briefings')).toBeInTheDocument();
        expect(screen.getByText('No generated newsletters available yet')).toBeInTheDocument();
    });

    it('renders newsletter title, executive summary, and formatted time', () => {
        render(<GeneratedNewslettersPage initialNewsletters={mockNewsletters} />);
        expect(screen.getByText('Daily Market Intelligence Briefings')).toBeInTheDocument();
        expect(
            screen.getAllByText('Morning Market Pulse: Tech Surge & Fed Signals')[0],
        ).toBeInTheDocument();
        expect(
            screen.getAllByText(
                'Tech stocks rally on AI hardware momentum while Fed signals rate stability.',
            )[0],
        ).toBeInTheDocument();
        expect(screen.getByText('Created at 09:15 ET')).toBeInTheDocument();
        expect(screen.getAllByText('3 min read')[0]).toBeInTheDocument();
    });

    it('renders bullet point key takeaways', () => {
        render(<GeneratedNewslettersPage initialNewsletters={mockNewsletters} />);
        expect(screen.getByText('NVIDIA & AMD hit fresh highs')).toBeInTheDocument();
        expect(screen.getByText('Fed signals rate stability')).toBeInTheDocument();
    });

    it('formats markdown syntax into HTML elements in the card body', () => {
        const markdownNewsletter: FormattedGeneratedNewsletter[] = [
            {
                ...mockNewsletters[0],
                content:
                    '### Section Heading\n\n**Bold Market Focus** text with a - Bullet point list item',
            },
        ];

        render(<GeneratedNewslettersPage initialNewsletters={markdownNewsletter} />);

        // Assert header is rendered as an h3 heading element
        const heading = screen.getByRole('heading', { level: 3, name: 'Section Heading' });
        expect(heading).toBeInTheDocument();

        // Assert bold text is rendered inside a strong element
        const boldText = screen.getByText('Bold Market Focus');
        expect(boldText.tagName).toBe('STRONG');
    });

    it('renders bold markdown in bullet point key takeaways and executive summary', () => {
        const markdownNewsletter: FormattedGeneratedNewsletter[] = [
            {
                ...mockNewsletters[0],
                summary: 'Executive summary with **Fed rate hike** focus.',
                bullet_points: ['🏭 **Manufacturing cracks**: US Production **-0.30% MoM** miss.'],
            },
        ];

        render(<GeneratedNewslettersPage initialNewsletters={markdownNewsletter} />);

        const boldTakeaway = screen.getByText('Manufacturing cracks');
        expect(boldTakeaway.tagName).toBe('STRONG');

        const boldMetric = screen.getByText('-0.30% MoM');
        expect(boldMetric.tagName).toBe('STRONG');

        expect(screen.queryByText(/\*\*Manufacturing cracks\*\*/)).not.toBeInTheDocument();

        const boldSummaries = screen.getAllByText('Fed rate hike');
        expect(boldSummaries.length).toBeGreaterThanOrEqual(1);
        for (const boldSummary of boldSummaries) {
            expect(boldSummary.tagName).toBe('STRONG');
        }
    });

    it('renders spotlighted company research dossiers when present', () => {
        const newsletterWithSpotlight: FormattedGeneratedNewsletter[] = [
            {
                ...mockNewsletters[0],
                spotlight_companies: [
                    {
                        id: 'rep-1',
                        ticker: 'NVDA',
                        company_name: 'NVIDIA Corporation',
                        sector: 'Semiconductors',
                        is_sector_etf: false,
                        entity_type: 'stock',
                        verdict: 'bullish',
                        conviction_score: 88,
                        risk_reward_score: 3.4,
                        target_horizon: '3-6 months',
                        spot_price_at_report: 189.2,
                        catalyst_context: 'AI data center GPU demand accelerating',
                        valuation_summary: 'Premium multiple supported by 60%+ net margins',
                    },
                ],
            },
        ];

        render(<GeneratedNewslettersPage initialNewsletters={newsletterWithSpotlight} />);

        expect(screen.getByText('Spotlighted Company & Sector Research')).toBeInTheDocument();
        expect(screen.getByText('NVDA')).toBeInTheDocument();
        expect(screen.getByText(/NVIDIA Corporation/)).toBeInTheDocument();
        expect(screen.getByText(/88% Conviction/)).toBeInTheDocument();
        expect(screen.getByText('AI data center GPU demand accelerating')).toBeInTheDocument();
        expect(screen.getByRole('link', { name: /View Full Dossier/i })).toBeInTheDocument();
    });

    it('strips decorative emojis from DB-generated newsletter content while keeping arrows', () => {
        const emojiNewsletter: FormattedGeneratedNewsletter[] = [
            {
                ...mockNewsletters[0],
                id: 'gn-emoji',
                title: '\u{1F3DB}\uFE0F Morning Pulse',
                summary: '\u{26A0}\uFE0F Yields 5.0% \u2192 curve steepened.',
                content: '\u{1F4C9} Bonds fell \u{26A1} sharply.',
                bullet_points: ['\u{1F504} Net short index'],
            },
        ];

        render(<GeneratedNewslettersPage initialNewsletters={emojiNewsletter} />);
        expect(screen.getAllByText('Morning Pulse')[0]).toBeInTheDocument();
        expect(screen.getAllByText('Yields 5.0% → curve steepened.')[0]).toBeInTheDocument();
        expect(screen.getByText('Bonds fell sharply.')).toBeInTheDocument();
        expect(screen.getByText('Net short index')).toBeInTheDocument();
    });
});
