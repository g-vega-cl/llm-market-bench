import { Badge, Button, Skeleton } from '@llm-market-bench/ui-design-system';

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

export const CHAT_CHIP_BUTTON_CLASS = 'px-2 py-0.5 text-sm font-mono font-bold';

export const CHAT_INPUT_PLACEHOLDER = 'Ask about a stock ticker, memory, or market feeling...';

export const CHAT_INPUT_BOX_CLASS =
    'flex-1 min-w-0 rounded-none border border-zinc-700 bg-zinc-950 px-3.5 py-2.5 text-xs';

/**
 * Geometry shared by the real chat terminal and its pre-hydration twin.
 *
 * The terminal is client-only (`<ClientOnly>` in `ChatPage`) because its message
 * list is seeded from `localStorage`, which the server cannot read — reading it in
 * a render path is what produced React error #418 on `/chat`. The fallback below
 * therefore has to occupy the *same* box as the panel it replaces, or the swap
 * would be a layout shift.
 */
export const CHAT_FRAME_BASE =
    'flex flex-col rounded-none border border-zinc-800/80 bg-zinc-950/90 shadow-sm transition-all';

export function chatFrameClass(isFullPage: boolean): string {
    return `${CHAT_FRAME_BASE} ${
        isFullPage
            ? 'w-full h-[calc(100vh-140px)] min-h-[580px]'
            : 'h-[540px] w-96 max-w-[calc(100vw-2rem)]'
    }`;
}

/** Header block shared by the live terminal and its skeleton, so the copy cannot drift. */
export function ChatHeader({ children }: { children?: React.ReactNode }) {
    return (
        <div className="flex items-center justify-between border-b border-zinc-800 bg-zinc-900/60 px-4 py-3 rounded-none">
            <div className="flex items-center gap-3">
                <div className="flex h-8 w-8 items-center justify-center rounded-none bg-voxel-elevated border border-voxel-bevel-hi font-bold font-mono text-accent text-sm">
                    AI
                </div>
                <div>
                    <div className="flex items-center gap-2">
                        <h3 className="font-bold text-zinc-100 text-sm leading-none">
                            Benchify AI Gateway
                        </h3>
                        <Badge variant="soft" size="sm" colorScheme="accent">
                            Live DB Connected
                        </Badge>
                    </div>
                    <span className="text-xs font-normal text-zinc-400">
                        DeepSeek Flash · 4 Database Tools Enabled
                    </span>
                </div>
            </div>
            {children}
        </div>
    );
}

/** Placeholder bubbles: width is set by the wrapper so the `Skeleton` primitive keeps its own sizing. */
const SKELETON_BUBBLES = [
    { align: 'items-start', width: 'w-11/12', lines: 3 },
    { align: 'items-end', width: 'w-2/3', lines: 1 },
    { align: 'items-start', width: 'w-10/12', lines: 2 },
] as const;

/**
 * Pre-hydration twin of the chat terminal: identical frame, header copy and input
 * row, with `Skeleton` blocks standing in for the message stream, prompt chips and
 * the submit control.
 */
export function ChatFrameSkeleton({ isFullPage }: { isFullPage: boolean }) {
    return (
        <div className={chatFrameClass(isFullPage)}>
            {/*
              The live region is this span alone, not the frame: the frame is removed wholesale on
              hydration, so an aria-busy region would defer its announcement forever. role=status is
              already polite.
            */}
            <span role="status" aria-live="polite" className="sr-only">
                Loading conversation
            </span>

            <ChatHeader>
                {/* Same control as the live Clear button so the header wraps identically at narrow widths. */}
                <div className="flex items-center gap-2" aria-hidden="true">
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
            </ChatHeader>

            {/* The terminal is client-only, so without JS the frame would stay empty forever. */}
            <noscript>
                <div className="border-b border-zinc-800 bg-zinc-900/60 px-4 py-3 text-xs text-zinc-400 rounded-none">
                    This terminal needs JavaScript. Enable it to load your conversation and ask
                    questions.
                </div>
            </noscript>

            {/* Same overflow + scrollbar styling as the live list, so bubble widths do not reflow
                if the restored history is tall enough to scroll. */}
            <div
                className="flex-1 overflow-y-auto p-4 flex flex-col gap-4 scrollbar-thin scrollbar-thumb-zinc-700"
                aria-hidden="true"
            >
                {SKELETON_BUBBLES.map((bubble) => (
                    <div key={bubble.width} className={`flex flex-col ${bubble.align}`}>
                        <div className={bubble.width}>
                            <Skeleton variant="card" lines={bubble.lines} />
                        </div>
                    </div>
                ))}
            </div>

            {/*
              The composer is a transparent twin of the live form rather than a set of bars: the
              real chip labels and input placeholder carry the box to exactly the hydrated height,
              so the message area does not resize when the terminal takes over. Text is invisible,
              and `tabIndex={-1}` + `pointer-events-none` keep the controls inert and out of the tab
              order without the opacity change that `disabled` would flash on swap.
            */}
            <div
                className="border-t border-zinc-800 bg-zinc-900/80 p-3 rounded-none flex flex-col gap-2"
                aria-hidden="true"
            >
                <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-sm font-bold uppercase tracking-wider">
                        <span className="text-transparent select-none">Attach DB Context:</span>
                    </span>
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
                            <span className="text-transparent select-none">{chip.label}</span>
                        </Button>
                    ))}
                </div>
                <div className="flex items-center gap-2">
                    {/* `block truncate` keeps the twin one line tall, exactly like the single-line
                        input it stands in for; a plain span would wrap and grow the composer. */}
                    <div className={CHAT_INPUT_BOX_CLASS}>
                        <span className="block truncate text-transparent select-none">
                            {CHAT_INPUT_PLACEHOLDER}
                        </span>
                    </div>
                    <Button
                        type="button"
                        variant="solid"
                        size="sm"
                        colorScheme="accent"
                        tabIndex={-1}
                        className="font-bold text-sm shadow-sm shrink-0 pointer-events-none opacity-50"
                    >
                        <span className="text-transparent select-none">Send</span>
                    </Button>
                </div>
            </div>
        </div>
    );
}
