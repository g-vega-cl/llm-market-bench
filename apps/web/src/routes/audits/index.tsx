import { createFileRoute } from '@tanstack/react-router';
import { createServerFn, useServerFn } from '@tanstack/react-start';
import { fetchAudits } from '~/features/audits/api/fetch-audits';
import { fetchLedgerReceipts } from '~/features/audits/api/fetch-ledger-receipts';
import { AuditsPage } from '~/features/audits/pages/AuditsPage';

const getAudits = createServerFn({ method: 'GET' })
    .validator((d?: string) => d)
    .handler(async ({ data }) => {
        return fetchAudits(data);
    });

const getLedgerReceipts = createServerFn({ method: 'GET' }).handler(async () => {
    return fetchLedgerReceipts();
});

export const Route = createFileRoute('/audits/')({
    component: RouteComponent,
});

function RouteComponent() {
    const getAuditsFn = useServerFn(getAudits);
    const getLedgerReceiptsFn = useServerFn(getLedgerReceipts);

    return (
        <AuditsPage
            fetchFn={(pageParam: string | undefined) => getAuditsFn({ data: pageParam })}
            fetchReceiptsFn={() => getLedgerReceiptsFn()}
        />
    );
}
