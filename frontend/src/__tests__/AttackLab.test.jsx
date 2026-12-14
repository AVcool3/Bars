// Tests for the Attack lab page: table + chart render, and missing-file handling.
import { render, screen, within, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import AttackLab, { AttackView } from '../pages/AttackLab.jsx';
import { costPerPoint } from '../components/charts/CostDepthChart.jsx';

const fixture = JSON.parse(fs.readFileSync(path.resolve(__dirname, '../../public/data/attacks.json'), 'utf8'));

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
