// Tests for the core <OddsBars> forest-plot card and the inline <OddsBadge>.
import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import OddsBars, { OddsBadge } from '../components/OddsBars.jsx';
import { dollars, safeInterval, pct, plusMinusText } from '../lib/format.js';

/** A full RELIABILITY object, same shape as the API / examples.json. */
function makeMarket(overrides = {}) {
  return {
    market: { venue: 'kalshi', id: 'KXFED-TEST', title: 'Fed cuts 25 bps in January?', close_time: '2027-01-28T19:00:00Z', category: 'macro' },
    price: 0.62,
    grade: 'B',
    score: 0.41,
    interval_90: [0.53, 0.7],
    move_interval_24h: [0.55, 0.69],
    features: { dollar_volume_7d: 182000, trades_7d: 940, hours_since_last_trade: 0.2, amihud: 0.0000031, roll_spread: 0.012, quoted_spread: 0.01, top5_wallet_share: null, washlike_share: null, thin_hours_share: 0.31 },
    sources: [
      { name: 'Kalshi', kind: 'venue', price: 0.62, interval: [0.53, 0.7], grade: 'B', weight: 0.45, note: 'last trade 12 min ago' },
      { name: 'Polymarket', kind: 'venue', price: 0.55, interval: [0.42, 0.67], grade: 'C', weight: 0.25, note: 'matched contract' },
      { name: 'Deribit options', kind: 'options', price: 0.58, interval: [0.52, 0.64], grade: null, weight: 0.3, note: 'risk-neutral, not real-world' },
    ],
    consensus: { price: 0.59, interval: [0.53, 0.65] },
    disagreement: { value: 0.07, level: 'low' },
    as_of: '2026-12-14T09:00:00Z',
    warnings: ['Polymarket contract settles on a different source'],
    ...overrides,
  };
}

