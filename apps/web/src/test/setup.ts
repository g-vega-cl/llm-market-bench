import '@testing-library/jest-dom';

/**
 * jsdom has no layout engine: `getBoundingClientRect()` returns zeros and
 * `ResizeObserver` does not exist. Components that draw into an SVG read their
 * box size, so they get a stubbed one here — 800 x 400, the size the comparison
 * chart used to hardcode — and a test that needs another size overrides this.
 */
if (typeof globalThis.ResizeObserver === 'undefined') {
    class StubResizeObserver implements ResizeObserver {
        private readonly callback: ResizeObserverCallback;

        constructor(callback: ResizeObserverCallback) {
            this.callback = callback;
        }

        observe(target: Element) {
            this.callback(
                [
                    {
                        target,
                        contentRect: {
                            width: 800,
                            height: 400,
                            top: 0,
                            left: 0,
                            bottom: 400,
                            right: 800,
                            x: 0,
                            y: 0,
                            toJSON: () => ({}),
                        },
                        borderBoxSize: [],
                        contentBoxSize: [],
                        devicePixelContentBoxSize: [],
                    } as unknown as ResizeObserverEntry,
                ],
                this,
            );
        }

        unobserve() {}
        disconnect() {}
    }

    globalThis.ResizeObserver = StubResizeObserver;
}
