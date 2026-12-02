import { Badge, Card } from '@llm-market-bench/ui-design-system';
import type * as React from 'react';

interface StrategyExplainerProps {
    ownerId: string;
}

interface ExplainerConfig {
    emoji: string;
    title: string;
    badgeText: string;
    badgeColorScheme: 'success' | 'info' | 'warning' | 'accent';
    subtitle: string;
    borderColor: string;
    bgColor: string;
    gridColsClass?: string;
    pillars: Array<{
        title: string;
        description: React.ReactNode;
    }>;
}

const STRATEGY_CONFIGS: Record<string, ExplainerConfig> = {
    'sys-future-forces': {
        emoji: '🔮',
        title: 'Multi-Horizon Thematic Forces & Forward Catalysts',
        badgeText: '2 to 24 Months Horizon',
        badgeColorScheme: 'accent',
        subtitle:
            'Autonomous thematic portfolio exploiting unpriced forces across geopolitics, government agendas, AI attack surfaces, and sleeper moats.',
        borderColor: 'border-purple-500/20',
        bgColor: 'bg-purple-950/10',
        gridColsClass: 'grid-cols-1 md:grid-cols-2 lg:grid-cols-4',
        pillars: [
            {
                title: '🌐 7 Canonical Archetypes',
                description:
                    'Captures geopolitical chokepoints (Hormuz/Iran oil), government priorities (DoD/Replicator defense mass), sleeping giants (Google valuation reconnection), AI attack surface toll roads (CRWD/NET), and mega-events (2026 World Cup).',
            },
            {
                title: '⏳ 2 to 24 Month Floor',
                description:
                    'Minimum 60-day horizon filters out intraday/weekly headline chop, giving corporate earnings cycles, statutory appropriations, and real-world supply bottlenecks time to reflect in fundamentals.',
            },
            {
                title: '🛑 Adversarial Luna Sentinel',
                description:
                    'Daily headline monitoring powered by OpenAI Luna (gpt-6-luna) with thinking. If explicit thesis invalidation criteria are satisfied, positions are flagged for immediate liquidation.',
            },
            {
                title: '⚡ Live Market Hours & Alpaca Attestation',
                description:
                    'No out-of-market fills and no reconstructed trades. Every ledger trade carries an Alpaca paper order id — one share per trade, so the size stays in our ledger and the venue attests that the order was really sent; a short is a sell order at the venue. A missed leg is retried live at market, never backfilled.',
            },
        ],
    },
    'sys-smid-quality-compounder': {
        emoji: '🌱',
        title: 'Small/Mid-Cap Quality Compounder Strategy',
        badgeText: 'Zero-Ceiling Invariant',
        badgeColorScheme: 'success',
        subtitle:
            'Overcoming the Russell 2000 reconstitution bleed via quality filtering and multi-bagger retention.',
        borderColor: 'border-emerald-500/20',
        bgColor: 'bg-emerald-950/10',
        gridColsClass: 'grid-cols-1 md:grid-cols-2 lg:grid-cols-4',
        pillars: [
            {
                title: '📚 Academic Thesis',
                description: (
                    <>
                        Grounded in Asness et al. (2018){' '}
                        <em>"Size Matters, If You Control Your Junk"</em> and Chen, Noronha, &
                        Singal (2006). Eliminates the ~1.8% annual Russell reconstitution
                        front-running loss and weeds out unprofitable zombies.
                    </>
                ),
            },
            {
                title: '🎯 Entry Screen ($1B–$10B)',
                description:
                    'S&P 600 rule: 4 quarters positive GAAP Net Income + positive Free Cash Flow + ROIC > 10% + top quintile 12-month relative momentum. Target portfolio of 25 to 30 concentrated compounders.',
            },
            {
                title: '🚀 The Zero-Ceiling Rule',
                description: (
                    <>
                        When a holding grows into a large cap ($20B, $50B, $100B+), it is{' '}
                        <strong>never sold for size reasons</strong>. Bessembinder (2018) showed
                        that 4% of stocks generate all net market wealth; multi-baggers ride
                        indefinitely.
                    </>
                ),
            },
            {
                title: '🛑 Strict Exit Discipline',
                description:
                    'Positions are only liquidated if fundamentals break: trailing 12-month net income turns negative, 2 consecutive quarters of negative cash flow, or debt leverage spikes. Rebalances quarterly following SEC 10-Q deadlines.',
            },
        ],
    },
    'sys-frontier-tech': {
        emoji: '⚛️',
        title: 'Frontier Tech Supercycle Strategy',
        badgeText: '5-Point Rubric & Power-Law',
        badgeColorScheme: 'accent',
        subtitle:
            'Identifying pre-explosion technological gestations and accumulating small-cap pure plays before mainstream market mania.',
        borderColor: 'border-violet-500/20',
        bgColor: 'bg-violet-950/10',
        gridColsClass: 'grid-cols-1 md:grid-cols-2 lg:grid-cols-4',
        pillars: [
            {
                title: '🔬 5-Point Supercycle Rubric',
                description:
                    'Qualifies themes satisfying >= 3 of 5 criteria: cost deflation/scaling law, pure-play enabler bottleneck, talent migration, regulatory catalyst, and early pilot contracts.',
            },
            {
                title: '🛡️ Small-Cap Guardrails',
                description:
                    'Major US exchanges only (NASDAQ, NYSE, AMEX), minimum $100M market cap, and $1M daily trading volume to weed out illiquid penny stocks.',
            },
            {
                title: '🛑 Anti-Overpaying & Runway',
                description:
                    'Requires at least 18 months of cash runway (cash / burn) and strictly rejects stocks trading > 150% of their 200-day moving average to avoid buying the top of retail hype.',
            },
            {
                title: '🚀 Venture Power-Law Sizing',
                description:
                    'Allocates 2% to 4% stakes per stock across 5-8 themes. Zero tight stop-losses; holds through multi-year volatility, exiting only on fundamental thesis death.',
            },
        ],
    },
    'sys-pead-drift': {
        emoji: '📊',
        title: 'Post-Earnings Announcement Drift (PEAD) Strategy',
        badgeText: 'SUE + Jev System One',
        badgeColorScheme: 'info',
        subtitle:
            'Capturing structural 15 to 45 day institutional drift following top-decile earnings surprises.',
        borderColor: 'border-cyan-500/20',
        bgColor: 'bg-cyan-950/10',
        gridColsClass: 'grid-cols-1 md:grid-cols-2 lg:grid-cols-4',
        pillars: [
            {
                title: '📚 Academic Foundation',
                description:
                    'First documented by Ball & Brown (1968) and Bernard & Thomas (1989). Exploits the multi-week institutional accumulation window post-earnings driven by TWAP/VWAP block execution frictions.',
            },
            {
                title: '🎯 Quantitative Pre-Filter',
                description:
                    'Screened daily across S&P 500 constituents: Standardized Unexpected Earnings (SUE >= +2.0), positive revenue growth surprise, Sloan accrual quality ratio <= 0.10, and 20-day pre-earnings run-up < 25%.',
            },
            {
                title: '🧠 Jev System One Gatekeeper',
                description:
                    'TypeSafe Jev evaluates candidate surprise metrics, margin deltas, and qualitative guidance on the OpenRouter Decisions API, requiring P(QUALIFIED) >= 70% to eliminate guidance traps.',
            },
            {
                title: '⏱️ 30-Day Horizon & ATR Stop',
                description:
                    'Target 10 to 15 equal-weighted positions held for 30 trading days (the core drift sweet spot). Managed with a 5% trailing ATR stop and mandatory exit before the subsequent quarter earnings print.',
            },
        ],
    },
    'sys-max-pain': {
        emoji: '🎯',
        title: 'Daily Options Max Pain Pinning Strategy',
        badgeText: '0DTE Pinning + Jev Gate',
        badgeColorScheme: 'warning',
        subtitle:
            'Exploiting daily options dealer gamma hedging on SPY and QQQ into 4:00 PM expiration.',
        borderColor: 'border-amber-500/20',
        bgColor: 'bg-amber-950/10',
        gridColsClass: 'grid-cols-1 md:grid-cols-2 lg:grid-cols-4',
        pillars: [
            {
                title: '📚 Academic Foundation',
                description:
                    'Documented by Ni, Pearson & Poteshman (2005) in the Journal of Financial Economics. Dealer dynamic delta and gamma hedging clusters market prices at the minimum payout strike price.',
            },
            {
                title: '🎯 0DTE Quantitative Filter',
                description:
                    "Screened across liquid index ETFs: spot price trading at a 0.25% to 2.50% discount below today's 0DTE Max Pain strike with high open interest concentration.",
            },
            {
                title: '🧠 Jev System One Gatekeeper',
                description:
                    'TypeSafe Jev evaluates dealer gamma pinning dynamics on the OpenRouter Decisions API, requiring P(QUALIFIED) >= 70% to eliminate runaway macro catalyst risk.',
            },
            {
                title: '⏱️ 0.01% Friction & 3:50 PM MOC',
                description:
                    'Exits when price touches the Max Pain strike (within 0.05%) or liquidates systematically at 3:50 PM MOC before close. Ultra-tight 1 bps slippage, zero overnight holding.',
            },
        ],
    },
    'sys-sentiment-fader': {
        emoji: '🌊',
        title: 'Contrarian Options Sentiment Fader Strategy',
        badgeText: 'Put/Call Ratio Exhaustion',
        badgeColorScheme: 'warning',
        subtitle:
            'Fading retail crowd options volume panics on SPY and QQQ to capture oversold mean-reversion bounces.',
        borderColor: 'border-amber-500/20',
        bgColor: 'bg-amber-950/10',
        gridColsClass: 'grid-cols-1 md:grid-cols-2 lg:grid-cols-4',
        pillars: [
            {
                title: '📚 Academic Principle',
                description:
                    'Retail options flow exhibits negative expected value due to aggressive buying at the ask and IV inflation (Barber & Odean). Extreme Put/Call volume spikes serve as reliable contrarian exhaustion signals.',
            },
            {
                title: '🎯 Panic Entry Trigger (P/C ≥ 1.30)',
                description:
                    'When intraday Put/Call volume ratio on SPY or QQQ spikes into the 95th percentile (≥ 1.30), panic hedging is exhausted, triggering an equal-weighted oversold bounce buy.',
            },
            {
                title: '🛑 Euphoria Exit (P/C ≤ 0.60)',
                description:
                    'When options sentiment flips into extreme call complacency (Put/Call ≤ 0.60), long positions are systematically closed to lock in mean-reversion profits.',
            },
            {
                title: '⏱️ Risk Controls & 1.5% Stop Loss',
                description:
                    'Strict 1.5% adverse stop loss from entry protects against macro trend breakdowns. Positions are liquidated after a maximum 3-day holding horizon with 1 bps execution friction.',
            },
        ],
    },
    'sys-sector-ls-consensus': {
        emoji: '⚖️',
        title: 'Weekly Sector Long/Short Consensus Strategy',
        badgeText: 'Market Neutral Tilt',
        badgeColorScheme: 'info',
        subtitle:
            'Mechanical sector rotation allocating 50% long to predicted best sectors and 50% short to predicted worst sectors.',
        borderColor: 'border-blue-500/20',
        bgColor: 'bg-blue-950/10',
        pillars: [
            {
                title: '📊 Consensus Signal',
                description:
                    'Aggregates weekly predictions from multi-model sector arenas across major US sector ETFs (XLE, XLF, XLK, XLI, XLP, XLY, XLU, XLV, XLB, XLC, XBI, XOP).',
            },
            {
                title: '⚔️ Conflict Netting',
                description:
                    'If any ETF appears simultaneously in both the predicted best and predicted worst sets across different models, it is netted out and dropped from both sides.',
            },
            {
                title: '⏱️ Disciplined Cadence',
                description:
                    'Positions are entered at Monday 9:30 AM ET open with 5 bps slippage and closed at Friday 4:00 PM ET close, with zero weekend overnight risk.',
            },
        ],
    },
    'sys-sector-ls-30d': {
        emoji: '📅',
        title: '30-Day Sector Long/Short Consensus Strategy',
        badgeText: 'Monthly Horizon',
        badgeColorScheme: 'info',
        subtitle:
            'Systematic multi-week sector allocation holding 50% long in consensus 30d top sectors and 50% short in 30d worst sectors.',
        borderColor: 'border-cyan-500/20',
        bgColor: 'bg-cyan-950/10',
        pillars: [
            {
                title: '📊 30-Day Multi-Model Consensus',
                description:
                    'Synthesizes 30-day forward sector ETF projections across DeepSeek, MiniMax, Gemini, and GPT inference arenas.',
            },
            {
                title: '⚔️ Conflict Cancellation',
                description:
                    'Tickers predicted simultaneously as both top and bottom performers across models are neutralized to avoid contradictory exposure.',
            },
            {
                title: '⏱️ Discrete 30-Day Holding',
                description:
                    'Positions are held across the full 30-day forecast window, capturing medium-term macroeconomic shifts and momentum drift.',
            },
        ],
    },
    'sys-sector-ls-90d': {
        emoji: '🏛️',
        title: '90-Day Sector Long/Short Consensus Strategy',
        badgeText: 'Quarterly Horizon',
        badgeColorScheme: 'accent',
        subtitle:
            'Quarterly macroeconomic sector dispersion strategy holding 50% long and 50% short across 90-day multi-model consensus predictions.',
        borderColor: 'border-indigo-500/20',
        bgColor: 'bg-indigo-950/10',
        pillars: [
            {
                title: '📈 Quarterly Macro Consensus',
                description:
                    'Aggregates 90-day forward outlooks from multi-model sector predictors, identifying structural quarterly sector rotations.',
            },
            {
                title: '⚔️ Factor Neutral Netting',
                description:
                    'Eliminates cross-model disagreements by dropping disputed sectors from both long and short buckets.',
            },
            {
                title: '⏱️ 90-Day Holding Horizon',
                description:
                    'Holds positions across the complete 90-day cycle to isolate multi-month earnings and monetary policy dispersion.',
            },
        ],
    },
    'sys-sector-uncorr-20d': {
        emoji: '🛡️',
        title: '20-Day Uncorrelated Sector Momentum',
        badgeText: 'Low-Beta Barbell',
        badgeColorScheme: 'success',
        subtitle:
            'Systematic weekly rotation selecting the top-performing pair of US sector ETFs with rolling 90-day correlation |ρ| < 0.30 and trailing 20-day returns.',
        borderColor: 'border-emerald-500/20',
        bgColor: 'bg-emerald-950/10',
        pillars: [
            {
                title: '🛡️ Uncorrelated Filter',
                description:
                    'Requires pairwise Pearson correlation |ρ| < 0.30 over 90 days, eliminating single-factor concentration and significantly dampening max drawdowns.',
            },
            {
                title: '📈 20-Day Momentum',
                description:
                    'Evaluates trailing 20-day (~1 month) returns to filter out 1-week whipsaws and ride persistent institutional sector rotations.',
            },
            {
                title: '⚖️ 50/50 Execution',
                description:
                    'Rebalances 50% capital into each ETF at Monday open and liquidates at Friday close with 5 bps execution friction.',
            },
        ],
    },
    'sys-sector-uncorr-7d': {
        emoji: '⚡',
        title: '7-Day Uncorrelated Sector Momentum',
        badgeText: 'Rapid Rotation',
        badgeColorScheme: 'info',
        subtitle:
            'Weekly rebalance selecting the top uncorrelated sector ETF pair (|ρ| < 0.30) based on trailing 7-day returns.',
        borderColor: 'border-teal-500/20',
        bgColor: 'bg-teal-950/10',
        pillars: [
            {
                title: '⚡ Weekly Pulse',
                description:
                    'Directly tracks the Sunday correlation matrix snapshot and the Uncorrelated Pairs with Positive Momentum screener.',
            },
            {
                title: '🛡️ Low-Beta Pairing',
                description:
                    'Constrains assets to |ρ| < 0.30, forcing the portfolio to pick independent rallies rather than concentrated factor bets.',
            },
            {
                title: '⚖️ 50/50 Allocation',
                description:
                    'Equal capital split between both ETFs entered at Monday open and liquidated at Friday close.',
            },
        ],
    },
    'sys-sector-naive-momentum': {
        emoji: '🚀',
        title: '20-Day Unconstrained Momentum',
        badgeText: 'Control Benchmark',
        badgeColorScheme: 'accent',
        subtitle:
            'Benchmark control holding the top 2 highest-returning sectors over the past 20 days regardless of pairwise correlation.',
        borderColor: 'border-purple-500/20',
        bgColor: 'bg-purple-950/10',
        pillars: [
            {
                title: '🚀 Maximum Beta Momentum',
                description:
                    'Selects top 2 winners unconstrained by correlation, allowing concentration in surging high-beta clusters (e.g. XLK + SMH).',
            },
            {
                title: '🔬 Scientific Control',
                description:
                    'Provides a direct baseline to quantify the exact risk-adjusted alpha provided by correlation filters versus raw momentum.',
            },
            {
                title: '⚖️ 50/50 Weekly Split',
                description:
                    'Equal weight across both top winners, rebalanced weekly with 5 bps friction.',
            },
        ],
    },
    'sys-sector-mean-reversion': {
        emoji: '🔄',
        title: '7-Day Sector Mean Reversion',
        badgeText: 'Contrarian Bounce',
        badgeColorScheme: 'warning',
        subtitle:
            'Systematic contrarian strategy buying the bottom 2 worst-performing sector ETFs of the prior week to capture oversold mean-reversion bounces.',
        borderColor: 'border-amber-500/20',
        bgColor: 'bg-amber-950/10',
        pillars: [
            {
                title: '🔄 Oversold Rebound',
                description:
                    'Exploits the short-term 1-week overreaction anomaly where heavily dumped sectors consistently bounce the following week.',
            },
            {
                title: '📉 Bottom 2 Selection',
                description:
                    'Systematically selects the 2 sector ETFs with the lowest trailing 7-day returns across the US sector universe.',
            },
            {
                title: '⚖️ 50/50 Weekly Holding',
                description: 'Equal weight entered at Monday open and liquidated at Friday close.',
            },
        ],
    },
};