describe('<OddsBars>', () => {
  it('renders header, one row per source, consensus and disagreement', () => {
    render(<OddsBars market={makeMarket()} />);
    expect(screen.getByRole('heading', { name: 'Fed cuts 25 bps in January?' })).toBeInTheDocument();
    expect(screen.getByTestId('headline')).toHaveTextContent('62% ± 9');
    expect(screen.getAllByTestId('source-row')).toHaveLength(3);
    const consensus = screen.getByTestId('consensus-row');
    expect(within(consensus).getByText('Consensus')).toBeInTheDocument();
    expect(within(consensus).getByText('59%')).toBeInTheDocument();
    expect(screen.getByText(/Low disagreement/)).toBeInTheDocument();
    expect(screen.getByText(/7 pt spread/)).toBeInTheDocument();
    expect(screen.getByText(/settles on a different source/)).toBeInTheDocument();
    // overall grade + per-source grades, with text (not colour only)
    expect(screen.getAllByLabelText(/^Grade B/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByLabelText(/^Grade C/)).toHaveTextContent('C');
    expect(screen.getByLabelText('Not graded')).toBeInTheDocument();
  });

  it('handles a single source: no consensus row, says "single source"', () => {
    const m = makeMarket({
      sources: [{ name: 'Kalshi', kind: 'venue', price: 0.94, interval: [0.66, 1.0], grade: 'D', weight: 1, note: 'thin' }],
      consensus: null,
      disagreement: null,
    });
    render(<OddsBars market={m} />);
    expect(screen.getAllByTestId('source-row')).toHaveLength(1);
    expect(screen.queryByTestId('consensus-row')).not.toBeInTheDocument();
    expect(screen.getByText(/single source/)).toBeInTheDocument();
  });

  it('handles missing intervals: dot only, "no interval" note, headline without ±', () => {
    const m = makeMarket({
      interval_90: null,
      sources: [
        { name: 'Kalshi', kind: 'venue', price: 0.4, interval: null, grade: 'B', note: '' },
        { name: 'Metaculus', kind: 'forecast', price: 0.45, grade: null },
      ],
    });
    render(<OddsBars market={m} />);
    expect(screen.queryAllByTestId('interval-bar')).toHaveLength(1); // only the consensus bar
    expect(screen.getAllByText('no interval')).toHaveLength(2);
    expect(screen.getAllByTestId('price-marker')).toHaveLength(3); // 2 sources + consensus
    expect(screen.getByTestId('headline')).toHaveTextContent(/^62%$/);
    expect(screen.getByText(/no calibration band/)).toBeInTheDocument();
  });

  it('clamps prices and intervals at 0 and 1 onto the axis', () => {
    const m = makeMarket({
      price: 1,
      interval_90: [0.9, 1.2],
      sources: [
        { name: 'Edge high', kind: 'venue', price: 1.05, interval: [0.95, 1.3], grade: 'A' },
        { name: 'Edge low', kind: 'venue', price: 0, interval: [-0.2, 0.04], grade: 'D' },
      ],
      consensus: { price: 0.5, interval: [0.4, 0.6] },
    });
    render(<OddsBars market={m} />);
    const bars = screen.getAllByTestId('interval-bar');
    for (const b of bars) {
      expect(Number(b.getAttribute('data-lo'))).toBeGreaterThanOrEqual(0);
      expect(Number(b.getAttribute('data-hi'))).toBeLessThanOrEqual(1);
    }
    expect(bars[0].getAttribute('data-hi')).toBe('1');
    expect(bars[1].getAttribute('data-lo')).toBe('0');
    const markers = screen.getAllByTestId('price-marker').map((el) => Number(el.getAttribute('data-p')));
    expect(markers).toEqual([1, 0, 0.5]);
    expect(screen.getByTestId('headline')).toHaveTextContent('100%');
  });

  it('keeps long titles in the DOM (CSS wraps them)', () => {
    const long = 'Will the Republican nominee win the 2028 Ohio U.S. Senate race by more than five percentage points over the Democratic nominee?';
    render(<OddsBars market={makeMarket({ market: { venue: 'polymarket', title: long } })} />);
    expect(screen.getByRole('heading', { name: long })).toBeInTheDocument();
  });

  it('renders every nullable field as null without crashing or printing NaN', () => {
    // Everything the live API is allowed to send as null, all at once.
    const m = makeMarket({
      grade: null,
      score: null,
      interval_90: null,
      move_interval_24h: null,
      consensus: null,
      disagreement: null,
      as_of: 'not a date',
      features: { dollar_volume_7d: null, trades_7d: null, hours_since_last_trade: null, amihud: null },
      sources: [
        { name: 'Kalshi', kind: 'venue', price: 0.4, interval: null, grade: null, weight: null, note: null },
        { name: 'Polymarket', kind: 'venue', price: null, interval: [null, 0.5], grade: null },
        null,
      ],
      warnings: ['Polymarket book is one-sided'],
    });
    const { container } = render(<OddsBars market={m} />);
    // text AND attributes (x="NaN%", data-lo, aria-labels) must be NaN-free
    expect(container.textContent).not.toMatch(/NaN|undefined/);
    expect(container.innerHTML).not.toMatch(/NaN/);
    expect(screen.getAllByTestId('source-row')).toHaveLength(2); // the null entry is skipped
    expect(screen.queryByTestId('consensus-row')).not.toBeInTheDocument();
    expect(screen.queryAllByTestId('interval-bar')).toHaveLength(0);
    expect(screen.getAllByLabelText('Not graded')).toHaveLength(3); // headline + 2 sources
    expect(screen.getByTestId('headline')).toHaveTextContent(/^62%$/); // price only, no "±"
    expect(screen.getByText(/no calibration band/)).toBeInTheDocument();
    expect(screen.getByText(/Disagreement: not available/)).toBeInTheDocument();
    expect(screen.getByText(/one-sided/)).toBeInTheDocument();
  });

  it('shows the example-data tag when asked', () => {
    render(<OddsBars market={makeMarket()} showExampleTag />);
    expect(screen.getByText('example data')).toBeInTheDocument();
  });
});

describe('<OddsBadge>', () => {
  it('renders "62% ±9 · B"', () => {
    render(<OddsBadge market={makeMarket()} />);
    const badge = screen.getByTestId('odds-badge');
    expect(badge).toHaveTextContent('62% ±9 · B');
    expect(badge).toHaveAttribute('aria-label', '62%, plus or minus 9 points, grade B');
  });

  it('accepts raw numbers and missing interval', () => {
    render(<OddsBadge price={0.3} grade="D" />);
    expect(screen.getByTestId('odds-badge')).toHaveTextContent('30% · D');
  });
});

describe('format helpers', () => {
  it('safeInterval clamps, swaps and rejects bad input', () => {
    expect(safeInterval([-0.1, 1.4])).toEqual([0, 1]);
    expect(safeInterval([0.7, 0.5])).toEqual([0.5, 0.7]);
    expect(safeInterval(null)).toBeNull();
    expect(safeInterval([0.1])).toBeNull();
  });
  it('pct never rounds a non-certain price to 0% or 100%', () => {
    expect(pct(0)).toBe('0%');
    expect(pct(1)).toBe('100%');
    expect(pct(0.003)).toBe('<1%');
    expect(pct(0.997)).toBe('>99%');
  });
  it('plusMinusText uses the average half-width', () => {
    expect(plusMinusText([0.53, 0.7])).toBe('± 9');
    expect(plusMinusText([0.5, 0.502])).toBe('± <1');
    expect(plusMinusText(undefined)).toBe('');
  });
  it('dollars keeps cents under $1, so only a true zero prints "$0"', () => {
    expect(dollars(0)).toBe('$0');
    expect(dollars(0.4)).toBe('$0.40');
    expect(dollars(1400)).toBe('$1.4k');
    expect(dollars(null)).toBe('–');
  });
});
