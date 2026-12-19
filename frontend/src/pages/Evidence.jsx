/**
 * Evidence: the pre-registered tests of the A–D letter (now shown only as a
 * descriptive "liquidity tier"). The page opens with a hand-written bottom
 * line (<TopSummary>): three tests found the letter does not predict which
 * prices end up wrong. The next-day ranges hit ~90% coverage only because they
 * were 72–86 points wide (trained on the price at close), so they are switched off.
 *
 * Main section: the Phase 0 backtest. Does the grade actually predict how wrong
 * a price turns out to be?
 *
 * Data: public/data/phase0_results.json (written by the Python backtest).
 *   status "example" -> made-up fixture, shown with an "example data" tag
 *   status "pending" -> "results not yet computed" panel
 *   status "final"   -> real results
 *   file missing     -> "results not yet computed" panel
 *
 * Optional second file: public/data/election2024.json (written by
 * scripts/run_election2024.py). It applies the frozen Phase 0 grade to the
 * 2024 US election markets. Shape:
 *   { n, events, grade_counts: {A,B,C,D},
 *     hypotheses: [{ id, title, estimate, ci: [lo, hi], passed, mde }],
 *     by_grade: [...same rows as by_grade.grade_v0...],
 *     coverage: [{ grade, coverage, half_width, n }] }
 * If that file is missing or not in this shape, its section is simply left
 * out (no error panel), because it is an extra, not the main result.
 *
 * Sections, in order (each is a small function below, so they are easy to
 * reorder or delete):
 *   Summary line · Headline finding (only for a final file whose H1 failed) ·
 *   Hypothesis cards (with "smallest detectable effect" when the file has
 *   `mde`) · Excess Brier by grade (chart + table) · Reliability diagrams ·
 *   Permutation test · Interval coverage · By category · By venue ·
 *   Robustness checks · Exploratory flags (clearly labelled, optional) ·
 *   Second check: 2024 election (optional) · Notes
 *
 * Real files contain null wherever the backend got NaN (e.g. a category with
 * too few markets has no gap, or no `matched_gap`). Every table cell goes
 * through stat()/int()/pct(), which print "–" for null, so nothing shows NaN.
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
  // Optional extra file; only used when it loads (state 'ok').
  const election = useJson(FILES.election2024);
  const extension = useJson(FILES.extension2025);
  const study2 = useJson(FILES.study2);
  const study3 = useJson(FILES.forecastModel);
  // "ready" (used by the screenshot script) once ALL requests have finished
  const ready = [result, election, extension, study2, study3].every((r) => r.state !== 'loading');
  return (
    <section aria-labelledby="evidence-title" data-ready={ready ? 'true' : undefined}>
      <h1 id="evidence-title" className="page-title">
        Evidence: does the letter predict which prices are wrong?
      </h1>
      {/* Static bottom line, shown whatever the data files say (see TopSummary below). */}
      <TopSummary />
      {result.state === 'ok' ? (
        <EvidenceView
          data={result.data}
          election={election.state === 'ok' ? election.data : null}
          extension={extension.state === 'ok' ? extension.data : null}
          study2={study2.state === 'ok' ? study2.data : null}
          study3={study3.state === 'ok' ? study3.data : null}
        />
      ) : (
        <LoadState result={result} what="Phase 0 backtest" file="public/data/phase0_results.json" />
      )}
    </section>
  );
}

/**
 * The bottom line, in plain words, above all the detailed sections.
 *
 * This is hand-written text, not computed from the files, because it
 * summarises three separate studies (Phase 0, the 2025 extension and
 * Study 2). If a future study changes the conclusion, edit the text here.
 * The detailed sections below still come straight from the JSON files.
 */
export function TopSummary() {
  return (
    <div className="headline-finding ev-top-summary" role="note" data-testid="evidence-top-summary">
      <p>
        <strong>Bottom line.</strong> The A–D letter (a liquidity score) was tested three ways, each with the tests
        written down in advance: the <strong>Phase 0</strong> backtest, the <strong>2025 extension</strong> on newer
        markets, and <strong>Study 2</strong>, which graded Kalshi–Polymarket disagreement. None of them showed that
        the letter predicts which prices end up wrong. The site now shows the letter only as a description of
        trading activity (“liquidity tier”). The next-day ranges are not evidence either: they covered 88–96% of cases, but only because they
        averaged 72–86 points wide. Their model was trained on the price at close (almost the outcome), not on a
        24-hour move, so they are switched off until retrained.
      </p>
      <p>
        <strong>Study 3</strong> then trained a model on 2025 markets to turn the price into a better probability.
        On 1,500 later markets it was <em>less</em> accurate than the plain price. A day before close, these prices
        are already about as well calibrated as the data can show.
      </p>
      <p className="muted small">The full results of each test follow.</p>
    </div>
  );
}

