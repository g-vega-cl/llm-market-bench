import { ATMOSPHERE_PHASES } from '@llm-market-bench/ui-design-system';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CedarRidgeBackdrop, type CedarRidgeBackdropProps } from './CedarRidgeBackdrop';

function mockMatchMedia({
    reduced = false,
    finePointer = true,
}: {
    reduced?: boolean;
    finePointer?: boolean;
} = {}) {
    Object.defineProperty(window, 'matchMedia', {
        writable: true,
        value: vi.fn().mockImplementation((query: string) => ({
            matches:
                query === '(prefers-reduced-motion: reduce)'
                    ? reduced
                    : query === '(hover: hover) and (pointer: fine)'
                      ? finePointer
                      : false,
            media: query,
            onchange: null,
            addListener: vi.fn(),
            removeListener: vi.fn(),
            addEventListener: vi.fn(),
            removeEventListener: vi.fn(),
            dispatchEvent: vi.fn(),
        })),
    });
}

function parseTranslate3d(transform: string): { x: number; y: number } {
    const match = transform.match(/translate3d\(([-\d.]+)px,\s*([-\d.]+)px,\s*0(?:px)?\)/);
    if (!match) return { x: 0, y: 0 };
    return { x: Number(match[1]), y: Number(match[2]) };
}

async function nextFrame() {
    await new Promise<void>((resolve) => {
        requestAnimationFrame(() => {
            resolve();
        });
    });
}

function renderBackdrop(overrides: Partial<CedarRidgeBackdropProps> = {}) {
    return render(<CedarRidgeBackdrop atmosphere="dusk" motion="running" {...overrides} />);
}

