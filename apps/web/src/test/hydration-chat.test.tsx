import { render } from '@testing-library/react';
import ReactDOMServer from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import {
    CHAT_CONTEXT_CHIPS,
    CHAT_INPUT_BOX_CLASS,
    CHAT_SHELL_CLASS,
    ChatFrameSkeleton,
    chatFrameClass,
} from '~/features/chat/ChatFrame';
import { ChatPage } from '~/features/chat/ChatPage';
import { SUGGESTED_RESEARCH_PROMPTS } from '~/features/chat/chat-types';

/**
 * The chat terminal seeds its message list from `localStorage`, which the server cannot
 * read, so `/chat` ships a client-only panel with a frame skeleton as its SSR payload.
 * These checks live in their own file because inlining them took `hydration.test.tsx` to
 * 802 lines, past the 800-line ceiling enforced by `agentic-fitness.test.ts`.
 *
 * The suite cannot reproduce the original #418 directly: the hydration helper calls
 * `renderToString` inside jsdom, where `window` exists, so an unguarded terminal renders
 * the same tree in both passes. These checks therefore assert the two properties that do
 * distinguish the fixed build — the SSR payload and the skeleton's shared classes — and
 * the payload test fails if the client-only boundary is removed.
 */

vi.mock('~/features/chat/chat-server', () => ({
    sendChatMessageFn: vi.fn(),
    distillChatMemoryFn: vi.fn(),
    saveChatMemoryFn: vi.fn(),
}));

const STORAGE_KEY = 'benchify_chat_messages_v2';

describe('Chat page SSR payload', () => {
    it('carries the skeleton, never the stored conversation or live chrome', () => {
        localStorage.setItem(
            STORAGE_KEY,
            JSON.stringify([{ role: 'assistant', content: 'STORED-MARKER answer' }]),
        );

        try {
            const html = ReactDOMServer.renderToString(<ChatPage user={null} />);

            expect(html).not.toContain('STORED-MARKER');
            // The frame announces itself instead of staying silent to assistive tech.
            expect(html).toContain('Loading conversation');
            // The twin mirrors the composer copy (transparent) so the frame keeps its
            // hydrated height, but the live controls belong to the client-only panel.
            expect(html).not.toContain('<input');
            expect(html).not.toContain('<textarea');
            expect(html).not.toContain('<form');
            // The panel is client-only, so a JS-blocked visitor needs to be told why.
            expect(html).toContain('This terminal needs JavaScript');
        } finally {
            localStorage.removeItem(STORAGE_KEY);
        }
    });
});

describe('Chat frame skeleton parity', () => {
    it('uses the shared shell and card classes, so it cannot drift from the live terminal', () => {
        const { container } = render(<ChatFrameSkeleton isFullPage={true} />);

        // Catches a hardcoded height or width that would shift the page on swap.
        expect(container.firstElementChild?.className).toBe(CHAT_SHELL_CLASS);
        expect(container.querySelector('[data-chat-card]')?.className).toBe(
            chatFrameClass(true, false),
        );
    });

    it('reserves no message area before the first question', () => {
        const { container } = render(<ChatFrameSkeleton isFullPage={true} />);

        // A fresh conversation has no messages, so the twin must not claim a scroll region:
        // an empty transcript box would push the composer below the fold on a phone.
        expect(container.querySelector('.overflow-y-auto.p-4')).toBeNull();
    });

    it('mirrors the composer box and its clipped placeholder', () => {
        const { container } = render(<ChatFrameSkeleton isFullPage={true} />);

        const box = container.querySelector('[data-chat-input-box]');
        expect(box?.className).toBe(CHAT_INPUT_BOX_CLASS);

        // The live control is a fixed-height textarea; a wrapping placeholder would grow the
        // composer and shift the swap, so the twin clips instead.
        const placeholder = box?.querySelector('span');
        expect(placeholder?.className).toContain('truncate');
        expect(placeholder?.textContent?.trim().length).toBeGreaterThan(0);

        for (const chip of CHAT_CONTEXT_CHIPS) {
            expect(container.textContent).toContain(chip.label);
        }
    });

    it('reserves the inquiry grid, so hydration does not add a page block', () => {
        const { container } = render(<ChatFrameSkeleton isFullPage={true} />);

        // The live empty state renders the grid below the card; if the twin omitted it, the
        // document height would jump and the block would pop in after hydration.
        for (const prompt of SUGGESTED_RESEARCH_PROMPTS) {
            expect(container.textContent).toContain(prompt);
        }
        expect(container.querySelectorAll('[data-chat-card] + div button')).toHaveLength(
            SUGGESTED_RESEARCH_PROMPTS.length,
        );
    });

    it('keeps every skeleton control out of the tab order', () => {
        const { container } = render(<ChatFrameSkeleton isFullPage={true} />);

        // Tabbable content inside an aria-hidden subtree is an accessibility violation, so
        // nothing in the twin may be reachable by keyboard — enumerate controls, not buttons.
        const controls = Array.from(
            container.querySelectorAll('button, a, input, textarea, select, [tabindex]'),
        );
        expect(controls.length).toBeGreaterThan(0);
        for (const control of controls) {
            expect((control as HTMLElement).tabIndex).toBe(-1);
        }
    });
});
