/**
 * Home ("Bars"): a one-paragraph explanation, the "Live" lookup box, then a
 * grid of example markets, each drawn with <OddsBars>.
 *
 * Data: public/data/examples.json  ->  { example: true, markets: [RELIABILITY, ...] }
 * To show real markets, replace that file with the same shape (or point
 * VITE_DATA_BASE at the API, see src/lib/data.js). When `example` is not
 * true the "example data" tags disappear.
 *
 * The Live box (src/components/LiveBox.jsx) is separate: it asks the running
 * API for one market chosen in a form, and only works when VITE_API_URL is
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
        How much should you trust a prediction-market price?
      </h1>
      <p className="lede">
        A market that says “62%” might be a deep, busy market or a handful of trades that one person could push
        around. Error Bars puts a grade (A best, D worst) on each price based on how much real trading stands behind
        it in the past week, and draws a 90% band showing how far the true chance could plausibly be from the price.
        Where other independent sources exist, such as a second exchange, options markets or forecasters, each gets
        its own bar, and they are combined into a consensus.
        {demo && (
          <>
            {' '}
            In running text, a price looks like this: <OddsBadge market={demo} />.
          </>
        )}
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