describe('CedarRidgeBackdrop (planes, atmosphere exposure, drift and pause)', () => {
    beforeEach(() => {
        mockMatchMedia({ reduced: false, finePointer: true });
    });

    afterEach(() => {
        vi.restoreAllMocks();
    });

    it('renders six depth planes with the moon and meadow fauna', () => {
        const { container } = renderBackdrop();
        const root = screen.getByTestId('cedar-ridge-backdrop');

        expect(root).toHaveAttribute('data-world', 'cedar-ridge');
        expect(root).toHaveAttribute('data-atmosphere', 'dusk');
        expect(root).toHaveAttribute('data-motion', 'running');
        expect(container.querySelectorAll('.cr-layer')).toHaveLength(6);
        expect(container.querySelector('.cr-celestial')).not.toBeNull();
        expect(container.querySelector('.cr-bot')).not.toBeNull();
        expect(container.querySelector('.cr-fox')).not.toBeNull();
        expect(container.querySelectorAll('.cr-firefly')).toHaveLength(4);
    });

    it('carries the atmosphere phase onto the root for exposure-only styling', () => {
        for (const phase of ATMOSPHERE_PHASES) {
            const { unmount } = renderBackdrop({ atmosphere: phase });
            expect(screen.getByTestId('cedar-ridge-backdrop')).toHaveAttribute(
                'data-atmosphere',
                phase,
            );
            unmount();
        }
    });

    it('carries the derived motion onto the root so CSS can freeze every loop', () => {
        const { rerender } = renderBackdrop();
        expect(screen.getByTestId('cedar-ridge-backdrop')).toHaveAttribute(
            'data-motion',
            'running',
        );

        rerender(<CedarRidgeBackdrop atmosphere="dusk" motion="paused" />);
        expect(screen.getByTestId('cedar-ridge-backdrop')).toHaveAttribute('data-motion', 'paused');

        rerender(<CedarRidgeBackdrop atmosphere="dusk" motion="reduced" />);
        expect(screen.getByTestId('cedar-ridge-backdrop')).toHaveAttribute(
            'data-motion',
            'reduced',
        );
    });

    it('walks its meadow by default and stands still when the bot is not live', () => {
        const { rerender, container } = renderBackdrop();
        const root = screen.getByTestId('cedar-ridge-backdrop');

        expect(root).toHaveAttribute('data-fauna', 'walking');
        expect(container.querySelectorAll('.cr-beacon')).toHaveLength(2);

        rerender(<CedarRidgeBackdrop atmosphere="dusk" motion="running" fauna="standby" />);
        expect(screen.getByTestId('cedar-ridge-backdrop')).toHaveAttribute('data-fauna', 'standby');
    });

    it('writes pointer drift directly onto each .cr-layer without root CSS variables', async () => {
        const { container } = renderBackdrop();
        const root = screen.getByTestId('cedar-ridge-backdrop');
        const layers = Array.from(container.querySelectorAll<HTMLElement>('.cr-layer'));

        await act(async () => {
            fireEvent.pointerMove(window, { clientX: 0, clientY: 0, pointerType: 'mouse' });
            await nextFrame();
            await nextFrame();
        });

        expect(root.style.getPropertyValue('--cr-px')).toBe('');
        expect(root.style.getPropertyValue('--cr-py')).toBe('');
        const meadow = parseTranslate3d(layers[5].style.transform);
        expect(meadow.x).toBeGreaterThan(0);
        expect(meadow.y).toBeGreaterThan(0);
    });

    it('skips pointer and scroll drift on touch / coarse-pointer devices', async () => {
        mockMatchMedia({ reduced: false, finePointer: false });
        Object.defineProperty(window, 'scrollY', { value: 900, configurable: true });
        try {
            const { container } = renderBackdrop();
            const layers = Array.from(container.querySelectorAll<HTMLElement>('.cr-layer'));

            await act(async () => {
                fireEvent.pointerMove(window, { clientX: 0, clientY: 0, pointerType: 'touch' });
                fireEvent.scroll(window);
                await nextFrame();
                await nextFrame();
            });

            expect(layers[5].style.transform).toBe('');
        } finally {
            Object.defineProperty(window, 'scrollY', { value: 0, configurable: true });
        }
    });

    it('pauses drift writes while offscreen via IntersectionObserver', async () => {
        const originalIO = globalThis.IntersectionObserver;
        let triggerIO: ((isIntersecting: boolean) => void) | null = null;
        class MockIO implements IntersectionObserver {
            readonly root = null;
            readonly rootMargin = '';
            readonly thresholds = [];
            constructor(private readonly cb: IntersectionObserverCallback) {}
            observe(target: Element) {
                triggerIO = (isIntersecting: boolean) => {
                    this.cb([{ isIntersecting, target } as IntersectionObserverEntry], this);
                };
            }
            unobserve() {}
            disconnect() {}
            takeRecords() {
                return [];
            }
        }
        globalThis.IntersectionObserver = MockIO as unknown as typeof IntersectionObserver;
        try {
            const { container } = renderBackdrop();
            const layers = Array.from(container.querySelectorAll<HTMLElement>('.cr-layer'));

            await act(async () => {
                triggerIO?.(false);
                fireEvent.pointerMove(window, { clientX: 0, clientY: 0, pointerType: 'mouse' });
                await nextFrame();
                await nextFrame();
            });

            expect(layers[5].style.transform).toBe('');

            await act(async () => {
                triggerIO?.(true);
                fireEvent.pointerMove(window, { clientX: 0, clientY: 0, pointerType: 'mouse' });
                await nextFrame();
                await nextFrame();
            });

            expect(parseTranslate3d(layers[5].style.transform).x).toBeGreaterThan(0);
        } finally {
            globalThis.IntersectionObserver = originalIO;
        }
    });

    it('ignores pointer drift while paused and settles back to centre', async () => {
        const { container } = renderBackdrop({ motion: 'paused' });
        const layers = Array.from(container.querySelectorAll<HTMLElement>('.cr-layer'));

        await act(async () => {
            fireEvent.pointerMove(window, { clientX: 10, clientY: 10, pointerType: 'mouse' });
            await nextFrame();
            await nextFrame();
        });

        expect(parseTranslate3d(layers[5].style.transform)).toEqual({ x: 0, y: 0 });
    });

    it('settles without a pointer sample when the OS asks for reduced motion', async () => {
        mockMatchMedia({ reduced: true, finePointer: true });
        const { container } = renderBackdrop({ motion: 'reduced' });
        const layers = Array.from(container.querySelectorAll<HTMLElement>('.cr-layer'));

        await act(async () => {
            fireEvent.pointerMove(window, { clientX: 1500, clientY: 900, pointerType: 'mouse' });
            await nextFrame();
            await nextFrame();
        });

        expect(parseTranslate3d(layers[5].style.transform)).toEqual({ x: 0, y: 0 });
    });

    it('derives the scroll offset instead of accumulating it and anchors the forest floor', async () => {
        Object.defineProperty(window, 'scrollY', { value: 900, configurable: true });

        try {
            const { container } = renderBackdrop();
            const layers = Array.from(container.querySelectorAll<HTMLElement>('.cr-layer'));

            await act(async () => {
                for (let i = 0; i < 6; i += 1) {
                    fireEvent.scroll(window);
                    await nextFrame();
                }
            });

            // 900px is past the 400px range, so scroll term is -18 * depth (0.74 for meadow = -13.32px).
            expect(parseTranslate3d(layers[5].style.transform).y).toBeCloseTo(-18 * 0.74, 1);
            // Forest floor (Plane 4, index 4) stays anchored vertically at y = 0.
            expect(parseTranslate3d(layers[4].style.transform).y).toBe(0);
        } finally {
            Object.defineProperty(window, 'scrollY', { value: 0, configurable: true });
        }
    });

    it('settles to centre while the document is hidden', async () => {
        Object.defineProperty(document, 'hidden', { value: true, configurable: true });

        try {
            const { container } = renderBackdrop();
            const layers = Array.from(container.querySelectorAll<HTMLElement>('.cr-layer'));

            await act(async () => {
                fireEvent.pointerMove(window, {
                    clientX: 1500,
                    clientY: 900,
                    pointerType: 'mouse',
                });
                document.dispatchEvent(new Event('visibilitychange'));
                await nextFrame();
                await nextFrame();
            });

            expect(parseTranslate3d(layers[5].style.transform)).toEqual({ x: 0, y: 0 });
        } finally {
            Object.defineProperty(document, 'hidden', { value: false, configurable: true });
        }
    });
});
