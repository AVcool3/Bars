# Collector brief (claim benchmark 2)

You collect published sentences that quote a prediction-market probability.
Rules: `docs/BENCHMARK2_PROTOCOL.md` §1 (and `docs/BENCHMARK_PROTOCOL.md` §1 with
its change log). Read both before starting.

**Your topic** is given in your instructions. Search the web for news articles on
it that quote Kalshi, Polymarket or "prediction markets" with a specific number
("72%", "35 cents", "1 in 4"), published 2025-01-01 to 2026-12-16 by a named outlet.

* **Skip** any article whose URL is in `benchmark2/exclude_urls.txt`, and any
  syndicated copy of one (same headline on Yahoo, AOL, MSN, station groups).
* **Skip** pages owned by Kalshi, Polymarket or Gemini, and anonymous SEO pages.
* In each article you open, record **every** qualifying sentence, up to 3 per
  article, in the order they appear. Do not pick or skip sentences because
  they are easy or hard to read, and do not look up market prices: you are not
  judging whether they are right.
* Copy each sentence exactly as published (headlines and subheads count).
* Aim for about 50 sentences from at least 20 different articles. Prefer a
  spread of outlets and dates over many sentences from one site.

Output: one JSON object per line, appended to the file named in your
instructions:

```json
{"sentence": "...", "outlet": "Fox Business", "url": "https://...",
 "published_at": "2025-11-26T13:51:26-05:00", "time_shown": true,
 "venue_named": "kalshi|polymarket|both|generic",
 "topic": "fed", "search_query": "the query that found it",
 "notes": "which market/meeting/race it refers to if the article says; if the venue
           is named in a neighbouring sentence or the headline, say so; sponsorship or
           affiliate labels; whether published_at came from the page or metadata"}
```

`published_at`: the article's publication time from the page or its metadata
(ISO 8601 with offset). `time_shown` is false when only a date is available
(then give the date, `YYYY-MM-DD`).
