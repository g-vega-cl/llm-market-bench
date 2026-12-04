import { usePostHog } from '@posthog/react';
import { useQuery } from '@tanstack/react-query';
import { useCallback, useEffect, useRef, useState } from 'react';
import { track } from '~/lib/analytics';
import { assertServerFnResult } from '~/lib/server-fn';
import type { AlignmentAnswerEntry } from './BuilderAlignmentCard';
import type { BuilderPhase } from './builder-phases';
import {
    cancelCompileFn,
    enqueueCompileFn,
    fetchCompileJobFn,
    QUEUE_ABANDON_MS,
    queuedHint,
} from './compile-queue';
import {
    type BuilderMessage,
    type CompilerReply,
    fallbackReply,
    isCompilerReply,
    isNonTradingRefusal,
    MAX_ASSISTANT_TURN_CHARS,
    MAX_TURN_CHARS,
    parseCompilerReply,
    promoteDeclinedToBot,
} from './compiler';
import {
    clearQueuedCompile,
    loadQueuedCompile,
    openingIdea,
    saveQueuedCompile,
} from './queued-compile';

/**
 * Short, bounded failure taxonomy. `reason` keeps the human message for debugging,
 * but the insight breaks down on this code — a 120-char message string as a
 * breakdown value produces one row per distinct sentence.
 */
export type BuilderFailureCode = 'no_reply' | 'job_failed' | 'enqueue_rejected' | 'abandoned';

export interface UseBuilderChatArgs {
    idea?: string;
}

export type AlignmentPromptReply = Extract<CompilerReply, { status: 'align' }>;

export interface BuilderChat {
    messages: BuilderMessage[];
    messageIds: string[];
    draft: string;
    setDraft: (value: string) => void;
    reply: CompilerReply | null;
    /** Preserved across alignment compile retries/errors so selections are never lost. */
    activeAlignment: AlignmentPromptReply | null;
    /** Incremented on every compiled bot result to guarantee fresh workspace mounts. */
    compileNonce: number;
    isCompiling: boolean;
    /** A queued compile restored after a reload is polling: the form stays, its CTA waits. */
    isRestoring: boolean;
    error: string | null;
    phase: BuilderPhase;
    elapsedMs: number;
    /** Extra strip copy for a job that is sitting unclaimed; null until it matters. */
    statusDetail: string | null;
    send: (text: string) => Promise<void>;
    submitAlignment: (answers: AlignmentAnswerEntry[]) => Promise<void>;
    skipAlignment: () => Promise<void>;
    retry: () => void;
    /** Explicit escape hatch from a failed compile: drop in the closest template. */
    useTemplate: () => void;
    reset: () => void;
}

const NO_REPLY_MESSAGE =
    'The builder did not get an answer back — the reply was cut off before it finished. Try again.';
const FAILED_MESSAGE = 'The builder failed to answer. Try again, or use the closest template.';
const UNUSABLE_REPLY =
    'The model replied with something the engine cannot run, so here is the closest working recipe. Edit it and run it.';
const ABANDONED_MESSAGE =
    'The builder never picked this request up, so it was cancelled. Try again.';
const MISSING_JOB_MESSAGE =
    'That compile is no longer available — it may have been cancelled or cleared. Try again.';

function formatAlignmentTranscript(reply: AlignmentPromptReply): string {
    const lines = [
        reply.intro ? reply.intro : 'Alignment questions:',
        ...reply.questions.map((q, idx) => `${idx + 1}. ${q.question}`),
    ];
    return lines.join('\n').slice(0, MAX_ASSISTANT_TURN_CHARS);
}

function formatAlignmentAnswersTurn(entries: AlignmentAnswerEntry[]): string {
    const lines = entries.map(
        ({ question, answer }) => `- ${question.slice(0, 120)}: ${answer.slice(0, 120)}`,
    );
    return [
        'Alignment choices:',
        ...lines,
        'Compile the final bot now with a clear prompt block first.',
    ]
        .join('\n')
        .slice(0, MAX_TURN_CHARS);
}

