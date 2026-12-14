/**
 * Evidence: the Phase 0 backtest. Does the grade actually predict how wrong
 * a price turns out to be?
 *
 * Data: public/data/phase0_results.json (written by the Python backtest).
 *   status "example" -> made-up fixture, shown with an "example data" tag
 *   status "pending" -> "results not yet computed" panel
 *   status "final"   -> real results
 *   file missing     -> "results not yet computed" panel
 *
 * Sections, in order (each is a small function below, so they are easy to
 * reorder or delete):
 *   Summary line · Hypothesis cards (H1–H4) · Excess Brier by grade (chart +
 *   table) · Reliability diagrams · Permutation test · Interval coverage ·
 *   By category · Notes
 *
 * `Evidence` does the loading; `EvidenceView` only renders, which is what
 * the tests use.
 */
import LoadState from '../components/LoadState.jsx';
import ExampleTag, { isExampleData } from '../components/ExampleTag.jsx';
import GradeBadge from '../components/GradeBadge.jsx';
import ExcessBrierChart from '../components/charts/ExcessBrierChart.jsx';
import ReliabilityDiagram from '../components/charts/ReliabilityDiagram.jsx';
import PermutationHistogram from '../components/charts/PermutationHistogram.jsx';
import CiStrip from '../components/charts/CiStrip.jsx';
import { FILES, useJson } from '../lib/data.js';
import { GRADES } from '../lib/grades.js';
import { int, isNum, pct, signedStat, stat, venueName } from '../lib/format.js';

/** The pre-registered acceptable coverage range for the 90% intervals (H4). */
const COVERAGE_OK = [0.87, 0.93];

/** Labels for the grading schemes that may appear under `by_grade`. */
const SCHEME_LABEL = {
  grade_v0: 'Grade v0 (pre-registered)',
  volume_only: 'Volume-only baseline',
  grade_v1: 'Grade v1 (fitted, exploratory)',
};

export default function Evidence() {
  const result = useJson(FILES.phase0);
  return (
    <section aria-labelledby="evidence-title" data-ready={result.state !== 'loading' ? 'true' : undefined}>
      <h1 id="evidence-title" className="page-title">
        Evidence: does the grade predict error?
      </h1>
      {result.state === 'ok' ? (
        <EvidenceView data={result.data} />
      ) : (
        <LoadState result={result} what="Phase 0 backtest" file="public/data/phase0_results.json" />
      )}
    </section>
  );
}

