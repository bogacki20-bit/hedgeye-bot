"""The series list: one row per data series the bot stores (step 5 of DATA_CLEANUP_WEEKEND.md, Kris 12/6).

A series is a table, or one feed inside a table (one FRED series, one SpotGamma note kind). For each:
what it is in plain words, where it comes from, which table or clean view to read, the date column,
the name column and whether those names are in symbol_map, how often it arrives, first and last
date, days with data, live or stopped, and a caution from the audit where there is one.

Measured columns come from the database on every run. The hand-written ones (plain name, source,
frequency, caution) live in META below, so a re-run keeps them. A table that is not in META still
gets a row: its name, source and frequency are guessed and the row is marked "auto" to be filled in.

Read-only on the database. Writes data/series_list.csv and docs/playbook/SERIES_LIST.md.

    py -m tools.series_list                    # status measured against Fri 2026-12-04
    py -m tools.series_list --ref 2026-12-11   # another reference day
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import sys

from db_pg import get_conn
from tools.data_stocktake import pick_columns

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_CSV = os.path.join(ROOT, "data", "series_list.csv")
OUT_MD = os.path.join(ROOT, "docs", "playbook", "SERIES_LIST.md")
REF_DEFAULT = "2026-12-04"
STOP_SESSIONS = 5                 # last row older than this many trading days before the reference = stopped
SLOW_OK = {"weekly": 10, "monthly": 75, "quarterly": 200, "on event": 30}   # calendar days a slow feed may be quiet
ET = "America/New_York"
NAME_COLS = ("ticker", "symbol", "sym", "series_id", "asset", "asset_name", "market", "country", "index_name",
             "code", "fund", "name", "contract")
SOURCES = ("Hedgeye", "SpotGamma", "MFR", "Tier 1 Alpha", "FRED", "TradingView", "prices", "own book (Fidelity)",
           "own calculations", "own decisions", "other outside data", "bot housekeeping")

# Feeds inside one table: table -> the column that tells them apart. One row per value.
SPLIT = {"fred_observations": "series_id", "sg_reports": "kind", "spotgamma_snapshots": "capture_type",
         "hedgeye_research_notes": "product", "hedgeye_dashboard_positions": "product",
         "yahoo_snapshots": "capture_type"}

# One line per table:  table | source code | how often | plain name | caution | overrides (date=..;name=..)
# Source codes: H Hedgeye, S SpotGamma, F MFR, T Tier 1 Alpha, R FRED, V TradingView, P prices,
# B own book (Fidelity), C own calculations, D own decisions, O other outside data, X bot housekeeping.
# name=- means "no name column". Cautions are from docs/playbook/DATA_CLEAN_AUDIT.md (12/6).
META = """
hedgeye_risk_ranges|H|daily|Risk Range: daily low, high and trend per name|USD here is the dollar index, not the semis fund; GOLD is the metal. Known at the mail's arrival (about 7:50 AM ET), not at midnight
hedgeye_risk_range_refresh|H|on event|Risk Range intraday refresh mails|Rare: 3 rows ever
hedgeye_risk_range_outbucket|H|daily|Names dropped from the Risk Range page (out bucket)|
hedgeye_trend_daily|H|daily|Risk Range trend tag per name carried to every day|Built from risk ranges; no write-time column, so "known at" follows the Risk Range mail
hedgeye_trend_changes|H|on event|Risk Range trend flips (bullish / bearish / neutral)||date=change_date
hedgeye_signal_changes|H|on event|Risk Range signal changes per name|
hedgeye_rta|H|intraday|Keith's Real-Time Alerts (buy / sell / short / cover)|Read the view: the base table's signal_ts is ET clock time stored as UTC (4 to 5 hours early)|date=signal_ts
hedgeye_rta_archive|H|on event|Real-Time Alerts archive since 2008 (open, add, close times)|True UTC times; sits 4 to 5 hours after the base hedgeye_rta for the same trade|name=symbol
hedgeye_hedgai|H|daily|HedgAI signals (asset, action, side)|Read the view: time fixed and first send kept. Use ticker, not asset_name (30 tickers have 2 to 6 names)|date=signal_ts;name=ticker
hedgeye_keiths_signals|H|weekly|Keith's Signal longs and shorts (weekend list)|Read the view: Sunday-evening mails were dated Monday. signal_date = mail day, market_date = first session to act
hedgeye_sector_monitor_events|H|weekly|Sector Position Monitor changes (adds, removes, moves)|Read the view: Sunday mails dated Monday; same mail arrives twice (first kept)
hedgeye_retail|H|daily|Retail Position Monitor and retail calls|Read the view: 166 Sunday rows were dated Monday
hedgeye_financials|H|weekly|Financials Sector Pro calls|Stopped 11/6
hedgeye_research_notes|H|daily|Research notes|Read the view: 15 Sunday rows were dated Monday|name=-
hedgeye_early_look|H|daily|Early Look morning note (text)||name=-
hedgeye_macro_show_notes|H|daily|Macro Show notes (text)||name=-
hedgeye_macro_show|H|daily|Macro Show ticker calls (old parser)|Stopped 8/27; research_calls carries the show since 10/19
hedgeye_the_call|H|daily|The Call: analyst ticker calls|Read the view (one row per day + ticker + side)
hedgeye_the_call_analyst|H|daily|The Call analyst page: names by analyst|
hedgeye_etf_pro_ranges|H|weekly|ETF Pro weekly ranges per fund|week_of is the Monday of the week, even when Monday is a holiday
hedgeye_etf_pro_changes|H|on event|ETF Pro adds and removes|
hedgeye_investing_ideas|H|weekly|Investing Ideas list (old snapshot parser)|Stopped 8/7; hedgeye_dashboard_positions carries the list now
hedgeye_ii_newsletter|H|weekly|Investing Ideas newsletter names|
hedgeye_ii_changes|H|on event|Investing Ideas adds and removes|
hedgeye_signal_strength|H|daily|Signal Strength long and short lists|
hedgeye_portfolio_solutions|H|daily|Portfolio Solutions holdings and weights|
hedgeye_portfolio_actions|H|on event|Portfolio Solutions buys and sells (basis points)|Read the view: the same mail twice doubled 8 rows
hedgeye_position_monitors|H|weekly|Weekly Position Monitor mails (old parser)|Stopped 6/23|name=-
hedgeye_model_portfolio|H|weekly|Model portfolio weekly mail|Two weeks missed (last 11/23); check the parser|name=-
hedgeye_momo|H|daily|MOMO Tracker names|MAG7 is a basket with no price series
hedgeye_crypto_quant|H|daily|Crypto Quant ranges and signals per coin|Ranges came only from images in the week of 11/30; asset names are not in symbol_map|name=asset
hedgeye_inflation_nowcast|H|weekly|Inflation nowcast mails|Read the view: the mail arrives twice (58 repeat rows)|name=-
inflation_nowcast|H|monthly|Inflation nowcast history from notes (older table)|Stopped 9/3|name=-
hedgeye_quad|H|daily|Quad dashboard header: monthly, quarterly, global quad|Stopped 11/27 (page read not restarted)|name=-
quad_regime_history|H|on event|Quad regime as the bot holds it (each change or read)|Ends the same minute as hedgeye_quad, 11/27|name=-
hedgeye_country_quads|H|daily|Country quads table (macro dashboard page)|Stopped 11/27
hedgeye_cap_alloc_country_quads|H|daily|Capital Allocation page: country quads|
hedgeye_cap_alloc_dashboard|H|daily|Capital Allocation dashboard: funds and outlook|
hedgeye_gip_model|H|weekly|GIP model table (growth, inflation, policy by period)||name=-
hedgeye_monthly_quad_probs|H|weekly|Monthly quad probabilities (Friday Macro Week notes)|loaded_at is later than the publish day; treat as known from the load|name=-
hedgeye_quad_nowcast|H|weekly|Quad nowcast probabilities by region and quarter||name=-
hedgeye_quad_stated|H|on event|Quad calls as stated in notes, since 2022|Has its own known_at column; use it|name=-
hedgeye_quad_actual|H|quarterly|Quad that actually printed, by quarter|Stopped 8/13|name=-
quad_monthly|H|monthly|Monthly quad history since 2016|Stopped 6/2026|name=-
quad_nowcast_daily|H|daily|Daily quad nowcast series (history build)|Stopped 9/4|name=-
hedgeye_rerank|H|daily|Signal Strength re-rank history since 2023|Stopped 9/4; no write-time column
hedgeye_monthly_trend_tail|H|monthly|Monthly Trend and Tail levels|One day only (11/13)
hedgeye_dashboard_positions|H|daily|Hedgeye product page positions|
hedgeye_ticker_history|H|intraday|Every mention of a ticker in a Hedgeye mail|Read the view: 13,817 repeat rows in the base table|date=seen_date_et
hedgeye_ticker_inventory|H|daily|The Hedgeye inventory: every name seen, first and last time|Latest state only, by design|date=last_seen_at
hedgeye_emails_raw|H|intraday|Every Hedgeye mail, raw, with arrival time|93 mails stored twice; received_at is the arrival time to use for "known at"|date=received_at;name=-
research_digest|H|daily|Research digest: one row per report read|KM's Top 3 comes in two mails|name=-
research_calls|H|daily|Research digest: each call (name, direction) by report|Read the view. name holds themes as well as tickers (374 of 912 not in the map); no write-time column|name=name
tms_decks|H|daily|Macro Show slide decks (parsed)||date=show_date;name=-
keith_levels|H|on event|Keith's stated levels typed in from shows|Stopped 11/5; no write-time column
ss_roster_history|H|on event|Signal Strength roster: when each name came on and off||date=added_on
ss_roster_anchor|H|daily|Signal Strength roster as mailed (anchor copies)|8 days hold two anchors; keep the last|name=-
ss_flow_events|H|on event|Signal Strength adds, removes and moves|
ps_flow_events|H|on event|Portfolio Solutions adds, removes and resizes|
ai_short_watch|H|weekly|AI-bubble short watch list from the deck|One deck a week
rta_position_closes|H|on event|Real-Time Alert positions closed|
alerts_fired|C|intraday|Range alerts the bot fired (price reached a range edge)|Read the view: fired_date_et is the event day; signal_date is the range's date (1,445 rows fired days later). USD = dollar index|date=fired_date_et
book_alerts_fired|C|intraday|Alerts fired on the book's own positions|Switched off 11/21 by Kris; expected to be quiet
spotgamma_snapshots|S|daily|Equity Hub per-name walls, gamma, IV, skew|Read the view: weekend reads were dated as market days (90,869 rows); no rows 12/1 and 12/2. USD = semis fund; BTC, ETH, GOLD are funds or a stock here|date=market_date
sg_index_levels|S|daily|Index levels from the Founder's Notes (vol trigger, zero gamma, walls)|The evening note's levels are for the next session; 29 of 51 days were loaded late
sg_index_daily|S|daily|Index page daily numbers (walls, gamma, deltas)|Rewritten on later days; captured_at is not the first read
sg_equity|S|daily|Equity Hub page numbers for watched names|Rewritten on later days
sg_tilt|S|daily|Gamma tilt and call-wall record (probation study)|None on 11/30
sg_reports|S|daily|SpotGamma note, full text|The 12/3 notes were captured the next morning|name=-
sg_events|S|daily|Economic events calendar|Read the view: 229 leftover rows from moved event times. Holds future dates|name=-
sg_series|S|intraday|Chart series scraped from SpotGamma pages|Keeps only the day's last read (pages are read up to 11 times a day)
sg_scanner_rows|S|daily|Scanner page rows (squeeze candidates and others)|Keeps only the day's last read; none on 12/1
sg_page_captures|S|intraday|Log of every SpotGamma page capture||name=-
sg_vol_intraday|S|intraday|Vol dashboard through the day: IV30, term slope, skew per name|73 rows carry midnight as their time: use captured_at as "known at"|date=as_of
sg_vol_daily|S|daily|Vol dashboard, end-of-day copy|Replaced during the day; sg_vol_intraday keeps the series
sg_vol_skew|S|daily|Skew by strike and expiry|Keeps only the day's last read (written in up to 9 hours a day); no intraday table
sg_vol_term|S|daily|IV term structure by expiry|Keeps only the day's last read; no intraday table
sg_vol_vix|S|daily|VIX futures curve, end-of-day copy|Replaced during the day; sg_vol_vix_intraday keeps the series
sg_vol_vix_intraday|S|intraday|VIX futures curve through the day||date=as_of
sg_watch_reads|S|intraday|SpotGamma watcher reads: TRACE zone, HIRO, floor and ceiling (S&P)|read_at is ET clock time with no zone; loaded into the table after the close|date=read_at;name=-
sg_watch_days|S|daily|SpotGamma watcher day summaries||name=-
sg_tape_prints|S|intraday|Options tape prints (a sample: about 550 per read)|A sample, not the full tape. Use ts, not read_at. 140 prints from a Sunday test read (11/15)|date=ts
sg_tape_reads|S|intraday|Options tape read summaries||name=-
sg_tape|S|intraday|Options tape, old capture|Stopped 10/23; sg_tape_prints replaced it|name=symbol
sg_tap_index|S|intraday|Index of every raw SpotGamma file the listener saved|An index of raw files, not a gauge|name=-
sg_tap_decoded_files|X|on event|Log of raw SpotGamma files decoded||name=-
sg_tap_feed_reads|S|intraday|Read log of the decoded small feeds|Loaded for 11/25 to 11/27 only
sg_chain_quotes|S|intraday|Full option chain (bid, ask, greeks per contract)|Three days loaded (11/24, 11/25, 11/27); raw files are the record, loaded on demand (Kris 11/30)|date=quote_at
sg_chain_reads|S|intraday|Read log of the option chain|Three days loaded
sg_iv_stats|S|intraday|IV statistics per name (z-scores)|Loaded 11/25 to 11/27 only; run tools.sg_tap_feeds
sg_iv_stats_reads|S|intraday|Read log of the IV statistics|Loaded 11/25 to 11/27 only
sg_hiro_flow|S|intraday|HIRO flow points per name|Loaded to 11/27 only; raw files run to 12/4|date=point_at
sg_hiro_candles|S|intraday|HIRO candles per name|Read the view (a forming candle was read more than once). Loaded to 11/27 only|date=candle_at
sg_hiro_screener|S|intraday|HIRO screener, all names|Loaded 11/25 to 11/27 only
sg_stream_prices|S|intraday|SpotGamma streamed price candles|Read the view. Loaded to 11/27 only; overnight hours not verified|date=candle_at
sg_trace_heatmap|S|intraday|TRACE gamma map (heat map cells)|Loaded to 11/27 only|date=model_at
sg_trace_strike_bars|S|intraday|TRACE strike bars|Loaded to 11/27 only; model_at hours run overnight (not verified)|date=model_at
sg_trace_stats|S|daily|TRACE statistics|One day only (11/25)
sg_eh_rr|S|daily|Equity Hub risk reversal history per name|Loaded to 11/25 only
sg_eh_strikes|S|daily|Equity Hub per-strike impact|Two captures on the same data day, by design. Loaded to 11/27 only
sg_eh_curves|S|daily|Equity Hub gamma and delta curves|Two captures on the same data day, by design. Loaded to 11/27 only
sg_compass|S|intraday|Compass page points|Loaded 11/25 to 11/27 only
sg_compass_hist|S|daily|Compass history|Loaded 11/24 to 11/25 only
sg_earnings|S|daily|Earnings implied moves|Read the view (last capture per name and date). Loaded to 11/27 only|date=captured_at
mfr_snapshots|F|daily|MFR per name: Hurst, IV, RV, range, trend and momentum signals|Read the view: a row belongs to the session before the read (market_date). Keeps only the day's last read. Price is a later day's on about half the rows (price_is_market_date). USD rows: meaning unknown, leave out; SOL is the coin|date=market_date
mfr_indicators|F|daily|MFR chart indicators: Vola Trade/Trend, cloud, pivots, signals|Rewritten on later days (corrections)
mfr_book_corr|F|daily|MFR correlations of book names|
mfr_book_pairs|F|daily|MFR pair correlations inside the book||name=-
mfr_pair_corr|F|daily|MFR chosen pair correlations||name=-
mfr_sector_corr|F|daily|MFR sector correlation||name=-
mfr_backlog_snapshots|X|daily|MFR fetch backlog size|91 of 93 rows dated a day ahead (UTC date)|name=-
tv_mfr_history|F|daily|MFR range history built from TradingView, since 2018|Stopped 9/4; has known_at
t1a_snapshots|T|daily|Tier 1 Alpha morning report: gamma, flows, bands, breadth|report_date is the mail day; the numbers are the prior session's (data_date)|name=-
t1a_daily|T|daily|Tier 1 Alpha, old parser|One row (7/10); use t1a_snapshots|name=-
fred_observations|R|daily|FRED series|fetched_at is rewritten on every fetch, so it does not say when a value was first known
fred_series_meta|X|on event|FRED series titles and update times||name=-
tv_levels|V|daily|TradingView chart levels per name (ranges, lines)|Keeps only the last read of the current bar; USD is the dollar index on 14 of 16 rows; 10 names stored under two spellings
tv_levels_misses|V|daily|Names the TradingView run missed|No write-time column
tv_features_history|V|daily|TradingView feature history since 2018|Stopped 9/4
ts_export_log|V|daily|TradingView export log (history build)|Stopped 9/6|date=known_at
level_lines|C|daily|Trade, Trend and cloud lines per name (working levels)|Rewritten on later days; 7 names under two spellings
prices_daily|P|daily|Daily prices, every priced symbol, since 1990|Was stale 11/30 to 12/5; reloaded 12/6. Weekend rows are crypto. USD = the 2x semis fund|name=symbol
prices_intraday|P|intraday|5-minute bars, core symbols, last 60 days|Yahoo keeps only about 60 days: a missed week cannot be refetched later|name=symbol
symbol_map|X|on event|Symbol map: every spelling to one symbol|Built once 11/30; 18 spellings missing; USD, BTC, ETH, SOL, GOLD need per-source rows (v_clean_symbol_fix)|name=-
quote_snapshots|P|intraday|Quote polls through the day (watch list)|14% repeat a stale quote: use quote_at, not fetched_at. USD = dollar index; BTC and ETH were funds before 10/5; 4 names under two spellings
live_quotes|P|intraday|Latest quote per name|Latest state only. fetched_at is the quote's time; polled_at is the fetch|date=fetched_at
yahoo_snapshots|P|daily|Yahoo price snapshot|Stopped 12/2. USD = dollar index; BTC and ETH are funds
px_daily|P|daily|Daily prices, old table|Stopped 9/7; prices_daily replaced it
eod_bar_store|P|daily|End-of-day bar store|Stopped 11/19; retire if prices_daily replaces it
eod_close_store|P|daily|End-of-day closes, old|Stopped 9/4
eod_pack_artifacts|X|daily|End-of-day pack build log|Stopped 10/8|name=-
ibkr_bars|P|intraday|Interactive Brokers bars (trial)|Stopped 10/26
ibkr_quotes|P|intraday|Interactive Brokers quotes (trial)|Stopped 10/27
intraday_bars|P|intraday|Intraday bars, old table|Stopped 10/29; prices_intraday replaced it
energy_cracks_daily|O|daily|Energy crack spreads||name=-
vol_regime_daily|O|daily|Vol index regime per index (VIX, VVIX, GVZ, RVX, VXN, OVX)|index_name is not read by the symbol_map build; no write-time column|name=index_name
spx_realized_vol|C|daily|S&P realized volatility||name=-
macro_calendar|O|on event|Macro release calendar|Holds future dates|name=-
global_macro_morning|C|daily|Global macro morning sweep (text)||name=-
sys_flow_cot|O|weekly|CFTC positioning (Commitments of Traders) per market|market is not in symbol_map|name=market
sys_flow_cta|C|daily|Own CTA tracker: trend-follower position per market|10 futures (currencies, softs, cattle) have no price series; rewritten on later days|name=symbol
sys_flow_volcontrol|C|daily|Own vol-control tracker: equity weight||name=-
sys_flow_fit|C|daily|CTA tracker fit against the reference funds|market is not in symbol_map|name=market
sys_flow_fund_holdings|O|daily|Managed-futures fund holdings (DBMF, KMLM, CTA)|49 Treasury bill rows per fund and day are different bills|name=fund
correlation_matrix|C|daily|Correlation matrix, all pairs|No history: only the newest run is kept|name=-
correlation_snapshots|C|daily|Correlation of chosen pairs, daily history||name=-
diversification_snapshots|C|daily|Book diversification score||name=-
rs_pairwise|C|daily|Relative strength, pair against pair||name=-
rs_snapshots|C|daily|Relative strength per name against a benchmark|
volume_snapshots|C|daily|Volume picture per name (relative volume, up/down days)|
rp_divergence|C|daily|Range position: published against derived|Read the view: 623 rows were a day ahead (UTC date). Keeps the FIRST read of the day|date=market_date
trend_daily|C|daily|Own trend tag per name (old)|Stopped 8/29
ml_features|C|daily|Model features (old study)|Stopped 9/4
ml_targets|C|daily|Model targets (old study)|Stopped 9/4
ml_runs|X|on event|Model run log|Stopped 9/7|name=-
shadow_snapshots|C|daily|Shadow range model snapshots|Stopped 11/5
shadow_validation|C|daily|Shadow range model checks|Stopped 11/5
shadow_scorecard|C|daily|Shadow range model scorecard|Stopped 10/5|name=-
signal_controls|C|daily|Signal study control group|Stopped 8/29
signal_paper_fires|C|daily|Paper signals fired (old study)|Stopped 8/29
book_positions|B|daily|The book: every position by account (Fidelity download)|snapshot_date is the download day, not a market day (839 weekend rows). USD = the 2x semis fund|name=symbol
book_activity|B|daily|Account activity: trades, dividends, cash (Fidelity)|30 cash rows are pending items dated ahead|name=symbol
cash_flows|B|daily|Cash in and out of the accounts|3 rows dated ahead are pending items|name=-
portfolio_positions|B|on event|Positions, first loader|Stopped 5/18; book_positions replaced it|name=symbol
positions_snapshot|B|on event|Positions snapshot, first loader|One day (5/18)|name=symbol
bucket_history|D|on event|Bucket (role) of each name in the book over time||date=effective_date
position_targets|D|on event|Position targets set by hand|One day (7/11)
short_shelf|D|on event|Covered shorts kept on the shelf for re-entry||date=cover_date
actions_log|D|daily|Action lists the desk sent, line by line||name=-
fills|D|daily|Fills matched to the action lists|160 look-alike rows are real split fills
outcomes_log|D|daily|Closed trades and their results|Stopped 11/2|date=closed_at
trade_recommendations|D|intraday|Bot trade recommendations (old engine)|Stopped 11/5|date=created_at
wrapper_links|D|on event|Fund-to-underlying links confirmed by hand||name=-
wrapper_no_mapping|D|on event|Names marked "no underlying"|
ticker_tags|D|on event|Tags on names|No date column
report_rows|X|daily|Report builder rows||name=-
report_snapshots|X|daily|Report builder snapshots||name=-
corpus_documents|X|daily|Text store for search (MFR copies, notes, courses)|122,687 rows dated a day ahead (UTC date), mostly MFR copies|name=-
doc_uploads|X|on event|Documents uploaded by hand|5 files stored more than once|name=-
llm_calls|X|intraday|Log of model calls|Stopped 11/5 (scanner off)|name=-
capture_runs|X|daily|Log of capture runs||name=-
bot_state|X|intraday|Bot settings and last-run marks|Latest state only|name=-
bridge_commands|X|on event|Bridge command log|One day (5/12)|name=-
_canary_test|X|on event|Test row|One row|name=-
"""

# Decision logs kept as files, not tables: path -> (plain name, how often, caution).
FILES = {
    "data/stalk/conviction_log.csv": ("Conviction log: every call with its score parts, fill and outcome", "intraday",
                                      "Outcomes lag (346 of 581 without one on 12/4): run the scorer every evening"),
    "data/stalk/blocked_log.csv": ("Blocked-action log: every action a rule stopped", "on event", ""),
    "data/stalk/reflex_study.csv": ("Reflex study: capital-preservation cover, tracked off the card", "on event", ""),
    "data/stalk/options_study.csv": ("Options study rows (paper)", "on event",
                                     "Stalled at about 10 rows (needs the TradingView tab)"),
    "data/stalk/ledger.csv": ("Stalk ledger: sector report calls tracked", "on event", ""),
}
CODES = dict(zip("HSFTRVPBCDOX", SOURCES[:7] + ("own book (Fidelity)", "own calculations", "own decisions",
                                                "other outside data", "bot housekeeping")))
FRED_FREQ = {"D": "daily", "W": "weekly", "M": "monthly", "Q": "quarterly"}
PREFIX_SOURCE = (("hedgeye_", "Hedgeye"), ("sg_", "SpotGamma"), ("spotgamma", "SpotGamma"), ("mfr_", "MFR"),
                 ("t1a_", "Tier 1 Alpha"), ("fred_", "FRED"), ("tv_", "TradingView"), ("prices", "prices"))


def load_meta():
    out = {}
    for line in META.strip().splitlines():
        p = [x.strip() for x in line.split("|")]
        p += [""] * (6 - len(p))
        over = dict(kv.split("=", 1) for kv in p[5].split(";") if "=" in kv)
        out[p[0]] = dict(source=CODES[p[1]], freq=p[2], plain=p[3], caution=p[4], **over)
    return out


def day_expr(col, typ):
    """SQL for the ET day of a date or time column."""
    return f'("{col}" at time zone \'{ET}\')::date' if typ == "timestamp with time zone" else f'"{col}"::date'


def guess_freq(first, last, days, typ, reads):
    if typ != "date" and reads and reads > 3:
        return "intraday"
    span = (last - first).days + 1 if first and last else 0
    gap = span / days if days else 0
    return "daily" if gap <= 2.2 else "weekly" if gap <= 10 else "monthly" if gap <= 45 else "on event"


def status(last, freq, ref, cutoff):
    if not last:
        return "no dates"
    if last >= cutoff:
        return "live"
    if freq in SLOW_OK and (ref - last).days <= SLOW_OK[freq]:
        return "live (slow feed)"
    return "stopped"


def map_share(cur, conn, read, name):
    """How many of the name column's spellings symbol_map knows."""
    try:
        cur.execute(f'''select count(*), count(sm.spelling) from (select distinct "{name}"::text v from "{read}"
                        where "{name}" is not null) x left join (select distinct spelling from symbol_map) sm
                        on sm.spelling = x.v''')
        n_all, n_map = cur.fetchone()
    except Exception:
        conn.rollback()
        return "not checked"
    share = n_map / n_all if n_all else 0
    word = "yes" if share >= 0.9 else "partly" if share >= 0.3 else "no"
    return f"{word} ({share:.0%} of {n_all:,} names)"


