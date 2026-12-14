// Tests for the Attack lab page: table + chart render, and missing-file handling.
import { render, screen, within, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import AttackLab, { AttackView } from '../pages/AttackLab.jsx';
import { costPerPoint } from '../components/charts/CostDepthChart.jsx';

// Tests read EXAMPLE fixtures from src/__tests__/fixtures/, never public/data/
// (the backend overwrites public/data/ with real results). The real files are
// checked separately, for their data contract only, in realData.test.js.

const fixture = JSON.parse(fs.readFileSync(path.resolve(__dirname, './fixtures/attacks.json'), 'utf8'));

afterEach(() => vi.unstubAllGlobals());

describe('<AttackView>', () => {
  it('renders a table row and a chart point per attack', () => {
    render(<AttackView data={fixture} />);
    const table = screen.getByTestId('attack-table');
    // +1 for the header row
    expect(within(table).getAllByRole('row')).toHaveLength(fixture.attacks.length + 1);
    expect(screen.getAllByTestId('attack-point')).toHaveLength(fixture.attacks.length);
    const caught = fixture.attacks.filter((a) => a.detected).length;
    expect(within(table).getAllByText('Caught')).toHaveLength(caught);
    expect(within(table).getAllByText('Missed')).toHaveLength(fixture.attacks.length - caught);
    expect(screen.getByText(/never run against live markets/)).toBeInTheDocument();
  });

  it('draws free (cost $0) attacks as diamonds in a "$0" lane, with a legend entry', () => {
    const free = fixture.attacks.filter((a) => a.cost_usd === 0);
    expect(free.length).toBeGreaterThan(0); // the fixture must include some
    render(<AttackView data={fixture} />);
    // still one point per attack, and the free ones are marked as such
    const points = screen.getAllByTestId('attack-point');
    expect(points).toHaveLength(fixture.attacks.length);
    expect(points.filter((p) => p.getAttribute('data-free') === 'true')).toHaveLength(free.length);
    expect(screen.getByTestId('free-lane')).toBeInTheDocument();
    expect(screen.getByText('Costs $0 in the simulation')).toBeInTheDocument();
    expect(screen.getByTestId('free-note')).toHaveTextContent(`${free.length} of ${fixture.attacks.length} attacks cost nothing`);
    expect(within(screen.getByTestId('attack-table')).getAllByText('free')).toHaveLength(free.length);
    expect(document.body.innerHTML).not.toMatch(/NaN|Infinity/);
  });

  it('does not show the free lane when nothing was free', () => {
    const paid = { ...fixture, attacks: fixture.attacks.filter((a) => a.cost_usd > 0) };
    render(<AttackView data={paid} />);
    expect(screen.queryByTestId('free-lane')).not.toBeInTheDocument();
    expect(screen.queryByText('Costs $0 in the simulation')).not.toBeInTheDocument();
  });

  it('handles the minimal contract example row', () => {
    const data = {
      status: 'example',
      attacks: [{ attack: 'pump', depth_usd: 5000, budget_usd: 2000, price_move: 0.12, cost_usd: 1400, grade_before: 'B', grade_after: 'D', detected: true }],
      notes: [],
    };
    render(<AttackView data={data} />);
    expect(screen.getByText('pump')).toBeInTheDocument();
    expect(screen.getByText('12 pts')).toBeInTheDocument();
    expect(costPerPoint(data.attacks[0])).toBeCloseTo(116.67, 1);
  });

  it('shows not-computed for pending', () => {
    render(<AttackView data={{ status: 'pending' }} />);
    expect(screen.getByTestId('not-computed')).toBeInTheDocument();
  });
});

describe('<AttackLab> loading', () => {
  it('shows not-computed when the file is missing', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    render(<AttackLab />);
    await waitFor(() => expect(screen.getByTestId('not-computed')).toBeInTheDocument());
  });
});
