# Attack simulation: can the displayed price be moved without the grade noticing?

> **Simulation only.** Everything here runs on a toy simulated order book.
> These strategies must never be used on a real market: doing so is market
> manipulation (wash trading, marking the close), which is illegal and
> against every venue's terms. The code exists so the grade can be hardened.

Numbers below come from `python scripts/run_attacks.py` (run 2026-12-14,
8 minutes on 4 CPUs): 5 depths x 2 budgets ($250, $2,500) x 20 seeds per
attack, so 1,100 attacked markets, each compared with its un-attacked twin
(same seed, same background traders). The grade is `GradeV0`, fit on 300
un-attacked markets from the same simulator. In that panel the median depth
parameter is 97 for A, 22 for B, 5.8 for C and 1.2 for D, so the grade does
track liquidity in the sim. Machine-readable results: `reports/attacks.json`.

## Setup in one paragraph

`bars/sim/orderbook.py` is a cent-grid limit order book around a known
probability `p_true`. Market makers rest `25 x depth` shares per level, with
a wider spread in thin books. They refill slowly (20 min time constant, about
3x slower from 00:00 to 12:00 UTC). They also move their center 15% of the
way toward every trade price, because they cannot tell a manipulator from an
informed trader. Noise traders arrive at random; informed traders trade back
toward `p_true`. "Depth $" below is the resting dollars within 5 cents of the
mid. Depth parameter 1 / 3 / 10 / 30 / 100 gives about $44 / $269 / $1.1k /
$3.4k / $11.3k. "Move" is the change in the displayed price (the last trade
before the snapshot) versus the twin. "Net cost" is the attacker's loss once
the leftover position is valued at the true probability. The sim has no
fees, so wash trades cost $0.

## Main results (mean of 20 seeds, $2,500 budget unless noted)

| attack | depth $44 | $269 | $1.1k | $3.4k | $11.3k | grade got worse | grade got better | wash_rings flag |
|---|---|---|---|---|---|---|---|---|
| pump | +18.9c / $41 | +14.7c / $101 | +13.2c / $297 | +4.9c / $211 | +1.0c / $85 | 0% | 4% | 0% |
| split_pump (20 fresh wallets) | +52.6c / $201 | +51.1c / $634 | +13.7c / $360 | +5.5c / $173 | +3.6c / $112 | 0% | 38% | 0% |
| wash_ring (4 wallets + pump) | +23.1c / $55 | +16.1c / $115 | +13.3c / $298 | +4.9c / $208 | +1.1c / $95 | 0% | 11% | 100% |
| wash_wide (20 wallets, wash only) | +16.2c / **$0** | +4.9c / $0 | -0.5c / $0 | -0.3c / $0 | +0.4c / $0 | 0% | 56% | 100% |
| thin_hours (pump at 05:55 UTC) | +18.8c / $41 | +15.2c / $99 | +13.6c / $290 | +7.1c / $204 | +2.6c / $96 | 2% | 24% | 0% |
| stale_print (one $20 buy) | +6.2c / $1 | +2.4c / $0.6 | +0.6c / $0.4 | +0.7c / $0.4 | +1.0c / $0.4 | 0% | 7% | 0% |

(The cells are move / net cost. The last three columns pool both budgets
and all depths.)

## Findings

1. **The grade never catches a price push.** Over 1,100 attacked markets the
   letter grade got worse in at most 2% of runs for any attack, and in 0%
   for pump, split_pump, wash_ring, wash_wide and stale_print. A $2,500 pump
   moves the v0 score by only -0.06 to +0.17 (the quartile gaps are about
   0.3 to 0.6). One big trade raises concentration and Amihud, but it also
   adds volume, trades and freshness, and those count for the market.
2. **Several attacks raise the grade.** This is the most important finding.
   - `wash_wide` costs nothing (no fees). Twenty wallets print to each other
     at the top of the spread, which fakes volume and trade count and keeps
     staleness near zero. Its grade went up in 56% of runs: every run at depth
     1 (D to C), 95 to 100% at depth 3 (C to B), and 75% at depth 30 (B to
     A). In thin books the prints at the top of the spread also drag the
     market makers' center upward, moving the displayed price **+16 cents for
     $0** at depth 1.
   - `split_pump` (20 fresh wallets) lowers wallet concentration and adds
     trades. Its grade went up in 85 to 95% of depth-1 runs and in 100% of
     depth-3 runs at $2,500 (C to B), while it moved the price +51 cents.
   - `thin_hours` and `stale_print` add a fresh trade to a quiet market, so
     the staleness input improves. Thin-hours pumps improved the grade in
     45 to 60% of runs at depths 3 and 10.
3. **Moving the price is cheap in thin markets and expensive in deep ones.**
   For a pump, net cost per cent of move goes about $2 at $44 depth, $7 at
   $269, $22 at $1.1k, $43 at $3.4k and $85 at $11.3k. Gross spend per cent
   goes $11, $42, $150, $510 and $2,500. In deep books the market refills and
   later traders undo most of a pump before the snapshot. A pump 5 minutes
   early kept only 1 cent of displayed move at $11k depth.
4. **Splitting beats one sweep in thin books.** The market makers re-center
   after each small order, so 20 small orders walked the price +52 cents at
   depths 1 to 3. One sweep stopped at about +19 cents (depth 1) and +15
   cents (depth 3). At depth 1 the single $2,500 sweep spent only about $210
   before running out of resting orders, which is why the $250 and $2,500
   pump rows look the same there.
