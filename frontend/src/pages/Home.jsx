/**
 * Home: "Check prediction-market numbers before you publish or act on them."
 *
 * Order matters (verification first, then the bars):
 *   1. Intro + a call-to-action card for the Verify page (#/verify), which
 *      checks a whole sentence about a market.
 *   2. The "Live" lookup box: one market's price, next-day range, liquidity
 *      tier, past-market comparison and other venues (needs VITE_API_URL).
 *   3. A grid of example markets, each drawn with <OddsBars>.
 *
 * Wording rule: the A–D letter is a LIQUIDITY TIER that describes trading
 * activity. Three pre-registered tests found it does not predict which
 * prices end up wrong, so nothing here may say it tells you how much to
 * trust a price.
 *
 * Data: public/data/examples.json  ->  { example: true, markets: [RELIABILITY, ...] }
 * To show real markets, replace that file with the same shape (or point
 * VITE_DATA_BASE at the API, see src/lib/data.js). When `example` is not
 * true the "example data" tags disappear.
 *
 * The Live box (src/components/LiveBox.jsx) only works when VITE_API_URL is
 * set (otherwise it shows a one-line how-to). Delete <LiveBox /> below to
 * remove it.
 */
import OddsBars, { OddsBadge } from '../components/OddsBars.jsx';
import LoadState from '../components/LoadState.jsx';
import LiveBox from '../components/LiveBox.jsx';
import ExampleTag, { isExampleData } from '../components/ExampleTag.jsx';
import { FILES, useJson } from '../lib/data.js';

export default function Home() {
  const result = useJson(FILES.examples);
  const markets = result.state === 'ok' ? (result.data.markets ?? []) : [];
  const example = result.state === 'ok' && isExampleData(result.data);
  // the first market doubles as the inline OddsBadge demo in the intro text
  const demo = markets[0];

  return (
    <section aria-labelledby="home-title" data-ready={result.state !== 'loading' ? 'true' : undefined}>
      <h1 id="home-title" className="page-title">
        Check prediction-market numbers before you publish or act on them
      </h1>
      <p className="lede">
        “Markets imply a 58% chance the Fed cuts in March” is easy to write and easy to get wrong: the price may
        have moved, the last trade may be days old, the contract may only pay on a cut of exactly 25 basis points,
        and another exchange may say something different. Error Bars checks those things for you.
      </p>

      {/* ---------- 1. Verification first ---------- */}
      <div className="verify-cta" data-testid="verify-cta">
        <h2 className="live-title">Verify a sentence</h2>
        <p>
          Paste the sentence and the market it quotes. You get a verdict (checks out, needs correction, or cannot
          verify), each check spelled out, and suggested wording to copy.
        </p>
        <ul className="small">
          <li>the stated probability against the live bid, ask and last trade;</li>
          <li>how recently the market traded, and the price at the time you name;</li>
          <li>whether the market is still open and what its contract actually pays on;</li>
          <li>the same question on other venues, and whether it is really the same contract.</li>
        </ul>
        <a className="button-link" href="#/verify">
          Go to Verify
        </a>
      </div>

      {/* ---------- 2. The bars ---------- */}
      <p className="lede">
        For a single market, the bars show the price, the same question on other venues (with the range each one
        quotes), a <strong>liquidity tier</strong> from A to D describing how much trading stands behind it, and how
        often past markets at about this price resolved YES. A next-day range will be added once it has a model
        trained on real 24-hour moves (see Method).
        {demo && (
          <>
            {' '}
            In running text a price looks like this: <OddsBadge market={demo} />.
          </>
        )}{' '}
        The liquidity tier describes trading activity only; in our tests it did not predict which prices turn out
        wrong (see <a href="#/evidence">Evidence</a>).
      </p>

      <LiveBox />

      <div className="section-head">
        <h2>Example markets</h2>
        {example && <ExampleTag />}
      </div>

      {result.state !== 'ok' ? (
        <LoadState result={result} what="example markets" file="public/data/examples.json" />
      ) : (
        <div className="market-grid">
          {markets.map((m, i) => (
            <OddsBars key={m.market?.id ?? i} market={m} showExampleTag={example} />
          ))}
        </div>
      )}
    </section>
  );
}
