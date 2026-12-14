// Tests for the Cross-venue page: headline numbers, chart, table, example tag,
// null-safety, and the missing-file state.
import { render, screen, within, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import CrossVenue, { CrossVenueView } from '../pages/CrossVenue.jsx';
import { PAGES, routeFromHash } from '../App.jsx';

// Tests read EXAMPLE fixtures from src/__tests__/fixtures/, never public/data/
// (the backend overwrites public/data/ with real results). The real files are
// checked separately, for their data contract only, in realData.test.js.
const fixture = JSON.parse(fs.readFileSync(path.resolve(__dirname, './fixtures/cross_venue.json'), 'utf8'));

afterEach(() => vi.unstubAllGlobals());

describe('<CrossVenueView>', () => {
  it('renders headline numbers, a chart group and a table row per band', () => {
    render(<CrossVenueView data={fixture} />);
    const stats = screen.getByTestId('cross-stats');
    expect(within(stats).getByText(String(fixture.snapshots))).toBeInTheDocument();
    expect(within(stats).getByText('0.46 pts')).toBeInTheDocument(); // mean_abs_gap 0.0046
    expect(within(stats).getByText('41%')).toBeInTheDocument(); // crossed_share
    expect(within(stats).getByText('0.78')).toBeInTheDocument(); // persistence

    expect(screen.getByRole('img', { name: /Gap between Kalshi and Polymarket by price band/ })).toBeInTheDocument();
    expect(screen.getAllByTestId('band-group')).toHaveLength(fixture.by_price_band.length);

    const table = screen.getByTestId('band-table');
    expect(within(table).getAllByRole('row')).toHaveLength(fixture.by_price_band.length + 1);
    expect(within(table).getByText('2–10%')).toBeInTheDocument();
  });

  it('explains the comparison and "crossed" in plain words', () => {
    render(<CrossVenueView data={fixture} />);
    expect(screen.getByText(/2028 US presidential election/)).toBeInTheDocument();
    expect(screen.getByText(/January and March 2027 FOMC/)).toBeInTheDocument();
    expect(screen.getByText(/one exchange’s bid is above the other exchange’s ask/)).toBeInTheDocument();
    expect(screen.getByText(/within Kalshi’s trading fee of about 1–2¢/)).toBeInTheDocument();
  });

  it('shows "crossed by more than 2¢ (beyond fees)" and the politics vs macro table', () => {
    render(<CrossVenueView data={fixture} />);
    const stats = screen.getByTestId('cross-stats');
    expect(within(stats).getByText('Crossed by more than 2¢ (beyond fees)')).toBeInTheDocument();
    expect(within(stats).getByText('1.2%')).toBeInTheDocument(); // crossed_2c_share 0.012
    const cats = screen.getByTestId('category-table');
    expect(within(cats).getAllByRole('row')).toHaveLength(fixture.by_category.length + 1);
    expect(within(cats).getByText(/Politics/)).toBeInTheDocument();
    expect(within(cats).getByText(/FOMC/)).toBeInTheDocument();
    expect(within(screen.getByTestId('band-table')).getByText('Crossed by >2¢')).toBeInTheDocument();
  });

  it('hides the 2¢ stat, column and category table for older files without them', () => {
    const { crossed_2c_share, by_category, ...old } = fixture;
    const bands = old.by_price_band.map(({ crossed_2c_share: _, ...b }) => b);
    render(<CrossVenueView data={{ ...old, by_price_band: bands }} />);
    expect(screen.queryByText('Crossed by more than 2¢ (beyond fees)')).not.toBeInTheDocument();
    expect(screen.queryByTestId('category-table')).not.toBeInTheDocument();
    expect(screen.queryByText('Crossed by >2¢')).not.toBeInTheDocument();
  });

  it('labels example data', () => {
    render(<CrossVenueView data={fixture} />);
    expect(screen.getByText(/example data, not real results/)).toBeInTheDocument();
    render(<CrossVenueView data={{ ...fixture, example: false }} />);
    expect(screen.getAllByText(/example data, not real results/)).toHaveLength(1);
  });

  it('shows dashes, not NaN, when numbers are null', () => {
    const data = {
      snapshots: 1,
      pairs: 3,
      hours: 0,
      mean_abs_gap: null,
      crossed_share: null,
      gap_persistence_corr: null,
      by_price_band: [{ band: '<2%', n: 3, mean_abs_gap: null, p90_abs_gap: 0.004, crossed_share: null, k_spread: null, p_spread: 0.001 }],
      notes: [],
    };
    const { container } = render(<CrossVenueView data={data} />);
    expect(container.innerHTML).not.toMatch(/NaN/);
    expect(screen.getAllByText('–').length).toBeGreaterThan(0);
  });
});

describe('<CrossVenue> page', () => {
  it('is registered as a tab at #/cross-venue', () => {
    expect(PAGES.some((p) => p.path === 'cross-venue' && p.label === 'Cross-venue')).toBe(true);
    expect(routeFromHash('#/cross-venue')).toBe('cross-venue');
  });

  it('loads cross_venue.json', async () => {
    const f = vi.fn(async () => ({ ok: true, status: 200, json: async () => fixture }));
    vi.stubGlobal('fetch', f);
    render(<CrossVenue />);
    expect(await screen.findByTestId('band-table')).toBeInTheDocument();
    expect(f.mock.calls[0][0]).toMatch(/cross_venue\.json$/);
  });

  it('shows not-computed when the file is missing', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, status: 404, json: async () => ({}) })));
    render(<CrossVenue />);
    await waitFor(() => expect(screen.getByTestId('not-computed')).toBeInTheDocument());
  });
});
