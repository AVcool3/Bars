/**
 * Method: static text explaining what each number on the site is, how it is
 * computed, and what it does NOT mean. No data file; edit the text directly.
 *
 * Keep it short and honest. In particular: the A–D letter is a liquidity
 * tier (descriptive), the next-day range is the only interval we draw, and
 * the historical frequency describes a group of past markets, not this one.
 */
import { OddsBadge } from '../components/OddsBars.jsx';

export default function Method() {
  return (
    <section className="prose" aria-labelledby="method-title" data-ready="true">
      <h1 id="method-title" className="page-title">
        Method
      </h1>
      <p className="lede">
        Every market on this site comes with a <strong>next-day range</strong>, a <strong>liquidity tier</strong>,
        a comparison with <strong>past markets at about the same price</strong>, and, where possible,{' '}
        <strong>other venues</strong> listing the same question. For example{' '}
        <OddsBadge price={0.62} nextDay={[0.52, 0.68]} grade="B" /> means: the market says 62%, its price is likely
        to be between 52% and 68% a day from now, and it is in liquidity tier B (moderate trading).
      </p>

      <h2>Verifying a sentence</h2>
      <p>
        The Verify page takes a sentence such as “Markets imply a 64% chance the Fed cuts in March” plus the market it
        quotes, and runs these checks against the live market:
      </p>
      <ul>
        <li>
          <strong>Price</strong>: is the stated probability inside, or close to, the live bid–ask and last trade?
        </li>
        <li>
          <strong>Freshness</strong>: how long ago was the last trade?
        </li>
        <li>
          <strong>Stated time</strong>: if the sentence names a time, what was the price then?
        </li>
        <li>
          <strong>Market status</strong>: is the market still open, or already closed or settled?
        </li>
        <li>
          <strong>Contract terms</strong>: does the contract pay on what the sentence says (for example “a cut” vs “a
          cut of exactly 25 bp”)?
        </li>
        <li>
          <strong>Other venues</strong>: what do other exchanges show, and is their contract really the same one?
        </li>
      </ul>
      <p>
        The verdict is “checks out”, “needs correction” or “cannot verify”, and the page suggests wording that
        states the price, the spread and the time.
      </p>

      <h2>The liquidity tier (A to D)</h2>
      <p>
        The tier describes how much trading stood behind a price in the 7 days <em>before</em> it was taken. It
        combines:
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
        Markets are ranked on this score against past markets: the most active quarter is A, the least active D.
        When there is not enough trading data to place a market, it gets no tier.
      </p>
      <p>
        <strong>What the tier is not:</strong> a measure of how far to trust the price. We tested that idea three
        times with pre-registered tests (the Phase 0 backtest, a 2025 extension, and a cross-venue study), and none
        showed that the letter predicts which prices end up wrong. The tier is shown because liquidity is useful
        context (a thin market is cheaper to move), not as an accuracy score. See the Evidence page.
      </p>

      <h2>The next-day range</h2>
      <p>
        <code>move_interval_24h</code> is meant to be a range for where the price will be a day from now.{' '}
        <strong>It is switched off for now</strong> (the API returns <code>null</code> with a warning). The model
        behind it was trained on the price at close, which is almost the outcome, rather than on a 24-hour move. Its
        90% ranges did cover 88–96% of cases, but only because they averaged 72–86 points wide, which tells a reader
        nothing. When a model with a true 24-hour target exists, the range will be printed with both ends (for
        example 52–68% around 62%), never as “plus or minus”.
      </p>

      <h2>Past markets at about this price</h2>
      <p>
        <code>historical_frequency</code> answers a different question: of past markets that traded at about this
        price, how often did they resolve YES? For example “Past markets at about this price resolved YES 71% of the
        time (90% CI 60–80%, 143 markets)”. This describes the group of past markets, not this market, so it is
        shown as a sentence and never drawn as a bar around the price. When too few past markets match, it is
        pooled across liquidity tiers and says so.
      </p>

      <h2>Other venues, the consensus and disagreement</h2>
      <p>
        Each extra row is a separate, independent source: another exchange listing the same question, a probability
        implied by options prices, or a forecasting platform. The <strong>consensus</strong> is an equal-weight
        average of the sources on the log-odds scale: every source counts the same. <strong>Disagreement</strong> is
        the gap between the highest and lowest source price: <em>low</em> up to 2 points (about the size of trading
        fees), <em>medium</em> up to 5 points, <em>high</em> above 5. Sites that simply resell one exchange’s prices
        are <em>not</em> counted as independent, so they never add a row.
      </p>

      <h2>Limits</h2>
      <ul>
        <li>These are descriptive statistics, not the truth. Any market can be wrong.</li>
        <li>
          Options-implied probabilities are “risk-neutral”: they include what traders pay for insurance, so they are
          not the same as real-world probabilities.
        </li>
        <li>
          The “same” question on two venues can settle on different rules or data sources. We flag known differences,
          but matching is imperfect, which is why each match says whether it is confirmed.
        </li>
        <li>
          Kalshi’s data terms restrict republishing raw data, so the site shows derived statistics, not raw trades.
        </li>
      </ul>
    </section>
  );
}
