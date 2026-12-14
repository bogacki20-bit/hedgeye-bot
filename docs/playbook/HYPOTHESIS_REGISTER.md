# Hypothesis register: every rule idea is written here BEFORE it is tested

Kris, Sun 12/6/2026: "study everything before we make a rule change so we don't shoot ourselves in the foot: back-test it on old data, then run a test on live data and refine it, then add the refined step to our card."

## The path of a rule idea
1. **Written down first.** The idea, the exact trigger, the action, what counts as a win, and every variant that will be tried, with the date. Nothing is added after the results are seen without a new dated entry.
2. **Back-test on old data.** Part of the history is held back (the holdout) and looked at once, at the end.
3. **Live paper test.** Every time the trigger fires in real time the desk writes a row at that moment (never back-filled) in the study's own file. Nothing goes on an action list.
4. **Refine,** as a new dated entry.
5. **Kris rules** on the numbers. Only then does it go on RULE_CARD.md.

Honest limits to state with every result: how many tests were run (with several variants one will look good by luck), the sample size, and that a back-test knows nothing about fills, borrow or his own behaviour.

---

## H1. Street-fighter mode: reduce when the range steps against the position, add back when it turns
Registered: Sun 12/6/2026 10:05 ET, before any result was looked at. Source: Kris 12/6 ("maybe we see the range for TLT moving down and at that point we reduce some, and when we see the range start to turn we start adding back").

- **Data:** Keith's daily Risk Range (hedgeye_risk_ranges, 4/24/2023 to 12/4/2026, 888 days) and daily closes (prices_daily).
- **Names:** every Risk Range row that is a tradable ticker with prices, plus rows read through a fund: SPX→SPY, COMPQ→QQQ, RUT→IWM, WTIC→USO, COPPER→CPER, GOLD→GLD, SILVER→SLV, NATGAS→UNG, BITCOIN→BTC, and the yields upside down: UST30Y→TLT, UST10Y→IEF. Left out: VIX, currencies, foreign indexes, the dollar row.
- **Position:** a long is assumed only while Keith's trend on the name is BULLISH on the trigger day; a short only while BEARISH (for the yield rows, the mirror).
- **Trigger (long):** the range low AND the range top are both lower than the day before, N days in a row. **Action:** sell half at that day's close.
- **Add back (long):** the first day the range "turns", then buy the half back at that day's close.
- **Short:** the mirror (range stepping up N days → cover half; re-short when it turns).
- **Variants, all four reported:** N = 2 or 3; turn = T1 (the range low is higher than the day before; for shorts the top is lower) or T2 (both ends move back).
- **Win:** the half was bought back lower than it was sold (short: re-shorted higher). Measure: saving per episode as % of the price, share of episodes that helped, average and median, by side, and TLT on its own.
- **Holdout:** episodes that start on or after 7/1/2026 are reported separately and were not used to choose anything.
- **Not modelled:** MIN size, the stops, trading costs, intraday prices. The range is known before the open; the trade is taken at that day's close.

## H2. Add at the extreme: buy a bullish name that closes below the range low (short a bearish name above the range top)
Registered: Sun 12/6/2026 10:05 ET, same time as H1 (the TLT example of 11/12-11/13 was an add at the extreme, not a reduce).

- Same data and names as H1.
- **Trigger (long):** trend BULLISH and the close is below that day's range low. **Action:** buy a half step at that close. **Exit of that piece:** the first close at the middle of the range or higher (rp 0.5+), or after 10 sessions, whichever comes first.
- **Short:** the mirror (BEARISH, close above the range top; cover the piece at rp 0.5 or lower, or after 10 sessions).
- One open piece per name at a time. **Win:** the piece made money. Measure: return per piece, share that won, average and median, by side, TLT on its own. Same holdout.
- One variant only.

Tests counted so far: H1 4 variants × 2 sides, H2 1 × 2 sides = 10.

## H3, H4, H5. The three rules that went on the card 12/6 before "study first"
Registered: Sun 12/6/2026 about 12:00 ET, before any result was looked at (Kris: "Yes, test them"). They stay on the card while tested; Kris rules on the numbers.

