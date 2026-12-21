import * as React from 'react';

export interface FrameSize {
    width: number;
    height: number;
}

/**
 * Reads a drawing surface's own box size, rounded to whole pixels so a
 * sub-pixel resize does not redraw.
 *
 * This is the one measurement design-spec §1.1 allows outside canvas/WebGL: a
 * chart that draws in CSS pixels has to know its box, because type inside a
 * scaled `viewBox` is measured in user units and cannot be pinned to 12px. It
 * measures the drawing, never the layout.
 */
const useIsomorphicLayoutEffect =
    typeof window !== 'undefined' ? React.useLayoutEffect : React.useEffect;

export function useChartFrameSize(): {
    frameRef: React.RefObject<HTMLDivElement | null>;
    size: FrameSize;
} {
    const frameRef = React.useRef<HTMLDivElement>(null);
    const [size, setSize] = React.useState<FrameSize>({ width: 0, height: 0 });

    useIsomorphicLayoutEffect(() => {
        const frame = frameRef.current;
        if (!frame) return;

        const observer = new ResizeObserver((entries) => {
            const rect = entries[0]?.contentRect;
            if (!rect) return;
            const width = Math.round(rect.width);
            const height = Math.round(rect.height);
            setSize((prev) =>
                prev.width === width && prev.height === height ? prev : { width, height },
            );
        });
        observer.observe(frame);
        return () => observer.disconnect();
    }, []);

    return { frameRef, size };
}
