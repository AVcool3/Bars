// Tests for the core <OddsBars> forest-plot card and the inline <OddsBadge>,
// built against the /v1/reliability contract (consensus object, disagreement
// as a range, liquidity tier, historical_frequency, 7-day features).
import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import OddsBars, { OddsBadge } from '../components/OddsBars.jsx';
import { dollars, dollarsFull, hoursText, pct, pointsText, safeInterval } from '../lib/format.js';
import * as format from '../lib/format.js';

/** A full RELIABILITY object, same shape as the API / examples.json. */
function makeMarket(overrides = {}) {
  return {
    market: { venue: 'kalshi', id: 'KXFED-TEST', title: 'Fed cuts 25 bps in January?', close_time: '2027-01-28T19:00:00Z', category: 'macro' },
    price: 0.62,
    grade: 'B',
    grade_meaning: 'Liquidity tier B: moderately active trading over the past 7 days.',
    score: 0.41,
    historical_frequency: {
      observed: 0.71,
      interval: [0.6, 0.8],
      n: 143,
      pooled: false,
      note: 'How often past markets at about this price resolved YES. Describes the group, not this market.',
    },
    move_interval_24h: [0.52, 0.68],
    features: {
      dollar_volume: 500000,
      n_trades: 1000,
      hours_since_last_trade: 0.2,
      amihud: 0.0000031,
      roll_spread: 0.012,
      quoted_spread: 0.01,
      top5_wallet_share: null,
      washlike_share: null,
      thin_hours_share: 0.31,
    },
    sources: [
      { name: 'Kalshi', kind: 'venue', price: 0.62, interval: [0.6, 0.8], grade: 'B', weight: 0.333, note: 'this market' },
      { name: 'Polymarket', kind: 'venue', price: 0.55, interval: [0.54, 0.56], grade: 'C', weight: 0.333, note: 'matched contract' },
      { name: 'Deribit options', kind: 'options', price: 0.58, interval: null, grade: null, weight: 0.333, note: 'risk-neutral, not real-world' },
    ],
    consensus: { price: 0.62, method: 'equal-weight log-odds pool', n_sources: 2 },
    disagreement: { value: 0.07, level: 'high', measure: 'range' },
    as_of: '2026-12-14T09:00:00Z',
    warnings: ['Polymarket contract settles on a different source'],
    ...overrides,
  };
}