const DAILY_SPY_CONFIG: ExplainerConfig = {
    emoji: '⚡',
    title: 'Daily S&P 500 Intraday Trader',
    badgeText: 'Intraday 100% Equity',
    badgeColorScheme: 'warning',
    subtitle:
        'Systematic day trading on SPY executing at 9:30 AM ET open with profit target limit orders and 3:30 PM time exits.',
    borderColor: 'border-amber-500/20',
    bgColor: 'bg-amber-950/10',
    pillars: [
        {
            title: '🎯 Profit Target Exit',
            description:
                'If intraday high/low touches the expected return percentage during regular trading hours, position closes immediately at the profit target price.',
        },
        {
            title: '⏱️ Time Exit Fallback',
            description:
                'If profit target is not reached during regular trading hours, position closes systematically at 3:30 PM ET price to avoid overnight gap risk.',
        },
        {
            title: '⛽ Zero Leverage / Slippage',
            description:
                'Allocates 100% available cash per session with 5 bps slippage modeling on both entry and exit legs.',
        },
    ],
};

const DAILY_SPY_CLOSE_CONFIG: ExplainerConfig = {
    emoji: '🕒',
    title: 'Daily S&P 500 Close Trader (3:50 PM Exit)',
    badgeText: 'Hold-to-Close 100% Equity',
    badgeColorScheme: 'warning',
    subtitle:
        'Systematic day trading on SPY executing at 9:30 AM ET open and holding until 3:50 PM ET close without intraday profit target exits.',
    borderColor: 'border-amber-500/20',
    bgColor: 'bg-amber-950/10',
    pillars: [
        {
            title: '⏱️ 3:50 PM Close Exit',
            description:
                'Position is held until 3:50 PM session close, avoiding premature intraday profit taking and capturing full-session trend continuation.',
        },
        {
            title: '📈 Full-Session Capture',
            description:
                'Disregards intraday price target touchpoints, riding entire morning and afternoon market trends to the closing bell.',
        },
        {
            title: '⛽ 0.02% Liquid Friction',
            description:
                'Allocates 100% available cash per session with ultra-tight 0.02% (2 bps) slippage reflecting SPY deep market liquidity.',
        },
    ],
};

