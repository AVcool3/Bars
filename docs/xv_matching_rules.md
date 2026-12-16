# Study 2: rules for deciding that two events are the same question

This turns the matching rules in `docs/PREREG_CROSSVENUE.md` (stage 1) into a
checklist that two independent reviewers can apply the same way. It was
written while the metadata crawl was running, before any candidate had been
looked at. It adds detail but changes no rule in the plan.

Reviewers see **only** titles, outcome names, dates and rules text
(`data/xv/candidates.jsonl`). No prices, volumes or results exist in that
file. Reviewers must not look anything up: decide from the file alone.

## A candidate is a MATCH only if all five hold

1. **Same underlying question.** Same country/state/district, same office
   or body, same stage (primary ≠ general ≠ runoff; nominee ≠ primary
   winner), same party where relevant, same meeting for the Fed, same person.
2. **Same settlement criterion.** For example: winner ≠ margin of victory ≠
   vote share; popular vote ≠ electoral college; "party wins" ≠ "person
   wins"; "seat count above X" ≠ "control of the chamber". For the Fed: the
   change in the target range (upper bound) decided at that meeting.
3. **Resolution dates within 48 hours**, judged from the dates in the titles
   and rules (the listed dates can be loose, especially on Polymarket).
4. **Outcomes map one-to-one**, using one of:
   * `name`: several outcomes that are people or parties, named the same on
     both venues (matching ignores accents, dots and case);
   * `fed`: Fed meeting buckets: cut 25 bp, cut more than 25 bp, hold,
     hike 25 bp, hike more than 25 bp. Buckets that do not line up (for
     example "rate above 4.25%" ladders) are excluded;
   * `binary`: exactly one yes/no market on each side, where "Yes" means
     the same thing on both.

   Ladders of thresholds (e.g. "more than 50 seats", "more than 52 seats")
   are excluded: they cannot be paired one-to-one by name.
5. **Polymarket outcomes are "Yes"/"No"** (the file shows `outcome_labels`).
   Markets with other outcome labels (e.g. "Democratic"/"Republican" in one
   market) are excluded.

If any point is unclear from the file, the decision is **exclude**, with the
reason.

## Conflicts

* Each Kalshi event matches at most one Polymarket event. If two Polymarket
  candidates both pass, keep the one with more outcome pairs; if tied, exclude
  both and log it.
* Each individual market (on either venue) may appear in at most one final
  pair. If a market would appear twice, the pair from the higher-scoring
  candidate is kept and the other logged.

## Record

For each candidate: `decision` (match / exclude), `pair_by` (name / fed /
binary, for matches), and a short `reason`. Pass 1 covers every candidate.
Pass 2 is a separate reviewer who does not see pass 1's reasons. It covers
every event pass 1 excluded where any candidate scored 0.5 or more, plus a
seeded random 20% of pass 1's matches (seed 2026). Any disagreement means
exclude.

The outcome pairs themselves are produced by code
(`bars/xv_match.outcome_pairs`) from the event-level decision, not by hand.
