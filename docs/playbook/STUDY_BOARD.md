# STUDY BOARD: every study on one page (Kris 12/13: "make sure none of these studies get lost in the mix like the options study does")

One line per study. The register (HYPOTHESIS_REGISTER.md) holds the design; this page holds the STATE: where the data lives, how many rows there are, how many are needed, who writes them, and what happens next. The study clerk updates the counts and the "last row" date at 4:05 every market day. The desk reads this page on Sunday and in the Friday handoff. A study with no new row for 5 sessions while its trigger could have fired is flagged STALLED at the top.

Path of every idea (Kris 12/6 and 12/13): write it down -> back-test on history -> live paper rows -> refine -> Kris rules -> the card -> execute. Nothing skips a step.

## STALLED OR AT RISK (as of Sun 12/13/2026)
- H13, H14: first back-test run 12/13 on closes only; the parts that need range lines, the Position Monitor and Kris's own fills are NOT done.
- H1, H7: back-tested 12/6, no live rows since. Need the clerk.
- H12: a trigger was missed Fri 12/11 (15:03). Live rows: 0 pin, 1 drift.
- Options (H15): 25 rows, most priced late. First clean day should be Mon 12/14 with the clerk.
- SpotGamma keep-or-cancel verdict is due about mid-December: not started.

## THE BOARD
| ID | Question | Data file | Rows now | Rows needed | Writer | Stage | Next step |
|---|---|---|---|---|---|---|---|
| H1 | Street-fighter: reduce when the range steps against, add back when it turns | street_fighter_study.csv | 0 live | 30 | clerk | back-tested 12/6 | live rows from 12/14 |
| H2 | Add at the extreme (bullish name closing below its range low; mirror for shorts) | street_fighter_study.csv | 9 | 30 | clerk | live paper | fill exits; first score at 30 |
| H3-H5 | The three 12/6 card rules (short cycle, day-2 adds, top-up to MIN) | conviction_log.csv | scored in the weekly review | - | desk / evening | on the card, back-tested 12/6 | re-score monthly |
| H6 | Shorts: flat at the low and restart at the top, against holding | street_fighter_study.csv | 8 | 30 | clerk | live paper | fill exits |
| H7 | H3 and H6 again with the Trade and Trend lines | street_fighter_study.csv | 0 live | 30 | clerk | back-tested 12/6 | live rows from 12/14 |
| H8-H10 | Ideas from the rule scorecard | - | 0 | - | desk | written down only | design a test or drop (Kris) |
| H11 | The map day trade (test / balance levels with hedging flow) | reflex_study.csv | 1 trade | 30 | clerk | live paper | keep logging; all vehicles in the note |
| H12 | Charm drift at 1 PM and the afternoon pin | reflex_study.csv + data/sg_watch | 0 pin, 1 drift live; 14 sessions back-tested | 30 pin days | clerk | back-tested 12/13: no edge shown | log every day; test "close above the pin" and flow-agrees splits at 30 |
| H13 | Signal Strength removals: exit by entry reason | street_fighter_study.csv | 0 | 30 | clerk | back-tested 12/13 (first cut): removed longs did NOT lag the names that stayed; long-stay removals kept falling | second cut with lines and Position Monitor; tag each held name's entry reason; live rows |
| H14 | Signal Strength adds: buy on the add day or wait for the pullback | street_fighter_study.csv | 1 (PLTR 12/11) | 30 | clerk | back-tested 12/13 twice (second cut = the card's real setup): the card lets you in on about 8% of adds; shorts, add day beat waiting in total; longs, nothing worked | same test on Position Monitor / ETF Pro adds; arm C (half and half); live rows on every add |
| H15 | Options on Keith's durations (T10, M30, 60-90 day, LT) + options-only portfolio | options_study.csv, options_portfolio.csv | 25 rows (2 T10, 2 M30, 2 LT, 13 older, 6 no market); 1 open portfolio line | 30 finished per arm | clerk + helper | live paper | COST T10 exit due by Wed 12/16; Friday marks |
| H17 | In when it comes on Signal Strength, out when it comes off, the card only adds | data/reviews/study_h17_*.md | 492 names back-tested | live rows: every add and removal | clerk | back-tested 12/13 and 12/14: works for shorts (+5.4% a name; the card's stops take a quarter of it away); longs lose with every stop and entry delay tested (-2.1% list only, -1.2% with all card stops) ; split 12/14: no long group positive in both periods; shorts pay most on names already falling and low in the range; adds that fight the analyst's side lose on both sides | clerk logs every add live with the add-day fields; re-run longs when the window holds a rising market |
| H18 | List in at one unit, trade around a core to get larger, out when it comes off (Kris 12/14) | data/reviews/study_h18_*.md | 950 name-spells back-tested (10/2025 to 12/2026) | live rows: every add, arms A and B | clerk | back-tested 12/14: SHORTS pass (core +652, with trade-around +2149, both periods); LONGS fail (no way of getting larger beat the single core unit in three runs) | Kris rules on the card wording; clerk paper rows; re-run shorts after a rising month |
| H16 | Act on Keith's cut at once, or wait for the 3:45 break | conviction_log.csv | 1 day (12/11) | 20 events | desk | registered 12/13 | back-test on past Real-Time Alerts |
| B1 | Which card rules help and which hurt | blocked_log.csv | 96 | month-end review | clerk | running | scorecard each evening; review at month end |
| C1 | Hit rate by grade (A / B / C), desk calls vs own trades | conviction_log.csv | all calls since 11/16 | - | desk + evening | running | weekly review |
| SG | SpotGamma: keep or cancel | founders_note_calls.md, sg tables | daily since 11/23 | pre-set criteria | capture desk + desk | verdict due about mid-Dec | score the call-wall and tilt reads; give Kris the verdict |
| SF | Systematic flows (vol-control, CTA): does our tracker lead the tape | data/sys_flows | daily since 11/24 | 60 sessions | capture desk | collecting | first test at 30 sessions (about 1/8/2027) |
| S1-S5 | Kris's own fills: where the money came from, hold time, trims, adds, give-back | data/reviews/study_s*.md | done 12/6 | - | - | DONE, findings in the handoff | re-run quarterly |

## RULES OF THE BOARD
- A new idea gets a register entry AND a line here on the same day, before any row.
- No study is dropped silently: it is marked DROPPED here with the date and the reason, by Kris's ruling.
- Every Sunday: one line per study in the weekend review (rows added this week, any result, STALLED or not).
