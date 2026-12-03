import { Button } from '@llm-market-bench/ui-design-system';
import { useEffect, useRef, useState } from 'react';

type CopyState = 'idle' | 'copied' | 'failed';

function CopyIcon() {
    return (
        <svg
            className="w-4 h-4 shrink-0"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
        >
            <rect x="9" y="9" width="12" height="12" rx="2" ry="2" />
            <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
        </svg>
    );
}

interface CopyPromptButtonProps {
    text: string;
    /** Defaults to "Copy prompt"; a section can name its own subject. */
    label?: string;
    ariaLabel?: string;
}

/**
 * Copies a prompt to the clipboard and reports the result in place.
 *
 * The clipboard API is unavailable outside secure contexts and may be denied, so
 * a failure is a visible state rather than a silent no-op: the label becomes
 * "Copy failed" and the raw text stays selectable beside it.
 */
export function CopyPromptButton({
    text,
    label = 'Copy prompt',
    ariaLabel = 'Copy prompt to clipboard',
}: CopyPromptButtonProps) {
    const [state, setState] = useState<CopyState>('idle');
    const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

    useEffect(
        () => () => {
            if (timer.current) clearTimeout(timer.current);
        },
        [],
    );

    const handleCopy = async () => {
        try {
            if (!navigator.clipboard) throw new Error('clipboard unavailable');
            await navigator.clipboard.writeText(text);
            setState('copied');
        } catch {
            setState('failed');
        }
        if (timer.current) clearTimeout(timer.current);
        timer.current = setTimeout(() => setState('idle'), 2000);
    };

    const buttonLabel = state === 'copied' ? 'Copied' : state === 'failed' ? 'Copy failed' : label;
    const announcement =
        state === 'copied' ? 'Prompt copied' : state === 'failed' ? 'Copy failed' : '';

    return (
        <div className="flex flex-wrap items-center gap-2">
            <Button
                type="button"
                size="sm"
                variant="outline"
                colorScheme="neutral"
                leftIcon={<CopyIcon />}
                onClick={handleCopy}
                aria-label={ariaLabel}
            >
                {buttonLabel}
            </Button>
            <span role="status" aria-live="polite" className="sr-only">
                {announcement}
            </span>
        </div>
    );
}
