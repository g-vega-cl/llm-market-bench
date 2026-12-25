import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { StrategyExplainer } from './StrategyExplainer';

describe('StrategyExplainer', () => {
    it('renders SMID Quality Compounder thesis and pillars', () => {
        render(<StrategyExplainer ownerId="sys-smid-quality-compounder" />);

        expect(screen.getByText('Small/Mid-Cap Quality Compounder Strategy')).toBeInTheDocument();
        expect(screen.getByText('Zero-Ceiling Invariant')).toBeInTheDocument();
        expect(screen.getByText(/Academic Thesis/i)).toBeInTheDocument();
        expect(screen.getByText(/The Zero-Ceiling Rule/i)).toBeInTheDocument();
        expect(screen.getByText(/Entry Screen/i)).toBeInTheDocument();
        expect(screen.getByText(/Strict Exit Discipline/i)).toBeInTheDocument();
    });

    it('renders details panel permanently without a collapse toggle or button', () => {
        render(<StrategyExplainer ownerId="sys-smid-quality-compounder" />);

        // Pillars are permanently visible
        expect(screen.getByText(/Asness et al/i)).toBeInTheDocument();

        // No collapse or expand button should exist
        expect(screen.queryByText(/Collapse/i)).not.toBeInTheDocument();
        expect(screen.queryByText(/Details/i)).not.toBeInTheDocument();
        expect(screen.queryByRole('button')).not.toBeInTheDocument();
    });

    it('renders sector long short explainer for sys-sector-ls-consensus', () => {
        render(<StrategyExplainer ownerId="sys-sector-ls-consensus" />);
        expect(screen.getByText('Weekly Sector Long/Short Consensus Strategy')).toBeInTheDocument();
        expect(screen.getByText(/Conflict Netting/i)).toBeInTheDocument();
    });

    it('renders daily stock pick explainer for every sys-picks- track', () => {
        for (const ownerId of [
            'sys-picks-consensus',
            'sys-picks-deepseek-flash',
            'sys-picks-MiniMax-M3.1-Flash',
            'sys-picks-gpt-6-luna',
        ]) {
            const { unmount } = render(<StrategyExplainer ownerId={ownerId} />);
            expect(screen.getByText('Daily 3 Up / 3 Down Stock Picks')).toBeInTheDocument();
            expect(screen.getByText(/Gross 100%, Net 0/i)).toBeInTheDocument();
            unmount();
        }
    });

    it('renders 30d sector long short explainer for sys-sector-ls-30d', () => {
        render(<StrategyExplainer ownerId="sys-sector-ls-30d" />);
        expect(screen.getByText('30-Day Sector Long/Short Consensus Strategy')).toBeInTheDocument();
        expect(screen.getByText(/Monthly Horizon/i)).toBeInTheDocument();
        expect(screen.getByText(/Conflict Cancellation/i)).toBeInTheDocument();
    });

    it('renders 90d sector long short explainer for sys-sector-ls-90d', () => {
        render(<StrategyExplainer ownerId="sys-sector-ls-90d" />);
        expect(screen.getByText('90-Day Sector Long/Short Consensus Strategy')).toBeInTheDocument();
        expect(screen.getByText(/Quarterly Horizon/i)).toBeInTheDocument();
        expect(screen.getByText(/Factor Neutral Netting/i)).toBeInTheDocument();
    });

    it('renders 20d uncorrelated sector momentum explainer', () => {
        render(<StrategyExplainer ownerId="sys-sector-uncorr-20d" />);
        expect(screen.getByText('20-Day Uncorrelated Sector Momentum')).toBeInTheDocument();
        expect(screen.getByText(/Uncorrelated Filter/i)).toBeInTheDocument();
    });

    it('renders 7d uncorrelated sector momentum explainer', () => {
        render(<StrategyExplainer ownerId="sys-sector-uncorr-7d" />);
        expect(screen.getByText('7-Day Uncorrelated Sector Momentum')).toBeInTheDocument();
        expect(screen.getByText(/Low-Beta Pairing/i)).toBeInTheDocument();
    });

    it('renders naive momentum explainer', () => {
        render(<StrategyExplainer ownerId="sys-sector-naive-momentum" />);
        expect(screen.getByText('20-Day Unconstrained Momentum')).toBeInTheDocument();
        expect(screen.getByText(/Control Benchmark/i)).toBeInTheDocument();
    });

    it('renders mean reversion explainer', () => {
        render(<StrategyExplainer ownerId="sys-sector-mean-reversion" />);
        expect(screen.getByText('7-Day Sector Mean Reversion')).toBeInTheDocument();
        expect(screen.getByText(/Oversold Rebound/i)).toBeInTheDocument();
    });

    it('renders daily SPY target exit explainer', () => {
        render(<StrategyExplainer ownerId="sys-daily-spy-deepseek-flash" />);
        expect(screen.getByText('Daily S&P 500 Intraday Trader')).toBeInTheDocument();
        expect(screen.getByText(/Profit Target Exit/i)).toBeInTheDocument();
    });

    it('renders daily SPY 3:50 close exit explainer', () => {
        render(<StrategyExplainer ownerId="sys-daily-spy-close-deepseek-flash" />);
        expect(screen.getByText('Daily S&P 500 Close Trader (3:50 PM Exit)')).toBeInTheDocument();
        expect(screen.getByText(/3:50 PM Close Exit/i)).toBeInTheDocument();
        expect(screen.getByText(/0.02% Liquid Friction/i)).toBeInTheDocument();
    });

    it('renders daily TLT bond close exit explainer', () => {
        render(<StrategyExplainer ownerId="sys-daily-tlt-close-gpt-6-luna" />);
        expect(
            screen.getByText('Daily 20+ Year Treasury Bond Trader (TLT Close Exit)'),
        ).toBeInTheDocument();
        expect(screen.getByText(/Duration Hold-to-Close/i)).toBeInTheDocument();
        expect(screen.getByText(/Fixed Income Duration/i)).toBeInTheDocument();
    });

    it('renders future forces explainer for sys-future-forces', () => {
        render(<StrategyExplainer ownerId="sys-future-forces" />);
        expect(
            screen.getByText('Multi-Horizon Thematic Forces & Forward Catalysts'),
        ).toBeInTheDocument();
        expect(screen.getByText('2 to 24 Months Horizon')).toBeInTheDocument();
        expect(screen.getByText(/7 Canonical Archetypes/i)).toBeInTheDocument();
        expect(screen.getByText(/Adversarial Luna Sentinel/i)).toBeInTheDocument();
        expect(screen.getByText(/Live Market Hours & Alpaca Attestation/i)).toBeInTheDocument();
    });

    it('renders PEAD drift explainer for sys-pead-drift', () => {
        render(<StrategyExplainer ownerId="sys-pead-drift" />);
        expect(
            screen.getByText('Post-Earnings Announcement Drift (PEAD) Strategy'),
        ).toBeInTheDocument();
        expect(screen.getByText('SUE + Jev System One')).toBeInTheDocument();
        expect(screen.getByText(/Academic Foundation/i)).toBeInTheDocument();
        expect(screen.getByText(/Jev System One Gatekeeper/i)).toBeInTheDocument();
        expect(screen.getByText(/30-Day Horizon & ATR Stop/i)).toBeInTheDocument();
    });

    it('renders Daily Options Max Pain explainer for sys-max-pain', () => {
        render(<StrategyExplainer ownerId="sys-max-pain" />);
        expect(screen.getByText('Daily Options Max Pain Pinning Strategy')).toBeInTheDocument();
        expect(screen.getByText('0DTE Pinning + Jev Gate')).toBeInTheDocument();
        expect(screen.getByText(/0DTE Quantitative Filter/i)).toBeInTheDocument();
        expect(screen.getByText(/0.01% Friction & 3:50 PM MOC/i)).toBeInTheDocument();
    });

    it('renders Contrarian Options Sentiment Fader explainer for sys-sentiment-fader', () => {
        render(<StrategyExplainer ownerId="sys-sentiment-fader" />);
        expect(screen.getByText('Contrarian Options Sentiment Fader Strategy')).toBeInTheDocument();
        expect(screen.getByText('Put/Call Ratio Exhaustion')).toBeInTheDocument();
        expect(screen.getByText(/Panic Entry Trigger/i)).toBeInTheDocument();
        expect(screen.getByText(/Euphoria Exit/i)).toBeInTheDocument();
    });

    it('renders explainers for the three mechanical allocation books', () => {
        const cases: Array<[string, string]> = [
            ['sys-trend-tsm', 'Cross-Asset Time-Series Momentum'],
            ['sys-sector-mom-volscaled', '12-1 Month Sector Momentum (Vol-Scaled)'],
            ['sys-factor-core', 'Passive Factor Core Control'],
        ];
        for (const [ownerId, heading] of cases) {
            const { unmount } = render(<StrategyExplainer ownerId={ownerId} />);
            expect(screen.getByText(heading)).toBeInTheDocument();
            unmount();
        }
    });

    it('returns null for non-system portfolio', () => {
        const { container } = render(<StrategyExplainer ownerId="deepseek-v3" />);
        expect(container.firstChild).toBeNull();
    });
});
