import { Link } from '@tanstack/react-router';
import { FinancialDisclaimer } from './FinancialDisclaimer';

export function SiteFooter() {
    return (
        <footer className="mt-auto border-t border-rule bg-stone px-6 py-8 text-muted">
            <div className="mx-auto grid w-full max-w-7xl grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-8 items-start">
                <div className="flex max-w-xl flex-col gap-3">
                    <p className="type-headline-md text-ink">Benchify</p>
                    <p className="type-body-sm">
                        Audited live AI and systematic trading strategies benchmarked against SPY
                        with independent third-party ledger receipts. Research and auditing only.
                    </p>
                    <FinancialDisclaimer />
                </div>

                <div className="flex flex-col gap-3 type-body-sm">
                    <p className="type-label text-ink">Learn</p>
                    <Link
                        to="/how-it-works"
                        className="pointer-coarse:inline-flex pointer-coarse:min-h-11 pointer-coarse:items-center w-fit hover:text-ink hover:underline"
                    >
                        How it works
                    </Link>
                    <Link
                        to="/prompts"
                        className="pointer-coarse:inline-flex pointer-coarse:min-h-11 pointer-coarse:items-center w-fit hover:text-ink hover:underline"
                    >
                        Prompt library
                    </Link>
                    <Link
                        to="/audits"
                        className="pointer-coarse:inline-flex pointer-coarse:min-h-11 pointer-coarse:items-center w-fit hover:text-ink hover:underline"
                    >
                        Audits
                    </Link>
                </div>

                <div className="flex flex-col gap-3 type-body-sm">
                    <p className="type-label text-ink">Legal</p>
                    <Link
                        to="/privacy"
                        className="pointer-coarse:inline-flex pointer-coarse:min-h-11 pointer-coarse:items-center w-fit hover:text-ink hover:underline"
                    >
                        Privacy Policy
                    </Link>
                    <Link
                        to="/terms"
                        className="pointer-coarse:inline-flex pointer-coarse:min-h-11 pointer-coarse:items-center w-fit hover:text-ink hover:underline"
                    >
                        Terms of Service
                    </Link>
                    <Link
                        to="/disclaimer"
                        className="pointer-coarse:inline-flex pointer-coarse:min-h-11 pointer-coarse:items-center w-fit hover:text-ink hover:underline"
                    >
                        Financial Disclaimer
                    </Link>
                    <p className="max-w-sm leading-relaxed">
                        Analytics notice: we use PostHog, served from our own domain, for page
                        views, clicks, session replay with form inputs masked, and error logs. No
                        advertising cookies. Details in the Privacy Policy.
                    </p>
                </div>
            </div>
        </footer>
    );
}
