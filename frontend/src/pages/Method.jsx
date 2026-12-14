/**
 * Method: static text explaining the grade, the intervals, the extra sources
 * and the limits. No data file; edit the text directly.
 *
 * Keep it short and honest: this page is where readers learn what the bars
 * do NOT mean.
 */
import { OddsBadge } from '../components/OddsBars.jsx';

export default function Method() {
  return (
    <section className="prose" aria-labelledby="method-title" data-ready="true">
      <h1 id="method-title" className="page-title">
        Method
      </h1>
      <p className="lede">
        Every price on this site comes with three things: a <strong>grade</strong>, a <strong>90% band</strong>, and,
        where possible, <strong>other sources</strong> to compare against. For example{' '}
        <OddsBadge price={0.62} interval={[0.53, 0.7]} grade="B" /> means: the market says 62%, the true chance is
        plausibly within about 9 points of that, and the market is a grade B.
      </p>

      <h2>The grade (A to D)</h2>
      <p>
        The grade is a liquidity and integrity score computed only from the 7 days of trading <em>before</em> the
        price was taken. It combines:
      </p>
      <ul>
        <li>dollar volume and the number of trades;</li>
        <li>staleness: how long since the last trade;</li>
        <li>price impact per dollar traded (the Amihud measure);</li>
        <li>the spread implied by back-and-forth price moves (the Roll measure) and the quoted bid-ask spread;</li>
        <li>how concentrated the volume is in a few wallets;</li>
        <li>the share of “round-trip” volume that looks like wash trading;</li>
        <li>the share of volume traded in thin, overnight hours.</li>
      </ul>
      <p>
        Markets are ranked on this score; the top quarter of past markets is A, the bottom quarter D. A grade D price
        is not necessarily wrong, but it is cheaper to push around and historically drifted further from what
        actually happened.
      </p>

      <h2>The bands</h2>
      <p>
        <strong>90% band</strong> (<code>interval_90</code>): we look at past markets with a similar price and the
        same grade, and ask how often those events actually happened. The band is the range that real-world frequency
        fell in. Thin markets get wider bands because their prices have been less reliable.
      </p>
      <p>
        <strong>Next 24 hours</strong> (<code>move_interval_24h</code>): a conformal prediction interval for where
        the price itself is likely to be a day from now, calibrated separately for each grade. If future markets
        behave like past ones, it covers the real outcome about 90% of the time.
      </p>

      <h2>Extra bars and the consensus</h2>
      <p>
        Each extra row is a separate, independent source: another exchange listing the same question, a probability
        implied by options prices, or a forecasting platform. The <strong>consensus</strong> is a weighted average of
        the sources on the log-odds scale (hover a row to see its weight). <strong>Disagreement</strong> is how
        far apart the sources are. Sites that simply resell one exchange’s prices are <em>not</em> counted as
        independent, so they never add a bar.
      </p>

      <h2>Limits</h2>
      <ul>
        <li>This is a statistical model, not the truth. A grade A market can still be wrong.</li>
        <li>
          Options-implied probabilities are “risk-neutral”: they include what traders pay for insurance, so they are
          not the same as real-world probabilities.
        </li>
        <li>
          The “same” question on two venues can settle on different rules or data sources. We flag known differences,
          but matching is imperfect.
        </li>
        <li>
          Kalshi’s data terms restrict republishing raw data, so the site shows derived statistics, not raw trades.
        </li>
        <li>The backtest covers one season of markets; see the Evidence page for how well the grade held up.</li>
      </ul>
    </section>
  );
}