Shared set-up, same as H1/H2: Keith's daily Risk Range and trend, daily closes and volume (prices_daily), the same names, holdout = entries on or after 7/1/2026. rp = where the close sits in that day's range. A green day = close above the day before; "day N" = the Nth green close in a row (red for longs). **Exit of every piece, same as H2 so the tests compare:** the first close at the middle of the range or past it (short: rp ≤ 0.5; long: rp ≥ 0.5) or after 10 sessions. One open piece per name per test. **Baselines:** short any BEARISH name on any day and hold 7 sessions; buy any BULLISH name and hold 7 sessions.
**Not modelled:** "below Trade" and "above Trend" (no history of his chart lines; Keith's trend label stands in), MIN and MAX sizes, the 25 bp covers, earnings dates, intraday prices, costs. Volume only for names that trade as themselves or through the fund named in H1.

- **H3. Short cycle: the under-MIN top-up.** Trigger: trend BEARISH, green day 2 or later, rp ≥ 0.65, no volume check. Action: short at that close. Two variants: (a) no stop; (b) the card's 4% stop (a close 4% above entry ends the piece). Win: the piece made money and beat the baseline.
- **H4. Day-2 adds to a position already owned.** Four variants: shorts day 2 (BEARISH, exactly green day 2, rp ≥ 0.65, volume lighter than the day before); shorts day 3+ (green day 3 or later, rp ≥ 0.65, volume falling across the last three up days); longs day 2 (BULLISH, exactly red day 2, rp ≤ 0.35, no volume check as on the card); longs day 3+ (red day 3 or later, rp ≤ 0.35). Win: the day-2 pieces make money, and going on day 2 does not do clearly worse than waiting for day 3. Also reported: how often a day-2 bounce goes on to day 4 or more, and how far it runs against the day-2 entry.
- **H5. Inverse funds.** Trigger read on the underlying exactly as H3 (BEARISH, green day 2+, rp ≥ 0.65); the piece is BOUGHT in the fund at the fund's close and sold at the fund's close on the exit day. Pairs: SPX→SH, COMPQ→PSQ, RUT→RWM, NVDA→NVDD, META→METD, MSFT→MSFD, ORCL→ORCS, WTIC→SCO (2x), SILVER→ZSL (2x), XLE→ERY (2x). Reported next to the same pieces taken as a direct short of the underlying fund or stock. Win: the fund pieces make money and track the direct short (2x funds at about twice). One variant.

Tests added: H3 2, H4 4, H5 1 = 7. Running total 17.

## H6. Shorts: go flat at the low and start again at the top, against holding through
Registered: Sun 12/6/2026 12:10 ET, before any result (Kris: "does it make sense to close shorts out completely and wait for the top of the range to start a new position?").
- Same data, names and holdout as H3. Counted only on days Keith's trend on the name is BEARISH. Daily close-to-close returns of the traded asset; a gap of more than 5 days in the row ends any open short.
- **Hold through (the comparison):** short every bearish day.
- **Variant A:** flat until bearish, green day 2+, rp 0.65 or higher (the H3 entry); then short until the first close at rp 0.15 or lower, or the trend stops being bearish; then flat again.
- **Variant B:** the same entry, out at the middle of the range (rp 0.5 or lower).
- **Measure:** total return per name over all its bearish days (sum of daily returns), share of bearish days spent short, return per day short. Win: the flat-and-restart version loses less (or makes more) in total than holding through, AND earns more per day short (otherwise the gain is only from being short less).
- 2 tests. Running total 19.

## H7. The short tests again WITH the Trade and Trend lines (refinement of H3 and H6)
Registered: Sun 12/6/2026 12:20 ET, before any result (Kris: "are we testing on bearish trend names and under Trade? why don't you have the lines"). H3-H6 used Keith's BEARISH label only. The stored chart lines go back only a few weeks, but both can be rebuilt from daily prices:
- **Trend cloud:** the MFR formula solved 11/2: middle of the 63-day high and low, plus and minus the middle times the 63-day stdev of daily log returns. Cloud top = the short's Trend line.
- **Trade:** the 34-day EMA of the close, the stand-in that matched Keith's Trade within about 0.4% on 11/2-11/3. It is not the Vola line (no formula for that).
- Lines are computed on the traded asset, known at the close of the day before the entry day.
- **Variant a:** the H3 entry (BEARISH, green day 2+, rp 0.65+) AND the close below Trade AND below the cloud top. Exit as H3 (middle of the range or 10 sessions).
- **Variant b:** the same entry with the card's stops: a close above Trade or 4% above entry takes half off; a close above the cloud top takes the rest off; what is left exits as in a.
- **Variant c:** H6-A (flat at rp 0.15, restart at the top) with the same below-Trade entry and out in full on a close above Trade; compared with holding through every day that is BEARISH and below Trade.
- Win: the pieces make money on average, study period and holdout. 3 tests. Running total 22.

## H8, H9, H10. Ideas from the rule scorecard (evening shift, Mon 12/7/2026 05:02 ET; written down only, no test designed or run)
Source: `py -m tools.rule_scorecard --commit` on data/stalk/blocked_log.csv. Each rule below blocked trades that would have made money more often than not. Small samples, one market stretch, so these are ideas to study, not evidence.
- **H8. New shorts from day 2 (not day 3+).** Blocked 9: helped 1, cost 8; would-be +14.2% after 1 session, +6.5% after 5. Same idea as the Keith rules study proposal P1 (11/30) and H4 for adds. Needs its own back-test for NEW shorts.
- **H9. Drop "below Trade" for new shorts.** Blocked 3: helped 0, cost 3 (+4.0% / +7.3%). Ties to the 12/1 note that three of Keith's four shorts that day failed it.
- **H10. Long entry gates: the 3-day red-day selloff (blocked 15: helped 5, cost 8) and "trims only on green, never below MIN" (blocked 7: helped 1, cost 4).**
Nothing goes on the card or an action list from these until each is designed, tested and ruled on.

---

## Results log

## H11. The map day trade (Kris 12/10/2026 12:3x: "what's the paper play going to be, we need to have some moves to study"; written down BEFORE any row; paper only)
- **Idea:** in negative gamma, SpotGamma's same-day map gives a "test" level and a "balance" level. When price reaches a test level, trade the outcome on paper: a hold with live flow turning up is a bounce to the balance; a break with live flow turning down runs to the next level.
- **Paper rules, fixed before the first row (data/stalk/reflex_study.csv, level_type "map test", written at the time from the watcher's 10-minute reads; a late row is BACKFILL and does not count):**
  - LONG branch: price has touched the test level (within 10 points) and then TWO watcher reads in a row are at or above it with HIRO UP on the second. Paper-buy $500 of SPY at that read. Target = the balance level. Stop = one read 10+ points under the test level. Out by 3:50 whatever happens.
  - SHORT branch: one watcher read 5+ points under the test level with HIRO DOWN. Paper-buy $500 of SPDN at that read. Target 1 = 45 points lower, target 2 = the next large gamma strike. Stop = one read 15+ points back above the test level. Out by 3:50.
  - One trade per branch per day. Record what charm, HIRO, stability, the VIX and Keith's range position said at entry.
- **What would count as support:** after about 30 rows, the branch taken beats doing nothing (positive average result, more winners than losers) and beats the opposite branch. Split by: charm agreeing or not, HIRO agreeing or not, stability under 10 or not, S&P position in Keith's range.
- **What it is not:** not a card rule, never on an action list, and no real order. The card has no index sleeve (talked through 11/21, not ruled).
- **Status:** registered 12/10 12:36 ET. No back-test yet (the map is only stored since 11/23). First live paper day 12/10.

## H12. The charm pin into the close (Kris 12/10/2026 evening: "are we able to see where the charm is going to pin price at around 1 pm... a short position of a 3x instrument on sp for a quick trade, would it have worked"; written down BEFORE any row; paper only)
- **Idea:** late in the day SpotGamma's charm map sometimes shows a pin (a buy zone just below a sell zone, or the mirror). Price tends to drift to that level into the close. Trade toward the pin on paper.
- **What 12/10 showed (one day, seen after the fact, so it does NOT count as a row):** at 1:00 PM there was no pin, only "drift down" (charm red everywhere from the 12:00 column on, stronger each column). The first pin read was the 2:30 column (about 7,030), then 7,035-7,040 on every column from 2:45. The S&P was 7,073 at 2:52 and closed 7,047, with the last 18 points coming in the final 8 minutes. Live hedging flow (HIRO) was rising the whole time, so flow did not confirm it.
- **Paper rules, fixed before the first row (data/stalk/reflex_study.csv, level_type "charm pin", written at the time from the watcher's reads; late rows are BACKFILL and do not count):**
  - Trigger: the watcher prints a charm pin on two columns in a row between 2:00 and 3:15 PM, the two reads within 10 points of each other, and the S&P is 20+ points away from it.
  - Paper trade toward the pin: pin below price = paper-buy $500 of SPDN (1x inverse); pin above price = paper-buy $500 of SPY. In the same row also record what a 3x fund would have done (SPXU for down, SPXL for up) as a second result column. The card says no 3x products, so that column is information only.
  - Exit at the 3:55 read, or earlier if the S&P touches the pin, or if the pin moves 15+ points against the trade.
  - Record at entry: distance to the pin, charm strength at price, HIRO direction (agrees or fights), gamma sign, the VIX, the time.
- **Which instrument (added 12/11 14:10 ET, BEFORE the first pin row; Kris: "We should also see which instrument is best to capitalize on these moves"):** every H11 and H12 row records, at the entry minute and at the exit minute, the price of each vehicle on the same side, so the review can compare them on identical trades: DOWN = SPDN (1x inverse, the paper vehicle), SH (1x inverse), SDS (2x inverse), SPXU (3x inverse, information only: the card says no 3x), and SPY itself (what a direct short would have made); UP = SPY (the paper vehicle), SSO (2x), SPXL (3x, information only). For each: the % move, the bid-ask width at entry as a % of price, and the result after one round-trip spread. Put them in the note as "veh: SPDN a>b, SH a>b, SDS a>b, SPXU a>b, SPY a>b". Compare after about 30 rows: result per unit of S&P move (does the leveraged fund really deliver 2x or 3x over a one-to-two-hour hold), cost of the spread, and worst move against before the exit. Options are NOT a vehicle here (Keith: never same-day options against a range trade; see H15).
- **Also record on drift-only days (no pin by 3:15):** one line with the drift direction at 1:00 PM and the S&P change from 1:00 to the close, so the review can test "drift at 1 PM" on its own.
- **What would count as support:** after about 30 pin days, the close lands within 10 points of the pin clearly more often than a level the same distance away, and the paper trade's average result is positive after a round-trip cost.
- **Status:** registered 12/10 after the close. No back-test yet (charm columns are only in the watcher log since 11/23). Not a card rule, never on an action list, no real order.

### H1 and H2, first back-test, Sun 12/6/2026 (tools/study_h1_h2.py; full tables in data/reviews/study_h1_h2_2026-12-06.md)
36 names, 4/2023 to 12/2026. Study period = to 6/30/2026; holdout = 7/1/2026 on.
- **H1 longs (reduce half, add back on the turn): did not pay in any of the four variants.** Best case N=2/T1: 241 episodes, helped 46%, average -0.07%; holdout 25 episodes, helped 36%, -0.34%. Waiting for both ends of the range to turn (T2) was worse: -0.44% and -1.86%. The half usually came back at a HIGHER price than it was sold.
- **H1 shorts (cover half, re-short on the turn): about a coin flip.** N=2/T1: 185 episodes, helped 55%, +0.47% (t 1.7, not solid); holdout 28 episodes, helped 39%, +0.09%.
- **TLT alone:** 6 episodes, 4 helped, average +1.15%. Too few to read, and the 30-year row is on the sheet only 357 of 888 days, so some episodes run across gaps.
- **H2 longs (add when a bullish name closes below the range low): paid.** 448 pieces, won 63%, average +0.98% in a median 7 sessions (t 4.2); holdout 41 pieces, won 76%, +1.05%. Baseline for comparison: buying ANY bullish-trend name on any day and holding 7 sessions made +0.55%, up 54% of the time. So the edge over doing nothing special is about +0.4 points and 9 points of hit rate.
- **H2 shorts (short a bearish name above the range top): did not pay on average.** 222 pieces, won 55%, average -0.42% (median +0.51%: a few big squeezes do the damage); holdout 41, won 59%, -0.26%. Baseline (short any bearish name, 7 sessions): -0.95%, won 43%.
- **Limits:** 10 tests were run; closes only; no stops, MIN size or costs; the sample is mostly a rising market, which hurts every short test and helps every long one.
- **Status:** H1 NOT supported as registered. H2 long side supported on the back-test and the holdout: next step is the live paper test (data/stalk/street_fighter_study.csv, rows written at the time). Refinements to register before testing them: (a) H1 only when the range steps against AND price is still in the top half of the range (reduce before the damage, not after); (b) H2 shorts with the 4% stop applied.

### H3, H4 and H5, first back-test, Sun 12/6/2026 (tools/study_h3_h5.py; full tables in data/reviews/study_h3_h5_2026-12-06.md)
36 names, 4/2023 to 12/2026. Every piece closed at the middle of the range or after 10 sessions. Baselines: short any bearish name 7 sessions -0.95%, won 43%; buy any bullish name +0.55%, won 54%.
- **H3 short top-up (bearish, green day 2+, rp 0.65+): wins more often than it loses, loses money on average.** 438 pieces, won 60%, median +0.69%, average -0.83% (t -3.1); holdout 92, won 67%, -0.70%. A tenth of the pieces closed 10% or more against. With the 4% stop (on closes): won 57%, average -0.58%; holdout -0.62%. Better hit rate than the baseline, about the same average. The squeezes are the whole problem and a 4% stop on the close does not fix it.
- **H4 shorts: day 2 was not worse than day 3.** Day 2 with lighter volume: 201 pieces, won 60%, -0.58%; holdout 35, won 66%, -0.95%. Day 3+ with volume fading three days: 90 pieces, won 51%, -1.31%; holdout 14 (too few). After a day-2 entry the bounce went on to day 3 54% of the time, day 4+ 27%, day 5+ 15%.
- **H4 longs: day 2 and day 3 are the same trade.** Day 2: 529 pieces, won 66%, +0.79% (t 3.7); day 3+: 388, won 71%, +0.86%. Holdout weak for both (+0.23% and +0.08%, under the +0.55% baseline). After a day-2 entry the selloff went on to day 4+ 20% of the time.
- **H5 inverse funds: the fund tracks the short.** 1x funds 137 pieces, fund -0.76% against -0.85% for the same pieces short; 2x funds 46 pieces, +0.80% against +0.22% (about 2x). No hidden cost over holds this short. So the inverse-fund rule is exactly as good or bad as the short rule it copies. ERY not tested (no prices loaded).
- **Limits:** 7 tests here, 17 in all. The exit is the study's (middle of the range), not the card's (25 bp covers on red, rp 0.15, Trade and Trend stops). "Below Trade" is not modelled: the card only adds below Trade, and that filter may be what removes the squeezes. Closes only. Mostly a rising market.
- **Status:** H4 (day 2 in place of day 3) and H5 (funds = shorts) are not contradicted: neither change made things worse than the rule it replaced. H3 is NOT supported as modelled: adding to shorts at the top of the range on a bounce lost money on average, old rule and new alike. Refinement to register before testing: H3 with a "below Trade" stand-in and the card's own exits. Kris to rule.

### H6, first back-test, Sun 12/6/2026 (tools/study_h6.py; data/reviews/study_h6_2026-12-06.md)
Bearish-trend days only, 27 names in the study period, 22 in the holdout.
- **Hold through:** -28.5% a name over the study period (-0.138% a day short); holdout -0.4% a name.
- **A, flat at rp 0.15 and restart at the top:** -9.6% a name, short 45% of the bearish days, -0.103% a day short; lost less than holding in 24 of 27 names. Holdout +0.2% a name against -0.4% (12 of 22 names).
- **B, flat at the middle:** -9.4% a name, short 33% of the days, -0.137% a day short (the same as holding); holdout -2.3% a name, worse than holding.
- **Reading:** going flat lost about a third of what holding lost, but most of that is simply being short less than half the time in a market that punished shorts. Per day short, A was a little better than holding (-0.10% against -0.14%) and B was no better. So "out at the low end, not at the middle" has weak support; "restarting at the top is an edge by itself" has none.
- **Limits:** 2 tests, 19 in all; closes only; no "below Trade"; no stops; mostly a rising market.
- **Status:** A weakly supported (total and per day, study and holdout same direction, small). Not a rule. Candidate for the live paper test next to the current "cover to MIN at rp 0.15" (the only difference is MIN against zero).

### H7, first back-test, Sun 12/6/2026 (tools/study_h7.py; data/reviews/study_h7_2026-12-06.md)
35 names. Trade = 34-day EMA stand-in, Trend = top of the rebuilt 63-day cloud. 77% of BEARISH name-days closed below Trade.
- **a. The H3 entry, only below Trade and below the cloud top:** 258 pieces, won 64%, median +1.13%, average -0.30% (H3 without the lines: -0.83%); holdout 61, won 67%, -0.57%. Worst tenth -7.2% or worse (was -10%).
- **b. With the card's stops:** 258 pieces, won 57%, average -0.07% (break-even); holdout 61, won 62%, -0.56%. Worst tenth -5.4%.
- **c. Flat at rp 0.15 and restart at the top, below Trade only, against holding every bearish day below Trade:** study period +2.2% a name against -19.9% holding (+0.05% a day short against -0.12%), short 26% of the days, better in 22 of 24 names. Holdout: both about zero (11 of 21 names).
- **Reading:** the lines matter: they cut the average loss on a short add from -0.83% to about break-even and trimmed the squeezes. Even so, a short add at the top of the range did not make money on average in this sample; it stopped losing. Holding a short through every bearish day lost steadily; being short only from the top of the range to the low end did not.
- **Limits:** 3 tests, 22 in all. The Trade line is the EMA stand-in, not his Vola line. Closes only. Mostly a rising market. Holdout results are flat, not positive.
- **Status:** "below Trade" filter and the card's stops supported (they do what they are for). H6-A with the lines supported in the study period, neutral in the holdout: candidate for the live paper test. Nothing changed on the card.

---

## H13. Signal Strength removals: does the exit depend on why the name was bought? (Kris 12/11/2026 12:1x: "It depends on the reason for buying it. If we bought it cuz it was on signal strength it comes off at the same time. If we are digging in the bag and looking at analysts inventory... that's different"; written down 12:13 ET BEFORE any test)
- **Idea:** a long (or short) bought because it was on Signal Strength is closed in full the day it comes off, even when it is still on the Position Monitor. A name bought from the analysts' inventory (Position Monitor, sector monitor, a Call idea) is managed by its lines when Signal Strength drops it. Today's card text: removed = out, except on the Position Monitor = keep.
- **Test design, fixed before running:** every Signal Strength removal in ss_roster_history (long and short). For each: the return over the next 1, 5, 10 and 20 sessions from the close of the removal day, against (a) SPY and (b) names that stayed on the list that day. Split by: on the Position Monitor at removal or not; above or below Trade and Trend at removal; days on the list; long vs short. Compare "sell all at the removal close" with "hold by the lines" (exit at the Trade or Trend break) and with "cut to MIN". Hold back the most recent third of removals; fit nothing on them.
- **Also:** Kris's own fills on removed names (book_activity): what he did and what the name did after.
- **What would count as support:** removed names lag the names that stayed, and "sell all" loses less than "hold by the lines" in both the earlier and the held-back periods, for the on-Position-Monitor group as well.
- **Needs:** an entry-reason tag on every buy from 12/11 on (conviction_log note / rule cell), and a pass over the current book to tag each held name.
- **Status:** registered 12/11. Kris said yes to the back-test ("Ya let's do that"). Not run. The card wording is unchanged until he rules on the result.

## H14. Signal Strength adds: enter the day a name comes on the list, or wait for the pullback? (Kris 12/11/2026 12:2x: "I even want to study adding signal strength right when it comes on the list, whether long or short, to see how well it does, or waiting for a pullback"; written down 12:13 ET BEFORE any test)
- **Idea:** two ways to act on a Signal Strength addition, long or short: (A) enter at the close of the day it is added (or the next open); (B) wait for the card's setup (longs: 3+ day selloff, red day, rp 0.35 or less; shorts: day 3+ bounce, green day, rp 0.65+). A third arm: (C) a half position on the add day and the rest on the pullback.
- **Test design, fixed before running:** every addition in ss_roster_history, long and short, scored separately. For each arm: the entry date and price, how many additions never gave the card's setup within 5, 10 and 20 sessions (missed trades count as zero, and are reported as a share), the return at 1, 5, 10 and 20 sessions from entry and to the removal date, the worst drawdown before +3%, and the hit rate of +3% before the card's stop. Against SPY over the same days. Split by: VIX bucket, quad, the name's rp and Trade / Trend position on the add day, and whether Keith sent a Real-Time Alert on it the same day. Hold back the most recent third of additions.
- **What would count as support for waiting:** arm B's result per addition (missed trades included as zero) beats arm A's after a round-trip cost, in both periods. Support for the add-day entry: the reverse, or B misses so many names that A wins on total.
- **Live paper leg after the back-test:** from the next list change, one row per addition at the time (the add-day price and the arm B trigger), in data/stalk/ss_add_study.csv.
- **Status:** registered 12/11. Not run. First paper candidates would be today's changes (PLTR long added 12:00): NOT entered as a row yet, the file and rules are set after the back-test design is confirmed with Kris.

## H15. Options the way Keith uses them: Trade-duration contracts, gated by the range and the implied-vol premium (Kris 12/11/2026 12:3x: "Keith uses a trade duration for options"; written down 12:37 ET BEFORE any row; paper only, the card still says no options)
- **What Keith says (helper brief 12/11 from Hedgeye University Ch3 "An Introductory Framework For Options Trading", the Macro Q&A of 1/27/2026 and the shows; paraphrased):** short-dated options belong to the Trade duration (3 weeks or less): 7, 10 or 14 days out, at the money, never 2-3 days or same-day; the monthly (about 30 days) is his "conservative" version. Longer-dated, further out-of-the-money options are a separate use, bought when he starts a core Trend or Quad position. Calls only in a bullish Trend at the low end of the range, usually sold within 2-3 days; puts the mirror at the top of the range ("I don't short things or buy puts unless they're up"). The implied-vol premium / discount (implied vs 30-day realized) is read WITH the range, never alone: buy (shares or calls) at the low end when a premium has built from a discount; buy puts at the top when a discount is developing from a premium (he cites about -10% to -20% and falling). No spreads or "exotic things". About 0.5% of capital at risk per trade, the whole options book 1-2%. Less or nothing when the VIX is 30-50.
- **Why the current study is off:** every row so far is the first monthly 60-90 days out, which matches neither of his uses.
- **Paper arms, fixed before the first row (data/stalk/options_study.csv, version column):**
  - T10: the expiry nearest 10 trading-calendar days out (7-14 days), at-the-money call for an A-grade BUY, at-the-money put for an A-grade SHORT. Exit: the stock reaches mid-range or the far edge of the range, or at the close of day 3, whichever is first.
  - M30: the nearest monthly about 30 days out, same strike rule, exit at the range edge or at half its days.
  - The existing 60-90 day rows continue as the third arm (his "at initiation, further out" case), so the three can be compared on the same calls.
  - LT (added 12/11 14:16 ET, before any row; Kris: "we also should test the longer dated out of the money strategy just to see what our hypothetical portfolio would look like trading only options, just as a study for now"): Keith's second use, an option bought when a core Trend or Quad position is STARTED. One row per NEW position (the first buy of a long, the first short or inverse-fund buy of a short), not per add. Contract (our choice, he gives no expiry): the first monthly expiry 120 or more days out, out of the money, the call (long) or put (short) with delta nearest 0.30; if no strike is within 0.25-0.35, the strike nearest the far edge of the Trend range. Exit: when the cash position is closed (Trend break, off Signal Strength, a stop, Keith's full exit) or at half its days to expiry, whichever is first. No price stop: the premium is the stop.
- **The options-only paper portfolio (same date and time):** a ledger, data/stalk/options_portfolio.csv (local, never commit), that takes every desk call and every own trade from 12/11 on and replaces it with the option: T10 for trades around a position (adds, re-entries, shorts on bounces), LT for each new core position. Size: 0.5% of the three-account value at risk per trade (the premium paid), Keith's number; reported two ways: uncapped, and with his cap of 2% of capital in premium at any time (calls that would breach the cap are logged as "skipped: cap"). The rest sits in cash. Marked at each exit and every Friday close (open options re-priced by the helper). Compared each Friday with the real book over the same days: P&L, worst week, share of premium lost, number of trades skipped by the cap. It is a what-if only.
- **Logged at entry for every row, so the gate can be tested afterwards (rows are NOT filtered at entry):** rp, Trend side, the name's or its sector ETF's ivol premium now, 1 week ago and 1 month ago (tms_decks.ivol; SpotGamma or MFR IV vs RV where the deck has no row), the VIX bucket, Tier 1 Alpha's short-dated vol reading when available. A row "passes Keith's gate" when: call = bullish Trend, rp 0.35 or less, premium positive and higher than a week ago; put = bearish Trend, rp 0.65+, premium at -10% or lower and lower than a week ago.
- **What would count as support:** over 30+ finished calls per arm, the gated T10 rows beat the cash trade on the same calls after the bid-ask, and beat the ungated T10 rows; and the 60-90 day arm does not. Longs and shorts scored apart.
- **Status:** registered 12/11. Not back-tested (the 11/20 back-test used only 60-90 day contracts). Kris said to test it 12/11 afternoon ("as a study for now"): T10, M30 and LT rows start 12/11; paper size 0.5% at risk per trade (Keith's number) unless he changes it.

## S1. Where the money has actually come from: a study of Kris's own fills
Registered: Sun 12/6/2026 12:55 ET, before any result (Kris: "there has to be a way that we can run a study to find out the best way to make money"). This is not a rule test. It measures what his real entries and exits did, cut a fixed number of ways decided here, so the next rule ideas come from evidence and not from one example.
- **Data:** the fills table (every buy, add, trim, close, short, cover since 1/2/2026, with the range position and trend stamped at the fill where the bot had them) and daily closes.
- **Measure for an entry (open, add; long or short):** the move in the trade's direction from the fill price to the close 5, 10 and 20 sessions later, and the same minus SPY's move in that direction (so a rising market does not flatter the longs). Shown as the plain average per fill and weighted by dollars.
- **Measure for an exit (trim, close, cover):** what the name did over the next 5 and 10 sessions. For a long sell, a rise after it = sold early; for a short cover, a fall after it = covered early.
- **The cuts, all listed now:** (1) side x action; (2) range position at the fill in six bands (below the low, 0-0.15, 0.15-0.35, 0.35-0.65, 0.65-0.85, 0.85 and up), by side; (3) trend at the fill (bullish, bearish, neutral), by side; (4) with the trend and at the right end of the range (long: bullish and rp under 0.35; short: bearish and rp over 0.65) against every other entry; (5) account; (6) exits by range position.
- **Holdout:** fills from 10/1/2026 on, shown next to the earlier ones. A cut counts only if both periods point the same way.
- **Limits known in advance:** about half the fills have no range stamp (mostly before July); many cells = some will look good by luck; fills in the last 20 sessions have no 20-day result; it says what worked for him in this market, not what will.

### S1, first run, Sun 12/6/2026 (tools/study_s1_fills.py; numbers in data/reviews/study_s1_fills_2026-12-06.md, local only because they are his fills)
- **Correction made after the first run, before reading any cut:** averages were wrecked by split-distorted prices (5-day "returns" of +28%). Fills whose price is more than 10% from that day's close are now left out (109 ticker-days) and the median is shown next to the average. No cut was added or dropped.
- **Reading:** no cut of the entry (range band, trend, with-the-card or not, account) separated good entries from bad ones in BOTH periods. Long entries ran about level with SPY to 9/30 and ahead of it from 10/1. Short entries were ahead over 5 to 10 sessions and the gain was gone by 20 in both periods. Long sells at the top of the range were good sells to 9/30 and not after.
- **Status:** descriptive only, nothing for the card. Next cuts to register before running: closed-lot profit by holding time and by position size; the same study on names split by source list.

## S2. Closed-trade profit by how long it was held and how big the position was
Registered: Sun 12/6/2026 13:05 ET, before any result (Kris: "Yes, run it"). Descriptive, not a rule test.
- **Data:** every stock and fund buy, sell, short sale and cover in the Fidelity activity (7/1/2025 to 12/4/2026, loaded today), no options. Each sell is matched to the oldest open buy in that account and name (first in, first out); each cover to the oldest open short.
- **Per closed piece:** dollars made or lost, percent, calendar days held, and the dollars held in that name right after the opening fill.
- **The cuts, all listed now:** (1) long against short; (2) days held: same day, 1-2, 3-5, 6-10, 11-20, 21-60, over 60; by side; (3) position size at the open: under $100, $100-250, $250-500, $500-1,000, over $1,000; (4) how long winners were held against losers; (5) by the month the piece was closed; (6) account.
- **Measures:** total dollars, number of pieces, share that made money, average percent, and dollars made per $100 put to work.
- **Check period:** pieces closed from 10/1/2026 on, shown next to the earlier ones.
- **Limits known in advance:** sells of positions bought before 7/2025 have no matching buy and are left out (counted); splits distort a matched pair, so pairs with a move beyond +/-70% are left out (counted); identical same-day fills are stored once; open positions are not in it; within one day the order of fills is not known, so buys are taken before sells.

### S2, first run, Sun 12/6/2026 (tools/study_s2_closed.py; numbers in data/reviews/study_s2_closed_2026-12-06.md, local only)
- **Reading:** long pieces closed within 20 days lost money in every holding band, in both periods; long pieces held 21 days or more made all of it, in both periods; the two about cancel. Shorts made a little in both periods, best when held 6 to 20 days. The largest positions (over $1,000 in the name) did worst in the earlier period; small and mid-size ones made a little.
- **Caution on cause:** days held is partly a result, not a choice. The -5% stop closes losers early, so short holds collect the losers by construction, and first-in-first-out matching hands a quick trim to the oldest lot. This shows where the dollars were made, not that holding longer would have made more.
- **Status:** descriptive. Ideas it raises, to register before any test: fewer and longer long holds (does a long that is not stopped in the first 20 days need trimming at all?); a cap on single-name size; shorts held 6 to 20 days against quick covers.

## S3. Do the long trims cost money? A replay of every trim against just holding
Registered: Sun 12/6/2026 13:20 ET, before any result (Kris: "Yes, test it"). Descriptive.
- **Data:** every long trim in the fills table (a sell that leaves some of the position on), 1/2/2026 to 12/1/2026, and daily closes. Fills whose price is more than 10% from that day's close are left out (splits), as in S1.
- **Measure 1, hold instead:** the name's move from the trim price to the close 20 and 60 sessions later, and to the day the position was finally closed in that account (or 12/4 if still open). Plus = the shares sold would have been worth more held. Also minus SPY over the same days, since the cash from a trim could sit in the market. Totals in dollars: the trim's dollars times that move.
- **Measure 2, did the recycle work:** for each trim, the next add in the same name and account within 20 sessions. Share of trims that were bought back at all, share bought back LOWER than the trim price, and the average gap.
- **Cuts, listed now:** all trims; range position at the trim (0.85 and up, 0.65-0.85, 0.35-0.65, under 0.35, no stamp); days since the position was opened (under 21, 21 and over).
- **Check period:** trims from 10/1/2026 on (no 60-session result yet).
- **Limits known in advance:** it ignores what the freed cash actually earned elsewhere, and the risk a trim takes off; a held position might have hit the 5% stop that the smaller one did not.

### S3, first run, Sun 12/6/2026 (tools/study_s3_trims.py; numbers in data/reviews/study_s3_trims_2026-12-06.md, local only)
- **Reading:** the trims did not cost money. In both periods the trimmed name was lower 20 sessions later more often than not, and lower still against SPY; trims at the top of the range were the best ones and were bought back lower about 70% of the time. The one group that gave money up: trims made LOW in the range (rp under 0.35) through September; from 10/1 the same group saved money, so it is not settled.
- **What it means for S2:** the short-hold losses in S2 are not caused by trimming. They are the stop collecting losers.
- **Side finding:** names he trimmed went on to trail SPY over the next 20 and 60 sessions in the earlier period.
- **Status:** descriptive. Trim rule on the card stands untouched. Idea to register before testing: no trims below the middle of the range unless a stop fires.

## S4. Why the biggest positions did worst: are they the ones built by adding on the way down?
Registered: Sun 12/6/2026 13:35 ET, before any result (Kris: "I wonder why that is"). Descriptive. The guess written down first: a position gets big by adding, the card adds low in the range, so the biggest positions are the names that kept falling.
- **Data and matching:** as S2 (long pieces only). A "run" starts with the first buy when the account holds none of the name and ends when it is flat again.
- **Cuts, listed now:** (1) the piece was bought as the first buy of the run, as an add BELOW the run's first price (adding down), or as an add ABOVE it (adding up); (2) which buy of the run it was: 1st, 2nd-3rd, 4th-6th, 7th or later; (3) the over-$1,000 pieces alone, split the same way as (1).
- **Measures and check period:** as S2.

### S4, first run, Sun 12/6/2026 (tools/study_s4_adds.py; numbers in data/reviews/study_s4_adds_2026-12-06.md, local only)
- **The guess was wrong.** Adds made BELOW the run's first price came out about flat in both periods. The pieces that lost in both periods were adds made ABOVE the first price (won 44% then 42%); among the over-$1,000 pieces through September they won 31%. First buys did best (won 58% then 55%).
- 81% of the over-$1,000 pieces were the 7th buy of the run or later: big positions are late adds, and the losing late adds are the ones bought higher than the name was first bought.
- **Limits:** dollar totals are small either way; first in, first out decides which buy a sell is charged to; "above the first price" says nothing about where in the range the add was made.
- **Status:** descriptive. Idea to register before testing: no add to a long above the run's first buy price unless it is low in that day's range, and a cap on the number of adds.

## S5. Did the winners get bigger and then give it back?
Registered: Sun 12/6/2026 13:50 ET, before any result (Kris: "they were probably what I was making the most on, then started to get bigger and then we got stopped out").
- **Data:** long runs as in S4 (first buy when flat, to flat again), closed runs only, with daily closes between. For each day of the run: profit so far = cash from sells, minus cash paid, plus shares held at that day's close.
- **Per run:** the most it was ever up (peak), what it finished at, the most dollars ever in it, and whether any add was made above the first price ("added up").
- **Cuts, listed now:** (1) runs with adds above the first price against runs without; (2) runs whose peak was at least 3% of the most dollars in it ("was a winner"): how many finished below zero, and how much of the peak was kept; (3) the 20 runs that gave back the most dollars from the peak, by name, for him to recognise.
- **Check period:** runs that ended from 10/1/2026 on.
- **Limits known in advance:** closes only, so the peak is understated; runs with no price history or a split are left out (counted); open positions are not in it.

### S5, first run, Sun 12/6/2026 (tools/study_s5_giveback.py; numbers in data/reviews/study_s5_giveback_2026-12-06.md, local only)
- **His reading is half right.** The runs he added up into are where ALL the closed profit is, in both periods; runs with no add above the first price lost in both. So adding up is not the leak (S4's piece view was first-in-first-out accounting: the late, higher buys get charged with the pullback, the early buys with the gain).
- **The give-back is the leak.** Summed over runs, the best point of each run was about six times what the runs finished with in the earlier period and about eleven times in the check period. About 30% of runs that were up 3% or more at some point finished below zero.
- **Limits:** the sum of best points is not a profit anyone could have had (no one sells every top); closes only; closed runs only; adding up and winning go together by nature (a name has to rise for an add to be above the first price).
- **Status:** descriptive. The idea it raises, to register before any test: a profit-protection exit for longs (once a run is up a set amount, leave when a set share of the best point is given back).

### H12, first back-test, Sun 12/13/2026 10:20 ET (tools/study_h12_charm.py on data/sg_watch/watch_*.csv, 14 sessions 11/23-12/11; these days were all seen, so this is a back-test, not live rows)
- **Drift at 1 PM (the read nearest 13:00, S&P from that read to the watcher's last read):** 11 days had a direction (9 DOWN, 2 UP). Right 5, wrong 6. Points in the called direction: +16 in total, about +1.5 a day (DOWN days net 0; UP days +16). The two best days were the last two (12/10 -36, 12/11 -43), which is what made it look good. **No edge shown.**
- **The pin as a magnet (last pin read 14:00-15:15 against the close):** 11 days with a pin. Close within 10 points of it on 4 (11/30, 12/3, 12/8, 12/10). The close finished ABOVE the pin on 9 of 11 (average about +8 points). The pin level moved 15+ points after 15:12 on 4 days (11/25, 12/7, 12/9, 12/11).
- **The registered trigger (two reads in a row 2:00-3:15 within 10 points, S&P 20+ away, trade toward the pin, held to the last read, not the 3:55 exit):** fired on 5 days: 11/24 0, 11/25 +14, 12/8 +5, 12/10 +30, 12/11 -15 points. Net +34 points over 5, about +0.1% a trade before costs, one day carrying it. **Too few to say anything.**
- **A miss found:** by the registered rule a trigger fired Fri 12/11 at the 15:03 read (pin 7,104 on 14:24-15:03, S&P 7,078, 26 away). The desk wrote no pin row ("16-18 points away" was true only until 14:54). It would have lost about 15 points. Counted here as back-test only.
- **Next refinement to test (ideas, not rules):** split by whether live hedging flow agrees, by gamma sign, by distance to the pin, and by whether the pin has held 4+ reads; test "close finishes above the pin" on its own; test a later exit (last 10 minutes). All need more days: 14 sessions cannot carry a split.

## H16. Act on Keith's cut at once, or wait for the 3:45 break? (registered Sun 12/13/2026 10:45 ET from the 12/11 day review; written down BEFORE any test)
- **Idea:** when Keith sells some or all of a name we hold (Real-Time Alert, Portfolio Solutions cut, ETF Pro removal), selling our matching part at once may beat waiting for the card's 3:45 break check.
- **What 12/11 showed (one day, does not count):** XLU sold at 42.61 after his 10:44 cut closed 41.81 (-1.9%); AEP, cut the same hour, sold 123.34 and closed 121.17 (-1.8%).
- **Test:** every past Keith sell alert on a name: the price at the alert, at 3:45 the same day, and at the close 1, 5 and 20 sessions later, long and short alerts apart, split by whether the name was also under its Trade line. Source: real-time alerts and ETF Pro change mails in the bot.
- **What would count as support:** over 20+ events the price at the alert is better than the 3:45 price clearly more often than not, by more than the bid-ask.
- **Status:** registered. Not tested. The card is unchanged ("Move how Keith moves" covers full exits only).

### H13 and H14, first back-test, Sun 12/13/2026 11:25 ET (tools/study_h13_h14.py; full tables in data/reviews/study_h13_h14_2026-12-13.md)
- **Data:** ss_roster_history dated changes only (seed rows left out), 6/29-12/11/2026: 498 additions (372 long, 122 short), 560 removals (412 long, 143 short); prices_daily adjusted closes. Returns signed by side. Hold-out = the most recent third (from about 10/30).
- **A price-only stand-in was used for the card's pullback setup** (no risk-range history for most names): 3+ red closes in a row with the close in the bottom 35% of its own 21-session range (mirror for shorts). No volume test, no Trade / Trend lines, no Position Monitor split, no VIX or quad split, no Real-Time Alert split. Those parts of the registered design are NOT done.
- **H14 LONG adds (372):** buying the add-day close: -0.23% next day (42% up), +0.08% at 5 sessions, -0.32% at 10, -0.87% at 20; against SPY +0.5% at 5 and about 0 at 20. Waiting for the pullback: the setup never came within 20 sessions on 47%; when it came (median 10 sessions later) the price was 7.7% lower on average, and from there +0.81% at 5 sessions, -0.71% at 20. Per addition with misses as zero: +0.42% at 5, -0.34% at 20. **Neither arm shows an edge on longs; the two are within half a percent of each other in both periods.** One steady detail: the day after an add is down more often than up in both periods, so the add-day close is a slightly worse price than the next day's.
- **H14 SHORT adds (122):** shorting the add-day close: +1.84% at 5 sessions, +3.09% at 10, +6.52% at 20 (70% right); over shorting SPY: +0.7%, +1.2%, +2.5%. Waiting for the bounce: never came on 64%; filled ones +1.46% at 5, +3.17% at 20; per addition +0.5% and +0.9%. **The add-day short beat waiting on total in both periods at 20 sessions** (earlier: +4.65% vs +0.97% per addition; hold-out: +8.91% vs +0.78%). Caution: the early period has 45 events and its edge over SPY is about zero at 20 sessions; the hold-out was a falling market.
- **H13 LONG removals (412), return after the removal close (a plus = selling cost money):** +0.27% next day, +0.96% at 5 sessions (57% up), -0.20% at 10, -1.60% at 20 (43% up). Against the names that STAYED on the list: +0.87% at 5, about 0 at 10 and 20. **Removed longs did not lag the names that stayed.** By time on the list: 14 days or less: +1.25% at 5, -0.42% at 20; longer than 14 days: -1.96% at 10, -3.74% at 20 (38% up), same sign in the hold-out. So a long that sat on the list for weeks and then came off kept falling; a short-stay removal did not.
- **H13 SHORT removals (143):** after removal the short would have made -1.00% at 5 and -0.63% at 20; against shorts that stayed -1.45% and -1.75%. Covering on removal was right against staying short, with the sign flipping between the two periods on the raw number.
- **Against the registered support test:** H13 "removed names lag the names that stayed": NOT met for longs overall, met for shorts. "Sell all vs hold by the lines vs cut to MIN" was not tested (no line history in this cut). H14: no support for waiting on longs or for the add day on longs; support for the add-day entry on shorts.
- **Next (still to run before any ruling):** real card setup with rp where range history exists; Trade / Trend at the event; on the Position Monitor or not; Kris's own fills on removed names; a round-trip cost; the "sell 5 sessions after removal" arm, since removed longs bounced for a week on average.

### H14, second cut WITH THE CARD'S OWN SETUP, Sun 12/13/2026 11:50 ET (tools/study_h14_card.py; data/reviews/study_h14_card_2026-12-13.md). Kris: "run the second part as how the card would do it, otherwise we are not measuring apples to apples... we may miss the trade entirely". He was right: the first cut's stand-in was too easy.
- **Setup tested day by day while the name was on the list, up to 20 sessions:** longs = MFR trend bullish, rp 0.35 or less on that day's stored range, red day, 3+ red closes in a row, volume lower on each of the last three days. Shorts = the mirror plus 1-month return not positive. From v_clean_mfr_snapshots (daily ranges since June) and prices_daily. NOT tested (no history): earnings within 2 days, "below Trade" for shorts, the room under the cloud top. 413 of 494 additions had a stored range.
- **How often the card ever lets you in:** LONGS 26 of 319 (8%); SHORTS 7 of 94 (7%). The card's full entry setup misses about 92% of Signal Strength additions.
- **Which gate costs the trades (share of on-list days failing it):** day 3+ in a row about 89-91%, falling volume 74-78%, rp 64-70%, trend 4-12%. Dropping one gate at a time: without the volume test fills go from 8% to 37% (longs) and from 7% to 31% (shorts); without the day-3 test to about 35%; without rp only to 13-14%.
- **LONGS, results:** add-day close: +0.08% at 5 sessions, -0.81% at 20 (n about 300). The 26 card entries: -1.80% at 5, -2.80% at 20 (42% and 38% up). Every looser version was also negative at 20 (-2.2% to -2.4%). Being low in the range on the add day did not help in the whole sample (20 sessions -0.86% vs -0.79%); in the hold-out it did (+1.32% vs -2.84%, 13 and 28 names). **No version of the long entry made money on Signal Strength adds in this window; the card's version made it worse, on few trades.**
- **SHORTS, results:** add-day close: +1.42% at 5 sessions, +3.03% at 10, +6.40% at 20 (70% right). The 7 card entries: +3.90% at 5 (6 of 7 right), entered 4.2% higher than the add-day price. Without the volume test: 29 entries, +4.85% at 5 (76% right), +11.9% at 20 (8 names). Per addition with misses as zero: card +0.29% at 5; no-volume +1.50%; add day +1.42%. **The card's short setup picks better entries but takes so few that the add-day short made far more in total; the bounce entry without the volume test matched the add day per addition with a third of the trades.**
- **Cautions:** one window (6/29-12/11), one regime shift inside it, small counts on every card row (26, 7), no cost, MFR trend stands in for the cloud, and the three-day volume test is the strict reading (each day lower than the one before).
- **What it says so far, not a rule:** (1) apples to apples, waiting for the card's setup on a Signal Strength add means missing it nine times in ten; (2) the volume gate and the 3-day count are what cost the trades, not rp; (3) for shorts, the add day worked; for longs, nothing did in this window.
- **Next:** the same test on Position Monitor and ETF Pro additions (is this about Signal Strength or about the gates?); arm C (half on the add day, half on the setup); shorts with "below Trade" where tv_levels has it; a cost; and the live rows from 12/14.

## H17. In the book when a name comes on Signal Strength, out when it comes off, the card only adds (Kris 12/13/2026 11:5x: "when they come on the list they go in the book and when they come out they go out and just use our card to add to the position"; written down and back-tested the same hour, tools/study_h17_list_in_out.py, data/reviews/study_h17_2026-12-13.md)
- **Test:** every dated addition 6/29-12/11: 1 unit at the add-day close, out at the removal-day close (names still on the list marked at the last close). Card add = 1 more unit at the close of any day the card's full entry setup shows while on the list (2 at most). No cost. Hold-out = the most recent third.
- **SHORTS (122 names):** average +5.35% a name, median +0.75%, 51% right, total +652 unit-%; over shorting SPY +2.42% average (median -1.35%). Card adds: 18, average +8.64%, 72% right, +155 more. Positive in both periods (earlier +7.43% average but only 36% right: a few big winners; hold-out +4.13%, 60% right). **Supported so far for shorts, with a fat-tail shape: about half the names lose, the ones that stay on the list 15+ sessions make it (+17% average, 89% right).**
- **LONGS (370 names):** average -2.05% a name, median -2.84%, 29% right, total -758 unit-%; against SPY -0.70% average. Negative in both periods. Card adds: 47, average -0.80%, 36% right. **Not supported for longs.**
- **Why the longs lose:** the list drops a long AFTER it has fallen. Names removed within 5 sessions (a third of them): -4.84% average, 7% right; removed in 6-14 sessions: -4.62%, 17% right; kept 15-40 sessions: +0.58%; kept 41+ sessions (19 names): +18.9%, 89% right. The removal is acting as a late stop on two thirds of the longs. (Hold time is known only afterwards: it describes the shape, it is not a filter.)
- **Fits with H13:** removed longs then bounced about 1% over the next 5 sessions, so the removal-day close is a poor exit price as well.
- **Next test before any ruling:** longs with the card's own stops in front of the removal (the -5% close stop, the Trade break to MIN, the Trend break out) against waiting for the removal; a delayed long entry (the day after the add; the first green day); shorts with the same stops; a cost; and whether the long result is this window (the S&P fell 10/30-12/11) or the list.
- **Status:** registered and first-tested 12/13. Not a rule. The card is unchanged.

### H17 second cut, 12/14/2026: the card's stops in front of the removal (tools/study_h17_stops.py, data/reviews/study_h17_stops_2026-12-14.md)
Same 370 long and 122 short adds. One unit in at the add-day close; out at the first stop (on the close) or the removal close. Trade line = STAND-IN (close outside the stored risk range; no Vola Trade history). Trend = computed MFR cloud edge. Cost 0.10% a round trip.
- LONGS, list only: avg -2.05%, total -758. With -5% stop: -1.87%, -693. With -3%: -1.72%, -636. Trade stand-in: -1.34%, -494 (stops 36% of names, +1.97% better a stopped name). Trend cloud bottom: -2.07% (fires on 6%; too late to matter). ALL card stops: -1.22%, -453 (48% stopped, +1.74% better a stopped name; 49 of 176 stopped names would have done better waiting). -3% + Trade + Trend: -1.15%, -427.
- LONGS still lose with every stop, in both periods. In the hold-out third the stops barely help (-2.81% to -2.56%). Entry the next day or on the first green close does not fix it (-1.09% and -1.45% with all stops).
- SHORTS, list only: avg +5.35%, total +652. 4% half: +4.79%. Trade stand-in (close above range high): +4.22% and it costs 6.3% a stopped name (11 of 22 came back). ALL card stops: +3.97%, total +484. The stops take about a quarter of the short profit away. Entry on the first red close after the add, list only: +6.51% a name on 98 of 122 names, 55% right, better in both periods.
- Read: the card's stops cut the long loss by about 40% and are worth having, but the long side of "list in, list out" has no edge in this window under any exit tested. The problem is the entry population, not the exit. The short side works best with the list as the only exit.
- Limits: one window (6/29 to 12/11), falling market from 10/30; daily closes only; Trade line is a stand-in; -5% is from entry, not from average cost.
- Next: split long adds by what the market and the name looked like on the add day (quad month, VXN bucket, sector, rp on the add day, analyst vs quant source) to see if any sub-group of long adds is positive; shorts: the 4% half stop and the Trade stop on live paper rows against list-only.

### H17 third cut, 12/14/2026: adds split by add-day conditions (tools/study_h17_split.py, data/reviews/study_h17_split_2026-12-14.md)
18 splits, about 45 groups a side; everything known at the add-day close except "on a Position Monitor now" (hindsight). A group counts only with 15+ names and the same sign in both periods (hold-out starts 10/30).
- LONGS: NO group of 15+ names is positive in both periods, with or without the card's stops. Not by VXN or VIX bucket, monthly or quarterly Quad, SPY trend, sector, range position, MFR trend or momentum, the name's prior month, its add-day move, first time vs re-add, or weekday. Every group loses in the hold-out third.
- LONGS, best of a losing set (with stops): Hedgeye bucket active_long +0.19% (96 names; +0.31% earlier, -0.28% hold-out); Technology +0.72% and Energy +2.47% (earlier period only, 2 and 1 names in the hold-out); name down 5%+ in the month before the add +1.56% (14 names).
- LONGS, a consistent NEGATIVE: a long add on a name the analysts carry as a short. Bucket active_short -5.11% list only, 10% right (31 names); short_bench -4.10%, 17% right (18); on a Position Monitor on the other side now -4.36%, 15% right (52; hindsight). Negative in both periods. Also: added above the range -5.13% (14), up 3%+ on the add day -4.35% (30), SPY up 3%+ in the prior 20 sessions -4.35% (44), top_idea_long -3.40%, 22% right (74).
- SHORTS: most groups are positive in both periods. Strongest: name already low in its range on the add day (rp under 0.35) +12.39% list only, 64% right (22 names; +7.4% and +8.3% with stops in the two periods); bucket active_short +9.22%, 69% right (35); name down 1%+ on the add day +9.33% (40); name down 5%+ in the prior month +7.41%, 61% right (74); VXN 20 to 29 +7.81% (79).
- SHORTS, weak spots: added with VXN 30+ only +0.82% (43 names, all in the hold-out); top_idea_short -2.60% (15); a short add on a name the analysts carry long -0.80% (10 and 17); name up over the prior month -1.92% (14).
- Read: the long side of Signal Strength adds had no edge in this window under any entry, exit or add-day condition tested. The short side is a momentum list: it pays most on names already falling and low in the range, which is the opposite of the card's "short the bounce at the top" entry for the FIRST unit. The one filter that held on both sides: skip an add that fights the analyst's side.
- Limits: one window, falling from 10/30; small groups; about 90 groups cut so a few results are luck; Hedgeye bucket is the 6/29 snapshot.
- Next: live paper rows by the clerk for every add (both sides, with the add-day fields above); re-run the long side when the window holds a rising market; shorts: first unit on the add day against the card's bounce entry, live.

### H17 fourth cut, 12/14/2026: his own long trading in Signal Strength names, rotation counted (tools/study_h17_own.py; results local in data/reviews/study_h17_own_2026-12-14.md)
Kris 12/14: "are you taking into account us rotating the capital, I have done well with Signal Strength on the long side". The first three cuts did NOT: they held one unit from add to removal. This cut uses his real fills: for each long-list spell, sells minus buys plus the change in the value of shares held, so every trim and re-buy is counted. Dollar results stay in the local file.
- 243 name-spells since 6/26. His result on the long list was about flat: slightly negative on the peak dollars he had in the names, 35% of spells made money. Rotation did better than holding where the name fell (he lost about half of what the name lost) and worse where the name rose (he kept about a quarter of the rise).
- Spells where he traded 4+ times were slightly positive; spells with 1 to 3 trades lost.
- Still-on-the-list names: 85% of spells positive. Removed names: 29%.
- His long trading in names OFF the list over the same period was also about flat.
- Read: rotation turned a -2% a name list result into about break-even. It did not make the long list pay in this window.
- Limits: the dated list history starts 6/26. His "done well in the past" may sit before that; hedgeye_signal_strength has partial snapshots from 2/9 (no side, no removals before May), not enough to test. 9 spells dropped where the activity file shows more sold than held. "Peak dollars" overstates the capital he had tied up.
- Next: rebuild the Signal Strength long list back to January from the mailbox so his first-half fills can be tested the same way.

### H17 fifth cut, 12/14/2026: the first half, long list rebuilt from the mailbox (tools/ss_rebuild_from_mail.py, tools/study_h17_own.py --pre; results local)
91 "Signal Strength Stocks" emails 10/6/2025 to 6/30/2026 pulled read-only and saved in data/hedgeye_mail_ss (local, ignored). 565 spells, 482 with a dated add. Check: the rebuilt list holds 75 of the 80 names on the first stored full list (6/28). 6 emails where the parsed count is one or more off the subject line.
- The list itself, add day to removal, 458 dated long adds 10/2025 to 6/2026: avg +0.95%, MEDIAN -2.02%, 39% right, -0.10% against SPY. By add month: Nov +7.7% (65% right), Mar to Jun +2% to +4% average but only 36% to 59% right; Dec, Jan, Feb -3% to -4% (16% to 33% right).
- His own long trading on the list over the same period (156 name-spells, rotation counted): about flat on peak dollars, 35% of spells made money. The same peak dollars bought at the spell's start and held made about +5%.
- Where the name rose over the spell he kept about a sixth of the move (+2.4% against +13.9%); where it fell he lost a bit over half of it (-3.3% against -6.0%).
- Same shape in both halves of the year (this cut and the fourth cut): a long-list name is a loser more often than not, and the average is carried by a few large winners. Rotation trims those winners early, so it protects on the losers and gives back more than that on the winners.
- Read: on the long list the money is in the few names that run. The question for the card is not the entry, it is how to hold a core through the trims on a name that keeps working (still on the list, trend intact).
- Limits: weekly emails before April, so add and removal dates are up to a week late there; names on the list on 10/6/2025 and never removed are not seen; peak dollars overstate capital tied up; spells cut at 6/26.
- Next (design before any result): H18, a core that is never trimmed while the name is on the list and above the Trend cloud, with the card's trims only on the part above the core; back-test on both halves; then live paper rows.
