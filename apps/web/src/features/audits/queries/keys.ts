export const auditsQueryKeys = {
    all: ['benchify', 'audits'] as const,
    list: (cursor?: string) => ['benchify', 'audits', 'list', cursor] as const,
    ledgerReceipts: () => ['benchify', 'audits', 'ledgerReceipts'] as const,
    dailySeals: () => ['benchify', 'audits', 'dailySeals'] as const,
} as const;
