import { createFileRoute, redirect } from '@tanstack/react-router';

/**
 * The portfolios index merged into the leaderboard: it was a card grid over the
 * same population, with no rank, no curve and no SEO head of its own.
 * `/portfolios/$portfolioId` (holdings, trades, cash) is untouched.
 */
export function redirectPortfoliosIndex() {
    throw redirect({ to: '/leaderboard', statusCode: 301 });
}

export const Route = createFileRoute('/portfolios/')({
    beforeLoad: () => {
        redirectPortfoliosIndex();
    },
});