/** Pure renderer for a loaded phase0_results.json object. */
export function EvidenceView({ data }) {
  if (!data || data.status === 'pending') {
    return <LoadState result={{ state: 'pending' }} what="Phase 0 backtest" />;
  }
  return (
    <div className="evidence">
      <Summary data={data} />
      <Hypotheses list={data.hypotheses ?? []} />

      <Section
        title="Excess Brier score by grade"
        intro="Excess Brier is how far a price ended up from the outcome, minus what you would expect from a perfectly calibrated price at that level, so 50% markets are not penalised just for being uncertain. 0 = as good as calibrated; higher = worse. Whiskers are 95% confidence intervals."
      >
        <ExcessBrierChart byGrade={data.by_grade} />
        <ByGradeTable byGrade={data.by_grade} />
      </Section>

      <Section
        title="Reliability by grade"
        intro="Each dot groups markets with a similar price (x) and shows how often they actually happened (y). On the dashed diagonal = calibrated. A flatter line means prices were over-confident."
      >
        <ReliabilityDiagram reliability={data.reliability} />
      </Section>

      <Section
        title="Is the gap just luck? (permutation test)"
        intro="We shuffled the grade labels at random many times and recomputed the D minus A gap each time (grey bars). If the real gap (solid line) is far to the right of the shuffles, the grade is picking up something real."
      >
        {data.permutation ? <PermutationHistogram permutation={data.permutation} /> : <p className="muted">Not available.</p>}
      </Section>

      <Section
        title="Do the 90% intervals cover 90%?"
        intro={`The 24-hour price-move intervals should contain the real outcome about 90% of the time in every grade (pre-registered range ${pct(COVERAGE_OK[0])}–${pct(COVERAGE_OK[1])}), and should be wider for thinner markets.`}
      >
        <CoverageTable rows={data.coverage ?? []} />
      </Section>

      <Section
        title="By category"
        intro="The D minus A gap in mean excess Brier within each topic. Dots right of the zero line mean grade D markets were worse than grade A."
      >
        <CategoryTable rows={data.by_category ?? []} />
      </Section>

      {Array.isArray(data.notes) && data.notes.length > 0 && (
        <Section title="Notes">
          <ul className="notes">
            {data.notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------------ */

/** Wrapper giving every section the same heading + intro styling. */
function Section({ title, intro, children }) {
  return (
    <section className="ev-section">
      <h2>{title}</h2>
      {intro && <p className="muted section-intro">{intro}</p>}
      {children}
    </section>
  );
}

/** Status tag, date, sample sizes, link to the pre-registration. */
function Summary({ data }) {
  const n = data.n_markets ?? {};
  const venues = Object.entries(n.by_venue ?? {})
    .map(([v, k]) => `${int(k)} ${venueName(v)}`)
    .join(', ');
  return (
    <div className="ev-summary">
      <p>
        {isExampleData(data) ? <ExampleTag>example data, not real results</ExampleTag> : <span className="final-tag">{data.status ?? 'results'}</span>}
        {data.generated_at && <span className="muted"> · generated {String(data.generated_at).slice(0, 10)}</span>}
      </p>
      <p>
        Tested on <strong>{int(n.test)}</strong> markets ({int(n.focus_test)} politics + macro in the focus set) after
        fitting on <strong>{int(n.train)}</strong> earlier ones{venues && <> ({venues} in total)</>}. The tests and
        pass/fail rules were written down before any data was downloaded
        {data.preregistration && (
          <>
            {' '}
            (<code>{data.preregistration}</code>)
          </>
        )}
        .
      </p>
    </div>
  );
}

/** One card per hypothesis with a pass/fail badge (icon + word, not colour alone). */
function Hypotheses({ list }) {
  if (list.length === 0) return null;
  return (
    <div className="hyp-grid" role="list" aria-label="Pre-registered hypotheses">
      {list.map((h) => {
        // passed may be true / false, or null if it could not be evaluated
        const state = h.passed === true ? 'pass' : h.passed === false ? 'fail' : 'na';
        return (
          <article key={h.id} className={`hyp-card hyp-${state}`} role="listitem" data-testid="hypothesis">
            <header>
              <span className="hyp-id">{h.id}</span>
              <span className={`verdict verdict-${state}`}>
                <span aria-hidden="true">{state === 'pass' ? '✓' : state === 'fail' ? '✗' : '–'}</span>{' '}
                {state === 'pass' ? 'Passed' : state === 'fail' ? 'Failed' : 'Not evaluated'}
              </span>
            </header>
            <h3>{h.title}</h3>
            <p className="hyp-plain">{h.plain}</p>
            <p className="hyp-stat">
              Estimate <strong>{stat(h.estimate)}</strong>
              {isNum(h.ci?.[0]) && (
                <>
                  {' '}
                  (95% CI {stat(h.ci[0])} to {stat(h.ci[1])})
                </>
              )}
            </p>
          </article>
        );
      })}
    </div>
  );
}

/** Numbers behind the bar chart, for every grading scheme in the file. */
function ByGradeTable({ byGrade = {} }) {
  const schemes = Object.keys(byGrade).filter((k) => Array.isArray(byGrade[k]));
  if (schemes.length === 0) return null;
  return (
    <details className="table-details">
      <summary>Show the numbers</summary>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">Scheme</th>
              <th scope="col">Grade</th>
              <th scope="col" className="num">n</th>
              <th scope="col" className="num">Mean excess Brier</th>
              <th scope="col" className="num">95% CI</th>
              <th scope="col" className="num">Brier</th>
              <th scope="col" className="num">Calibration slope</th>
            </tr>
          </thead>
          <tbody>
            {schemes.flatMap((k) =>
              sortByGrade(byGrade[k]).map((r) => (
                <tr key={`${k}-${r.grade}`}>
                  <td>{SCHEME_LABEL[k] ?? k}</td>
                  <td>
                    <GradeBadge grade={r.grade} size="sm" />
                  </td>
                  <td className="num">{int(r.n)}</td>
                  <td className="num">{signedStat(r.mean_excess_brier)}</td>
                  <td className="num">
                    {stat(r.ci?.[0])} to {stat(r.ci?.[1])}
                  </td>
                  <td className="num">{stat(r.brier)}</td>
                  <td className="num">{stat(r.calibration_slope, 2)}</td>
                </tr>
              )),
            )}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function CoverageTable({ rows }) {
  if (rows.length === 0) return <p className="muted">Not available.</p>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th scope="col">Grade</th>
            <th scope="col" className="num">Target</th>
            <th scope="col" className="num">Actual coverage</th>
            <th scope="col">In range?</th>
            <th scope="col" className="num">Mean width</th>
            <th scope="col" className="num">n</th>
          </tr>
        </thead>
        <tbody>
          {sortByGrade(rows).map((r) => {
            const ok = isNum(r.coverage) && r.coverage >= COVERAGE_OK[0] && r.coverage <= COVERAGE_OK[1];
            return (
              <tr key={r.grade}>
                <td>
                  <GradeBadge grade={r.grade} size="sm" />
                </td>
                <td className="num">{pct(r.target)}</td>
                <td className="num">{isNum(r.coverage) ? `${(r.coverage * 100).toFixed(1)}%` : '–'}</td>
                <td>
                  <span className={`verdict verdict-${ok ? 'pass' : 'fail'}`}>
                    <span aria-hidden="true">{ok ? '✓' : '✗'}</span> {ok ? 'Yes' : 'No'}
                  </span>
                </td>
                <td className="num">{isNum(r.mean_width) ? `${(r.mean_width * 100).toFixed(1)} pts` : '–'}</td>
                <td className="num">{int(r.n)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function CategoryTable({ rows }) {
  if (rows.length === 0) return <p className="muted">Not available.</p>;
  // shared scale for the inline CI strips: include 0 and every CI end
  const ends = rows.flatMap((r) => [r.ci?.[0], r.ci?.[1], r.gap_D_minus_A]).filter(isNum);
  const span = Math.max(...ends.map(Math.abs), 0.01) * 1.1;
  const domain = [Math.min(0, ...ends) < 0 ? -span : -span * 0.25, span];
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th scope="col">Category</th>
            <th scope="col" className="num">n</th>
            <th scope="col" className="num">D − A gap</th>
            <th scope="col" className="num">95% CI</th>
            <th scope="col">
              <span className="sr-only">Gap with confidence interval; vertical line is zero</span>
              <span aria-hidden="true">0 = no difference</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.category}>
              <td className="cap">{r.category}</td>
              <td className="num">{int(r.n)}</td>
              <td className="num">{signedStat(r.gap_D_minus_A)}</td>
              <td className="num">
                {stat(r.ci?.[0])} to {stat(r.ci?.[1])}
              </td>
              <td>
                <CiStrip
                  estimate={r.gap_D_minus_A}
                  ci={r.ci}
                  domain={domain}
                  label={`${r.category}: gap ${stat(r.gap_D_minus_A)}, 95% CI ${stat(r.ci?.[0])} to ${stat(r.ci?.[1])}`}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Sort rows A, B, C, D (unknown grades last). */
function sortByGrade(rows) {
  const idx = (g) => (GRADES.includes(g) ? GRADES.indexOf(g) : 99);
  return [...rows].sort((a, b) => idx(a.grade) - idx(b.grade));
}
