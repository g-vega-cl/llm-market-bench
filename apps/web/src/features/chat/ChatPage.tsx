import { PageLayout } from '@llm-market-bench/ui-design-system';
import { ClientOnly } from '@tanstack/react-router';
import { ChatFrameSkeleton } from './ChatFrame';
import { ChatInterface } from './ChatInterface';

interface ChatPageProps {
    user: { email: string } | null;
    initialPrompt?: string;
}

/**
 * The terminal is client-only on purpose: its message list is seeded from
 * `localStorage`, which the server cannot read, and rendering it during SSR is what
 * produced React error #418 on every reload that carried saved history. The
 * skeleton is a static twin of the frame — same box, same header copy — so the
 * swap costs no layout shift.
 */
export function ChatPage({ user, initialPrompt }: ChatPageProps) {
    return (
        <PageLayout maxWidth="xl" className="flex flex-col gap-6">
            <h1 className="sr-only">Investment Chat Gateway</h1>

            <div className="w-full min-w-0">
                <ClientOnly fallback={<ChatFrameSkeleton isFullPage={true} />}>
                    <ChatInterface user={user} initialPrompt={initialPrompt} isFullPage={true} />
                </ClientOnly>
            </div>
        </PageLayout>
    );
}
