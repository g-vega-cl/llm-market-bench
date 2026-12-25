import { Badge, Button } from '@llm-market-bench/ui-design-system';
import { useEffect, useRef, useState } from 'react';
import { MarkdownContent } from '~/components/ui/MarkdownContent';
import {
    CHAT_CHIP_BUTTON_CLASS,
    CHAT_CONTEXT_CHIPS,
    CHAT_INPUT_BOX_CLASS,
    CHAT_INPUT_PLACEHOLDER,
    CHAT_SHELL_CLASS,
    ChatStatusRow,
    chatFrameClass,
    SendIcon,
} from './ChatFrame';
import { distillChatMemoryFn, saveChatMemoryFn, sendChatMessageFn } from './chat-server';
import {
    type ChatMemory,
    type ChatMessage,
    type DistillMemoryResult,
    SUGGESTED_RESEARCH_PROMPTS,
    type ToolTrace,
} from './chat-types';
import { PromoteMemoryPanel } from './PromoteMemoryPanel';

const STORAGE_KEY = 'benchify_chat_messages_v2';
const MAX_OUTBOUND_MESSAGES = 40;
const MAX_OUTBOUND_CONTENT_LENGTH = 16_000;

export function prepareOutboundMessages(history: ChatMessage[]): ChatMessage[] {
    return history.slice(-MAX_OUTBOUND_MESSAGES).map((msg) => {
        if (typeof msg.content === 'string' && msg.content.length > MAX_OUTBOUND_CONTENT_LENGTH) {
            return { ...msg, content: msg.content.slice(0, MAX_OUTBOUND_CONTENT_LENGTH) };
        }
        return msg;
    });
}

/**
 * Gaps before re-sending a turn whose browser connection dropped. The server keeps the
 * running job under the turn's request id, so each retry attaches to it (see sendChatTurnOnce).
 */
export const CHAT_NETWORK_RETRY_DELAYS_MS = [700, 1500, 3000] as const;

export const CHAT_NETWORK_LOST_MESSAGE =
    'Connection lost while the assistant was working. Your question is saved below. Press Send to pick the answer back up.';

let messageSequence = 0;
let turnSequence = 0;

function newTurnRequestId(): string {
    turnSequence += 1;
    const random = Math.random().toString(36).slice(2, 10);
    return `turn-${Date.now().toString(36)}-${turnSequence}-${random}`;
}

/** A severed fetch surfaces in the browser as a TypeError; server responses arrive as Error. */
export function isConnectionDrop(err: unknown): boolean {
    return (
        err instanceof TypeError && /failed to fetch|networkerror|load failed/i.test(err.message)
    );
}

function waitForRetry(ms: number): Promise<void> {
    return new Promise((resolve) => {
        setTimeout(resolve, ms);
    });
}

/** Sends one turn, re-attaching with the same requestId while the connection keeps dropping. */
async function sendTurnWithRetry(
    messages: ChatMessage[],
    requestId: string,
    onReconnecting: (reconnecting: boolean) => void,
): Promise<ChatMessage> {
    for (let attempt = 0; ; attempt += 1) {
        try {
            return await sendChatMessageFn({ data: { messages, requestId } });
        } catch (err) {
            const delay = CHAT_NETWORK_RETRY_DELAYS_MS[attempt];
            if (!isConnectionDrop(err) || delay === undefined) throw err;
            onReconnecting(true);
            await waitForRetry(delay);
        }
    }
}

function chatErrorText(err: unknown): string {
    if (isConnectionDrop(err)) return CHAT_NETWORK_LOST_MESSAGE;
    if (err instanceof Error) return err.message;
    return 'Failed to retrieve response';
}

/**
 * Client-side identity for a message. Two identical prompts must not collide on a React
 * key (the suggestion cards make "same question twice" a normal path), so each send gets
 * a unique id that survives re-renders.
 */
function nextMessageId(prefix: 'u' | 'a'): string {
    messageSequence += 1;
    return `${prefix}-${Date.now().toString(36)}-${messageSequence}`;
}

/**
 * The welcome paragraph the terminal used to open with.
 *
 * It is no longer rendered: the composer is the first thing on the page and a fresh
 * conversation starts with zero messages. Histories written by the previous build still
 * open with this message, so `readStoredMessages` strips it on load.
 */