function resolveConversationBase(args: {
    messages: BuilderMessage[];
    messageIds: string[];
    reply: CompilerReply | null;
    activeAlignment: AlignmentPromptReply | null;
}): { baseMessages: BuilderMessage[]; baseIds: string[] } {
    if (args.reply?.status === 'declined') {
        return { baseMessages: [], baseIds: [] };
    }
    const retryingAlignment =
        Boolean(args.activeAlignment) && args.messages[args.messages.length - 1]?.role === 'user';
    if (retryingAlignment) {
        return {
            baseMessages: args.messages.slice(0, -1),
            baseIds: args.messageIds.slice(0, -1),
        };
    }
    return { baseMessages: args.messages, baseIds: args.messageIds };
}

function isInFlight(status: string | undefined): boolean {
    return status === 'pending' || status === 'processing';
}

/** One discrete phase: the lifecycle is derived, never a set of booleans. */
function derivePhase(args: {
    error: string | null;
    jobStatus: string | undefined;
    reply: CompilerReply | null;
    activeAlignment: AlignmentPromptReply | null;
}): BuilderPhase {
    if (args.error) return 'error';
    if (args.jobStatus === 'pending') return 'queued';
    if (args.jobStatus === 'processing') return 'compiling';
    if (args.reply) return args.reply.status === 'ok' ? 'ready' : args.reply.status;
    if (args.activeAlignment) return 'align';
    return 'idle';
}

/**
 * Builder conversation state. Compiles are queued (see compile-queue.ts): `send`
 * enqueues a job, this hook polls it, and the reply is parsed and validated here
 * when it lands — so the model contract lives in exactly one place.
 *
 * Nothing in the conversation is persisted except a compile that is already
 * queued (`queued-compile.ts`): an unsubmitted idea lives in the page only.
 */
