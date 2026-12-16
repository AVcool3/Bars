/**
 * <BenchmarkSummary data={...} />
 *
 * "How well does the checker work?": the claim benchmark's results, shown on
 * the Verify page. Data comes from public/data/benchmark.json, written by
 * scripts/bench_site.py from the committed results (reports/BENCHMARK.md has
 * the full write-up). Nothing here is computed in the browser except
 * formatting.
 *
 * What each number means (keep these sentences in sync with the report):
 *  - error rate: share of real published sentences that were wrong;
 *  - caught: wrong sentences the checker flagged (recall);
 *  - false alarms: correct sentences it flagged anyway;
 *  - injected: real sentences with their number moved 15 points, flagged.
 *
 * To change wording, edit the JSX below; to change numbers, re-run
 * scripts/bench_site.py (never hand-edit the JSON).
 */

/** 0.075 -> "7.5%"; null -> "–". One decimal unless it is a whole number. */
function pct(x) {
  if (typeof x !== 'number' || Number.isNaN(x)) return '–';
  const v = Math.round(x * 1000) / 10;
  return `${Number.isInteger(v) ? v.toFixed(0) : v.toFixed(1)}%`;
}

/** [0.024, 0.139] -> "2.4–13.9%"; anything else -> null (then no CI is shown). */
function ci(pair) {
  if (!Array.isArray(pair) || pair.length !== 2 || pair.some((v) => typeof v !== 'number')) return null;
  return `${pct(pair[0]).replace('%', '')}–${pct(pair[1])}`;
}

/** True if `data` has the fields this component reads (guards against a broken file). */
export function isBenchmarkData(data) {
  const t = data?.test;
  return Boolean(t && typeof t.errors === 'number' && typeof t.correct === 'number' && t.ci95);
}

export default function BenchmarkSummary({ data }) {
  if (!isBenchmarkData(data)) return null;
  const t = data.test;
  const inj = t.injected;
  const errorsTotal = Object.entries(data.labels || {})
    .filter(([k]) => k !== 'correct' && k !== 'unidentifiable')
    .reduce((s, [, v]) => s + v, 0);
  const identifiable = data.sentences - (data.labels?.unidentifiable ?? 0);

  return (
    <section className="benchmark-summary" aria-labelledby="bench-title" data-testid="benchmark-summary">
      <h2 id="bench-title">How well does it work?</h2>
      <p>
        We collected {data.sentences} real published sentences that quote Kalshi or Polymarket ({data.articles}{' '}
        articles). Two independent labelling passes by AI agents, which could not see each other's work or the
        checker, judged each one against the market's price history (they agreed {pct(data.agreement?.label)} of the
        time; disagreements went to a third reviewer). Then the checker was run once on a held-out set of {t.n}.
      </p>
      <dl className="bench-stats">
        <div data-testid="bench-errors">
          <dt>Published sentences that were wrong</dt>
          <dd>
            {errorsTotal} of {identifiable} ({pct(errorsTotal / identifiable)}), mostly prices that had since moved
          </dd>
        </div>
        {inj && (
          <div data-testid="bench-injected">
            <dt>Deliberately wrong numbers caught (real sentences, number moved 15 points)</dt>
            <dd>
              {pct(inj.recall)} of {inj.n}
              {ci(inj.ci95?.recall) && <span className="ci"> (95% CI {ci(inj.ci95.recall)})</span>}
            </dd>
          </div>
        )}
        <div data-testid="bench-false-alarms">
          <dt>Correct sentences flagged anyway</dt>
          <dd>
            {t.flagged_correct} of {t.correct} ({pct(t.false_alarm_rate)})
            {ci(t.ci95?.false_alarm_rate) && <span className="ci"> (95% CI {ci(t.ci95.false_alarm_rate)})</span>}
          </dd>
        </div>
        <div data-testid="bench-real-errors">
          <dt>Real wrong sentences caught (held-out set)</dt>
          <dd>
            {t.flagged_errors} of {t.errors}: too few to measure reliably
          </dd>
        </div>
      </dl>
      <p className="note">
        The checker is told which market a sentence is about; finding the market from the sentence alone is not
        tested yet. Its false alarms come from reading sentences (spelled-out numbers, "from X to Y", dates mistaken
        for the contract's month), not from price data. Full method and every miss: <code>{data.report}</code>.
      </p>
    </section>
  );
}