export const INITIAL_GREETING: ChatMessage = {
    role: 'assistant',
    content:
        'Welcome to the **Benchify Investment Chat Gateway**.\n\nI have direct read access to your PostgreSQL database, past agent memory theses, daily newsletters, and trade execution logs. Ask me anything about stock tickers (e.g. *NVO*, *NVDA*), macroeconomic sentiment, or model performance.',
};

/**
 * Any greeting the terminal has ever shipped, matched by shape rather than by exact text:
 * the constant below has changed once (the original opened with a wave emoji and read
 * "Welcome to the **Benchify Investment Chat Gateway**!"), and a history written by an
 * older build still opens with it.
 */
function isLegacyGreeting(msg: ChatMessage): boolean {
    const content = msg.content ?? '';
    return msg.role === 'assistant' && /welcome/i.test(content) && /chat gateway/i.test(content);
}

function isToolTrace(value: unknown): value is ToolTrace {
    return (
        typeof value === 'object' &&
        value !== null &&
        typeof (value as ToolTrace).tool_name === 'string' &&
        typeof (value as ToolTrace).summary === 'string'
    );
}

function isChatMessage(value: unknown): value is ChatMessage {
    if (typeof value !== 'object' || value === null) return false;
    const candidate = value as Record<string, unknown>;
    if (candidate.role !== 'user' && candidate.role !== 'assistant') return false;
    if (typeof candidate.content !== 'string') return false;
    if (
        candidate.tool_traces !== undefined &&
        (!Array.isArray(candidate.tool_traces) || !candidate.tool_traces.every(isToolTrace))
    ) {
        return false;
    }
    if (
        candidate.suggested_questions !== undefined &&
        (!Array.isArray(candidate.suggested_questions) ||
            !candidate.suggested_questions.every((q) => typeof q === 'string'))
    ) {
        return false;
    }
    if (candidate.saved_memory_id !== undefined && typeof candidate.saved_memory_id !== 'string') {
        return false;
    }
    return true;
}

/**
 * Stored history, minus a leading greeting message. Only index 0 is a candidate: every
 * build has prepended the greeting exactly once, at the start of a conversation. Never
 * runs on the server.
 */
function readStoredMessages(): ChatMessage[] {
    if (typeof window === 'undefined') return [];
    try {
        const stored = window.localStorage.getItem(STORAGE_KEY);
        if (!stored) return [];
        const parsed: unknown = JSON.parse(stored);
        if (!Array.isArray(parsed)) return [];
        const restored = parsed.filter(isChatMessage);
        const messages =
            restored[0] && isLegacyGreeting(restored[0]) ? restored.slice(1) : restored;
        // Positional ids are stable: a restored history is append-only, so index == identity.
        return messages.map((msg, index) => ({ ...msg, id: msg.id ?? `stored-${index}` }));
    } catch {
        return [];
    }
}

export interface ChatInterfaceProps {
    initialPrompt?: string;
    isFullPage?: boolean;
    onClose?: () => void;
}

function ToolTracesView({ traces }: { traces: ToolTrace[] }) {
    if (!traces.length) return null;
    const seen = new Map<string, number>();
    const keyedTraces = traces.map((trace) => {
        const base = `${trace.tool_name}-${trace.summary}`;
        const count = (seen.get(base) ?? 0) + 1;
        seen.set(base, count);
        return { trace, key: `${base}#${count}` };
    });
    return (
        <div className="flex w-full max-w-[90%] flex-col gap-2 rounded bg-stone p-3">
            <span className="font-mono text-xs font-normal uppercase tracking-wider text-info">
                {traces.length} tool {traces.length === 1 ? 'call' : 'calls'}
            </span>
            <div className="flex flex-col gap-1.5">
                {keyedTraces.map(({ trace, key }) => (
                    <div
                        key={key}
                        className="flex flex-wrap items-baseline gap-2 border-t border-rule pt-1.5 first:border-t-0 first:pt-0"
                    >
                        <Badge variant="soft" size="sm" colorScheme="accent">
                            {trace.tool_name}
                        </Badge>
                        <span className="min-w-0 flex-1 text-xs font-normal text-muted">
                            {trace.summary}
                        </span>
                    </div>
                ))}
            </div>
        </div>
    );
}

