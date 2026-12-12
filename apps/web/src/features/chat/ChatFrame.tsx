import { Button } from '@llm-market-bench/ui-design-system';
import { SUGGESTED_RESEARCH_PROMPTS } from './chat-types';

/** Context chips offered above the composer — shared so the skeleton wraps identically. */
export const CHAT_CONTEXT_CHIPS = [
    {
        label: '+ Briefing',
        prompt: 'Please check the latest daily market briefing and market feeling.',
    },
    {
        label: '+ Memories',
        prompt: 'Please search our memories for recent market lessons and causal scenarios.',
    },
    {
        label: '+ Portfolio Trades',
        prompt: 'Please query our recent trade decisions and portfolio leaderboard.',
    },
] as const;

export const CHAT_CHIP_BUTTON_CLASS = 'font-mono';

export const CHAT_INPUT_PLACEHOLDER = 'Ask about a stock ticker, memory, or market feeling...';

/**
 * The composer input. Fixed height with its own scrollbar (`h-24 overflow-y-auto`) rather
 * than an auto-growing textarea, so long questions never push the send control or the
 * suggestion grid down the page.
 */
export const CHAT_INPUT_BOX_CLASS =
    'w-full h-24 overflow-y-auto resize-none rounded-none border border-voxel-bevel-hi bg-voxel-trough px-3 py-2 text-xs text-voxel-ink placeholder:text-voxel-muted outline-none transition-colors focus:border-accent disabled:opacity-50';

/** Mirrors `EXPOSED_CHAT_READ_TOOLS` in the server-only `chat-tools.ts`. */
export const CHAT_TOOL_COUNT = 5;

export const CHAT_STATUS_LINE = 'Live DB connected';

/**
 * Meta line segments. Rendered as atomic `whitespace-nowrap` spans, so a narrow screen
 * wraps between facts instead of splitting "Live DB" from "connected".
 */
export const CHAT_META_SEGMENTS = [
    'DeepSeek Flash',
    `${CHAT_TOOL_COUNT} database tools`,
    CHAT_STATUS_LINE,
] as const;

export const CHAT_META_LINE = CHAT_META_SEGMENTS.join(' · ');

/** Page blocks: status row, chat surface, suggestion grid. */
export const CHAT_SHELL_CLASS = 'flex w-full flex-col gap-6';

const CHAT_CARD_BASE = 'flex flex-col rounded-none border border-voxel-bevel-hi bg-voxel-surface';

/**
 * Geometry of the chat surface.
 *
 * Empty-state and conversation-state are different boxes on purpose: a fresh page shows
 * the composer right under the status row (no reserved message area to scroll past), and
 * only a live conversation caps the panel at the viewport remainder so the input stays on
 * screen. The cap is a `max-height` alone — a `min-height` beside it would outrank the cap
 * on short viewports (CSS 2.1 §10.7) and push the composer below the fold. The skeleton
 * twin calls this with the empty-state arguments, so the pre-hydration box is the one that
 * actually renders.
 */
export function chatFrameClass(isFullPage: boolean, hasConversation = false): string {
    if (!isFullPage) return `${CHAT_CARD_BASE} h-[540px] w-96 max-w-[calc(100vw-2rem)]`;
    return hasConversation
        ? `${CHAT_CARD_BASE} w-full max-h-[calc(100vh-260px)]`
        : `${CHAT_CARD_BASE} w-full`;
}

export function SendIcon() {
    return (
        <svg
            className="h-4 w-4 shrink-0"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
        >
            <path d="m22 2-7 20-4-9-9-4Z" />
            <path d="M22 2 11 13" />
        </svg>
    );
}

/**
 * Identity and state line shared by the live terminal and its skeleton: the mark, the
 * gateway name, and the single meta line that carries the model, how many read-only tools
 * are wired, and the connection state. `children` holds the Clear control.
 */
export function ChatStatusRow({ children }: { children?: React.ReactNode }) {
    return (
        <div className="flex flex-col gap-2 rounded-none border border-voxel-bevel-hi bg-voxel-surface px-4 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex min-w-0 items-center gap-3">
                    <span
                        aria-hidden="true"
                        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-none border border-voxel-bevel-hi bg-voxel-elevated font-mono text-sm font-bold text-accent"
                    >
                        AI
                    </span>
                    <h2 className="truncate text-sm font-bold text-voxel-ink">
                        Benchify AI Gateway
                    </h2>
                </div>
                {children}
            </div>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                {CHAT_META_SEGMENTS.map((segment, index) => (
                    <span
                        key={segment}
                        className="whitespace-nowrap text-xs font-normal text-voxel-muted"
                    >
                        {index > 0 ? `· ${segment}` : segment}
                    </span>
                ))}
            </div>
        </div>
    );
}

