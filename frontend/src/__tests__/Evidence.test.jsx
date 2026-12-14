// Tests for the Evidence page: hypothesis cards, charts/tables, and the
// "results not yet computed" states (pending status, missing file).
import { render, screen, within, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import Evidence, { EvidenceView } from '../pages/Evidence.jsx';

// Use the real example fixture so the test also checks the file matches the contract.
const fixture = JSON.parse(fs.readFileSync(path.resolve(__dirname, '../../public/data/phase0_results.json'), 'utf8'));

afterEach(() => vi.unstubAllGlobals());

describe('<EvidenceView>', () => {
  it('renders one card per hypothesis with pass/fail text', () => {
    render(<EvidenceView data={fixture} />);
    const cards = screen.getAllByTestId('hypothesis');
    expect(cards).toHaveLength(fixture.hypotheses.length);
    const h1 = cards.find((c) => within(c).queryByText('H1'));
    expect(within(h1).getByText(/Passed/)).toBeInTheDocument();
    const h2 = cards.find((c) => within(c).queryByText('H2'));
    expect(within(h2).getByText(/Failed/)).toBeInTheDocument();
    expect(within(h1).getByText(fixture.hypotheses[0].plain)).toBeInTheDocument();
  });

  it('draws the charts and tables', () => {
    render(<EvidenceView data={fixture} />);
    expect(screen.getByRole('img', { name: /Mean excess Brier score by grade/ })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /Permutation test/ })).toBeInTheDocument();
    expect(screen.getAllByRole('img', { name: /^Reliability for grade/ })).toHaveLength(4);
    expect(screen.getByText('politics')).toBeInTheDocument();
    expect(screen.getByText('macro')).toBeInTheDocument();
    // coverage: grade D at 85.6% is outside 87–93%
    expect(screen.getByText('85.6%')).toBeInTheDocument();
  });

  it('labels example data', () => {
    render(<EvidenceView data={fixture} />);
    expect(screen.getByText(/example data, not real results/)).toBeInTheDocument();
  });

  it('shows the not-computed state for status "pending"', () => {
    render(<EvidenceView data={{ status: 'pending' }} />);
    expect(screen.getByTestId('not-computed')).toHaveTextContent(/results not yet computed/);
    expect(screen.queryAllByTestId('hypothesis')).toHaveLength(0);
  });
});

/** A minimal election2024.json in the shape scripts/run_election2024.py writes. */
const election = {
  n: 412,
  events: 37,
  grade_counts: { A: 160, B: 120, C: 82, D: 50 },
  hypotheses: [
    { id: 'H1', title: 'D − A excess Brier (frozen grade)', estimate: 0.018, ci: [0.002, 0.034], passed: true, plain: '', mde: 0.023 },
    { id: 'H1b', title: 'D − A Brier at the same price (frozen grade)', estimate: 0.006, ci: [-0.02, 0.032], passed: false, plain: '', mde: 0.0371 },
  ],
  by_grade: [{ grade: 'A', n: 160, mean_excess_brier: -0.002, ci: [-0.01, 0.006], brier: 0.12, calibration_slope: 1.01 }],
  coverage: [{ grade: 'A', coverage: 0.912, half_width: 0.04, n: 150 }],
};

describe('smallest detectable effect (mde)', () => {
  it('shows mde on each card plus the one-sentence explanation', () => {
    render(<EvidenceView data={fixture} />);
    const mdes = screen.getAllByTestId('mde');
    expect(mdes).toHaveLength(fixture.hypotheses.filter((h) => typeof h.mde === 'number').length);
    expect(mdes[0]).toHaveTextContent(/Smallest detectable effect/);
    expect(screen.getByTestId('mde-note')).toHaveTextContent(/not enough data yet/);
  });

  it('leaves mde out when the file has none', () => {
    const noMde = { ...fixture, hypotheses: fixture.hypotheses.map(({ mde, ...h }) => h) };
    render(<EvidenceView data={noMde} />);
    expect(screen.queryAllByTestId('mde')).toHaveLength(0);
    expect(screen.queryByTestId('mde-note')).not.toBeInTheDocument();
  });
});

describe('second check: 2024 election', () => {
  it('renders the section with its hypotheses when election data is given', () => {
    render(<EvidenceView data={fixture} election={election} />);
    const section = screen.getByTestId('election2024');
    expect(within(section).getByRole('heading', { name: 'Second check: 2024 US election (frozen grade)' })).toBeInTheDocument();
    const table = within(section).getByTestId('election-table');
    expect(within(table).getAllByRole('row')).toHaveLength(election.hypotheses.length + 1);
    expect(within(table).getByText(/same price/)).toBeInTheDocument();
    expect(within(table).getByText('0.037')).toBeInTheDocument(); // H1b mde
    expect(within(table).getByText(/Passed/)).toBeInTheDocument();
    expect(within(table).getByText(/Failed/)).toBeInTheDocument();
    expect(within(section).getByText('412')).toBeInTheDocument();
    // coverage row: half_width 0.04 -> 8.0 pts wide, target defaults to 90%
    expect(within(section).getByText('8.0 pts')).toBeInTheDocument();
  });

  it('renders nothing for a missing or wrong-shaped file', () => {
    const { rerender } = render(<EvidenceView data={fixture} election={null} />);
    expect(screen.queryByTestId('election2024')).not.toBeInTheDocument();
    rerender(<EvidenceView data={fixture} election={fixture} />); // phase0 shape, not election shape
    expect(screen.queryByTestId('election2024')).not.toBeInTheDocument();
  });
});

/** Fake fetch that answers by file name; anything unknown is a 404. */
function fakeFetch(files) {
  return vi.fn(async (url) => {
    const name = Object.keys(files).find((f) => String(url).endsWith(f));
    return name ? { ok: true, status: 200, json: async () => files[name] } : { ok: false, status: 404, json: async () => ({}) };
  });
}

describe('<Evidence> loading', () => {
  it('loads election2024.json when present and skips it when missing', async () => {
    vi.stubGlobal('fetch', fakeFetch({ 'phase0_results.json': fixture, 'election2024.json': election }));
    const { unmount } = render(<Evidence />);
    expect(await screen.findByTestId('election2024')).toBeInTheDocument();
    unmount();

    vi.stubGlobal('fetch', fakeFetch({ 'phase0_results.json': fixture }));
    const { container } = render(<Evidence />);
    await waitFor(() => expect(container.querySelector('[data-ready="true"]')).not.toBeNull());
    expect(screen.getAllByTestId('hypothesis')).toHaveLength(4);
    expect(screen.queryByTestId('election2024')).not.toBeInTheDocument();
  });

  it('shows the not-computed state when the file is missing (404)', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, status: 404, json: async () => ({}) })));
    render(<Evidence />);
    await waitFor(() => expect(screen.getByTestId('not-computed')).toBeInTheDocument());
    expect(screen.getByText(/results not yet computed/)).toBeInTheDocument();
  });

  it('renders results when the file loads', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: async () => fixture })));
    render(<Evidence />);
    await waitFor(() => expect(screen.getAllByTestId('hypothesis')).toHaveLength(4));
  });
});