export function useBuilderChat({ idea }: UseBuilderChatArgs): BuilderChat {
    const posthog = usePostHog();
    const [messages, setMessages] = useState<BuilderMessage[]>(() =>
        idea ? [{ role: 'user', content: idea }] : [],
    );
    const [messageIds, setMessageIds] = useState<string[]>(() => (idea ? ['seed'] : []));
    const [draft, setDraft] = useState('');
    const [reply, setReply] = useState<CompilerReply | null>(null);
    const [activeAlignment, setActiveAlignment] = useState<AlignmentPromptReply | null>(null);
    const [compileNonce, setCompileNonce] = useState(0);
    const [error, setError] = useState<string | null>(null);
    const [jobId, setJobId] = useState<string | null>(null);
    const [elapsedMs, setElapsedMs] = useState(0);
    // A latch, not state: two clicks in one tick must not enqueue two compiles.
    const inFlight = useRef(false);
    const hasAlignedRef = useRef(false);
    /** When the polled job was enqueued, so a reload keeps counting from there (display only). */
    const startedAtRef = useRef(0);
    /** When this page started polling — the only clock the abandon window measures. */
    const pollStartedAtRef = useRef(0);
    /** The adopted idea, deliberately kept out of the conversation until the job lands. */
    const adoptedIdeaRef = useRef<string | null>(null);
    const [isRestoring, setIsRestoring] = useState(false);

    // Adopt a compile that was queued before the reload. The job is already charged
    // and running on the recipe queue, so the page reattaches to it instead of
    // offering a second compile — but it restores the *sentence*, not the
    // conversation: painting the pipeline or the transcript here would swap the SSR
    // layout after hydration, which is the shift this change exists to remove. The
    // idea goes back into the fixed-height box, the CTA waits, and the conversation
    // is seeded only when the reply lands.
    useEffect(() => {
        const queued = loadQueuedCompile();
        // A `?idea=` deep link wins the page: adopting here would clear the seeded turn after
        // hydration and swap the card's shape, which is the shift this change removes. The
        // record is left untouched, so the paid job is still adoptable on a later visit.
        if (!queued || idea) return;
        startedAtRef.current = queued.enqueuedAt;
        pollStartedAtRef.current = Date.now();
        adoptedIdeaRef.current = queued.idea;
        setDraft(queued.idea);
        setElapsedMs(Math.max(0, Date.now() - queued.enqueuedAt));
        setIsRestoring(true);
        setJobId(queued.jobId);
    }, [idea]);

    const updateDraft = useCallback((value: string) => {
        setDraft(value);
    }, []);

    const job = useQuery({
        queryKey: ['builder-compile', jobId],
        queryFn: async () => {
            const result = await fetchCompileJobFn({ data: { jobId: jobId as string } });
            return assertServerFnResult(result, 'The builder');
        },
        enabled: Boolean(jobId),
        // The abandon timer owns the give-up window, so the poll just follows status.
        refetchInterval: (q) => (isInFlight(q.state.data?.status) ? 2000 : false),
    });

    // The strip counts up from the moment the job was queued, including after a reload.
    useEffect(() => {
        if (!jobId) {
            setElapsedMs(0);
            return;
        }
        if (!startedAtRef.current) startedAtRef.current = Date.now();
        if (!pollStartedAtRef.current) pollStartedAtRef.current = Date.now();
        const startedAt = startedAtRef.current;
        setElapsedMs(Date.now() - startedAt);
        const timer = setInterval(() => setElapsedMs(Date.now() - startedAt), 1000);
        return () => clearInterval(timer);
    }, [jobId]);

    const finish = useCallback(
        (next: CompilerReply) => {
            // Guard against a second alignment round: at most one alignment round per session.
            // Trading ideas that came back as `declined` (e.g. offline toolset gaps) are
            // promoted to a runnable bot with a warning advising Live execution instead of blocking.
            let resolved: CompilerReply = next;
            if (next.status === 'align' && hasAlignedRef.current) {
                resolved = fallbackReply(UNUSABLE_REPLY);
            } else if (next.status === 'declined' && !isNonTradingRefusal(next)) {
                resolved = promoteDeclinedToBot(next);
            }

            setReply(resolved);
            if (resolved.status === 'ok') {
                setActiveAlignment(null);
                setCompileNonce((n) => n + 1);
                track(posthog, 'builder_compiled', {
                    cadence: resolved.strategy.cadence,
                    fallback: Boolean(resolved.fallback),
                });
            } else if (resolved.status === 'align') {
                hasAlignedRef.current = true;
                setActiveAlignment(resolved);
                track(posthog, 'builder_alignment_shown', {
                    question_count: resolved.questions.length,
                });
                const transcript = formatAlignmentTranscript(resolved);
                setMessages((prev) => [...prev, { role: 'assistant', content: transcript }]);
                setMessageIds((ids) => [...ids, `a${ids.length}-${Date.now()}`]);
            } else if (resolved.status === 'question') {
                track(posthog, 'builder_question_answered');
                setMessages((prev) => [...prev, { role: 'assistant', content: resolved.question }]);
                setMessageIds((ids) => [...ids, `q${ids.length}-${Date.now()}`]);
            } else {
                setActiveAlignment(null);
                track(posthog, 'builder_declined');
            }
        },
        [posthog],
    );

    const fail = useCallback(
        (message: string, code: BuilderFailureCode) => {
            track(posthog, 'builder_failed', {
                reason_code: code,
                reason: message.slice(0, 120),
            });
            setError(message);
            setReply(null);
        },
        [posthog],
    );

    const settle = useCallback(
        (data: {
            status: string;
            result_json: { content?: string } | null;
            error_message: string | null;
        }) => {
            // The job is no longer queued, so a later reload starts from a clean page.
            clearQueuedCompile();
            // A restored compile has no conversation in state yet: seed the turn that
            // produced it before the reply, so the transcript reads in order. The sentence
            // also leaves the box — leaving it there would let one click re-submit it and
            // spend a second compile on the same idea.
            if (adoptedIdeaRef.current !== null) {
                const idea = adoptedIdeaRef.current;
                adoptedIdeaRef.current = null;
                setDraft((prev) => (prev === idea ? '' : prev));
                if (idea) {
                    setMessages([{ role: 'user', content: idea }]);
                    setMessageIds(['seed']);
                }
            }
            setIsRestoring(false);
            if (data.status === 'failed' || data.status === 'cancelled') {
                fail(data.error_message || FAILED_MESSAGE, 'job_failed');
                return;
            }
            const content = data.result_json?.content;
            if (!content) {
                fail(NO_REPLY_MESSAGE, 'no_reply');
                return;
            }
            try {
                const parsed = parseCompilerReply(content);
                if (!isCompilerReply(parsed)) throw new Error('malformed reply');
                finish(parsed);
            } catch {
                finish(fallbackReply(UNUSABLE_REPLY));
            }
        },
        [fail, finish],
    );

    const settledJobId = useRef<string | null>(null);
    useEffect(() => {
        if (!jobId || job.data === undefined) return;
        if (settledJobId.current === jobId) return;
        if (job.data === null) {
            // `readCompileJob` answers null for a row that is missing, deleted or owned
            // by another identity (a guest who signed in mid-compile). That is a
            // settled job, not a pending one — say so instead of spinning for minutes.
            settledJobId.current = jobId;
            clearQueuedCompile();
            adoptedIdeaRef.current = null;
            setIsRestoring(false);
            inFlight.current = false;
            setJobId(null);
            fail(MISSING_JOB_MESSAGE, 'job_failed');
            return;
        }
        if (isInFlight(job.data.status)) return;
        settledJobId.current = jobId;
        settle(job.data);
        inFlight.current = false;
        setIsRestoring(false);
        setJobId(null);
    }, [jobId, job.data, settle, fail]);

    useEffect(() => {
        if (!job.error) return;
        // A transport failure is not a settle: the row may still be pending or processing, and
        // its token is already spent, so the record stays and a reload reattaches to it. Only a
        // status the poll actually reported (or `reset()`) may clear it.
        inFlight.current = false;
        setIsRestoring(false);
        setJobId(null);
        // The in-memory adoption ends here even though the record survives: leaving the sentence
        // armed would seed it into the transcript of whatever the visitor compiles next.
        adoptedIdeaRef.current = null;
        fail(job.error instanceof Error ? job.error.message : NO_REPLY_MESSAGE, 'no_reply');
    }, [job.error, fail]);

    /** The last status the poll reported, so the abandon timer can tell unclaimed from working. */
    const statusRef = useRef<string | undefined>(undefined);
    /** The give-up timer, so a re-armed wait is cleared on unmount or when the job changes. */
    const abandonTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
    useEffect(() => {
        // Assigned in an effect, not during render: a discarded concurrent render must not
        // leave the timer reading a status the tree never committed.
        statusRef.current = job.data?.status;
    }, [job.data]);

    // Abandonment is measured from when this page started polling, never from
    // `enqueuedAt`: a job that finished while the tab was closed must get its result,
    // not a "never picked up" cancel five minutes after the fact. Only an *unclaimed*
    // row is cancelled — a worker that is already running it keeps its result, and the
    // queue's own sweep fails a row that dies mid-flight.
    useEffect(() => {
        if (!jobId) return;
        if (!pollStartedAtRef.current) pollStartedAtRef.current = Date.now();
        const arm = () => {
            const remaining = Math.max(
                0,
                QUEUE_ABANDON_MS - (Date.now() - pollStartedAtRef.current),
            );
            abandonTimerRef.current = setTimeout(() => {
                if (statusRef.current === 'processing') {
                    // A worker owns this row: cancelling would throw away its result. Re-arm
                    // rather than returning for good, so a row that is reaped and re-claimed
                    // across the threshold still gets a give-up path once it settles or goes
                    // back to `pending`.
                    pollStartedAtRef.current = Date.now();
                    arm();
                    return;
                }
                inFlight.current = false;
                adoptedIdeaRef.current = null;
                setIsRestoring(false);
                setJobId(null);
                clearQueuedCompile();
                fail(ABANDONED_MESSAGE, 'abandoned');
                void cancelCompileFn({ data: { jobId } }).catch(() => {
                    // Best effort: the sweep fails the row within ten minutes regardless.
                });
            }, remaining);
        };
        arm();
        return () => {
            if (abandonTimerRef.current) clearTimeout(abandonTimerRef.current);
        };
    }, [jobId, fail]);

    const requestCompile = async (conversation: BuilderMessage[]) => {
        if (inFlight.current) return;
        inFlight.current = true;
        setError(null);
        // A fresh enqueue supersedes any adopted sentence, whatever ended the adoption.
        adoptedIdeaRef.current = null;
        try {
            const { jobId: queued } = await enqueueCompileFn({ data: { messages: conversation } });
            const enqueuedAt = Date.now();
            startedAtRef.current = enqueuedAt;
            pollStartedAtRef.current = enqueuedAt;
            setIsRestoring(false);
            setJobId(queued);
            // The one thing a reload may keep: a job that is already charged.
            saveQueuedCompile({ jobId: queued, idea: openingIdea(conversation), enqueuedAt });
        } catch (err) {
            inFlight.current = false;
            fail(
                err instanceof Error ? err.message : 'The builder failed to answer',
                'enqueue_rejected',
            );
        }
    };

    const send = async (text: string) => {
        const trimmed = text.trim();
        // A restored compile owns the queue until it settles: enqueuing now would
        // spend a second compile on the same sentence.
        if (!trimmed || inFlight.current || isRestoring) return;

        // After a decline, start fresh; if re-submitting alignment after a failure,
        // replace the failed trailing user turn so strict user/assistant alternation holds.
        const { baseMessages, baseIds } = resolveConversationBase({
            messages,
            messageIds,
            reply,
            activeAlignment,
        });

        const next: BuilderMessage[] = [...baseMessages, { role: 'user', content: trimmed }];
        const nextIds = [...baseIds, `m${baseIds.length}-${Date.now()}`];
        setMessages(next);
        setMessageIds(nextIds);
        setReply(null);
        setDraft('');
        await requestCompile(next);
    };

    const submitAlignment = async (answers: AlignmentAnswerEntry[]) => {
        await send(formatAlignmentAnswersTurn(answers));
    };

    const skipAlignment = async () => {
        await send(
            'Skip alignment and compile the final bot now with sensible defaults based on my instructions.',
        );
    };

    /**
     * Re-run the last turn without appending a duplicate message. After a restored
     * compile failed there is no conversation in state — the sentence is in the box —
     * so the recovery is to send that sentence rather than to do nothing.
     */
    const retry = () => {
        // Same guard as `send`: a restored compile owns the queue until it settles.
        if (inFlight.current || isRestoring) return;
        if (messages.length > 0) {
            void requestCompile(messages);
            return;
        }
        const idea = draft.trim();
        if (idea) void send(idea);
    };

    /** Explicit fallback: a working starter recipe, never a dead end. */
    const useTemplate = () => {
        setError(null);
        finish(fallbackReply(UNUSABLE_REPLY));
    };

    const reset = () => {
        setMessages([]);
        setMessageIds([]);
        setDraft('');
        setReply(null);
        setActiveAlignment(null);
        hasAlignedRef.current = false;
        setError(null);
        setJobId(null);
        inFlight.current = false;
        startedAtRef.current = 0;
        pollStartedAtRef.current = 0;
        adoptedIdeaRef.current = null;
        setIsRestoring(false);
        settledJobId.current = null;
        clearQueuedCompile();
    };

    return {
        messages,
        messageIds,
        draft,
        setDraft: updateDraft,
        reply,
        activeAlignment,
        compileNonce,
        isCompiling: Boolean(jobId) && !isRestoring,
        isRestoring,
        error,
        phase: derivePhase({
            error,
            jobStatus: job.data?.status,
            reply,
            activeAlignment,
        }),
        elapsedMs,
        statusDetail: jobId && isInFlight(job.data?.status) ? queuedHint(elapsedMs) : null,
        send,
        submitAlignment,
        skipAlignment,
        retry,
        useTemplate,
        reset,
    };
}
