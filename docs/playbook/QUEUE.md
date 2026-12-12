# Work queue (Kris, 11/14/2026): one thing at a time, to done

Work top to bottom. A new idea goes under Parked with one line of scope, and never jumps the line unless Kris says so.

## Now
- **Process audit rulings.** docs/playbook/PROCESS_AUDIT_RULINGS.md: round 1 (8 items) then round 2 (16). Kris rules one at a time, then the card is updated and he gets the full copy box. Pass 2 adds the Q&As and coaching lessons as the capture desk lands them.
- (see Next after Drive)

## Next after Drive
- **Dry run of the weekend prompt (Sat 11/14 evening).** Kris opens a NEW chat on the model he'd use, pastes WEEKEND_PROMPT, and it runs on the week of 11/9. Compare it with what we know happened. Tests: a fresh chat picking everything up from the files, model differences, and prompt fixes before Sunday.
- **Gemini side by side.** The Gemini API reads the Drive pack, writes its own action list in the same format, and both show side by side (Sheet or page) so Kris picks. Needs Kris's Gemini API key. Depends on Drive.

## Parked (in order)
- **Weekend 12/12-13: FIFTH CHAT, the study clerk (Kris 12/11 evening: "if we need a helper chat that's what we do, I am tired of half measures").** Prompt written: docs/playbook/STUDY_CLERK_PROMPT.md (owns blocked_log, options_study, options_portfolio, street_fighter_study, reflex_study; copies every desk list from telegram_out.txt every 5 min). To do: (1) Kris reads the prompt and rules on the open points (quote source: TradingView first, Yahoo as fallback; start time 7:00); (2) desk prompt: remove the desk's own option/blocked logging, add "message the clerk blocked names, own trades, paper triggers" and the 4:05 clerk block in the handoff; (3) WORKSTATION.md and the two-chat-split memory say five chats; (4) first live day Mon 12/14, review its rows Mon evening.
- **Weekend 12/12-13: desk prompt, paperwork gate (Kris 12/11 evening: "I want to stop missing shit").** RULE_CHECKER.md already has check 10 (blocked log, conviction log, option rows, required lines, desk_watch, exposure re-run; any OWED item = no pass). Still to do: desk prompt wording so the desk (1) writes blocked_log and conviction_log rows BEFORE calling the checker, (2) hands the checker its blocked names and its previous list, (3) may not send a list with an OWED line open. Deliver the whole desk prompt in one plain-text copy box.
- **Weekend 12/12-13: desk prompt, options paper study by helper.** Kris 12/11: "Let's go with the helper and we need to make sure that gets into the new prompt this weekend." The desk no longer prices the option rows itself: right after each list with an A-grade BUY, SHORT or rp 0.85+ trim goes out, it starts a general-purpose helper with the ticker, account, side, grade, score, call time, stock price, range and the scanner's IV vs RV; the helper prices the versions in its own temp TradingView tab, writes data/stalk/options_study.csv, prices exits when the cash outcome lands, closes its tab and reports. Rewrite the OPTIONS PAPER STUDY section of DESK_PROMPT.md that way, then the whole prompt in one copy box. First helper run 12/11 12:3x (COST, RSG, WM late rows + the ten old exits).
- **Weekend 12/12-13: rule card wording, Signal Strength removals.** Kris 12/11: "It depends on the reason for buying it. If we bought it cuz it was on signal strength it comes off at the same time. If we are digging in the bag and looking at analysts inventory... that's different." So: removed from Signal Strength + bought because of Signal Strength = sell all the same day, even if still on the Position Monitor; bought from the analysts' inventory = manage by the lines. Needs an entry-reason field on every buy (conviction log) and a pass over the current book to tag each held name's entry reason. Not back-tested. Then the whole card in one copy box.
- **Weekend 12/12-13: desk prompt + capture desk prompt.** Kris 12/11: "have the whole macro show and the call delivered to you everyday by 10 so you can have how he thinks about it in your head". Capture desk messages the desk the moment each full transcript is saved; the desk starts a helper that reads each in full and returns the mindset brief (regime, his moves, how he executes, longs / shorts, what he is waiting for, held names), and the desk gives Kris the short version and runs the day's calls against it. Write it into DESK_PROMPT.md and CAPTURE_DESK_PROMPT.md with the realistic delivery time (12/11: The Call 10:09, Macro Show 10:20), then each whole prompt in one copy box.
- **Weekend 12/12-13: capture desk prompt.** Kris 12/11: the capture desk monitors the Capital Allocation Dashboard 2.0 web page (capital-allocation.onrender.com) as a standing part of its daily routine; it has his permission to open that site. Write it into CAPTURE_DESK_PROMPT.md, then the whole prompt in one copy box.
- **Capital Allocation dashboard into the bot (capture desk, sent 11/14).** Per-ticker country-defining quad, 3Q26–2Q27 quads with probabilities, Hubble outlook, daily Trend/Tail levels → table hedgeye_cap_alloc_dashboard + QUAD_STATUS "Capital Allocation view". Then: update the capture prompt (full copy box), and ask Kris whether CA's daily Trend/Tail levels count as "Keith's number" on the card.
- **Check the Gem on Mon 11/16:** does it see the refreshed Drive files (quad line and dates match that morning's pack)? And on/after 11/17 Google migrates Gems to "skills" and may ask to re-confirm files: check the Gem still has its 8 files.
- **For the capture desk: find and transcribe Tier 1 Alpha's how-to video** (how to read the MSR: throttle, toggle, gamma, vol control, CTAs). Kris 11/14. Then check Layer 3 of the rule card's MARKET PICTURE section against it.
3. **Live SpotGamma monitor.** Watch SPY, QQQ and IWM: the live options-flow page (likely HIRO or the Tape; confirm which), the equity hub and market tilt, every ~15 min in market hours, inside Kris's main Chrome, paced like a human.
   - The old canary (2nd Chrome) is retired; don't revive canary.py as-is.
   - The equity hub (dead since 11/4) and tilt (dead since 10/22) captures need fixing as part of this.
   - Adds a capture-prompt section; the desk reads it into the market picture next to Tier 1 Alpha's gamma.
4. **Whole-market board tool.** One command for the cross-asset board plus 30/60-day correlations (stocks, sectors, rates, 47 countries, FX, commodities, crypto, vol, credit) and the book's correlations. Builds on `tools.market_tape` and `tools.macro_sunday`.
5. **Inverse-ETF mapping in the desk tools.** Read METD on META, NVDD on NVDA, ORCS on ORCL and PSQ on QQQ automatically (today it's done by hand).

## Done 11/14
- tools/factor_board.py: what's working with ownable factor ETFs + sectors, and the book's 60-day factor tilt; in the desk prompt (WHAT I SEE #7).
- level_lines --lookup now prints TREND for LONGS (cloud bottom) and for SHORTS (cloud top) separately.
- Evening shift prompt (docs/playbook/EVENING_PROMPT.md): Fidelity ingest, data check, day grade (Kris + desk), book reconcile, tomorrow's handoff.
- Process audit: all 24 rulings in the card (rounds 1 and 2). Pass 2 (Q&As + coaching lessons) pending capture.
- Kris ruled (11/14): keep the 7-day rule. Capital Allocation's daily Trend/Tail are Keith's monthly numbers re-shown; their age counts from the Trend & Tail email.
- Gemini Gem "Hedgeye Desk" created (gemini.google.com/gem/e0d0989b6c6e): desk instructions + the 8 .txt files from 00_GEMINI_START linked from Drive. Test answered the regime and data dates correctly. Use it from the Gemini phone app.
- Gemini in Drive working: point Ask Gemini at Hedgeye Desk/00_GEMINI_START (key files as .txt, rebuilt by every drive_export). The full folder is too big and .md isn't read.
- Google Drive for desktop installed (G:). DRIVE_EXPORT_DIR=G:/My Drive in .env; first export 18 tables + 1,867 files into G:\My Drive\Hedgeye Desk; re-runs copy only changes.
- Weekend prompt (docs/playbook/WEEKEND_PROMPT.md): weekly review, decision scorecard (data/reviews/), Big Theme, global sweep, game plan; monthly rule review on the last weekend (first: 11/28-29).
- Conviction score + 30-minute glance cycle in the card and the desk prompt.
- Market picture agreed (4 layers, combining rule, Keith's slant, worked example) and written into RULE_CARD.md and DESK_PROMPT.md.
- Capture desk split out; 9 scheduled tasks off; capture prompt (sections A–H).
- Rule card rewritten (fast recycling, inverse ETFs, BUXX $5,000/month, regime read live).
- QUAD_STATUS.md, BUXX_STATUS.md, PORTFOLIO_DIRECTION.md.
- FRED: 44 series stored (migration 130, `tools/fred_load.py`), live tape (`tools/market_tape.py`), feed-health lines.

- **MFR_MCP_TOKEN renewal by 2/6/2027** (created 11/15/2026, expires ~2/13/2027, 90 days). MFR → account menu → API tokens and MCP → create `hedgeye-bot`, paste into Railway as MFR_MCP_TOKEN, click Deploy. Symptom if missed: the nightly MFR indicators job sends a Telegram "auth" failure.
- MFR website-only (not in API as of 11/15): CFTC positioning, Scanner, Backtests. COT option: pull free CFTC weekly report direct (Fri 3:30 PM ET, Tue data) for full contract coverage incl. softs/grains; Keith's CFTC page already comes in via the TMS deck (parser_tms_deck). Parked: Kris 11/15 'additive'.