const DAILY_PICKS_CONFIG: ExplainerConfig = {
    emoji: '🎯',
    title: 'Daily 3 Up / 3 Down Stock Picks',
    badgeText: 'Model Baskets · Long/Short',
    badgeColorScheme: 'accent',
    subtitle:
        'One mechanical long/short portfolio per Daily Stock Picker track — DeepSeek Flash, MiniMax M3.1 Flash, GPT-6 Luna and the RRF consensus basket.',
    borderColor: 'border-emerald-500/20',
    bgColor: 'bg-emerald-950/10',
    pillars: [
        {
            title: '🎯 Six-Leg Basket',
            description:
                'Each session the arena emits exactly 3 UP and 3 DOWN picks; the portfolio buys the three longs and shorts the three predicted losers at the official RTH open print.',
        },
        {
            title: '⚖️ Gross 100%, Net 0',
            description:
                '50% of equity is allocated long and 50% short with equal weight per leg (16.67% notional each), keeping the book market-neutral and free of leverage.',
        },
        {
            title: '⏱️ Close-Print Exit',
            description:
                'Legs are liquidated at the official closing print with 5 bps slippage per side, so portfolio PnL and the arena attributed L/S spread alpha share one price basis.',
        },
    ],
};

const DAILY_TLT_CLOSE_CONFIG: ExplainerConfig = {
    emoji: '🏛️',
    title: 'Daily 20+ Year Treasury Bond Trader (TLT Close Exit)',
    badgeText: 'Duration Hold-to-Close',
    badgeColorScheme: 'info',
    subtitle:
        'Systematic duration day trading on TLT entering at 9:30 AM ET open and liquidating at 3:50 PM ET close based on tool-first macro predictions.',
    borderColor: 'border-blue-500/20',
    bgColor: 'bg-blue-950/10',
    pillars: [
        {
            title: '⏱️ 3:50 PM Close Exit',
            description:
                'Position is entered at the 9:30 AM open and held until 3:50 PM session close, capturing daily yield curve repricing and macro print drift.',
        },
        {
            title: '📊 Fixed Income Duration',
            description:
                'Trades 20+ Year Treasury paper (~17y duration) systematically across Long (UP on rate drop) and Short (DOWN on rate spike) signals.',
        },
        {
            title: '⛽ 0.02% Liquid Friction',
            description:
                'Allocates 100% available portfolio cash with tight 0.02% (2 bps) slippage reflecting institutional-grade TLT liquidity.',
        },
    ],
};