def build(ref):
    meta = load_meta()
    rows, empty = [], []
    with get_conn() as c:
        cur = c.cursor()
        cur.execute("select session_date from v_clean_sessions where session_date < %s order by 1 desc offset %s limit 1",
                    (ref, STOP_SESSIONS - 1))
        cutoff = cur.fetchone()[0]
        cur.execute("select table_name, table_type from information_schema.tables where table_schema='public'")
        rels = dict(cur.fetchall())
        cur.execute("select table_name, column_name, data_type from information_schema.columns "
                    "where table_schema='public' order by table_name, ordinal_position")
        cols = {}
        for t, n, d in cur.fetchall():
            cols.setdefault(t, []).append((n, d))
        cur.execute("select series_id, title, frequency from fred_series_meta")
        fred = {s: (t, FRED_FREQ.get((f or "")[:1], "daily")) for s, t, f in cur.fetchall()}

        for t in sorted(n for n, ty in rels.items() if ty == "BASE TABLE"):
            cur.execute(f'select count(*) from "{t}"')
            if not cur.fetchone()[0]:
                empty.append(t)
                continue
            m = dict(meta.get(t, {}))
            read = f"v_clean_{t}" if f"v_clean_{t}" in rels else t
            rc = dict(cols[read])
            day = m.get("date") if m.get("date") in rc else pick_columns(cols[read])[0]
            name = m.get("name") or next((x for x in NAME_COLS if x in rc), "")
            name = name if name in rc else ""
            if t in ("prices_daily", "prices_intraday"):
                mapped = "is the map's target (symbol_map.symbol)"
            else:
                mapped = map_share(cur, c, read, name) if name else ""
            split = SPLIT.get(t)
            try:
                d = day_expr(day, rc[day]) if day else "null::date"
                sel = f"min({d}), max({d}), count(distinct {d}), count(*)"
                if split:
                    cur.execute(f'select "{split}"::text, {sel} from "{read}" group by 1 order by 1')
                    groups = [(r[0], r[1:]) for r in cur.fetchall()]
                else:
                    cur.execute(f'select {sel} from "{read}"')
                    groups = [(None, cur.fetchone())]
            except Exception as e:      # a relation we cannot measure is still listed
                c.rollback()
                groups = [(None, (None, None, 0, 0))]
                m["caution"] = (m.get("caution", "") + f" [could not measure: {type(e).__name__}]").strip()
            for val, (first, last, days, n) in groups:
                freq = m.get("freq") or guess_freq(first, last, days, rc.get(day, "date"), n / days if days else 0)
                plain = m.get("plain") or t.replace("_", " ")
                if split and val is not None:
                    plain = f"{plain}: {val}"
                    if t == "fred_observations" and val in fred:
                        plain, freq = f"FRED {val}: {fred[val][0]}", fred[val][1]
                source = m.get("source") or next((s for p, s in PREFIX_SOURCE if t.startswith(p)), "own calculations")
                rows.append(dict(
                    series=plain, source=source, read_from=read, base_table=t if read != t else "",
                    feed_filter=f"{split} = '{val}'" if split and val is not None else "",
                    date_column=day or "", name_column=name, joins_symbol_map=mapped, how_often=freq,
                    first=str(first or ""), last=str(last or ""), days=days or 0, rows=n,
                    status=status(last, freq, ref, cutoff), caution=m.get("caution", ""),
                    hand_written="yes" if t in meta else "auto"))
    for path, (plain, freq, caution) in FILES.items():
        full = os.path.join(ROOT, path)
        if not os.path.exists(full):
            continue
        with open(full, encoding="utf-8", errors="replace", newline="") as f:
            recs = list(csv.DictReader(f))
        ds = sorted({(r.get("date") or "")[:10] for r in recs} - {""})
        try:
            last = dt.date.fromisoformat(ds[-1]) if ds else None
        except ValueError:
            ds, last = [], None
        rows.append(dict(series=plain, source="own decisions", read_from=path, base_table="", feed_filter="",
                         date_column="date + time (ET clock)" if ds else "", name_column="ticker",
                         joins_symbol_map="not checked (file)", how_often=freq, first=ds[0] if ds else "",
                         last=ds[-1] if ds else "", days=len(ds), rows=len(recs),
                         status=status(last, freq, ref, cutoff), caution=caution, hand_written="yes"))
    return rows, empty, cutoff