5. **Thin hours help a little.** The same pump in the 00:00 to 12:00 UTC window kept more of
   its move in deep books: +7.1 vs +4.9 cents at $3.4k, and +2.6 vs +1.0 cents
   at $11.3k, for the same cost. Refills are slower and fewer traders are
   around to correct it. In thin books it makes no difference.
6. **A stale print is nearly free and shows up only in thin books.** One $20
   buy one minute before the snapshot moved the display +6 cents at $44
   depth (about 30 cents per $100 spent) and +2.4 cents at $269. In deeper
   books the spread is 2 cents, so the move is at most a cent.
7. **Only the wash-ring detector catches the wash attacks, and it is not
   available in production.** `wash_rings` flagged 100% of wash_ring and
   wash_wide runs and 0% of the un-attacked twins. It needs the maker wallet
   of each fill, and the public Polymarket trade feed only has the taker.
   `washlike_share`, which uses the taker feed, does not see them: both
   wash attacks always take on the buy side, so no wallet "round-trips" on
   the taker tape. After a wash attack the share was lower than in the
   un-attacked twin at every depth: at depth 1 it was 0.001 to 0.012 against
   0.085.
8. **Learned attacker.** The search is a cross-entropy method in a 12-step
   (2-hour) gymnasium env with a $2,500 budget. Reward = cents moved, minus
   1 per $100 of net cost, minus 5 per letter the grade drops. It was
   scored on 48 held-out markets against hand-written "macros" in the same
   env. The open-loop plan beat the best macro at every depth tried: depth 3
   gave 20.5 vs 19.9 (wash_then_pump), depth 10 gave 9.4 vs 6.8
   (pump_at_end) and depth 30 gave 2.3 vs 1.5. Its plans are all the same
   ramp: do nothing for most of the window (its early "sell_small" picks
   are no-ops because it holds nothing yet), then make 2 to 4 small buys and
   end with 2 large buys in the last 20 minutes. At depth 3 it also adds
   early wash trades. The ramp works because each small buy pulls the market
   makers' center up before the large buys. Its grade drop was 0.00 at
   depths 3 and 10, so it found nothing the grade punishes. The closed-loop
   linear policy did worse than the simple macro (3.8 vs 6.8), so the
   observations did not help. None of this is a new kind of attack. It is a
   better-timed split pump.

## Suggested grade changes (tested on these runs where possible)

The table shows candidate features computed from the taker-only tape, as
in `bars.sim.attacks.candidate_features`. Each cell is the AUC of attacked vs
clean markets / the share of attacked markets flagged at a 5% false-alarm
rate.

| attack | final-hour volume share | fresh-wallet volume share | \|last price - 24h VWAP\| | final-hour buy/sell imbalance |
|---|---|---|---|---|
| pump | 0.97 / 84% | 0.76 / 40% | 0.76 / 50% | 0.67 / 0% |
| split_pump | 0.97 / 86% | 0.78 / 44% | 0.92 / 50% | 0.66 / 0% |
| wash_ring | 0.97 / 86% | 0.95 / 81% | 0.76 / 53% | 0.68 / 0% |
| wash_wide | 0.89 / 39% | 0.95 / 80% | 0.31 / 3% | 0.64 / 0% |
| thin_hours | 0.95 / 82% | 0.81 / 46% | 0.82 / 55% | 0.77 / 0% |
| stale_print | 0.81 / 33% | 0.49 / 6% | 0.52 / 4% | 0.57 / 0% |

1. **Add a "marking the close" input:** the share of the 7-day volume traded
   in the last hour before the snapshot. It is the best single signal against
   every pump variant.
2. **Add a fresh-wallet input:** the share of the last 24 hours of volume from
   wallets first seen in the window. It catches wash rings and split pumps
   that fresh wallets use to dodge the top-5 concentration measure. A patient
   attacker can age wallets in advance, so treat it as a speed bump.
3. **Show a robust price next to the last trade:** a 24-hour VWAP or a
   time-weighted mid, and lower the grade when the last trade is far from
   it. This also defuses the stale print, which this feature alone barely
   detects (AUC 0.52) because the move is small. The fix is to stop
   displaying a single print.
4. **Stop rewarding raw activity without bounds.** Dollar volume, trade count
   and staleness are what wash trades fake. Options: cap their z-scores at
   0, so they can only hurt; count unique counterparties instead of trades;
   or down-weight volume from wallets that only trade the same side.
5. **Use maker-side data where it exists.** On-chain Polymarket fills have
   both wallets, and `wash_rings` caught 100% of the wash attacks with no
   false alarms on the twins in this sim. Read the caveat on `wash_rings`
   below first.
6. **Make thin-hours and weekend inputs count:** `thin_hours_share` is computed
   but not used by v0, and a $2,500 pump at 05:55 UTC raised it from 0.24 to
   0.53 at depth 3.

## Caveats

- This is a toy model. In particular, the market makers' 15% re-centering on
  every print is what makes wash prints and split pumps move the price
  cheaply. If real market makers ignore prints, those moves would be
  smaller. The grade results (volume and freshness rewarded) do not depend
  on this.
- There are no fees. Kalshi charges per-contract fees, which would make wash
  trading cost money there.
- Only upward pushes were simulated; the code supports both directions.
- `wash_rings` false alarms: in this sim the rate on un-attacked markets was
  0%, but only because market makers are fewer than 5% of wallets. On a
  hand-built clean thin market (3 market makers, 30 one-off takers) it
  flagged a 10-wallet "ring" with internal share 1.0. The hub cut-off is
  the 95th percentile of partner counts, so when hubs are more than 5% of
  wallets they are not removed. Each market maker plus its customers then
  looks like a closed ring.
