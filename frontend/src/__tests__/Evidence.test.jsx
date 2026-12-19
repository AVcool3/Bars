// Tests for the Evidence page: hypothesis cards, charts/tables, and the
// "results not yet computed" states (pending status, missing file).
import { render, screen, within, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import Evidence, { EvidenceView } from '../pages/Evidence.jsx';

// Tests read EXAMPLE fixtures from src/__tests__/fixtures/, never public/data/
// (the backend overwrites public/data/ with real results). The real files are
// checked separately, for their data contract only, in realData.test.js.
const fixture = JSON.parse(fs.readFileSync(path.resolve(__dirname, './fixtures/phase0_results.json'), 'utf8'));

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

/** The fixture turned into a FINAL file whose H1 failed, like the real results. */
function finalFailed({ days = 51, mde = 0.2215 } = {}) {
  return {
    ...fixture,
    status: 'final',
    n_markets: { ...fixture.n_markets, focus_test_events: days },
    hypotheses: fixture.hypotheses.map((h) => (h.id === 'H1' ? { ...h, passed: false, mde } : h)),
  };
}

describe('headline finding (final results, H1 failed)', () => {
  it('states plainly that no effect was found, with numbers from the JSON', () => {
    render(<EvidenceView data={finalFailed()} />);
    const box = screen.getByTestId('headline-finding');
    expect(box).toHaveTextContent('The pre-registered test did not find an effect.');
    expect(box).toHaveTextContent('With only 51 independent days in the test set');
    expect(box).toHaveTextContent('smallest effect it could detect (0.22)');
    expect(box).toHaveTextContent('“not enough data yet”, not “no effect”');
  });

  it('uses whatever numbers the file has (nothing hard-coded)', () => {
    render(<EvidenceView data={finalFailed({ days: 73, mde: 0.1449 })} />);
    expect(screen.getByTestId('headline-finding')).toHaveTextContent(/only 73 independent days.*\(0\.14\)/);
  });

  it('is not shown for example data or when H1 passed', () => {
    render(<EvidenceView data={fixture} />); // status "example", H1 passed
    expect(screen.queryByTestId('headline-finding')).not.toBeInTheDocument();
    const passed = { ...finalFailed(), hypotheses: fixture.hypotheses };
    render(<EvidenceView data={passed} />);
    expect(screen.queryByTestId('headline-finding')).not.toBeInTheDocument();
  });
});

describe('robustness, venues, exploratory and nulls', () => {
  it('shows the robustness rows with readable labels', () => {
    render(<EvidenceView data={fixture} />);
    const rob = screen.getByTestId('robustness');
    expect(within(rob).getAllByRole('row')).toHaveLength(Object.keys(fixture.robustness).length + 1);
    expect(within(rob).getByText(/bid-ask midpoint/)).toBeInTheDocument();
    expect(within(rob).getByText(/election nights/)).toBeInTheDocument();
    expect(within(rob).getByText(/scheduled close/)).toBeInTheDocument();
  });

  it('labels the exploratory flags as not pre-registered', () => {
    render(<EvidenceView data={fixture} />);
    const ex = screen.getByTestId('exploratory');
    expect(ex).toHaveTextContent(/exploratory, not pre-registered/i);
    expect(ex).toHaveTextContent(`${fixture.exploratory.flags.n_flagged} of ${fixture.exploratory.flags.n}`);
  });

  it('renders null gaps (macro matched_gap, an n-only "other" row) as dashes, never NaN', () => {
    const { container } = render(<EvidenceView data={fixture} />);
    expect(screen.getByText('other')).toBeInTheDocument();
    expect(screen.getByText('Polymarket')).toBeInTheDocument(); // by-venue table
    expect(container.innerHTML).not.toMatch(/NaN|Infinity|undefined/);
  });

  it('copes with a file that has none of the optional blocks', () => {
    const { robustness, exploratory, by_venue, ...bare } = fixture;
    render(<EvidenceView data={bare} />);
    expect(screen.queryByTestId('robustness')).not.toBeInTheDocument();
    expect(screen.queryByTestId('exploratory')).not.toBeInTheDocument();
    expect(screen.queryByText('By venue')).not.toBeInTheDocument();
  });
});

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

/** A minimal extension2025.json in the shape scripts/run_extension2025.py writes. */
const hyp = (id, estimate, ci, passed, mde) => ({ id, title: `${id} title`, estimate, ci, passed, mde, plain: '' });
const extensionFile = {
  primary: { test: 'Pooled H1', estimate: 0.021, ci: [0.004, 0.038], mde: 0.047, passed: true },
  primary_passed: true,
  overlap_dropped: 3,
  extension: {
    n: 1890, days: 301,
    hypotheses: [hyp('H1', 0.019, [0.001, 0.037], true, 0.05), hyp('H2', 0.004, [-0.01, 0.02], false, 0.04)],
    coverage: [{ grade: 'A', coverage: 0.9, half_width: 0.4, n: 500 }],
  },
  original_test: { n: 485, days: 51, hypotheses: [hyp('H1', 0.0349, [-0.2314, 0.0787], false, 0.2215)] },
  pooled: { n: 2375, days: 352, hypotheses: [hyp('H1', 0.021, [0.004, 0.038], true, 0.047), hyp('H1b', 0.01, [-0.01, 0.03], false, 0.05)] },
};

describe('third check: 2025 history extension', () => {
  it('shows the pooled decision, the markets/days per set, and the pooled tests', () => {
    render(<EvidenceView data={fixture} extension={extensionFile} />);
    const section = screen.getByTestId('extension2025');
    expect(within(section).getByTestId('extension-headline')).toHaveTextContent(/pooled test passed/);
    const sets = within(section).getByTestId('extension-sets');
    expect(within(sets).getAllByRole('row')).toHaveLength(4); // header + extension, original, pooled
    expect(within(sets).getByText('352')).toBeInTheDocument(); // pooled days
    expect(within(sets).getByText('0.222')).toBeInTheDocument(); // original MDE 0.2215, so the shrink is visible
    const pooled = within(section).getByTestId('extension-pooled');
    expect(within(pooled).getAllByRole('row')).toHaveLength(3);
  });

  it('says plainly when the pooled test did not pass', () => {
    const failed = { ...extensionFile, primary: { ...extensionFile.primary, passed: false, ci: [-0.01, 0.03] } };
    render(<EvidenceView data={fixture} extension={failed} />);
    expect(screen.getByTestId('extension-headline')).toHaveTextContent(/did not pass/);
  });

  it('renders nothing for a missing or wrong-shaped file', () => {
    const { rerender } = render(<EvidenceView data={fixture} extension={null} />);
    expect(screen.queryByTestId('extension2025')).not.toBeInTheDocument();
    rerender(<EvidenceView data={fixture} extension={election} />);
    expect(screen.queryByTestId('extension2025')).not.toBeInTheDocument();
  });

  it('is loaded by the page when the file exists', async () => {
    vi.stubGlobal('fetch', fakeFetch({ 'phase0_results.json': fixture, 'extension2025.json': extensionFile }));
    render(<Evidence />);
    expect(await screen.findByTestId('extension2025')).toBeInTheDocument();
  });
});

/** A minimal xv_study2.json in the shape scripts/xv_stage4.py writes. */
const t = (estimate, ci, mde, pass) => ({ estimate, ci, mde, pass, n: 100, days: 40 });
const study2File = {
  n_pairs: 100, independent_days: 40, cuts_points: [1, 2, 5],
  exclusions_X5: { eligible_pairs: 112, no_clean_result: 4, settled_differently: 8 },
  decision: { letter: 'INCONCLUSIVE: letter test', bar_width: 'PASS: width test' },
  tests: { H1: t(0.01, [-0.05, 0.07], 0.09, false), H6: t(0.006, [0.001, 0.012], 0.008, true) },
};

describe('fourth check: Study 2 cross-venue grade', () => {
  it('shows both decisions, the exclusions and one row per test present', () => {
    render(<EvidenceView data={fixture} study2={study2File} />);
    const section = screen.getByTestId('study2');
    expect(within(section).getByTestId('study2-decision')).toHaveTextContent(/INCONCLUSIVE: letter test/);
    expect(within(section).getByTestId('study2-decision')).toHaveTextContent(/PASS: width test/);
    expect(section).toHaveTextContent(/8 pairs were left out because the two venues settled them differently/);
    expect(within(within(section).getByTestId('study2-tests')).getAllByRole('row')).toHaveLength(3);
  });

  it('renders nothing for a missing or wrong-shaped file', () => {
    const { rerender } = render(<EvidenceView data={fixture} study2={null} />);
    expect(screen.queryByTestId('study2')).not.toBeInTheDocument();
    rerender(<EvidenceView data={fixture} study2={extensionFile} />);
    expect(screen.queryByTestId('study2')).not.toBeInTheDocument();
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

describe('top-of-page summary', () => {
  it('says the letter was tested three ways and the next-day ranges are too wide to count, even before the data loads', async () => {
    vi.stubGlobal('fetch', fakeFetch({ 'phase0_results.json': fixture }));
    render(<Evidence />);
    const s = screen.getByTestId('evidence-top-summary');
    expect(s).toHaveTextContent(/Phase 0/);
    expect(s).toHaveTextContent(/2025 extension/);
    expect(s).toHaveTextContent(/Study 2/);
    expect(s).toHaveTextContent(/None of them showed that the letter predicts which prices end up wrong/);
    expect(s).toHaveTextContent(/72–86 points wide/);
    // the existing sections still render below it
    expect(await screen.findAllByTestId('hypothesis')).not.toHaveLength(0);
  });
});

/** A minimal forecast_model.json in the shape scripts/run_forecast_model.py writes (Study 3). */
const study3File = {
  n: 1500,
  n_train: 1411,
  days: 216,
  pass: false,
  H1_gain_vs_recal: { estimate: -0.0023, ci95: [-0.004, -0.0001] },
  H2_gain_vs_market: { estimate: -0.0024, ci95: [-0.0045, 0.0002] },
  brier: { price: 0.1461, recal: 0.1462, m: 0.1484 },
  log_loss: { price: 0.4536, recal: 0.454, m: 0.4634 },
};

describe('Study 3 section', () => {
  it('shows the fail, both tests and the three Brier scores', () => {
    render(<EvidenceView data={fixture} study3={study3File} />);
    const section = screen.getByTestId('study3');
    expect(within(section).getByTestId('study3-decision')).toHaveTextContent(/FAIL/);
    // header row + H1 + H2
    expect(within(within(section).getByTestId('study3-tests')).getAllByRole('row')).toHaveLength(3);
    expect(within(section).getByTestId('study3-scores')).toHaveTextContent('0.1484');
  });

  it('is left out when the file is missing or malformed', () => {
    const { rerender } = render(<EvidenceView data={fixture} study3={null} />);
    expect(screen.queryByTestId('study3')).not.toBeInTheDocument();
    rerender(<EvidenceView data={fixture} study3={{ pass: true }} />);
    expect(screen.queryByTestId('study3')).not.toBeInTheDocument();
  });
});
