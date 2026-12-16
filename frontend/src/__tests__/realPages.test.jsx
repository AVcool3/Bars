// Smoke test: render every page's view with the REAL files in public/data/
// (whatever the backend last wrote) and check nothing crashes and no NaN,
// Infinity or "undefined" leaks into the page. Values are never asserted, so
// this keeps passing as results change. Missing files are skipped.
import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import OddsBars from '../components/OddsBars.jsx';
import ClaimCheck from '../components/ClaimCheck.jsx';
import { EvidenceView } from '../pages/Evidence.jsx';
import { CrossVenueView } from '../pages/CrossVenue.jsx';
import { AttackView } from '../pages/AttackLab.jsx';

const DIR = path.resolve(__dirname, '../../public/data');
const load = (f) => (fs.existsSync(path.join(DIR, f)) ? JSON.parse(fs.readFileSync(path.join(DIR, f), 'utf8')) : null);
const maybe = (f) => (load(f) ? it : it.skip);

/** Render and check the HTML (text AND attributes) is free of NaN etc. */
function expectClean(ui) {
  const { container } = render(ui);
  expect(container.innerHTML).not.toMatch(/NaN|Infinity|undefined/);
  return container;
}

describe('pages render the real public/data files cleanly', () => {
  maybe('examples.json')('Home: every market card', () => {
    for (const m of load('examples.json').markets) expectClean(<OddsBars market={m} />);
  });
  maybe('verify_examples.json')('Verify: every example claim check', () => {
    for (const x of load('verify_examples.json').examples) expectClean(<ClaimCheck result={x.response} claim={x.request?.claim} showExampleTag />);
  });
  maybe('phase0_results.json')('Evidence (with election2024.json if present)', () => {
    expectClean(<EvidenceView data={load('phase0_results.json')} election={load('election2024.json')} />);
  });
  maybe('cross_venue.json')('Cross-venue', () => {
    expectClean(<CrossVenueView data={load('cross_venue.json')} />);
  });
  maybe('attacks.json')('Attack lab: one chart point per attack', () => {
    const data = load('attacks.json');
    const c = expectClean(<AttackView data={data} />);
    expect(c.querySelectorAll('[data-testid="attack-point"]')).toHaveLength(data.attacks.length);
  });
});
