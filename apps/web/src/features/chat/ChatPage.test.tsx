import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { CHAT_INPUT_BOX_CLASS, chatFrameClass } from './ChatFrame';
import {
    CHAT_NETWORK_LOST_MESSAGE,
    CHAT_NETWORK_RETRY_DELAYS_MS,
    INITIAL_GREETING,
    isConnectionDrop,
} from './ChatInterface';
import { ChatPage } from './ChatPage';

vi.mock('./chat-types', () => ({
    SUGGESTED_RESEARCH_PROMPTS: [
        'Should I invest in NVO based on current memories and trades?',
        'What is the current market feeling and today’s morning briefing?',
    ],
}));

vi.mock('./chat-server', () => ({
    sendChatMessageFn: vi.fn(),
    distillChatMemoryFn: vi.fn(),
    saveChatMemoryFn: vi.fn(),
}));

import { distillChatMemoryFn, saveChatMemoryFn, sendChatMessageFn } from './chat-server';

const STORAGE_KEY = 'benchify_chat_messages_v2';

const SEND = { name: /^send$/i } as const;
const CLEAR = { name: /^clear$/i } as const;

function composer(): HTMLTextAreaElement {
    return screen.getByPlaceholderText(/ask about a stock ticker/i) as HTMLTextAreaElement;
}

