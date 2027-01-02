import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { getVisibleBarRange, SPYCandlestickChart } from './SPYCandlestickChart';

const mockBars = [
    {
        time: '2026-10-29T14:00:00Z',
        open: 580.0,
        high: 581.5,
        low: 579.5,
        close: 581.0,
        volume: 12000,
    },
    {
        time: '2026-10-29T14:01:00Z',
        open: 581.0,
        high: 582.0,
        low: 580.5,
        close: 580.8,
        volume: 15000,
    },
    {
        time: '2026-10-29T14:02:00Z',
        open: 580.8,
        high: 583.0,
        low: 580.6,
        close: 582.5,
        volume: 22000,
    },
];

const mockTrades = [
    {
        time: '2026-10-29T14:02:00Z',
        action: 'BUY' as const,
        price: 582.5,
        shares: 15,
    },
];

describe('SPYCandlestickChart', () => {
    it('renders empty fallback grid and SVG frame when no bars provided', () => {
        const { container } = render(<SPYCandlestickChart bars={[]} />);
        expect(container.querySelector('svg')).toBeInTheDocument();
        expect(screen.getByText(/awaiting live spy market tape/i)).toBeInTheDocument();
        expect(screen.getByText(/syncing market tape/i)).toBeInTheDocument();
    });

    it('uses the BTC asset label in the empty fallback message for BTC/USD', () => {
        render(<SPYCandlestickChart ticker="BTC/USD" bars={[]} />);
        expect(screen.getByText(/awaiting live btc market tape/i)).toBeInTheDocument();
        expect(screen.queryByText(/awaiting live spy market tape/i)).not.toBeInTheDocument();
    });

    it('renders SVG chart with bars and trade marker', () => {
        const { container } = render(<SPYCandlestickChart bars={mockBars} trades={mockTrades} />);
        const svg = container.querySelector('svg');
        expect(svg).toBeInTheDocument();
        expect(screen.getByText('SPY 1m')).toBeInTheDocument();
        expect(screen.getByText(/Oct 29, 2026/)).toBeInTheDocument();
        // Candlestick bodies
        const candleRects = container.querySelectorAll('.candlestick-body');
        expect(candleRects.length).toBe(3);
        // Candlestick wicks
        const candleWicks = container.querySelectorAll('.candlestick-wick');
        expect(candleWicks.length).toBe(3);
        // Trade markers
        const markers = container.querySelectorAll('.trade-marker');
        expect(markers.length).toBe(1);
        expect(container.querySelector('.trade-marker--auto')).not.toBeNull();
    });

    it('renders auto triangles and Jev diamonds with legend, fill-price labels, and agent telemetry', () => {
        const mixedTrades = [
            {
                id: 'auto-1',
                time: '2026-10-29T14:02:00Z',
                action: 'BUY' as const,
                price: 582.5,
                shares: 15,
                agent: 'auto' as const,
            },
            {
                id: 'jev-1',
                time: '2026-10-29T14:02:00Z',
                action: 'SELL' as const,
                price: 97000.25,
                shares: 0.5,
                agent: 'Jev' as const,
            },
        ];
        const { container } = render(
            <SPYCandlestickChart ticker="BTC/USD" bars={mockBars} trades={mixedTrades} />,
        );

        const autoMarker = container.querySelector('.trade-marker--auto');
        const jevMarker = container.querySelector('.trade-marker--jev');
        expect(autoMarker).not.toBeNull();
        expect(jevMarker).not.toBeNull();
        expect(autoMarker?.getAttribute('data-agent')).toBe('auto');
        expect(jevMarker?.getAttribute('data-agent')).toBe('Jev');

        const autoPath = autoMarker?.querySelector('path')?.getAttribute('d') ?? '';
        const jevPath = jevMarker?.querySelector('path')?.getAttribute('d') ?? '';
        expect(autoPath).not.toBe(jevPath);
        expect(jevPath).toContain('L 6,0');

        const legend = screen.getByTestId('trade-marker-legend');
        expect(legend).toHaveTextContent('auto');
        expect(legend).toHaveTextContent('Jev');

        const priceLabels = [...container.querySelectorAll('.trade-marker-price')].map(
            (node) => node.textContent,
        );
        expect(priceLabels).toEqual(expect.arrayContaining(['$582.50', '$97,000.25']));

        if (jevMarker) fireEvent.click(jevMarker);
        const slot = screen.getByTestId('selected-trade-slot');
        expect(slot).toHaveTextContent(/AGENT:\s*Jev/);
    });

    it('staggers colliding fill-price labels for multiple trades on the same bar', () => {
        const sameBarTrades = [
            {
                id: 'same-a',
                time: '2026-10-29T14:02:10Z',
                action: 'BUY' as const,
                price: 582.1,
                shares: 10,
                agent: 'auto' as const,
            },
            {
                id: 'same-b',
                time: '2026-10-29T14:02:40Z',
                action: 'BUY' as const,
                price: 582.4,
                shares: 25,
                agent: 'Jev' as const,
            },
        ];
        const { container } = render(
            <SPYCandlestickChart bars={mockBars} trades={sameBarTrades} />,
        );
        const labels = [...container.querySelectorAll('.trade-marker-price')];
        expect(labels).toHaveLength(2);
        expect(labels[0]?.getAttribute('y')).not.toBe(labels[1]?.getAttribute('y'));
    });

    it('displays summary metrics bar above chart', () => {
        render(<SPYCandlestickChart bars={mockBars} />);
        expect(screen.getAllByText(/582.50/).length).toBeGreaterThanOrEqual(1);
    });

    it('matches trade with sub-minute seconds/milliseconds to the enclosing 1-minute bar', () => {
        const unalignedTrades = [
            {
                time: '2026-10-29T14:01:23.456Z',
                action: 'SELL' as const,
                price: 581.2,
                shares: 20,
            },
        ];
        const { container } = render(
            <SPYCandlestickChart bars={mockBars} trades={unalignedTrades} />,
        );
        const markers = container.querySelectorAll('.trade-marker');
        expect(markers.length).toBe(1);
    });

    it('offsets multiple trades occurring within the same 1-minute candlestick', () => {
        const multiTrades = [
            {
                time: '2026-10-29T14:02:10Z',
                action: 'BUY' as const,
                price: 582.1,
                shares: 10,
            },
            {
                time: '2026-10-29T14:02:40Z',
                action: 'BUY' as const,
                price: 582.4,
                shares: 25,
            },
        ];
        const { container } = render(<SPYCandlestickChart bars={mockBars} trades={multiTrades} />);
        const markers = container.querySelectorAll('.trade-marker');
        expect(markers.length).toBe(2);
        const transform1 = markers[0].getAttribute('transform');
        const transform2 = markers[1].getAttribute('transform');
        expect(transform1).not.toBe(transform2);
        const x1 = Number(transform1?.match(/translate\(([-\d.]+)/)?.[1]);
        const x2 = Number(transform2?.match(/translate\(([-\d.]+)/)?.[1]);
        expect(Math.abs(x1 - x2)).toBeGreaterThanOrEqual(14);
    });

    it('renders a virtualized window inside a horizontally scrollable pane beyond 60 bars', () => {
        const longBars = Array.from({ length: 300 }, (_, i) => ({
            time: `2026-10-29T${String(15 + Math.floor(i / 60)).padStart(2, '0')}:${String(i % 60).padStart(2, '0')}:00Z`,
            open: 580 + i * 0.05,
            high: 581 + i * 0.05,
            low: 579 + i * 0.05,
            close: 580.5 + i * 0.05,
            volume: 1000 + i * 10,
        }));
        const oldTrade = [
            {
                id: 'old-trade',
                time: longBars[5].time,
                action: 'BUY' as const,
                price: 580.5,
                shares: 10,
            },
        ];
        const { container } = render(<SPYCandlestickChart bars={longBars} trades={oldTrade} />);

        const initialCandles = container.querySelectorAll('.candlestick-body').length;
        expect(initialCandles).toBeGreaterThan(40);
        expect(initialCandles).toBeLessThan(300);
        expect(container.querySelectorAll('.trade-marker')).toHaveLength(0);

        const scrollPane = screen.getByTestId('candle-scroll');
        expect(scrollPane.className).toContain('overflow-x-auto');
        scrollPane.scrollLeft = 0;
        fireEvent.scroll(scrollPane);

        expect(container.querySelectorAll('.trade-marker')).toHaveLength(1);
        const chartSvgs = [...container.querySelectorAll('svg')].filter(
            (node) => !node.closest('[data-testid="trade-marker-legend"]'),
        );
        expect(chartSvgs).toHaveLength(2);
        expect(chartSvgs[1].getAttribute('aria-hidden')).toBe('true');

        const marker = container.querySelector('.trade-marker');
        expect(marker).not.toBeNull();
        if (marker) fireEvent.click(marker);
        expect(container.querySelectorAll('.trade-marker.is-selected')).toHaveLength(1);
        expect(screen.getByTestId('selected-trade-slot')).toBeInTheDocument();

        // Panning redraws the visible slice; the open trade's highlight must survive.
        scrollPane.scrollLeft = 40;
        fireEvent.scroll(scrollPane);
        const selectedAfterPan = container.querySelectorAll('.trade-marker.is-selected');
        expect(selectedAfterPan).toHaveLength(1);
        expect(selectedAfterPan[0]?.querySelector('path')?.getAttribute('stroke')).toBe('#92400e');
        expect(screen.getByTestId('selected-trade-slot')).toBeInTheDocument();
    });

    it('scales the price axis to visible bars instead of distant history extremes', () => {
        const bars = Array.from({ length: 300 }, (_, i) => {
            const isOldSpike = i < 90;
            const base = isOldSpike ? 400 : 580 + (i % 10) * 0.4;
            return {
                time: `2026-10-29T${String(15 + Math.floor(i / 60)).padStart(2, '0')}:${String(i % 60).padStart(2, '0')}:00Z`,
                open: base,
                high: Math.max(base + 0.5, isOldSpike ? 900 : base + 0.8),
                low: Math.min(base - 0.5, isOldSpike ? 300 : base - 0.8),
                close: base,
                volume: 1000 + i,
            };
        });
        const { container } = render(<SPYCandlestickChart bars={bars} />);
        const getAxisTicks = () =>
            [...container.querySelectorAll('svg')[1].querySelectorAll('text')]
                .map((node) => Number(node.textContent))
                .filter((value) => Number.isFinite(value));

        const rightEdgeTicks = getAxisTicks();
        expect(rightEdgeTicks.length).toBeGreaterThan(0);
        expect(Math.min(...rightEdgeTicks)).toBeGreaterThan(570);
        expect(Math.max(...rightEdgeTicks)).toBeLessThan(600);

        const scrollPane = screen.getByTestId('candle-scroll');
        scrollPane.scrollLeft = 0;
        fireEvent.scroll(scrollPane);

        const leftEdgeTicks = getAxisTicks();
        expect(Math.min(...leftEdgeTicks)).toBeLessThan(500);
        expect(Math.max(...leftEdgeTicks)).toBeGreaterThan(750);
    });

    it('computes visible bar ranges at the edges and for short histories', () => {
        expect(getVisibleBarRange(0, 0, 540, 528)).toEqual({ start: 0, end: 0 });
        expect(getVisibleBarRange(3, 0, 540, 528)).toEqual({ start: 0, end: 3 });
        const rightEdge = getVisibleBarRange(1440, 12485, 487, 12960);
        expect(rightEdge.end).toBe(1440);
        expect(rightEdge.start).toBeGreaterThan(1380);
        expect(rightEdge.start).toBeLessThan(1440);
    });

    it('opens and dismisses trade description slot on marker click with full telemetry and active highlight', () => {
        const testTrades = [
            {
                id: 't-1',
                time: '2026-10-29T14:02:15Z',
                action: 'BUY' as const,
                price: 582.5,
                shares: 100,
            },
        ];
        const { container } = render(<SPYCandlestickChart bars={mockBars} trades={testTrades} />);

        // Before click, no description slot
        expect(screen.queryByTestId('selected-trade-slot')).not.toBeInTheDocument();

        // Marker must have zero <title> tags to forbid native browser tooltips
        expect(container.querySelectorAll('.trade-marker title')).toHaveLength(0);

        // Marker must have accessible button role and hit target
        const marker = container.querySelector('.trade-marker');
        expect(marker).not.toBeNull();
        expect(marker?.getAttribute('role')).toBe('button');
        expect(marker?.getAttribute('tabindex')).toBe('0');
        expect(marker?.getAttribute('aria-label')).toMatch(/BUY trade at \$582\.50/);

        // Keyboard navigation (Enter key) selects the marker
        if (marker) {
            fireEvent.keyDown(marker, { key: 'Enter' });
        }

        // Now description slot is rendered with full telemetry
        const slot = screen.getByTestId('selected-trade-slot');
        expect(slot).toBeInTheDocument();
        expect(slot).toHaveTextContent(/BUY/);
        expect(slot).toHaveTextContent(/100\s*sh/i);
        expect(slot).toHaveTextContent(/\$582\.50/);
        expect(slot).toHaveTextContent(/\$58,250\.00/); // 100 * 582.50
        expect(slot).toHaveTextContent(/ET/);

        // Selected marker path has accent highlight stroke
        const selectedMarker = container.querySelector('.trade-marker.is-selected');
        expect(selectedMarker).not.toBeNull();
        const markerPath = selectedMarker?.querySelector('path');
        expect(markerPath?.getAttribute('stroke')).toBe('#92400e');

        // Re-clicking selected marker toggles/deselects it
        const newSelectedMarker = container.querySelector('.trade-marker.is-selected');
        expect(newSelectedMarker).not.toBeNull();
        if (newSelectedMarker) {
            fireEvent.click(newSelectedMarker);
        }
        expect(screen.queryByTestId('selected-trade-slot')).not.toBeInTheDocument();

        // Clicking marker again opens slot, clicking SVG background dismisses it
        const reOpenedMarker = container.querySelector('.trade-marker');
        expect(reOpenedMarker).not.toBeNull();
        if (reOpenedMarker) {
            fireEvent.click(reOpenedMarker);
        }
        expect(screen.getByTestId('selected-trade-slot')).toBeInTheDocument();
        const svg = container.querySelector('[data-testid="candle-scroll"] svg');
        expect(svg).not.toBeNull();
        if (svg) {
            fireEvent.click(svg);
        }
        expect(screen.queryByTestId('selected-trade-slot')).not.toBeInTheDocument();
    });

    it('renders dotted open-position lines and labels for open positions', () => {
        const openPositions = [
            { agent: 'auto' as const, price: 581.25 },
            { agent: 'Jev' as const, price: 580.5 },
        ];
        const { container } = render(
            <SPYCandlestickChart ticker="BTC/USD" bars={mockBars} openPositions={openPositions} />,
        );

        const lines = [...container.querySelectorAll('.open-position-line')];
        expect(lines).toHaveLength(2);
        expect(container.querySelector('.open-position-line--auto')).not.toBeNull();
        expect(container.querySelector('.open-position-line--jev')).not.toBeNull();
        for (const line of lines) {
            expect(line.getAttribute('stroke-dasharray')).toBeTruthy();
            expect(line.getAttribute('x1')).toBe('0');
        }

        const legend = screen.getByTestId('open-position-legend');
        expect(legend).toHaveTextContent('ENTRY auto');
        expect(legend).toHaveTextContent('$581.25');
        expect(legend).toHaveTextContent('ENTRY Jev');
        expect(legend).toHaveTextContent('$580.50');
        expect(container.querySelectorAll('.open-position-line title')).toHaveLength(0);
    });

    it('keeps an open-position line inside the price scale even when the entry is far from visible candles', () => {
        const { container } = render(
            <SPYCandlestickChart
                bars={mockBars}
                openPositions={[{ agent: 'auto' as const, price: 900 }]}
            />,
        );

        const line = container.querySelector('.open-position-line');
        expect(line).not.toBeNull();
        const y1 = Number(line?.getAttribute('y1'));
        expect(Number.isFinite(y1)).toBe(true);
        expect(y1).toBeGreaterThanOrEqual(0);
        expect(y1).toBeLessThanOrEqual(300);
        expect(screen.getByTestId('open-position-legend')).toHaveTextContent('$900.00');
    });

    it('renders SHORT and COVER trade markers and SHORT open-position legend label', () => {
        const shortCoverTrades = [
            {
                id: 'sh-1',
                time: mockBars[0].time,
                action: 'SHORT' as const,
                price: 581.0,
                shares: 4,
                agent: 'auto' as const,
            },
            {
                id: 'cv-1',
                time: mockBars[1].time,
                action: 'COVER' as const,
                price: 579.5,
                shares: 4,
                agent: 'auto' as const,
            },
        ];
        const { container } = render(
            <SPYCandlestickChart
                bars={mockBars}
                trades={shortCoverTrades}
                openPositions={[{ agent: 'auto' as const, price: 581.0, side: 'SHORT' }]}
            />,
        );

        const markers = [...container.querySelectorAll('.trade-marker')];
        expect(markers).toHaveLength(2);
        expect(markers[0].getAttribute('aria-label')).toMatch(/SHORT trade at \$581\.00/);
        expect(markers[1].getAttribute('aria-label')).toMatch(/COVER trade at \$579\.50/);
        expect(screen.getByTestId('open-position-legend')).toHaveTextContent('SHORT auto');
    });
});
