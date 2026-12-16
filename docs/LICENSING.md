# Data licensing: questions to settle before any commercial launch

**Status:** open. Nothing here is legal advice. We have not established what
permissions this project has beyond each venue's public developer terms, and
we have not yet read Kalshi's Developer Agreement in full ourselves. An
outside review (2026-12-16) reported that its Section 3 limits API use to
facilitating a member's own trading and restricts collecting, aggregating,
storing and sharing API-derived data without authorization. Check the current
text yourself before relying on that summary.

What the project does today, and why it matters:

| Use | Where in the repo | Risk |
|---|---|---|
| Downloading historical trades for research | `scripts/download_*`, `data/` (git-ignored) | Storage of API data |
| Publishing aggregate statistics (Brier gaps, coverage) | `reports/`, Evidence page | Derived data; usually the safest |
| Live API returning venue prices, bid/ask, last trade | `/v1/reliability`, `/v1/verify` | **Redistribution of real-time data** |
| Cross-venue comparison | `/v1/verify` cross-venue check, Cross-venue page | Aggregation across venues |
| Recorder storing order-book snapshots | `scripts/record_cross_venue.py` | Storage |
| AI agents reading prices through the MCP tool | `bars/mcp_server.py` | Redistribution to third parties |

## Questions to send (Kalshi first, then Polymarket and Gemini)

1. May a third party **show** your live prices (last trade, bid/ask) inside a
   verification result for a news organisation or AI tool, with attribution
   and a link? Free? Paid?
2. May we **store** historical trades and order-book snapshots for research
   and publish only **aggregate statistics** derived from them?
3. May we publish **derived metrics** (for example "last trade 47 minutes ago",
   "spread 2¢", "differs from venue X by 3 points") without the raw data?
4. Is a **cross-venue comparison** (your price next to another venue's for the
   same question) permitted?
5. Can AI agents (via an MCP tool or API) receive these results on behalf of
   their users?
6. Is there a **data licence or partnership programme** for media and
   research use? What does it cost?
7. Attribution and trademark rules for naming the venue in a suggested
   sentence ("On Kalshi, traders price ...").

## Until answered

* Keep raw venue data out of git (already enforced by `.gitignore`).
* Keep the live API **non-commercial** and rate-limited; no paid plans.
* Prefer derived facts over raw data in public outputs where possible.
* Do not run downloaders or recorders from shared CI.
