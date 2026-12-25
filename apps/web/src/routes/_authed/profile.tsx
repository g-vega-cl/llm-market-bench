import { Button } from '@llm-market-bench/ui-design-system';
import { createFileRoute, Link } from '@tanstack/react-router';

export const Route = createFileRoute('/_authed/profile')({
    component: ProfileComponent,
});

function ProfileComponent() {
    const { user } = Route.useRouteContext();

    return (
        <main className="container mx-auto px-4 py-12 max-w-4xl">
            <div className="bg-surface border border-rule rounded p-8 shadow-sm flex flex-col gap-8">
                <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-6 pb-8 border-b border-rule">
                    <div className="flex flex-col gap-1">
                        <div className="flex items-center gap-3">
                            <h1 className="text-sm font-bold font-display uppercase tracking-wider text-ink">
                                User Profile
                            </h1>
                        </div>
                        <p className="text-muted text-xs font-normal">
                            Manage your account settings and preferences
                        </p>
                    </div>
                    <Link to="/logout">
                        <Button variant="outline" colorScheme="danger" size="sm">
                            Log out
                        </Button>
                    </Link>
                </div>

                <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,16rem),1fr))] gap-6 items-stretch">
                    <div className="p-5 rounded bg-stone border border-rule shadow-sm flex flex-col justify-between gap-2">
                        <h2 className="text-sm font-bold uppercase tracking-wider text-muted">
                            Email Address
                        </h2>
                        <p className="text-sm font-bold text-ink font-mono">{user?.email}</p>
                    </div>

                    <div className="p-5 rounded bg-stone border border-rule shadow-sm flex flex-col justify-between gap-2">
                        <h2 className="text-sm font-bold uppercase tracking-wider text-muted">
                            Account Status
                        </h2>
                        <p className="text-sm font-bold text-pine">Active &amp; Verified</p>
                    </div>
                </div>
            </div>
        </main>
    );
}