/** Follow-ups the assistant proposed. Selecting one loads the composer, never sends. */
function SuggestedQuestionsView({
    questions,
    onSelect,
}: {
    questions?: string[];
    onSelect: (q: string) => void;
}) {
    if (!questions || questions.length === 0) return null;

    return (
        <div className="flex w-full max-w-[90%] flex-col gap-2">
            <p className="text-xs font-normal text-muted">Next best questions</p>
            <div className="flex flex-col gap-2">
                {questions.map((question) => (
                    <Button
                        key={question}
                        type="button"
                        variant="outline"
                        colorScheme="neutral"
                        size="sm"
                        onClick={() => onSelect(question)}
                        className="w-full justify-start text-left"
                    >
                        {question}
                    </Button>
                ))}
            </div>
        </div>
    );
}

function MessageBubble({
    msg,
    isUser,
    showSuggestions,
    onSelectSuggestion,
    isDistilling,
    onPromoteMemory,
    promotePanel,
}: {
    msg: ChatMessage;
    isUser: boolean;
    showSuggestions: boolean;
    onSelectSuggestion: (q: string) => void;
    isDistilling?: boolean;
    onPromoteMemory?: () => void;
    promotePanel?: React.ReactNode;
}) {
    const traces = msg.tool_traces || [];

    return (
        <div className={`flex flex-col gap-2 ${isUser ? 'items-end' : 'items-start'}`}>
            <div
                className={`max-w-[90%] rounded border px-4 py-3 text-xs font-normal leading-relaxed ${
                    isUser ? 'border-accent bg-accent text-on-ink' : 'border-rule bg-stone text-ink'
                }`}
            >
                {isUser ? (
                    <p className="whitespace-pre-wrap break-words">{msg.content}</p>
                ) : (
                    <MarkdownContent content={msg.content || ''} />
                )}
            </div>

            <ToolTracesView traces={traces} />

            {!isUser && onPromoteMemory && (
                <div className="flex items-center gap-2">
                    {msg.saved_memory_id ? (
                        <Badge variant="soft" size="sm" colorScheme="success">
                            Saved to My Theses
                        </Badge>
                    ) : (
                        <Button
                            type="button"
                            variant="outline"
                            colorScheme="neutral"
                            size="sm"
                            onClick={onPromoteMemory}
                            disabled={isDistilling}
                        >
                            <span>
                                {isDistilling ? 'Distilling thesis...' : 'Promote to Memory'}
                            </span>
                        </Button>
                    )}
                </div>
            )}

            {promotePanel}

            {showSuggestions && (
                <SuggestedQuestionsView
                    questions={msg.suggested_questions}
                    onSelect={onSelectSuggestion}
                />
            )}
        </div>
    );
}

/** The empty-state inquiry grid. Selecting a card loads the composer, never sends. */
function SuggestedInquiries({ onSelect }: { onSelect: (prompt: string) => void }) {
    return (
        <section aria-labelledby="suggested-heading" className="flex flex-col gap-4">
            <h2
                id="suggested-heading"
                className="text-sm font-bold uppercase tracking-wider text-muted"
            >
                Suggested inquiries
            </h2>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,22rem),1fr))] items-stretch gap-4">
                {SUGGESTED_RESEARCH_PROMPTS.map((prompt) => (
                    <Button
                        key={prompt}
                        type="button"
                        variant="outline"
                        colorScheme="neutral"
                        size="sm"
                        onClick={() => onSelect(prompt)}
                        className="h-full justify-start text-left"
                    >
                        {prompt}
                    </Button>
                ))}
            </div>
        </section>
    );
}

function findPrecedingUserQuery(messages: ChatMessage[], currentIndex: number): string {
    for (let i = currentIndex - 1; i >= 0; i--) {
        const item = messages[i];
        if (item?.role === 'user' && item?.content) {
            return item.content;
        }
    }
    return 'General investment inquiry';
}