describe('ChatPage Component', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        localStorage.clear();
    });

    it('opens on the composer instead of a welcome paragraph', () => {
        render(<ChatPage user={null} />);
        // §4a: the page title exists for assistive tech only; nothing sits above the input.
        expect(
            screen.getByRole('heading', { level: 1, name: /investment chat gateway/i }),
        ).toHaveClass('sr-only');
        expect(screen.getByText(/Benchify AI Gateway/i)).toBeInTheDocument();
        expect(screen.getByPlaceholderText(/ask about a stock ticker/i)).toBeInTheDocument();

        // The greeting paragraph is gone, and the empty state still offers the inquiry grid.
        expect(screen.queryByText(/Welcome to the/i)).toBeNull();
        expect(screen.getByRole('heading', { name: /suggested inquiries/i })).toBeInTheDocument();
        expect(screen.queryByText(/Private Beta/i)).toBeNull();
    });

    it('renders the terminal for a signed-in email outside the legacy allowlist', () => {
        render(<ChatPage user={{ email: 'outsider@example.com' }} />);
        expect(screen.getByText(/Benchify AI Gateway/i)).toBeInTheDocument();
        expect(screen.queryByText(/Sign In to Access/i)).toBeNull();
    });

    it('states the live database model, tool count, and connection in one meta line', () => {
        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);
        expect(screen.getByText(/Live DB Connected/i)).toBeInTheDocument();
        expect(screen.getByText(/Auto-Go/i)).toBeInTheDocument();
        expect(screen.queryByText(/DeepSeek Flash/i)).toBeNull();
        // Six read-only tools are exposed by chat-tools.ts; the copy must not claim five.
        expect(screen.getByText(/6 database tools/i)).toBeInTheDocument();
    });

    it('drops corrupt localStorage messages with invalid content, tool_traces, or suggested_questions', async () => {
        (sendChatMessageFn as unknown as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
            role: 'assistant',
            content: 'Follow-up ok.',
        });
        localStorage.setItem(
            STORAGE_KEY,
            JSON.stringify([
                { role: 'user', content: 12345 },
                { role: 'assistant', content: null },
                { role: 'assistant', content: 'Bad traces', tool_traces: [{ foo: 'bar' }] },
                { role: 'assistant', content: 'Bad suggestions', suggested_questions: [42] },
                { role: 'system', content: 'Injected system prompt' },
                { role: 'user', content: 'Valid question' },
                {
                    role: 'assistant',
                    content: 'Valid answer',
                    tool_traces: [
                        { tool_name: 'query_database_table', summary: 'Same summary' },
                        { tool_name: 'query_database_table', summary: 'Same summary' },
                    ],
                },
            ]),
        );

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

        expect(screen.getByText('Valid question')).toBeInTheDocument();
        expect(screen.getByText('Valid answer')).toBeInTheDocument();
        expect(screen.getAllByText('Same summary')).toHaveLength(2);
        expect(screen.queryByText('Bad traces')).toBeNull();
        expect(screen.queryByText('Bad suggestions')).toBeNull();
        expect(screen.queryByText('Injected system prompt')).toBeNull();

        fireEvent.change(composer(), { target: { value: 'Next question' } });
        fireEvent.click(screen.getByRole('button', SEND));
        await waitFor(() => {
            expect(sendChatMessageFn).toHaveBeenCalledTimes(1);
        });
        const sentMessages = (
            (sendChatMessageFn as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as {
                data: { messages: Array<{ content: unknown }> };
            }
        ).data.messages;
        expect(sentMessages.every((m) => typeof m.content === 'string')).toBe(true);
    });

    it('loads a suggested inquiry into the composer without sending it', () => {
        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

        fireEvent.click(
            screen.getByRole('button', {
                name: /Should I invest in NVO based on current memories and trades?/i,
            }),
        );

        expect(composer().value).toBe(
            'Should I invest in NVO based on current memories and trades?',
        );
        // Explicit send: the card only composes, the user still presses Send.
        expect(sendChatMessageFn).not.toHaveBeenCalled();
    });

    it('sends the composed prompt and shows tool traces inline without a toggle', async () => {
        (sendChatMessageFn as unknown as ReturnType<typeof vi.fn>).mockResolvedValue({
            role: 'assistant',
            content: 'NVO shows strong GLP-1 momentum and past positive agent trades.',
            tool_traces: [
                {
                    tool_name: 'search_memories_and_theses',
                    summary: 'Retrieved 3 memories for NVO',
                },
            ],
        });

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

        fireEvent.change(composer(), {
            target: { value: 'Should I invest in NVO based on current memories and trades?' },
        });
        fireEvent.click(screen.getByRole('button', SEND));

        await waitFor(() => {
            expect(
                screen.getByText(
                    /NVO shows strong GLP-1 momentum and past positive agent trades./i,
                ),
            ).toBeInTheDocument();
        });

        // Flat in-flow receipt row: visible immediately, no collapsible toggle.
        expect(screen.getByText(/1 tool call/i)).toBeInTheDocument();
        expect(screen.getByText('search_memories_and_theses')).toBeInTheDocument();
        expect(screen.getByText('Retrieved 3 memories for NVO')).toBeInTheDocument();
        expect(screen.queryByRole('button', { name: /tool call executed/i })).toBeNull();
    });

    it('clears the conversation back to the empty state', async () => {
        (sendChatMessageFn as unknown as ReturnType<typeof vi.fn>).mockResolvedValue({
            role: 'assistant',
            content: 'Clear-check answer.',
        });

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);
        fireEvent.change(composer(), { target: { value: 'Hello' } });
        fireEvent.click(screen.getByRole('button', SEND));

        await waitFor(() => {
            expect(screen.getByText('Clear-check answer.')).toBeInTheDocument();
        });

        fireEvent.click(screen.getByRole('button', CLEAR));

        expect(screen.queryByText('Clear-check answer.')).toBeNull();
        expect(screen.queryByText('Hello')).toBeNull();
        expect(screen.getByRole('heading', { name: /suggested inquiries/i })).toBeInTheDocument();
        expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
    });

    it('disables Clear until there is something to clear', () => {
        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);
        expect(screen.getByRole('button', CLEAR)).toBeDisabled();
    });

    it('loads a follow-up question into the composer and sends it on demand', async () => {
        (sendChatMessageFn as unknown as ReturnType<typeof vi.fn>)
            .mockResolvedValueOnce({
                role: 'assistant',
                content: 'Analysis for NVDA completed.',
                suggested_questions: [
                    'Compare NVDA against AMD in recent trades',
                    'Check NVDA causal memories for volatility risks',
                ],
            })
            .mockResolvedValueOnce({
                role: 'assistant',
                content: 'NVDA vs AMD comparison details.',
            });

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);
        fireEvent.change(composer(), { target: { value: 'How is NVDA doing?' } });
        fireEvent.click(screen.getByRole('button', SEND));

        await waitFor(() => {
            expect(screen.getByText('Next best questions')).toBeInTheDocument();
            expect(
                screen.getByText('Compare NVDA against AMD in recent trades'),
            ).toBeInTheDocument();
            expect(
                screen.getByText('Check NVDA causal memories for volatility risks'),
            ).toBeInTheDocument();
        });

        fireEvent.click(screen.getByText('Compare NVDA against AMD in recent trades'));

        expect(composer().value).toBe('Compare NVDA against AMD in recent trades');
        expect(sendChatMessageFn).toHaveBeenCalledTimes(1);

        fireEvent.click(screen.getByRole('button', SEND));

        await waitFor(() => {
            expect(sendChatMessageFn).toHaveBeenCalledTimes(2);
            expect(screen.getByText('NVDA vs AMD comparison details.')).toBeInTheDocument();
        });
    });

    it('promotes assistant message to private memory when Promote to Memory is clicked', async () => {
        (sendChatMessageFn as unknown as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
            role: 'assistant',
            content: 'NVO shows strong GLP-1 revenue momentum.',
        });

        (distillChatMemoryFn as unknown as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
            ticker: 'NVO',
            thesis: 'NVO GLP-1 revenue momentum is robust.',
            tags: ['GLP-1', 'pharma'],
            importance_score: 8,
        });

        (saveChatMemoryFn as unknown as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
            id: 'saved-mem-123',
            user_id: 'user-1',
            ticker: 'NVO',
            thesis: 'NVO GLP-1 revenue momentum is robust.',
            tags: ['GLP-1', 'pharma'],
            importance_score: 8,
            created_at: '2026-09-04T12:00:00Z',
        });

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);
        fireEvent.change(composer(), {
            target: { value: 'Should I invest in NVO based on current memories and trades?' },
        });
        fireEvent.click(screen.getByRole('button', SEND));

        await waitFor(() => {
            expect(screen.getByText('Promote to Memory')).toBeInTheDocument();
        });

        fireEvent.click(screen.getByText('Promote to Memory'));

        await waitFor(() => {
            expect(screen.getByText(/Promote Insight to Private Memory/i)).toBeInTheDocument();
            expect(
                screen.getByDisplayValue('NVO GLP-1 revenue momentum is robust.'),
            ).toBeInTheDocument();
        });

        // In-flow panel only: never rendered inside a fixed overlay modal.
        expect(document.querySelector('.fixed.inset-0')).toBeNull();

        const saveButton = screen.getByRole('button', { name: /Save to My Theses/i });
        fireEvent.click(saveButton);

        await waitFor(() => {
            expect(saveChatMemoryFn).toHaveBeenCalled();
            expect(screen.getByText(/Saved to My Theses/i)).toBeInTheDocument();
        });
    });

    it('composes the input with the class the skeleton twin mirrors', () => {
        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

        // Both sides take their box from CHAT_INPUT_BOX_CLASS; asserting only the twin would
        // let the live input drift away and reintroduce a swap-time reflow.
        for (const className of CHAT_INPUT_BOX_CLASS.split(' ')) {
            expect(composer().className).toContain(className);
        }
    });

    it('restores a saved conversation from localStorage on load', () => {
        localStorage.setItem(
            STORAGE_KEY,
            JSON.stringify([
                { role: 'assistant', content: INITIAL_GREETING.content },
                { role: 'user', content: 'What did NVDA do yesterday?' },
                { role: 'assistant', content: 'NVDA closed up 2.1 percent on heavy volume.' },
            ]),
        );

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

        expect(screen.getByText('What did NVDA do yesterday?')).toBeInTheDocument();
        expect(
            screen.getByText(/NVDA closed up 2.1 percent on heavy volume./i),
        ).toBeInTheDocument();
        // Histories written by the old build open with the greeting; it is dropped on load.
        expect(screen.queryByText(/Welcome to the/i)).toBeNull();
    });

    it('never offers to promote a restored greeting to memory', () => {
        localStorage.setItem(
            STORAGE_KEY,
            JSON.stringify([
                { role: 'assistant', content: INITIAL_GREETING.content },
                { role: 'user', content: 'Hello again' },
                { role: 'assistant', content: 'Welcome back. Ask me about any ticker.' },
            ]),
        );

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

        // Only the live assistant answer may offer promotion, never the restored greeting.
        expect(screen.getAllByText('Promote to Memory')).toHaveLength(1);
    });

    it('strips the original waved greeting that older histories open with', () => {
        // The greeting shipped in August read "👋 Welcome to the **Benchify Investment Chat
        // Gateway**!"; matching it by exact text would leave that paragraph on screen.
        localStorage.setItem(
            STORAGE_KEY,
            JSON.stringify([
                {
                    role: 'assistant',
                    content:
                        '👋 Welcome to the **Benchify Investment Chat Gateway**!\n\nI have direct read access to your PostgreSQL database.',
                },
                { role: 'user', content: 'What does NVO look like?' },
            ]),
        );

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

        expect(screen.queryByText(/Welcome to the/i)).toBeNull();
        expect(screen.getByText('What does NVO look like?')).toBeInTheDocument();
        // Still a conversation, so the empty-state grid stays hidden.
        expect(screen.queryByRole('heading', { name: /suggested inquiries/i })).toBeNull();
    });

    it('renders no conversation region before the first question', () => {
        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

        // An empty transcript box is the layout shift this page exists to avoid.
        expect(screen.queryByRole('log')).toBeNull();
        expect(document.querySelectorAll('[data-chat-card] .overflow-y-auto')).toHaveLength(1);
    });

    it('bounds the conversation panel once a message exists', async () => {
        (sendChatMessageFn as unknown as ReturnType<typeof vi.fn>).mockResolvedValue({
            role: 'assistant',
            content: 'Bounded-panel answer.',
        });

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);
        fireEvent.change(composer(), { target: { value: 'Hello' } });
        fireEvent.click(screen.getByRole('button', SEND));

        await waitFor(() => {
            expect(screen.getByText('Bounded-panel answer.')).toBeInTheDocument();
        });

        const card = document.querySelector('[data-chat-card]');
        // A `min-height` beside the cap would outrank it on a short phone viewport.
        expect(card?.className).not.toContain('min-h-');
        expect(card?.className).toBe(chatFrameClass(true, true));
        expect(screen.getByRole('log')).toBeInTheDocument();
    });

    it('submits with Ctrl+Enter, as the composer copy promises', async () => {
        (sendChatMessageFn as unknown as ReturnType<typeof vi.fn>).mockResolvedValue({
            role: 'assistant',
            content: 'Keyboard answer.',
        });

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

        fireEvent.change(composer(), { target: { value: 'Keyboard question' } });
        fireEvent.keyDown(composer(), { key: 'Enter', ctrlKey: true });

        expect(sendChatMessageFn).toHaveBeenCalledTimes(1);
        expect(sendChatMessageFn).toHaveBeenCalledWith({
            data: {
                messages: expect.arrayContaining([
                    expect.objectContaining({ content: 'Keyboard question' }),
                ]),
                requestId: expect.any(String),
            },
        });

        await waitFor(() => {
            expect(screen.getByText('Keyboard answer.')).toBeInTheDocument();
        });
    });

    it('moves focus to the composer after an inquiry is selected', () => {
        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

        fireEvent.click(
            screen.getByRole('button', {
                name: /Should I invest in NVO based on current memories/i,
            }),
        );

        expect(composer()).toHaveFocus();
    });

    it('never sends a whitespace-only prompt', () => {
        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

        fireEvent.change(composer(), { target: { value: '   ' } });
        expect(screen.getByRole('button', SEND)).toBeDisabled();

        fireEvent.keyDown(composer(), { key: 'Enter', ctrlKey: true });
        expect(sendChatMessageFn).not.toHaveBeenCalled();
    });

    it('rolls a failed turn back, announces it, and resends it only once', async () => {
        const send = sendChatMessageFn as unknown as ReturnType<typeof vi.fn>;
        send.mockRejectedValueOnce(new Error('Proxy unavailable'));

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);
        fireEvent.change(composer(), { target: { value: 'Does NVO still qualify?' } });
        fireEvent.click(screen.getByRole('button', SEND));

        await waitFor(() => {
            expect(screen.getByRole('alert')).toHaveTextContent('Proxy unavailable');
        });
        // The question moves back to the composer and the optimistic turn is discarded, so
        // nothing unanswered is persisted and the retry cannot duplicate it.
        expect(composer().value).toBe('Does NVO still qualify?');
        expect(screen.getByRole('button', SEND)).toBeEnabled();
        expect(localStorage.getItem(STORAGE_KEY)).toBeNull();

        send.mockResolvedValueOnce({ role: 'assistant', content: 'Retried answer.' });
        fireEvent.click(screen.getByRole('button', SEND));

        await waitFor(() => {
            expect(screen.getByText('Retried answer.')).toBeInTheDocument();
        });
        const retried = send.mock.calls.at(-1)?.[0] as {
            data: { messages: Array<{ role: string; content: string }> };
        };
        expect(retried.data.messages.filter((m) => m.role === 'user')).toHaveLength(1);
    });

    it('counts a dropped connection as a network error, not a server error', () => {
        expect(isConnectionDrop(new TypeError('Failed to fetch'))).toBe(true);
        expect(
            isConnectionDrop(new TypeError('NetworkError when attempting to fetch resource.')),
        ).toBe(true);
        expect(isConnectionDrop(new Error('Proxy unavailable'))).toBe(false);
        expect(isConnectionDrop(new TypeError('Cannot read properties of undefined'))).toBe(false);
    });

    it('retries a dropped connection with the same requestId and recovers the answer', async () => {
        vi.useFakeTimers();
        try {
            const send = sendChatMessageFn as unknown as ReturnType<typeof vi.fn>;
            send.mockRejectedValueOnce(new TypeError('Failed to fetch')).mockResolvedValueOnce({
                role: 'assistant',
                content: 'Recovered after the drop.',
            });

            render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);
            fireEvent.change(composer(), {
                target: { value: 'Did the connection survive?' },
            });
            fireEvent.click(screen.getByRole('button', SEND));

            await act(async () => {
                await Promise.resolve();
            });
            expect(send).toHaveBeenCalledTimes(1);
            expect(screen.getByText(/reconnecting to benchify ai/i)).toBeInTheDocument();

            await act(async () => {
                await vi.advanceTimersByTimeAsync(700);
            });

            expect(send).toHaveBeenCalledTimes(2);
            expect(screen.getByText('Recovered after the drop.')).toBeInTheDocument();
            expect(screen.queryByRole('alert')).toBeNull();
            const requestIds = send.mock.calls.map(
                ([arg]) => (arg as { data: { requestId: string } }).data.requestId,
            );
            expect(requestIds[1]).toBe(requestIds[0]);
        } finally {
            vi.useRealTimers();
        }
    });

    it('gives up after the retry budget with a readable message and reuses the turn on manual send', async () => {
        vi.useFakeTimers();
        try {
            const send = sendChatMessageFn as unknown as ReturnType<typeof vi.fn>;
            send.mockRejectedValue(new TypeError('Failed to fetch'));

            render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);
            fireEvent.change(composer(), { target: { value: 'Still there?' } });
            fireEvent.click(screen.getByRole('button', SEND));

            for (const delay of CHAT_NETWORK_RETRY_DELAYS_MS) {
                await act(async () => {
                    await Promise.resolve();
                    await vi.advanceTimersByTimeAsync(delay);
                });
            }

            expect(send).toHaveBeenCalledTimes(CHAT_NETWORK_RETRY_DELAYS_MS.length + 1);
            expect(screen.getByRole('alert')).toHaveTextContent(CHAT_NETWORK_LOST_MESSAGE);
            expect(composer().value).toBe('Still there?');

            const failedRequestId = (send.mock.calls[0][0] as { data: { requestId: string } }).data
                .requestId;

            send.mockResolvedValueOnce({ role: 'assistant', content: 'Picked back up.' });
            fireEvent.click(screen.getByRole('button', SEND));

            await act(async () => {
                await Promise.resolve();
            });
            expect(screen.getByText('Picked back up.')).toBeInTheDocument();
            const lastRequestId = (send.mock.calls.at(-1)?.[0] as { data: { requestId: string } })
                .data.requestId;
            expect(lastRequestId).toBe(failedRequestId);
        } finally {
            vi.useRealTimers();
        }
    });

    it('scrolls only the transcript on first paint, never the document', () => {
        const original = Element.prototype.scrollIntoView;
        const spy = vi.fn();
        Element.prototype.scrollIntoView = spy;
        try {
            localStorage.setItem(
                STORAGE_KEY,
                JSON.stringify([
                    { role: 'user', content: 'Restored question' },
                    { role: 'assistant', content: 'Restored answer' },
                ]),
            );

            render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

            // Scrolling the sentinel into view walked every ancestor and yanked the page to
            // its maximum on load; the transcript scrolls itself instead.
            expect(spy).not.toHaveBeenCalled();
        } finally {
            if (original) {
                Element.prototype.scrollIntoView = original;
            } else {
                Reflect.deleteProperty(Element.prototype, 'scrollIntoView');
            }
        }
    });

    it('pluralises the tool-call count', async () => {
        (sendChatMessageFn as unknown as ReturnType<typeof vi.fn>).mockResolvedValue({
            role: 'assistant',
            content: 'Two-tool answer.',
            tool_traces: [
                { tool_name: 'search_memories_and_theses', summary: 'Two memories' },
                { tool_name: 'get_stock_context_and_trades', summary: 'Three trades' },
            ],
        });

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);
        fireEvent.change(composer(), { target: { value: 'Two tools' } });
        fireEvent.click(screen.getByRole('button', SEND));

        await waitFor(() => {
            expect(screen.getByText(/2 tool calls/i)).toBeInTheDocument();
            expect(screen.getByText('Two memories')).toBeInTheDocument();
            expect(screen.getByText('Three trades')).toBeInTheDocument();
        });
    });

    it('offers follow-ups only under the newest assistant answer', () => {
        localStorage.setItem(
            STORAGE_KEY,
            JSON.stringify([
                {
                    role: 'assistant',
                    content: 'Older answer.',
                    suggested_questions: ['OLDER question that must not render'],
                },
                { role: 'user', content: 'Then what?' },
                {
                    role: 'assistant',
                    content: 'Newest answer.',
                    suggested_questions: ['NEWEST question that may render'],
                },
            ]),
        );

        render(<ChatPage user={{ email: 'g.vega.cl@gmail.com' }} />);

        expect(screen.getByText('NEWEST question that may render')).toBeInTheDocument();
        expect(screen.queryByText('OLDER question that must not render')).toBeNull();
    });

    it('pins the composer tokens its skeleton twin shares', () => {
        // The parity loop derives expectations from the constant itself, so the tokens that
        // carry meaning are named here, independently.
        expect(CHAT_INPUT_BOX_CLASS).toContain('placeholder:text-voxel-muted');
        expect(CHAT_INPUT_BOX_CLASS).toContain('focus:border-accent');
        expect(CHAT_INPUT_BOX_CLASS).toContain('disabled:opacity-50');
        expect(CHAT_INPUT_BOX_CLASS).toContain('h-24');
        expect(CHAT_INPUT_BOX_CLASS).toContain('resize-none');
    });
});