function ExplainerCard({ config }: { config: ExplainerConfig }) {
    return (
        <Card
            variant="default"
            padding="md"
            className={`border rounded-none shadow-sm ${config.borderColor}`}
        >
            <div className="flex items-center gap-2.5">
                <span className="text-lg">{config.emoji}</span>
                <div>
                    <h3 className="text-sm font-bold text-voxel-ink flex items-center gap-2">
                        {config.title}
                        <Badge variant="soft" size="xs" colorScheme={config.badgeColorScheme}>
                            {config.badgeText}
                        </Badge>
                    </h3>
                    <p className="text-xs font-normal text-voxel-muted">{config.subtitle}</p>
                </div>
            </div>

            <div
                className={`pt-4 border-t border-voxel-bevel-hi grid ${
                    config.gridColsClass ?? 'grid-cols-1 md:grid-cols-3'
                } gap-4 text-xs font-normal`}
            >
                {config.pillars.map((p) => (
                    <div
                        key={p.title}
                        className="flex flex-col gap-1.5 p-3 rounded-none bg-voxel-trough"
                    >
                        <span className="font-bold text-voxel-ink flex items-center gap-1.5">
                            {p.title}
                        </span>
                        <div className="text-voxel-muted leading-relaxed">{p.description}</div>
                    </div>
                ))}
            </div>
        </Card>
    );
}

export function StrategyExplainer({ ownerId }: StrategyExplainerProps) {
    const config =
        STRATEGY_CONFIGS[ownerId] ??
        (ownerId.startsWith('sys-daily-tlt-close-')
            ? DAILY_TLT_CLOSE_CONFIG
            : ownerId.startsWith('sys-picks-')
              ? DAILY_PICKS_CONFIG
              : ownerId.startsWith('sys-daily-spy-close-')
                ? DAILY_SPY_CLOSE_CONFIG
                : ownerId.startsWith('sys-daily-spy-')
                  ? DAILY_SPY_CONFIG
                  : null);

    if (!config) {
        return null;
    }

    return <ExplainerCard config={config} />;
}
