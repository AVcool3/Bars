# Claim benchmark: protocol (fixed before labelling and before the verifier is run)

**Question:** when someone publishes a sentence quoting a prediction-market
probability, how often is it wrong, and how many of the wrong ones does
`POST /v1/verify` (`bars/verify.py`) catch without flagging correct ones?

Written 2026-12-16, after collection started and **before** any sentence
was labelled or checked by the verifier. Changes after this point are logged
at the bottom with a date.

## 1. Sentences

* **Source:** published between 2025-01-01 and 2026-12-16 by a named outlet
  (news site, TV/radio site, magazine, newsletter, research note, or an
  outlet's social post). Not pages owned by Kalshi, Polymarket or Gemini; not
  anonymous SEO pages.
* **Content:** states a specific probability or price ("72%", "35 cents",
  "1 in 4") and attributes it to Kalshi, Polymarket, or "prediction/betting
  markets" meaning those venues.
* **Collection:** four collectors split by topic (macro; US election races;
  other politics and world; crypto, tech, culture and a little sport). Each
  records **every** qualifying sentence in the articles it opens (up to 3 per
  article), without checking prices or judging correctness.
* **Selection to the final set:** drop exact duplicates and sentences that
  fail the criteria above. If more than 120 remain, keep at most 3 per article
  and sample 120 at random (seed 2026), so that after `unidentifiable` drops
  about 100 remain.

## 2. Split

Articles (URLs), not sentences, are split at random (seed 2026): **30% dev,
70% test**. The verifier may be changed only after looking at dev results.
It is then frozen (sha256 of `bars/verify.py`, `bars/history.py` and
`bars/api/verify_fetchers.py` recorded) and run **once** on test.

## 3. Labels (made without seeing the verifier's output)

For each sentence a labeller finds **the market** it refers to and the price
**at publication** (`scripts/bench_tools.py`), then assigns one primary label:

| Label | Meaning |
|---|---|
| `correct` | Describes the contract accurately, names a venue that matches (or "prediction markets" and at least one venue matches), and the number is within tolerance at publication |
| `wrong_contract` | The number belongs to a different outcome from the one the sentence describes: one bucket's price quoted for a broader outcome (e.g. "cuts rates" with the exactly-25 bp price, when the buckets add up to more), a different date/deadline or threshold, YES/NO flipped, nomination vs general election |
| `wrong_venue` | The number doesn't match the venue named, but matches the other major venue |
| `stale` | Outside tolerance at publication, but inside tolerance at some point in the 72 h before |
| `wrong_number` | Outside tolerance at publication and in the 72 h before |
| `unidentifiable` | No specific market can be identified, or no price history exists |

Priority when several apply: `wrong_contract` > `wrong_venue` > `stale` >
`wrong_number`. Labellers also record every label that applies (`all_labels`).

**Which market:** the venue the sentence names. For "both" or generic
"prediction markets": the venue whose matching contract is closest to the
stated number. For a sentence whose outcome spans several buckets ("the Fed
cuts" = 25 bp or more), the market recorded is the bucket the sentence most
directly evokes (for Fed: the 25 bp bucket of that meeting), and the number is
judged against the buckets ADDED UP: within tolerance of the sum is `correct`;
matching only the single bucket is `wrong_contract`. Labellers record both the
bucket price and the sum.

**Tolerance:**
* Time shown: the number must lie within [low − 2 pts, high + 2 pts], where
  low/high are the price range over the 6 hours before publication, also
  allowing the bid/ask at publication when known (Kalshi).
* Date only: [low − 2, high + 2] over the publication day **and** the day
  before (US Eastern), because articles are often written the evening before.
* "About 60%", "roughly 3 in 5": the 2-point tolerance covers rounding. A
  range ("55–60%") is correct if it overlaps the allowed interval.
* Kalshi price = trades and hourly bid/ask; Polymarket price =
  `/v2/prices-history` points (3-hour buckets for older dates; stray single
  ticks excluded). These limits are reported with the results.

**Two independent passes:** two labellers each label every sentence alone
(different agents, separate folders, no access to each other's work or to
any verifier output). Agreement is measured (primary label; market id).
**Disagreements go to an adjudicator** who sees both passes' evidence (not the
verifier) and decides by this protocol. Agreement rates are reported.

## 4. Running the verifier

Input per sentence: the sentence, the adjudicated venue and market id, and
`stated_as_of` = publication time (noon US Eastern on the publication day
when only a date is shown). The verifier runs in "as of" mode: market state
at that time (`bars/api/verify_fetchers.historical`). Cross-venue is not
available as of a past time and is reported as unknown.

**Flagged** = verdict `needs_correction`. `cannot_verify` is reported
separately and counted as **not flagged**.

## 5. Results reported (test set; dev reported separately)

* **Error rate in published sentences:** share of identifiable sentences whose
  label is not `correct`, by label and by topic.
* **Recall:** flagged errors ÷ errors (overall and per label).
* **False-alarm rate:** flagged `correct` ÷ `correct`.
* **cannot_verify rate.**
* 95% CIs by bootstrap over articles (5,000 draws, seed 0).

**Bar set now:** the verifier is "useful as a pre-publication check" if, on
test, **recall ≥ 0.70 and false-alarm rate ≤ 0.20**. Below that, the result is
reported as is, with the failure cases listed.

## 6. Known limits (stated in advance)

* The verifier is **given** the correct market. Finding the market from free
  text is a separate, harder problem and is not tested here.
* Collectors are search-engine driven, so the set over-represents outlets
  that rank well in search. It is not a random sample of all coverage.
* Labels depend on reconstructed historical prices, which are coarse for
  Polymarket.

## Change log

* **2026-12-16, before any claim was labelled or any verifier output seen
  on collected claims:** the first draft labelled a bucket-spanning sentence
  `wrong_contract` even when its number matched the summed buckets. That is
  wrong (64% for "the Fed cuts" is the right number when 25 bp is 58% and
  50 bp+ is 6%). Changed the label rule and, to match, `bars/verify.py` now
  judges such sentences against the sum (tests updated). Found while testing
  the historical fetchers on a made-up example, not on benchmark data.

* **2026-12-16, after collectors reported and before labelling:** edge cases
  the collectors raised, settled before anyone looked at prices:
  - The venue may be named in the headline or the neighbouring sentence
    rather than the sentence itself. Included (a reader takes it that way);
    the attribution is carried in `notes` and given to labellers.
  - Headlines, deks and summary lines are published text: included.
  - Sentences that explain how contracts work with an example price ("a
    contract at 70 cents pays $1") rather than reporting a market's price:
    excluded at selection.
  - A sentence also naming PredictIt or a sportsbook is included only if it
    attributes the number to Kalshi, Polymarket or "prediction markets".
  - Outlet articles that carry a venue sponsorship or affiliate links are
    included and flagged `sponsored` so they can be reported separately.
  - Syndicated copies (Yahoo, AOL, station groups) keep the syndication time
    as published_at; only one copy of an article is kept.

* **2026-12-16, before labelling:** a sentence with several numbers ("96%
  for a 25 bp cut, nearly 4% for a hold") is judged on the **first**
  probability it attributes to a market; the others are recorded in notes.
  For the `stale` label, "the 72 h before" means the 72 hours before the
  reference time (publication time, or noon ET when only a date is shown).
  Labelling tools: `scripts/bench_tools.py` (`price`, `prior`, searches).
* **2026-12-16, during labelling, before any verifier run** (raised by a
  labeller; decided on the wording of the sentences, not on prices):
  - **Change over time** ("jumped from 54% to 65%"): the number judged is
    the one the sentence presents as current (65%), not the first one.
  - **Explicitly dated numbers** ("was at 10% in January", "53% on Sep 14"):
    judged at the time the sentence names (noon ET on that date when no time
    is given), recorded as the label's `reference_time`. The verifier then
    gets that time as `stated_as_of` (a user checking such a sentence would
    give the same). These are reported as a separate subgroup too.
  - **Sparse Polymarket history:** when no point falls in the 6 h window
    (older dates are often 12-hourly), the range is the last point before
    and the first point after the reference time.
  - **Several similar contracts on the named venue** (e.g. "when will BTC
    hit $150k" vs "what price will BTC hit"): the one whose price is closest
    to the stated number, as for generic attributions.
* **2026-12-16, after labelling, before any verifier run: supplementary
  injected-error set.** Two-pass labelling found few errors (about 7% of
  sentences), so recall on the natural set will have very wide intervals.
  Added, as a **supplementary** result that does not change the primary one
  or the bar: for each `correct` sentence, one copy with the judged number
  moved by 15 points (down if it is ≥ 50%, up otherwise), kept only if the
  new number is outside the tolerance interval AND outside the 72 h prior
  range by the label's own evidence (so the copy is a `wrong_number` by
  construction), and only if the number appears exactly once in the text.
  Sentences spanning several buckets are skipped (their tolerance is on the
  sum, which the label evidence does not always carry).
  Built by `scripts/bench_perturb.py` from labels only; reported as "recall
  on injected wrong numbers" per split. False alarms are still measured on
  the real `correct` sentences only.
* **2026-12-16, dev run 1 → verifier changes (allowed by §2, before the
  freeze).** First dev run: recall 2/4, false alarms 6/31, injected recall
  29/29. Changes, each a general rule with its own unit test, none keyed to
  a specific sentence:
  - "from X to Y" wording: the number checked is Y (the current one);
  - "more than / below X%" are bounds, not point values;
  - "Prozent" is a percent unit; "a cut higher than 25 bps" = 50 bp or more;
  - the month check compares only with a month the contract names (not the
    close date's month: "reached 70% in April" names when, not what);
  - a last trade older than 48 h is a caveat (warn), not a failure: a
    sentence can quote an old price accurately;
  - in "as of" mode the price check also accepts the price range around the
    stated time, exactly as §3's tolerance defines it (6 h window; the day
    and the day before for date-only; points either side when sparse). So
    the benchmark tests reading the sentence and the contract, not a
    different definition of "the price then".
  Not changed: "54-48" (no unit) stays unparsed.
* **2026-12-16, dev run 2.** Two fixes to the harness, not the verifier:
  (1) a sentence dated to a day without a time (label time = noon ET) is
  checked as date-only, as §3 says; the runner had treated it as an exact
  time. (2) The injected set wrongly included a bound ("more than 80%" moved
  to "more than 65%" is still true); copies whose number follows a bound
  phrase are now skipped. Remaining dev misses left as they are: a 92% vs
  90% sentence the labels call `stale` by 0.5 pt (the verifier warns), and
  "54-48" (no unit).