/**
 * Pre-hydration twin of the chat page.
 *
 * The terminal is client-only (its history is seeded from `localStorage`, which the server
 * cannot read), so this is the SSR payload. It is a transparent copy of the empty state —
 * status row, composer box, chip row, send control — and reserves no message area, because
 * a fresh conversation has no messages to reserve. Text is invisible and every control is
 * inert and out of the tab order rather than `disabled`, which would flash an opacity change
 * on swap.
 */
export function ChatFrameSkeleton({ isFullPage }: { isFullPage: boolean }) {
    return (
        <div className={CHAT_SHELL_CLASS}>
            {/* The live region is this span alone, not the frame: the frame is removed wholesale
                on hydration, so an aria-busy region would defer its announcement forever. */}
            <span role="status" aria-live="polite" className="sr-only">
                Loading conversation
            </span>

            {isFullPage && (
                <ChatStatusRow>
                    <div aria-hidden="true">
                        <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            colorScheme="neutral"
                            tabIndex={-1}
                            className="pointer-events-none"
                        >
                            <span className="text-transparent select-none">Clear</span>
                        </Button>
                    </div>
                </ChatStatusRow>
            )}

            <div className={chatFrameClass(isFullPage, false)} data-chat-card>
                {/* The terminal is client-only, so without JS the card would stay empty forever. */}
                <noscript>
                    <div className="border-b border-voxel-bevel-hi bg-voxel-trough px-4 py-3 text-xs font-normal text-voxel-muted">
                        This terminal needs JavaScript. Enable it to load your conversation and ask
                        questions.
                    </div>
                </noscript>

                <div className="flex flex-col gap-2 p-4" aria-hidden="true">
                    <div className={CHAT_INPUT_BOX_CLASS} data-chat-input-box>
                        <span className="block truncate text-xs font-normal text-transparent select-none">
                            {CHAT_INPUT_PLACEHOLDER}
                        </span>
                    </div>

                    <div className="flex flex-col gap-2">
                        <span className="text-xs font-normal uppercase text-voxel-muted">
                            <span className="text-transparent select-none">Attach DB context</span>
                        </span>
                        <div className="flex flex-wrap items-center gap-2">
                            {CHAT_CONTEXT_CHIPS.map((chip) => (
                                <Button
                                    key={chip.label}
                                    type="button"
                                    variant="outline"
                                    colorScheme="info"
                                    size="sm"
                                    tabIndex={-1}
                                    className={`${CHAT_CHIP_BUTTON_CLASS} pointer-events-none`}
                                >
                                    <span className="text-transparent select-none">
                                        {chip.label}
                                    </span>
                                </Button>
                            ))}
                        </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-xs font-normal text-voxel-muted">
                            <span className="text-transparent select-none">
                                Reads trades, memories, briefings, and execution logs. Ctrl + Enter
                                sends.
                            </span>
                        </span>
                        <div className="ml-auto flex flex-wrap items-center gap-2">
                            <span className="text-xs font-normal text-voxel-muted">
                                <span className="text-transparent select-none">
                                    Read-only SQL · Safe mode
                                </span>
                            </span>
                            <Button
                                type="button"
                                variant="solid"
                                size="sm"
                                colorScheme="accent"
                                tabIndex={-1}
                                className="pointer-events-none opacity-50"
                                leftIcon={<SendIcon />}
                            >
                                <span className="text-transparent select-none">Send</span>
                            </Button>
                        </div>
                    </div>
                </div>
            </div>

            {isFullPage && (
                <div className="flex flex-col gap-4" aria-hidden="true">
                    <span className="text-sm font-bold uppercase tracking-wider text-voxel-muted">
                        <span className="text-transparent select-none">Suggested inquiries</span>
                    </span>
                    <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,22rem),1fr))] items-stretch gap-4">
                        {SUGGESTED_RESEARCH_PROMPTS.map((prompt) => (
                            <Button
                                key={prompt}
                                type="button"
                                variant="outline"
                                colorScheme="neutral"
                                size="sm"
                                tabIndex={-1}
                                className="pointer-events-none h-full justify-start p-3 text-left"
                            >
                                <span className="text-transparent select-none">{prompt}</span>
                            </Button>
                        ))}
                    </div>
                </div>
            )}
        </div>
    );
}