describe('<OddsBars>', () => {
  it('renders header, one row per source, consensus and disagreement', () => {
    render(<OddsBars market={makeMarket()} />);
    expect(screen.getByRole('heading', { name: 'Fed cuts 25 bps in January?' })).toBeInTheDocument();
    expect(screen.getByTestId('headline')).toHaveTextContent(/^62%$/);
    expect(screen.getByTestId('next-day')).toHaveTextContent('Next-day range: 52–68%');
    expect(screen.getAllByTestId('source-row')).toHaveLength(3);
    expect(screen.getByText(/settles on a different source/)).toBeInTheDocument();
    // tier letters with text (not colour only), labelled as a liquidity tier
    expect(screen.getByTestId('tier')).toHaveTextContent('Liquidity tier');
    expect(screen.getAllByLabelText(/^Liquidity tier B/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByLabelText(/^Liquidity tier C/)).toHaveTextContent('C');
    expect(screen.getByLabelText('No liquidity tier for this source')).toBeInTheDocument();
  });

  it('renders the consensus row from the consensus object', () => {
    render(<OddsBars market={makeMarket({ consensus: { price: 0.59, method: 'equal-weight log-odds pool', n_sources: 3 } })} />);
    const consensus = screen.getByTestId('consensus-row');
    expect(within(consensus).getByText('Consensus')).toBeInTheDocument();
    expect(within(consensus).getByText('59%')).toBeInTheDocument();
    expect(within(consensus).getByText('equal-weight log-odds pool of 3 sources')).toBeInTheDocument();
    // a diamond marker, no bar: the consensus has no interval
    expect(within(consensus).getByTestId('price-marker')).toHaveAttribute('data-p', '0.59');
    expect(within(consensus).queryByTestId('interval-bar')).not.toBeInTheDocument();
  });

  it('shows a 7-point gap as 7 points, with the level word', () => {
    render(<OddsBars market={makeMarket()} />);
    const d = screen.getByTestId('disagreement');
    expect(d).toHaveTextContent('High disagreement');
    expect(d).toHaveTextContent('7 points apart');
    expect(d).not.toHaveTextContent(/0\.07|70/);
  });

  it('never prints "±" (card and badge)', () => {
    const { container } = render(
      <>
        <OddsBars market={makeMarket()} />
        <OddsBadge market={makeMarket()} />
        <OddsBadge price={0.4} nextDay={[0.3, 0.45]} grade="C" />
      </>,
    );
    expect(container.textContent).not.toContain('±');
    expect(container.innerHTML).not.toContain('±');
    expect(container.innerHTML).not.toMatch(/plus or minus/i);
    // and the old helper is gone from format.js
    expect(format.plusMinusText).toBeUndefined();
  });

  it('renders historical_frequency as a sentence, never as a bar around the price', () => {
    render(<OddsBars market={makeMarket()} />);
    const hf = screen.getByTestId('historical-frequency');
    expect(hf).toHaveTextContent(
      'Past markets at about this price resolved YES 71% of the time (90% CI 60–80%, 143 markets).',
    );
    expect(hf).toHaveTextContent('Describes the group, not this market.');
    // The first source row carries interval [0.6, 0.8] (the old band); the
    // card must draw the next-day range there instead.
    const bars = screen.getAllByTestId('interval-bar');
    expect(bars.some((b) => b.getAttribute('data-lo') === '0.6' && b.getAttribute('data-hi') === '0.8')).toBe(false);
    expect(bars[0]).toHaveAttribute('data-lo', '0.52');
    expect(bars[0]).toHaveAttribute('data-hi', '0.68');
  });

  it('says when the historical comparison is pooled or missing', () => {
    const { unmount } = render(
      <OddsBars market={makeMarket({ historical_frequency: { observed: 0.5, interval: [0.4, 0.6], n: 30, pooled: true, note: null } })} />,
    );
    expect(screen.getByTestId('historical-frequency')).toHaveTextContent(/Pooled across liquidity tiers/);
    unmount();
    render(<OddsBars market={makeMarket({ historical_frequency: null })} />);
    expect(screen.getByTestId('historical-frequency')).toHaveTextContent(/No comparison with past markets/);
  });

  it('renders the 7-day features with the API keys: 1,000 trades and $500,000', () => {
    render(<OddsBars market={makeMarket()} />);
    expect(screen.getByTestId('feature-n_trades')).toHaveTextContent('1,000');
    expect(screen.getByTestId('feature-dollar_volume')).toHaveTextContent('$500,000');
    expect(screen.getByText('Trades, 7 days')).toBeInTheDocument();
    expect(screen.getByText('Dollar volume, 7 days')).toBeInTheDocument();
    expect(screen.getByTestId('feature-hours_since_last_trade')).toHaveTextContent('12 min');
    // only the two Kalshi-only wallet features are unavailable
    expect(screen.getAllByText('not available')).toHaveLength(2);
    // the grade_meaning text is shown inside the details
    expect(screen.getByText(/moderately active trading/)).toBeInTheDocument();
  });

  it('shows "not enough trading data" for a null grade', () => {
    render(<OddsBars market={makeMarket({ grade: null, grade_meaning: null })} />);
    expect(screen.getByTestId('tier')).toHaveTextContent('Liquidity tier');
    expect(screen.getByTestId('tier')).toHaveTextContent('not enough trading data');
  });

  it('handles a single source: no consensus row, says "single source"', () => {
    const m = makeMarket({
      sources: [{ name: 'Kalshi', kind: 'venue', price: 0.94, interval: null, grade: 'D', weight: 1, note: 'thin' }],
      consensus: null,
      disagreement: null,
    });
    render(<OddsBars market={m} />);
    expect(screen.getAllByTestId('source-row')).toHaveLength(1);
    expect(screen.queryByTestId('consensus-row')).not.toBeInTheDocument();
    expect(screen.getByText(/single source/)).toBeInTheDocument();
  });

  it('handles missing ranges: dot only, "no range" note', () => {
    const m = makeMarket({
      move_interval_24h: null,
      sources: [
        { name: 'Kalshi', kind: 'venue', price: 0.4, interval: [0.3, 0.5], grade: 'B', note: '' },
        { name: 'Metaculus', kind: 'forecast', price: 0.45, grade: null },
      ],
    });
    render(<OddsBars market={m} />);
    // the first row ignores its own interval and has no next-day range
    expect(screen.queryAllByTestId('interval-bar')).toHaveLength(0);
    expect(screen.getAllByText('no range')).toHaveLength(2);
    expect(screen.getAllByTestId('price-marker')).toHaveLength(3); // 2 sources + consensus
    expect(screen.getByTestId('next-day')).toHaveTextContent('No next-day range (being retrained)');
  });

  it('clamps prices and ranges at 0 and 1 onto the axis', () => {
    const m = makeMarket({
      price: 1,
      move_interval_24h: [0.9, 1.2],
      sources: [
        { name: 'Edge high', kind: 'venue', price: 1.05, interval: null, grade: 'A' },
        { name: 'Edge low', kind: 'venue', price: 0, interval: [-0.2, 0.04], grade: 'D' },
      ],
      consensus: { price: 0.5, method: 'equal-weight log-odds pool', n_sources: 2 },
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
      grade_meaning: null,
      score: null,
      historical_frequency: null,
      move_interval_24h: null,
      consensus: null,
      disagreement: null,
      as_of: 'not a date',
      features: { dollar_volume: null, n_trades: null, hours_since_last_trade: null, amihud: null },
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
    expect(screen.getAllByLabelText('No liquidity tier for this source')).toHaveLength(2);
    expect(screen.getByTestId('tier')).toHaveTextContent('not enough trading data');
    expect(screen.getByTestId('headline')).toHaveTextContent(/^62%$/);
    expect(screen.getByText(/Disagreement: not available/)).toBeInTheDocument();
    expect(screen.getByText(/one-sided/)).toBeInTheDocument();
  });

  it('shows the example-data tag when asked', () => {
    render(<OddsBars market={makeMarket()} showExampleTag />);
    expect(screen.getByText('example data')).toBeInTheDocument();
  });
});

describe('<OddsBadge>', () => {
  it('renders "62% · next day 52–68% · Liquidity B"', () => {
    render(<OddsBadge market={makeMarket()} />);
    const badge = screen.getByTestId('odds-badge');
    expect(badge).toHaveTextContent('62% · next day 52–68% · Liquidity B');
    expect(badge).toHaveAttribute('aria-label', '62%, next-day range 52 to 68%, liquidity tier B');
  });

  it('accepts raw numbers and a missing range', () => {
    render(<OddsBadge price={0.3} grade="D" />);
    expect(screen.getByTestId('odds-badge')).toHaveTextContent(/^30% · Liquidity D$/);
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
  it('pointsText prints gaps in points without float noise', () => {
    expect(pointsText(0.07)).toBe('7 points');
    expect(pointsText(0.035)).toBe('3.5 points');
    expect(pointsText(0.01)).toBe('1 point');
    expect(pointsText(null)).toBe('–');
  });
  it('dollars keeps cents under $1, so only a true zero prints "$0"', () => {
    expect(dollars(0)).toBe('$0');
    expect(dollars(0.4)).toBe('$0.40');
    expect(dollars(1400)).toBe('$1.4k');
    expect(dollars(null)).toBe('–');
  });
  it('dollarsFull and hoursText', () => {
    expect(dollarsFull(500000)).toBe('$500,000');
    expect(dollarsFull(null)).toBe('–');
    expect(hoursText(0.8)).toBe('48 min');
    expect(hoursText(3.4)).toBe('3.4 h');
    expect(hoursText(216)).toBe('9.0 days');
  });
});
