import { createFileRoute, redirect } from '@tanstack/react-router';

export function redirectLeaderboardIndex() {
    throw redirect({ to: '/', statusCode: 301 });
}

export const Route = createFileRoute('/leaderboard/')({
    beforeLoad: () => {
        redirectLeaderboardIndex();
    },
});
