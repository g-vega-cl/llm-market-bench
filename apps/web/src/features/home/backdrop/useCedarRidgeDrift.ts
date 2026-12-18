import { useEffect, useRef } from 'react';

/** Pointer travel, in px, at depth 1. Layers scale this by their own depth. */
const POINTER_PX = 56;
/** Extra downward drift contributed by page scroll, in px, at depth 1. */
const SCROLL_PX = 18;
/** Scroll distance over which the scroll term reaches full strength. */
const SCROLL_RANGE_PX = 400;

interface DriftLayer {
    el: HTMLElement;
    depth: number;
    anchorBottom: boolean;
}

function collectDriftLayers(root: HTMLElement): DriftLayer[] {
    return Array.from(root.querySelectorAll<HTMLElement>('.cr-layer')).map((el) => ({
        el,
        depth: Number.parseFloat(el.dataset.depth ?? '0') || 0,
        anchorBottom: el.dataset.anchorBottom === 'true',
    }));
}

function applyLayerTransforms(layers: DriftLayer[], x: number, y: number) {
    for (const layer of layers) {
        const dx = (x * layer.depth).toFixed(2);
        const dy = layer.anchorBottom ? '0' : (y * layer.depth).toFixed(2);
        layer.el.style.transform = `translate3d(${dx}px, ${dy}px, 0)`;
    }
}

function clearLayerTransforms(layers: DriftLayer[]) {
    for (const layer of layers) {
        layer.el.style.transform = '';
    }
}

function observeBackdropVisibility(
    root: HTMLElement,
    onChange: (visible: boolean) => void,
): IntersectionObserver | null {
    if (typeof IntersectionObserver !== 'function') return null;
    const observer = new IntersectionObserver((entries) => {
        const entry = entries[entries.length - 1];
        if (entry) onChange(entry.isIntersecting);
    });
    observer.observe(root);
    return observer;
}

/**
 * Applies parallax drift directly to each `.cr-layer` node (`transform`) instead
 * of mutating CSS custom properties on the parent root, avoiding full-subtree
 * style recalculation on every frame.
 *
 * The offset is **derived, never accumulated**: `pointerX`/`pointerY` hold the
 * last mouse pointer sample, and `write()` recomputes each layer's transform
 * from that sample *plus* the current `scrollY`.
 *
 * Nothing moves on coarse/touch pointers (`(hover: hover) and (pointer: fine)`
 * required), while offscreen (`IntersectionObserver`), while paused, while the
 * document is hidden, or under `prefers-reduced-motion`.
 */
export function useCedarRidgeDrift(paused: boolean) {
    const ref = useRef<HTMLDivElement>(null);

    useEffect(() => {
        const root = ref.current;
        if (!root) return;

        const layers = collectDriftLayers(root);
        const match =
            typeof window.matchMedia === 'function' ? window.matchMedia.bind(window) : null;
        const finePointer = match ? match('(hover: hover) and (pointer: fine)') : null;
        if (finePointer && !finePointer.matches) {
            clearLayerTransforms(layers);
            return;
        }

        const reduce = match ? match('(prefers-reduced-motion: reduce)') : null;
        let frame = 0;
        let pointerX = 0;
        let pointerY = 0;
        let isVisible = true;

        const frozen = () => paused || (reduce?.matches ?? false) || document.hidden || !isVisible;
        const scrollTerm = () => Math.min(1, window.scrollY / SCROLL_RANGE_PX) * SCROLL_PX;

        const cancelPending = () => {
            if (frame !== 0) {
                cancelAnimationFrame(frame);
                frame = 0;
            }
        };

        const write = () => {
            frame = 0;
            if (frozen()) {
                clearLayerTransforms(layers);
                return;
            }
            applyLayerTransforms(layers, pointerX, pointerY - scrollTerm());
        };

        const schedule = () => {
            if (frame === 0) frame = requestAnimationFrame(write);
        };

        const onPointer = (event: PointerEvent) => {
            if ((event.pointerType && event.pointerType !== 'mouse') || frozen()) return;
            pointerX = -(event.clientX / window.innerWidth - 0.5) * POINTER_PX;
            pointerY = -(event.clientY / window.innerHeight - 0.5) * POINTER_PX * 0.5;
            schedule();
        };

        const onScroll = () => {
            if (!frozen()) schedule();
        };

        const onVisibilityToggle = (nextVisible: boolean) => {
            if (nextVisible === isVisible) return;
            isVisible = nextVisible;
            if (!isVisible) {
                cancelPending();
                clearLayerTransforms(layers);
                return;
            }
            schedule();
        };

        const observer = observeBackdropVisibility(root, onVisibilityToggle);
        if (frozen()) clearLayerTransforms(layers);

        window.addEventListener('pointermove', onPointer, { passive: true });
        window.addEventListener('scroll', onScroll, { passive: true });
        document.addEventListener('visibilitychange', schedule);
        reduce?.addEventListener('change', schedule);

        return () => {
            observer?.disconnect();
            window.removeEventListener('pointermove', onPointer);
            window.removeEventListener('scroll', onScroll);
            document.removeEventListener('visibilitychange', schedule);
            reduce?.removeEventListener('change', schedule);
            cancelPending();
        };
    }, [paused]);

    return ref;
}