export function ChatInterface({ initialPrompt, isFullPage = false, onClose }: ChatInterfaceProps) {
    const [messages, setMessages] = useState<ChatMessage[]>(readStoredMessages);
    const [input, setInput] = useState(initialPrompt || '');
    const [isLoading, setIsLoading] = useState(false);
    const [isReconnecting, setIsReconnecting] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [distillingIdx, setDistillingIdx] = useState<number | null>(null);
    const [promoteState, setPromoteState] = useState<{
        isOpen: boolean;
        messageIndex: number;
        userQuery: string;
        assistantResponse: string;
        initialData: DistillMemoryResult;
    } | null>(null);

    const inputRef = useRef<HTMLTextAreaElement | null>(null);
    const transcriptRef = useRef<HTMLDivElement | null>(null);
    const messageCountRef = useRef(messages.length);
    const retryTurnRef = useRef<{ question: string; requestId: string } | null>(null);

    // Persist the conversation; an empty list is a cleared terminal, so drop the key.
    useEffect(() => {
        if (typeof window === 'undefined') return;
        try {
            if (messages.length > 0) {
                window.localStorage.setItem(STORAGE_KEY, JSON.stringify(messages));
            } else {
                window.localStorage.removeItem(STORAGE_KEY);
            }
        } catch {
            // Ignore localStorage errors
        }
    }, [messages]);

    // Keep the newest turn in view.
    // biome-ignore lint/correctness/useExhaustiveDependencies: scroll down on message addition
    useEffect(() => {
        const grew = messages.length > messageCountRef.current;
        messageCountRef.current = messages.length;

        // Scroll the transcript itself, never the document: `scrollIntoView` on a child
        // walks every scrollable ancestor, which yanked the whole page to its maximum on
        // first paint whenever a saved history was restored.
        const transcript = transcriptRef.current;
        if (transcript) {
            if (typeof transcript.scrollTo === 'function') {
                transcript.scrollTo({ top: transcript.scrollHeight, behavior: 'smooth' });
            } else {
                transcript.scrollTop = transcript.scrollHeight;
            }
        }

        // The panel grows downward when the transcript appears, so keep the composer — the
        // control the user needs next — inside the viewport. `block: 'nearest'` scrolls
        // nothing when it is already visible.
        if (grew) {
            inputRef.current?.scrollIntoView?.({ block: 'nearest' });
        }
    }, [messages.length, isLoading]);

    // Handle initial prompt changes from query params
    useEffect(() => {
        if (initialPrompt?.trim()) {
            setInput(initialPrompt);
            inputRef.current?.focus();
        }
    }, [initialPrompt]);

    const handleClearHistory = () => {
        setMessages([]);
        setInput('');
        setError(null);
        setPromoteState(null);
        retryTurnRef.current = null;
        if (typeof window !== 'undefined') {
            window.localStorage.removeItem(STORAGE_KEY);
        }
        inputRef.current?.focus();
    };

    const handleStartPromote = async (msgIndex: number, visibleList: ChatMessage[]) => {
        const targetMsg = visibleList[msgIndex];
        if (!targetMsg?.content || distillingIdx !== null) return;

        const userQuery = findPrecedingUserQuery(visibleList, msgIndex);
        setDistillingIdx(msgIndex);
        setError(null);
        try {
            const distilled = await distillChatMemoryFn({
                data: {
                    userQuery,
                    assistantResponse: targetMsg.content,
                },
            });
            setPromoteState({
                isOpen: true,
                messageIndex: msgIndex,
                userQuery,
                assistantResponse: targetMsg.content,
                initialData: distilled,
            });
        } catch (err) {
            const errText = err instanceof Error ? err.message : 'Failed to distill thesis';
            setError(errText);
        } finally {
            setDistillingIdx(null);
        }
    };

    const handlePromoteSavedSuccess = (saved: ChatMemory, visibleList: ChatMessage[]) => {
        if (!promoteState) return;
        const targetMsg = visibleList[promoteState.messageIndex];
        if (!targetMsg) return;

        setMessages((prev) =>
            prev.map((m) => (m === targetMsg ? { ...m, saved_memory_id: saved.id } : m)),
        );
        setPromoteState(null);
    };

    const executeSend = async (messageText: string) => {
        const trimmed = messageText.trim();
        if (!trimmed || isLoading) return;

        // A previous attempt for this same question lost its socket: reuse the request id so
        // the server attaches to the job it already started instead of running the tool loop again.
        const requestId =
            retryTurnRef.current?.question === trimmed
                ? retryTurnRef.current.requestId
                : newTurnRequestId();

        const userMsg: ChatMessage = { id: nextMessageId('u'), role: 'user', content: trimmed };
        const previousMessages = messages;
        const updatedMessages = [...messages, userMsg];
        setMessages(updatedMessages);
        setInput('');
        setIsLoading(true);
        setError(null);

        try {
            const assistantMsg = await sendTurnWithRetry(
                prepareOutboundMessages(updatedMessages),
                requestId,
                setIsReconnecting,
            );
            retryTurnRef.current = null;
            setIsReconnecting(false);
            setMessages((prev) => [...prev, { ...assistantMsg, id: nextMessageId('a') }]);
        } catch (err) {
            retryTurnRef.current = { question: trimmed, requestId };
            setError(chatErrorText(err));
            // Roll the optimistic turn back and hand the question to the composer: keeping
            // it would persist an unanswered message, and a retry would send it twice.
            setMessages(previousMessages);
            setInput(trimmed);
        } finally {
            setIsReconnecting(false);
            setIsLoading(false);
        }
    };

    const handleSubmit = (e: React.FormEvent) => {
        e.preventDefault();
        executeSend(input);
    };

    /** Load a prompt into the composer and put the caret there. Sending stays explicit. */
    const selectPrompt = (prompt: string) => {
        setInput(prompt);
        inputRef.current?.focus();
    };

    const handleInputKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
        if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
            e.preventDefault();
            executeSend(input);
        }
    };

    const insertChipPrompt = (prompt: string) => {
        setInput((prev) => `${prev ? `${prev} ` : ''}${prompt}`);
        inputRef.current?.focus();
    };

    const visibleMessages = messages.filter((msg) => msg.role !== 'tool' && msg.content);
    const hasConversation = visibleMessages.length > 0;

    return (
        <div className={CHAT_SHELL_CLASS}>
            {isFullPage && (
                <ChatStatusRow>
                    <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        colorScheme="neutral"
                        onClick={handleClearHistory}
                        disabled={!hasConversation && !input.trim()}
                    >
                        Clear
                    </Button>
                </ChatStatusRow>
            )}

            <div className={chatFrameClass(isFullPage, hasConversation)} data-chat-card>
                {!isFullPage && (
                    <div className="flex items-center justify-between gap-2 border-b border-rule px-3 py-2">
                        <h2 className="truncate text-sm font-bold text-ink">Benchify AI Gateway</h2>
                        {onClose && (
                            <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                colorScheme="neutral"
                                aria-label="Close chat"
                                onClick={onClose}
                            >
                                <svg
                                    className="h-3 w-3 shrink-0"
                                    viewBox="0 0 24 24"
                                    fill="none"
                                    stroke="currentColor"
                                    strokeWidth="2"
                                    strokeLinecap="round"
                                    strokeLinejoin="round"
                                    aria-hidden="true"
                                >
                                    <path d="M18 6 6 18" />
                                    <path d="m6 6 12 12" />
                                </svg>
                            </Button>
                        )}
                    </div>
                )}

                {hasConversation && (
                    <div
                        className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4"
                        role="log"
                        aria-label="Conversation"
                        aria-live="polite"
                        aria-relevant="additions"
                        ref={transcriptRef}
                    >
                        {visibleMessages.map((msg, idx) => {
                            const isUser = msg.role === 'user';
                            const isLatestAssistant = !isUser && idx === visibleMessages.length - 1;
                            const activePromote =
                                promoteState?.isOpen && promoteState.messageIndex === idx
                                    ? promoteState
                                    : null;

                            return (
                                <MessageBubble
                                    key={msg.id}
                                    msg={msg}
                                    isUser={isUser}
                                    showSuggestions={Boolean(isLatestAssistant && !isLoading)}
                                    onSelectSuggestion={selectPrompt}
                                    isDistilling={distillingIdx === idx}
                                    onPromoteMemory={
                                        !isUser && !isLegacyGreeting(msg)
                                            ? () => handleStartPromote(idx, visibleMessages)
                                            : undefined
                                    }
                                    promotePanel={
                                        activePromote ? (
                                            <PromoteMemoryPanel
                                                isOpen={activePromote.isOpen}
                                                onClose={() => setPromoteState(null)}
                                                userQuery={activePromote.userQuery}
                                                assistantResponse={activePromote.assistantResponse}
                                                initialData={activePromote.initialData}
                                                onSave={async (payload) => {
                                                    return await saveChatMemoryFn({
                                                        data: payload,
                                                    });
                                                }}
                                                onRedistill={async (instruction) => {
                                                    return await distillChatMemoryFn({
                                                        data: {
                                                            userQuery: activePromote.userQuery,
                                                            assistantResponse:
                                                                activePromote.assistantResponse,
                                                            customInstruction: instruction,
                                                        },
                                                    });
                                                }}
                                                onSavedSuccess={(saved) =>
                                                    handlePromoteSavedSuccess(
                                                        saved,
                                                        visibleMessages,
                                                    )
                                                }
                                            />
                                        ) : null
                                    }
                                />
                            );
                        })}

                        {isLoading && (
                            <div className="flex items-center gap-2 rounded border border-rule bg-stone px-4 py-3 text-xs font-normal text-info">
                                <span className="h-2 w-2 animate-pulse rounded bg-accent motion-reduce:animate-none" />
                                <span>
                                    {isReconnecting
                                        ? 'Connection dropped. Reconnecting to Benchify AI...'
                                        : 'Benchify AI is querying database & analyzing memories...'}
                                </span>
                            </div>
                        )}
                    </div>
                )}

                {error && (
                    <div className="p-4">
                        <div
                            role="alert"
                            className="rounded border border-danger/40 bg-stone p-3 text-xs font-normal text-danger"
                        >
                            {error}
                        </div>
                    </div>
                )}

                <form
                    onSubmit={handleSubmit}
                    className={`flex flex-col gap-2 p-4 ${
                        hasConversation ? 'border-t border-rule' : ''
                    }`}
                >
                    <label htmlFor="chat-input" className="sr-only">
                        Ask about stock tickers, memories, briefings, or trade logs
                    </label>
                    <textarea
                        id="chat-input"
                        ref={inputRef}
                        rows={4}
                        value={input}
                        onChange={(e) => setInput(e.target.value)}
                        onKeyDown={handleInputKeyDown}
                        placeholder={CHAT_INPUT_PLACEHOLDER}
                        disabled={isLoading}
                        data-chat-input
                        className={CHAT_INPUT_BOX_CLASS}
                    />

                    <div className="flex flex-col gap-2">
                        <span className="text-xs font-normal uppercase text-muted">
                            Attach DB context
                        </span>
                        <div className="flex flex-wrap items-center gap-2">
                            {CHAT_CONTEXT_CHIPS.map((chip) => (
                                <Button
                                    key={chip.label}
                                    type="button"
                                    variant="outline"
                                    colorScheme="info"
                                    size="sm"
                                    onClick={() => insertChipPrompt(chip.prompt)}
                                    disabled={isLoading}
                                    className={CHAT_CHIP_BUTTON_CLASS}
                                >
                                    {chip.label}
                                </Button>
                            ))}
                        </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="text-xs font-normal text-muted">
                            Reads trades, memories, briefings, and execution logs. Ctrl + Enter
                            sends.
                        </p>
                        <div className="ml-auto flex flex-wrap items-center gap-2">
                            <span className="whitespace-nowrap text-xs font-normal text-muted">
                                Read-only SQL · Safe mode
                            </span>
                            <Button
                                type="submit"
                                variant="solid"
                                size="sm"
                                colorScheme="accent"
                                disabled={isLoading || !input.trim()}
                                leftIcon={<SendIcon />}
                            >
                                Send
                            </Button>
                        </div>
                    </div>
                </form>
            </div>

            {isFullPage && !hasConversation && <SuggestedInquiries onSelect={selectPrompt} />}
        </div>
    );
}