/**
 * Pure renderer for a loaded phase0_results.json object.
 * `election` (optional) is a loaded election2024.json object, or null.
 * `extension` (optional) is a loaded extension2025.json object, or null.
 * `study2` (optional) is a loaded xv_study2.json object, or null.
 * `study3` (optional) is a loaded forecast_model.json object, or null.
 */
export function EvidenceView({ data, election = null, extension = null, study2 = null, study3 = null }) {
  if (!data || data.status === 'pending') {
    return <LoadState result={{ state: 'pending' }} what="Phase 0 backtest" />;
  }
  return (
    <div className="evidence">
      <Summary data={data} />
      <HeadlineFinding data={data} />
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
        <GapTable rows={data.by_category ?? []} labelKey="category" labelHeader="Category" />
      </Section>

      {Array.isArray(data.by_venue) && data.by_venue.length > 0 && (
        <Section
          title="By venue"
          intro="The same D minus A gap, computed separately for each exchange."
        >
          <GapTable rows={data.by_venue} labelKey="venue" labelHeader="Venue" format={venueName} />
        </Section>
      )}

      <Robustness robustness={data.robustness} />
      <Exploratory exploratory={data.exploratory} />

      <Election2024 data={election} />
      <Extension2025 data={extension} />
      <Study2 data={study2} />
      <Study3 data={study3} />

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

/**
 * One sentence explaining the "smallest detectable effect" (MDE). Shown once
 * under the hypothesis cards, and above the 2024 table, when any hypothesis
 * has an `mde` field. (The backend computes mde as 2.8 standard errors:
 * 80% power at the 5% two-sided level.)
 */
function MdeExplainer() {
  return (
    <p className="muted small mde-note" data-testid="mde-note">
      <strong>Smallest detectable effect</strong>: the smallest true effect this test had a good (80%) chance of
      detecting with the data we have. A failed test with a large smallest detectable effect means “not enough data
      yet”, not “no effect”.
    </p>
  );
}

/** True when at least one hypothesis carries a numeric `mde`. */
function hasMde(list) {
  return list.some((h) => isNum(h?.mde));
}

/** passed true / false / null -> 'pass' | 'fail' | 'na' (null = could not be evaluated). */
function verdictState(passed) {
  return passed === true ? 'pass' : passed === false ? 'fail' : 'na';
}

/** Pass/fail pill: icon + word, so it never relies on colour alone. */
function Verdict({ passed }) {
  const state = verdictState(passed);
  return (
    <span className={`verdict verdict-${state}`}>
      <span aria-hidden="true">{state === 'pass' ? '✓' : state === 'fail' ? '✗' : '–'}</span>{' '}
      {state === 'pass' ? 'Passed' : state === 'fail' ? 'Failed' : 'Not evaluated'}
    </span>
  );
}

/**
 * Plain-language headline for a FINAL results file whose main test (H1)
 * failed. Every number comes from the JSON:
 *   - independent days = n_markets.focus_test_events. The bootstrap resamples
 *     whole calendar days (see the notes in the file), so this is the real
 *     sample size for the confidence intervals, not the number of markets.
 *   - smallest detectable effect = H1's `mde`.
 * Shown only when status is "final" and H1 has passed === false; renders
 * nothing for example files, passing results or missing H1.
 */
function HeadlineFinding({ data }) {
  const h1 = (data.hypotheses ?? []).find((h) => h?.id === 'H1');
  if (data.status !== 'final' || !h1 || h1.passed !== false) return null;
  const days = data.n_markets?.focus_test_events;
  const mde = h1.mde;
  return (
    <div className="headline-finding" role="note" data-testid="headline-finding">
      <p>
        <strong>The pre-registered test did not find an effect.</strong>{' '}
        {isNum(mde) && (
          <>
            {isNum(days) ? `With only ${int(days)} independent days in the test set, the` : 'The'} smallest effect it
            could detect ({stat(mde, 2)}) is far larger than any plausible one — so this is “not enough data yet”, not
            “no effect”.
          </>
        )}
      </p>
    </div>
  );
}

/** One card per hypothesis with a pass/fail badge (icon + word, not colour alone). */
function Hypotheses({ list }) {
  if (list.length === 0) return null;
  return (
    <>
      <div className="hyp-grid" role="list" aria-label="Pre-registered hypotheses">
        {list.map((h) => {
          const state = verdictState(h.passed);
          return (
            <article key={h.id} className={`hyp-card hyp-${state}`} role="listitem" data-testid="hypothesis">
              <header>
                <span className="hyp-id">{h.id}</span>
                <Verdict passed={h.passed} />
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
              {/* only when the results file includes it (newer backend versions do) */}
              {isNum(h.mde) && (
                <p className="hyp-stat" data-testid="mde">
                  Smallest detectable effect <strong>{stat(h.mde)}</strong>
                </p>
              )}
            </article>
          );
        })}
      </div>
      {hasMde(list) && <MdeExplainer />}
    </>
  );
}

/* ------------------------------------------------------------------------ */
/* Second check: the 2024 US election, graded with the frozen Phase 0 grade  */
/* ------------------------------------------------------------------------ */

/**
 * True when `d` looks like election2024.json (and not, say, a copy of
 * phase0_results.json): it needs a hypotheses list plus `n` or `grade_counts`.
 */
export function isElectionData(d) {
  return Boolean(
    d && typeof d === 'object' && Array.isArray(d.hypotheses) && (isNum(d.n) || (d.grade_counts && typeof d.grade_counts === 'object')),
  );
}

/**
 * Section for election2024.json. Renders nothing at all when the file is
 * missing or malformed. "Frozen" = the grade cut-offs and weights from Phase 0
 * were reused unchanged, so this is a genuinely out-of-sample check.
 */
function Election2024({ data }) {
  if (!isElectionData(data)) return null;
  const counts = data.grade_counts ?? {};
  const hyps = data.hypotheses;
  return (
    <section className="ev-section" data-testid="election2024">
      <h2>Second check: 2024 US election (frozen grade)</h2>
      <p className="muted section-intro">
        We took the grade exactly as fitted above, without refitting anything, and applied it to{' '}
        {isNum(data.n) ? <strong>{int(data.n)}</strong> : 'the'} markets
        {isNum(data.events) && <> from {int(data.events)} events</>} about the 2024 US election, whose outcomes are now
        known. Nothing in the grade was tuned on these markets. Because the grade cut-offs were not refitted, the four
        grades need not hold equal numbers of markets.
      </p>

      {Object.keys(counts).length > 0 && (
        <p className="grade-counts" aria-label="Markets per grade">
          {GRADES.filter((g) => isNum(counts[g])).map((g) => (
            <span key={g} className="grade-count">
              <GradeBadge grade={g} size="sm" /> {int(counts[g])}
            </span>
          ))}
        </p>
      )}

      {hasMde(hyps) && <MdeExplainer />}
      <div className="table-wrap">
        <table data-testid="election-table">
          <thead>
            <tr>
              <th scope="col">Test</th>
              <th scope="col" className="num">Estimate</th>
              <th scope="col" className="num">95% CI</th>
              <th scope="col" className="num">Smallest detectable effect</th>
              <th scope="col">Result</th>
            </tr>
          </thead>
          <tbody>
            {hyps.map((h, i) => (
              <tr key={h.id ?? i}>
                <td>
                  <span className="hyp-id">{h.id}</span> {h.title}
                  {h.plain && <div className="muted small">{h.plain}</div>}
                </td>
                <td className="num">{stat(h.estimate)}</td>
                <td className="num">{isNum(h.ci?.[0]) ? `${stat(h.ci[0])} to ${stat(h.ci[1])}` : '–'}</td>
                <td className="num">{stat(h.mde)}</td>
                <td>
                  <Verdict passed={h.passed} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* the detail tables reuse the ones from the main sections above */}
      {Array.isArray(data.by_grade) && data.by_grade.length > 0 && <ByGradeTable byGrade={{ grade_v0: data.by_grade }} />}
      {Array.isArray(data.coverage) && data.coverage.length > 0 && (
        <details className="table-details">
          <summary>Show 24-hour interval coverage</summary>
          <CoverageTable rows={data.coverage} />
        </details>
      )}
    </section>
  );
}

/* ------------------------------------------------------------------------ */
/* Third check: 2025 history, frozen grade, pooled with the Phase 0 test set */
/* ------------------------------------------------------------------------ */

/**
 * True when `d` looks like extension2025.json (written by
 * scripts/run_extension2025.py): it has a `pooled` block with hypotheses
 * and the pre-registered `primary` decision.
 */
export function isExtensionData(d) {
  return Boolean(d && typeof d === 'object' && d.primary && Array.isArray(d?.pooled?.hypotheses));
}

/** One hypotheses table (id/title, estimate, CI, smallest detectable effect, result). */
function HypothesisTable({ hyps, testId }) {
  return (
    <div className="table-wrap">
      <table data-testid={testId}>
        <thead>
          <tr>
            <th scope="col">Test</th>
            <th scope="col" className="num">Estimate</th>
            <th scope="col" className="num">95% CI</th>
            <th scope="col" className="num">Smallest detectable effect</th>
            <th scope="col">Result</th>
          </tr>
        </thead>
        <tbody>
          {hyps.map((h, i) => (
            <tr key={h.id ?? i}>
              <td>
                <span className="hyp-id">{h.id}</span> {h.title}
              </td>
              <td className="num">{stat(h.estimate)}</td>
              <td className="num">{isNum(h.ci?.[0]) ? `${stat(h.ci[0])} to ${stat(h.ci[1])}` : '–'}</td>
              <td className="num">{stat(h.mde)}</td>
              <td>
                <Verdict passed={h.passed} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * Section for extension2025.json. Renders nothing when the file is missing.
 * The point of this check is MORE INDEPENDENT DAYS: the original test failed
 * because 51 days could only detect a very large effect. The table of sets
 * shows how many days each part adds and how the smallest detectable effect shrinks.
 */
function Extension2025({ data }) {
  if (!isExtensionData(data)) return null;
  const { extension: ext, original_test: orig, pooled, primary } = data;
  // The rows of the "which markets" table; the extension may be null if nothing was eligible.
  const sets = [
    ['2025 extension (Jan 2025 – Mar 2026)', ext],
    ['Original Phase 0 test set', orig],
    ['Pooled (the pre-registered decision)', pooled],
  ].filter(([, s]) => s);
  const h1mde = (s) => s?.hypotheses?.find((h) => h.id === 'H1')?.mde;
  return (
    <section className="ev-section" data-testid="extension2025">
      <h2>Third check: 2025 history (frozen grade, more independent days)</h2>
      <p className="muted section-intro">
        The first test could only spot a very large effect because its test set covered few independent days. Here the
        same grade, frozen and not refitted, is applied to politics and macro markets that closed between January 2025
        and March 2026, and pooled with the original test set. The plan was written down before this data was
        downloaded (deviation D7).
      </p>

      <div className="headline-finding" role="note" data-testid="extension-headline">
        <strong>
          {primary.passed
            ? 'The pre-registered pooled test passed: grade-D markets ended up measurably further from the truth than grade-A.'
            : 'The pre-registered pooled test did not pass: the interval still includes zero.'}
        </strong>{' '}
        Estimate {stat(primary.estimate)} (95% CI {stat(primary.ci?.[0])} to {stat(primary.ci?.[1])}); smallest
        detectable effect {stat(primary.mde)}.
      </div>

      <div className="table-wrap">
        <table data-testid="extension-sets">
          <thead>
            <tr>
              <th scope="col">Markets used</th>
              <th scope="col" className="num">Markets</th>
              <th scope="col" className="num">Independent days</th>
              <th scope="col" className="num">Smallest detectable effect (H1)</th>
            </tr>
          </thead>
          <tbody>
            {sets.map(([label, s]) => (
              <tr key={label}>
                <td>{label}</td>
                <td className="num">{int(s.n)}</td>
                <td className="num">{int(s.days)}</td>
                <td className="num">{stat(h1mde(s))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3>Pooled</h3>
      <HypothesisTable hyps={pooled.hypotheses} testId="extension-pooled" />

      {ext && (
        <details className="table-details">
          <summary>Show the 2025 markets on their own</summary>
          <HypothesisTable hyps={ext.hypotheses} testId="extension-alone" />
          {Array.isArray(ext.coverage) && ext.coverage.length > 0 && <CoverageTable rows={ext.coverage} />}
        </details>
      )}
    </section>
  );
}

/* ------------------------------------------------------------------------ */
/* Study 2: cross-venue agreement grade (XV1)                                */
/* ------------------------------------------------------------------------ */

// Plain-English names for the Study 2 tests, in the order they are shown.
// Edit these strings to change the table labels; the keys match
// scripts/xv_stage4.py's `tests` block.
const STUDY2_TESTS = [
  ['H1', 'Primary: are prices less accurate when Kalshi and Polymarket disagree? (decides the letter)'],
  ['H6', 'Does the price move more over the next 12 hours when they disagree? (decides bar width)'],
  ['H1s', 'Rank correlation of disagreement with error (all pairs)'],
  ['H1e', 'Excess Brier gap, D minus A'],
  ['H2', 'Does disagreement beat a volume-only grade?'],
  ['H1v', 'Per-venue gap (includes a built-in arithmetic part)'],
  ['H1v_minus_floor', 'Per-venue gap minus the built-in arithmetic part'],
  ['H3', 'When they disagree, is the busier venue the one that is right?'],
  ['H5', 'Gap bigger than fees (2 points) vs within fees'],
];

/** True when `d` looks like xv_study2.json (it has `tests` and `decision`). */
export function isStudy2Data(d) {
  return Boolean(d && typeof d === 'object' && d.decision && d.tests && typeof d.tests === 'object');
}

/**
 * Section for xv_study2.json. Renders nothing when the file is missing.
 * The runner stores each test as {estimate, ci, mde, pass}; here they are
 * mapped to the {id, title, estimate, ci, mde, passed} rows HypothesisTable expects.
 */
function Study2({ data }) {
  if (!isStudy2Data(data)) return null;
  const hyps = STUDY2_TESTS.filter(([id]) => data.tests[id]).map(([id, title]) => ({
    id,
    title,
    estimate: data.tests[id].estimate,
    ci: data.tests[id].ci,
    mde: data.tests[id].mde,
    passed: data.tests[id].pass,
  }));
  const ex = data.exclusions_X5 ?? {};
  return (
    <section className="ev-section" data-testid="study2">
      <h2>Fourth check: does Kalshi–Polymarket disagreement predict error? (Study 2)</h2>
      <p className="muted section-intro">
        A new grade, written down before any data was collected: for questions listed on both Kalshi and
        Polymarket, grade A means the two prices agree closely and grade D means they are far apart. The matched
        questions were picked by two independent review passes without seeing prices or outcomes, and the cut-offs
        ({(data.cuts_points ?? []).join(' / ')} points) were frozen before outcomes were downloaded.
      </p>

      <div className="headline-finding" role="note" data-testid="study2-decision">
        <strong>Letter: </strong>
        {data.decision.letter}
        <br />
        <strong>Bar width: </strong>
        {data.decision.bar_width}
      </div>

      <p className="muted">
        {int(data.n_pairs)} matched pairs over {int(data.independent_days)} independent days.
        {isNum(ex.settled_differently) && ex.settled_differently > 0
          ? ` ${int(ex.settled_differently)} pairs were left out because the two venues settled them differently.`
          : ''}
        {isNum(ex.no_clean_result) && ex.no_clean_result > 0
          ? ` ${int(ex.no_clean_result)} were left out because a venue had no clean Yes/No result.`
          : ''}
      </p>

      <HypothesisTable hyps={hyps} testId="study2-tests" />
    </section>
  );
}

/** True when `d` looks like forecast_model.json (it has the two tests and `pass`). */
export function isStudy3Data(d) {
  return Boolean(d && typeof d === 'object' && d.H1_gain_vs_recal && d.H2_gain_vs_market && 'pass' in d);
}

// Short labels for the three forecasts compared in Study 3.
const STUDY3_FORECASTS = [
  ['price', 'Market price'],
  ['recal', 'Recalibrated price'],
  ['m', 'Trained model'],
];

/**
 * Section for forecast_model.json (Study 3, docs/PREREG_MODEL.md).
 * Two pre-registered tests: does the trained model have a lower Brier score
 * than (H1) the recalibrated price and (H2) the raw market price? Positive
 * numbers favour the model. Renders nothing when the file is missing.
 */
function Study3({ data }) {
  if (!isStudy3Data(data)) return null;
  const hyps = [
    ['H1', 'Model beats the recalibrated price (Brier gain)', data.H1_gain_vs_recal],
    ['H2', 'Model beats the market price (Brier gain)', data.H2_gain_vs_market],
  ].map(([id, title, t]) => ({
    id,
    title,
    estimate: t.estimate,
    ci: t.ci95,
    mde: null,
    // Pass = lower end of the 95% CI above zero.
    passed: Array.isArray(t.ci95) && t.ci95[0] > 0,
  }));
  return (
    <section className="ev-section" data-testid="study3">
      <h2>Fifth check: can a trained model improve the price? (Study 3)</h2>
      <p className="muted section-intro">
        A model was trained on {int(data.n_train ?? 1411)} markets that closed in 2025 and early 2026. It saw the
        price 24 hours before close plus 19 trading measures (volume, staleness, spread, wallet concentration and
        so on). It then gave a probability for {int(data.n)} markets that closed April–December 2026 (
        {int(data.days)} close days). To pass, it had to beat both the market price and a simple recalibration of
        the price. All of this was written down before training.
      </p>
      <div className="headline-finding" role="note" data-testid="study3-decision">
        <strong>{data.pass ? 'PASS' : 'FAIL'}: </strong>
        {data.pass
          ? 'the trained model gave more accurate probabilities than both baselines.'
          : 'the trained model was less accurate than the plain market price. Neither it nor recalibration improved on the price.'}
      </div>
      <HypothesisTable hyps={hyps} testId="study3-tests" />
      <div className="table-wrap">
        <table data-testid="study3-scores">
          <thead>
            <tr>
              <th scope="col">Forecast</th>
              <th scope="col" className="num">Brier score (lower is better)</th>
              <th scope="col" className="num">Log loss</th>
            </tr>
          </thead>
          <tbody>
            {STUDY3_FORECASTS.map(([k, label]) => (
              <tr key={k}>
                <td>{label}</td>
                <td className="num">{isNum(data.brier?.[k]) ? data.brier[k].toFixed(4) : '–'}</td>
                <td className="num">{isNum(data.log_loss?.[k]) ? data.log_loss[k].toFixed(4) : '–'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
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
                  <td className="num">{ciText(r.ci)}</td>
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
                {/* election2024 rows have no `target`; the pre-registered target is always 90% */}
                <td className="num">{pct(r.target ?? 0.9)}</td>
                <td className="num">{isNum(r.coverage) ? `${(r.coverage * 100).toFixed(1)}%` : '–'}</td>
                <td>
                  <span className={`verdict verdict-${ok ? 'pass' : 'fail'}`}>
                    <span aria-hidden="true">{ok ? '✓' : '✗'}</span> {ok ? 'Yes' : 'No'}
                  </span>
                </td>
                <td className="num">{widthText(r)}</td>
                <td className="num">{int(r.n)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** Human names for the robustness checks in results.robustness. Add new keys here. */
const ROBUSTNESS_LABEL = {
  kalshi_mid_price: 'Kalshi priced at the bid-ask midpoint instead of the last trade',
  without_election_nights: 'Leaving out markets that closed on election nights',
  not_closed_early: 'Only markets that ran to their scheduled close',
};

/**
 * Robustness checks: the main D − A gap recomputed under different choices,
 * to see whether the result hinges on one of them. Data: results.robustness,
 * an object { check_name: { n, gap_D_minus_A, ci, matched_gap?, matched_ci? } }.
 * Renders nothing if the file has no robustness block.
 */
function Robustness({ robustness }) {
  if (!robustness || typeof robustness !== 'object') return null;
  const rows = Object.entries(robustness)
    .filter(([, v]) => v && typeof v === 'object')
    .map(([key, v]) => ({ ...v, check: ROBUSTNESS_LABEL[key] ?? key.replace(/_/g, ' ') }));
  if (rows.length === 0) return null;
  return (
    <Section
      title="Robustness checks"
      intro="The main D minus A gap, recomputed with one analysis choice changed at a time. If the answer flips sign or the interval moves a lot, the main result depends on that choice."
    >
      <div data-testid="robustness">
        <GapTable rows={rows} labelKey="check" labelHeader="Check" capitalise={false} />
      </div>
    </Section>
  );
}

/**
 * Exploratory (NOT pre-registered) analyses. Currently only the manipulation
 * flags: results.exploratory.flags = { n_flagged, n, thresholds, note }.
 * Labelled with an "exploratory" pill so it is never read as a tested result.
 */
function Exploratory({ exploratory }) {
  const flags = exploratory?.flags;
  if (!flags || typeof flags !== 'object') return null;
  return (
    <Section title="Exploratory: manipulation flags">
      <div className="exploratory" data-testid="exploratory">
        <p>
          <span className="exploratory-tag">exploratory, not pre-registered</span>{' '}
          {isNum(flags.n_flagged) && isNum(flags.n) ? (
            <>
              <strong>{int(flags.n_flagged)}</strong> of {int(flags.n)} test markets were flagged as possibly
              manipulated by the exploratory flag rules. These rules are not part of the grade and were not tested.
            </>
          ) : (
            'Manipulation flags were computed for the test markets.'
          )}
        </p>
        {flags.note && <p className="muted small">{String(flags.note)}</p>}
      </div>
    </Section>
  );
}

/**
 * Table of D − A gaps with 95% CIs and an inline CI strip, one row per group.
 * Used for by_category, by_venue and the robustness checks.
 *   labelKey     which field names the row ("category", "venue", "check")
 *   format       optional function to prettify that label (e.g. venueName)
 * A "same-price gap" column (matched_gap) is added when any row has that
 * field, even if its value is null (then the cell shows "–"). Rows with only
 * `n` (too few markets to estimate anything) show dashes.
 */
function GapTable({ rows, labelKey, labelHeader, format = (v) => v, capitalise = true }) {
  if (rows.length === 0) return <p className="muted">Not available.</p>;
  const showMatched = rows.some((r) => 'matched_gap' in r);
  // shared scale for the inline CI strips: include 0 and every CI end
  const ends = rows.flatMap((r) => [r.ci?.[0], r.ci?.[1], r.gap_D_minus_A]).filter(isNum);
  const span = Math.max(...ends.map(Math.abs), 0.01) * 1.1;
  const domain = [Math.min(0, ...ends) < 0 ? -span : -span * 0.25, span];
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th scope="col">{labelHeader}</th>
            <th scope="col" className="num">n</th>
            <th scope="col" className="num">D − A gap</th>
            <th scope="col" className="num">95% CI</th>
            {showMatched && (
              <th scope="col" className="num" title="D − A gap in Brier score comparing markets at the same displayed price">
                Same-price gap (95% CI)
              </th>
            )}
            <th scope="col">
              <span className="sr-only">Gap with confidence interval; vertical line is zero</span>
              <span aria-hidden="true">0 = no difference</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => {
            const label = format(r[labelKey]) || '–';
            return (
              <tr key={`${r[labelKey]}-${i}`}>
                <td className={capitalise ? 'cap' : undefined}>{label}</td>
                <td className="num">{int(r.n)}</td>
                <td className="num">{signedStat(r.gap_D_minus_A)}</td>
                <td className="num">{ciText(r.ci)}</td>
                {showMatched && (
                  <td className="num">
                    {signedStat(r.matched_gap)}
                    {isNum(r.matched_ci?.[0]) && <span className="muted"> ({ciText(r.matched_ci)})</span>}
                  </td>
                )}
                <td>
                  <CiStrip
                    estimate={r.gap_D_minus_A}
                    ci={r.ci}
                    domain={domain}
                    label={`${label}: gap ${stat(r.gap_D_minus_A)}, 95% CI ${ciText(r.ci)}`}
                  />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** [lo, hi] -> "−0.231 to 0.079", or "–" when either end is missing. */
function ciText(ci) {
  return isNum(ci?.[0]) && isNum(ci?.[1]) ? `${stat(ci[0])} to ${stat(ci[1])}` : '–';
}

/**
 * Interval width in points. Phase 0 rows give `mean_width`; election2024 rows
 * give `half_width` (the interval is price ± half_width, so width = 2 × that).
 */
function widthText(r) {
  const w = isNum(r.mean_width) ? r.mean_width : isNum(r.half_width) ? 2 * r.half_width : null;
  return w === null ? '–' : `${(w * 100).toFixed(1)} pts`;
}

/** Sort rows A, B, C, D (unknown grades last). */
function sortByGrade(rows) {
  const idx = (g) => (GRADES.includes(g) ? GRADES.indexOf(g) : 99);
  return [...rows].sort((a, b) => idx(a.grade) - idx(b.grade));
}
