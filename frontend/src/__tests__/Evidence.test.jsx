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

describe('<Evidence> loading', () => {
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
