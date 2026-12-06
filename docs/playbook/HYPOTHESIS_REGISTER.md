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

---

## Results log

### H1 and H2, first back-test, Sun 12/6/2026 (tools/study_h1_h2.py; full tables in data/reviews/study_h1_h2_2026-12-06.md)
36 names, 4/2023 to 12/2026. Study period = to 6/30/2026; holdout = 7/1/2026 on.
- **H1 longs (reduce half, add back on the turn): did not pay in any of the four variants.** Best case N=2/T1: 241 episodes, helped 46%, average -0.07%; holdout 25 episodes, helped 36%, -0.34%. Waiting for both ends of the range to turn (T2) was worse: -0.44% and -1.86%. The half usually came back at a HIGHER price than it was sold.
- **H1 shorts (cover half, re-short on the turn): about a coin flip.** N=2/T1: 185 episodes, helped 55%, +0.47% (t 1.7, not solid); holdout 28 episodes, helped 39%, +0.09%.
- **TLT alone:** 6 episodes, 4 helped, average +1.15%. Too few to read, and the 30-year row is on the sheet only 357 of 888 days, so some episodes run across gaps.
- **H2 longs (add when a bullish name closes below the range low): paid.** 448 pieces, won 63%, average +0.98% in a median 7 sessions (t 4.2); holdout 41 pieces, won 76%, +1.05%. Baseline for comparison: buying ANY bullish-trend name on any day and holding 7 sessions made +0.55%, up 54% of the time. So the edge over doing nothing special is about +0.4 points and 9 points of hit rate.
- **H2 shorts (short a bearish name above the range top): did not pay on average.** 222 pieces, won 55%, average -0.42% (median +0.51%: a few big squeezes do the damage); holdout 41, won 59%, -0.26%. Baseline (short any bearish name, 7 sessions): -0.95%, won 43%.
- **Limits:** 10 tests were run; closes only; no stops, MIN size or costs; the sample is mostly a rising market, which hurts every short test and helps every long one.
- **Status:** H1 NOT supported as registered. H2 long side supported on the back-test and the holdout: next step is the live paper test (data/stalk/street_fighter_study.csv, rows written at the time). Refinements to register before testing them: (a) H1 only when the range steps against AND price is still in the top half of the range (reduce before the damage, not after); (b) H2 shorts with the 4% stop applied.