def write(rows, empty, ref, cutoff):
    with open(OUT_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    live = [r for r in rows if r["status"].startswith("live")]
    slow = [r for r in live if r["status"] != "live"]
    stopped = [r for r in rows if r["status"] == "stopped"]
    slow_txt = ", ".join(f"{k} {v} days" for k, v in SLOW_OK.items())
    L = [f"# Series list ({dt.date.today():%m/%d/%Y}, py -m tools.series_list)", "",
         f"{len(rows)} series: {len(live)} live ({len(slow)} of them slow feeds inside their normal gap), "
         f"{len(stopped)} stopped, {len(rows) - len(live) - len(stopped)} with no dates.", "",
         f"Stopped = last row before {cutoff:%m/%d} (more than {STOP_SESSIONS} trading days before {ref:%m/%d/%Y}). "
         "A weekly, monthly, quarterly or on-event feed that fails that test but is inside its own normal gap "
         f"({slow_txt}) is marked \"live (slow feed)\".", "",
         "Read from = what a study should read: the `v_clean_` view where one exists (migrations/157_clean_views.sql), "
         "else the table. Dates are ET days. \"In symbol_map\" = share of the name column's spellings the map knows; "
         "the join is spelling -> symbol_map.symbol -> prices_daily.symbol. For USD, BTC, ETH, SOL and GOLD check "
         "`v_clean_symbol_fix` first.", "",
         "Cautions are from DATA_CLEAN_AUDIT.md. The same rows, with row counts, are in data/series_list.csv. "
         "To ask what every gauge said at one moment, use `py -m tools.as_of`.", ""]
    for src in SOURCES:
        grp = [r for r in rows if r["source"] == src]
        if not grp:
            continue
        n_live = sum(r["status"].startswith("live") for r in grp)
        L += [f"## {src} ({len(grp)} series, {n_live} live)", "",
              "| Series | Read from | Date / time column | Name column (in symbol_map) | How often | First | Last | Days | Status | Caution |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for r in sorted(grp, key=lambda r: (not r["status"].startswith("live"), r["read_from"], r["series"])):
            rf = f"`{r['read_from']}`" + (f" where {r['feed_filter']}" if r["feed_filter"] else "")
            nm = f"{r['name_column']}: {r['joins_symbol_map']}" if r["name_column"] else ""
            auto = " (auto: add to META)" if r["hand_written"] == "auto" else ""
            L.append(f"| {r['series']}{auto} | {rf} | {r['date_column']} | {nm} | {r['how_often']} | {r['first']} | "
                     f"{r['last']} | {r['days']} | {r['status']} | {r['caution']} |")
        L.append("")
    L += [f"## Empty tables ({len(empty)})", "", ", ".join(empty), ""]
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return len(live), len(slow), len(stopped)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default=REF_DEFAULT, help="reference day for live / stopped (default 2026-12-04)")
    a = ap.parse_args()
    ref = dt.date.fromisoformat(a.ref)
    rows, empty, cutoff = build(ref)
    live, slow, stopped = write(rows, empty, ref, cutoff)
    auto = sorted({r["read_from"] for r in rows if r["hand_written"] == "auto"})
    print(f"{len(rows)} series: {live} live ({slow} slow feeds), {stopped} stopped, "
          f"{len(rows) - live - stopped} with no dates. Stopped = last row before {cutoff}.")
    if auto:
        print("Not in META (guessed):", ", ".join(auto))
    print(f"Written: {os.path.relpath(OUT_CSV, ROOT)} and {os.path.relpath(OUT_MD, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
