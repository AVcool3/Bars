# Labeller brief (claim benchmark 2)

You are one of two independent labellers. Label each assigned sentence by
`docs/BENCHMARK2_PROTOCOL.md`, which points to `docs/BENCHMARK_PROTOCOL.md` for the
shared label rules (read both in full, including both change logs). Work alone.

**Do not** read any other labeller's folder, `benchmark/labels*`, `benchmark2/labels*`, or any
`reports/BENCHMARK*` file; **do not** run `bars/verify.py`, `/v1/verify`,
`scripts/run_benchmark.py`, `scripts/run_benchmark2.py`, `bars/claim_reader.py` or anything that calls the verifier. Your labels
must be made without seeing what the verifier says.

## For each sentence

1. Read the sentence, its `published_at`, `time_shown`, `venue_named` and the
   collector's `notes` (which may say which race or meeting it is about).
2. Find the market it refers to (protocol §3 "Which market"). Tools, run from
   `/home/user/bars`:
   ```
   .venv/bin/python scripts/bench_tools.py poly-search "<words>"
   .venv/bin/python scripts/bench_tools.py kalshi-search "<words>"
   .venv/bin/python scripts/bench_tools.py kalshi-markets SERIES [EVENT]
   .venv/bin/python scripts/bench_tools.py price VENUE ID WHEN
   .venv/bin/python scripts/bench_tools.py prior VENUE ID WHEN [HOURS]
   ```
   Polymarket ids are condition ids (`0x...`); Kalshi ids are market tickers.
   WHEN is the full ISO time when `time_shown` is true, else the date
   (`YYYY-MM-DD`, which the tool treats as noon US Eastern).
3. Get the price evidence at publication (`price`; for date-only, also
   `price` on the previous day), and the 72 h before (`prior`).
4. If the sentence's outcome spans several buckets (e.g. "the Fed cuts"),
   look up the other buckets of the same event at the same time and add them.
5. Apply the tolerance and choose `primary_label` and `all_labels`.

Searches are slow and some markets are hard to find; spend up to ~5 minutes
per sentence, then mark it `unidentifiable` with the reason.

## Output

Append one JSON object per line to `labels.jsonl` in YOUR folder:

```json
{"id": "c001",
 "identifiable": true,
 "venue": "kalshi",
 "market_id": "KXFEDDECISION-25DEC-C25",
 "market_title": "...", "outcome_label": "Cut 25bps",
 "stated_probability": 0.35,
 "stated_bound": "exact",
 "stated_range": null,
 "reference_time": "2025-11-20T14:05:00-05:00",
 "spans_buckets": false, "bucket_ids": [], "bucket_sum": null,
 "evidence": {"bid": 0.34, "ask": 0.35, "last": 0.35,
              "window_low": 0.31, "window_high": 0.36,
              "day_low": 0.16, "day_high": 0.38,
              "prev_day_low": null, "prev_day_high": null,
              "prior72_low": 0.16, "prior72_high": 0.38},
 "primary_label": "correct",
 "all_labels": ["correct"],
 "confidence": "high",
 "reasoning": "One to three sentences."}
```

`stated_probability` is the number the sentence gives for this market at the LATEST moment it
describes ("from 35% to 67%" -> 0.67; "fell 10 points from 34%" -> 0.24; "Eighty-two percent" -> 0.82);
null if none. `stated_bound` is "exact", "at_least" ("more than 80%") or "at_most" ("under 20%");
"about"/"around" are "exact". For a range or vague approximation ("~54–65%", "mid-50s",
"between 1% and 2%") give `stated_range: [low, high]` as fractions ("mid-50s" = [0.53, 0.57]) and
`stated_probability` = its midpoint; otherwise `stated_range` is null. Fractions in words
("around half", "one-quarter") are plain numbers, not ranges.

`venue`/`market_id` are null when unidentifiable. `confidence` is high,
medium or low. Keep `reasoning` short and factual.
