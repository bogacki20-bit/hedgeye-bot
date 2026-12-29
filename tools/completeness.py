"""Evening completeness report: is every feed COMPLETE for the session, not just fresh? (Kris 12/6)

feed_health says fresh or stale. This says, per feed and session: FULL / PARTIAL / MISSING,
what is stored against what is usual, which time slots are missing, how late it landed, and
whether the hole can still be back-filled.

    py -m tools.completeness                    # today's session (the last one on a weekend)
    py -m tools.completeness --day 2026-12-04
    py -m tools.completeness --days 5           # the last 5 sessions

"Usual" numbers are the median of the 20 sessions before the day, read from the database.
Cadences, arrive-by times and back-fill rules live in the FEEDS registry below: one short
entry per feed. Statuses besides the three: PENDING = not due yet, N/A = not expected that day.
A feed that is complete but landed after its due time stays FULL and carries a "late" note.

Writes data/completeness/completeness_<date>.csv (replaced each run) and appends new holes and
late arrivals to data/completeness/holes_log.csv (one line per date + feed + status).
Read-only on the database. No LLM calls.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import pathlib
import statistics
import sys
from zoneinfo import ZoneInfo

from tools.trading_calendar import is_trading_day, previous_trading_day, _nth_weekday, sessions_since

ET = ZoneInfo("America/New_York")
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "completeness"
STALK = ROOT / "data" / "stalk"
LOOKBACK = 20          # sessions the "usual" number is taken from
HISTORY_DAYS = 45      # calendar days read to cover LOOKBACK sessions
LATE_GRACE_MIN = 5     # mails
LATE_GRACE_H = 1.0     # tables with a write-time column

GONE = "no"
MAILS = "hedgeye_emails_raw"


# --------------------------------------------------------------------------------------------
# Registry. kind:
#   count = rows (or distinct names) stored for the day against the usual number
#   mail  = a daily mail due "by" HH:MM ET, and its rows in its table
#   slots = intraday reads every N minutes inside a window (ET)
#   week  = a weekly table checked on the first session of the week
#   file  = a file per day;  log = a decision log in data/stalk
# Keys:  t table/view, c date or time column (zone is detected: timestamptz -> ET day, else as is),
#   names = count distinct of this column instead of rows, where = extra SQL filter,
#   tol = share of usual that still counts as FULL (default 0.9), any = one row is enough,
#   floor = at least this many expected even with no history, due = (sessions after the day, "HH:MM"),
#   w = write-time column (to measure lateness), intraday = scale the usual number on a half day,
#   bf = "yes" / "no" / "mail", how = the command or the reason.
# --------------------------------------------------------------------------------------------
def _p(parser):   # the mail parsers all take --backfill (parse every stored mail not parsed yet)
    return f"railway run py {parser}.py --backfill"


FEEDS = [
    # ---- Hedgeye mails (arrive-by times: about the 90th percentile of November arrivals)
    dict(name="Tier 1 Alpha Market Situation Report", src="T1A", kind="mail", subj="MARKET SITUATION REPORT%", by="07:00",
         t="t1a_snapshots", c="report_date", how="raw mail stored: read the PDF again with parser_t1a.py --pdf"),
    dict(name="Risk Range Signals", src="Hedgeye", kind="mail", cls="risk_range", by="08:15",
         t="hedgeye_risk_ranges", c="signal_date", how="raw mail stored: re-run the mail loop on it (parser_risk_range.py has no backfill flag)"),
    dict(name="Early Look", src="Hedgeye", kind="mail", subj="EARLY LOOK%", by="08:15",
         t="hedgeye_early_look", c="publish_date", how="py -m tools.fill_empty_tables"),
    dict(name="Crypto Quant", src="Hedgeye", kind="mail", cls="crypto_quant", by="09:00",
         t="hedgeye_crypto_quant", c="signal_date", any=True, how=_p("parser_crypto_quant")),
    dict(name="MOMO Tracker", src="Hedgeye", kind="mail", cls="momo", by="09:30",
         t="hedgeye_momo", c="signal_date", any=True, how=_p("parser_momo")),
    dict(name="Macro Show deck", src="Hedgeye", kind="mail", subj="THE MACRO SHOW:%Access Show%", by="09:00",
         t="tms_decks", c="show_date", how="raw mail stored: parser_tms_deck.py --link, then --json"),
    dict(name="The Call (replay + analyst calls)", src="Hedgeye", kind="mail", subj="The Call @ Hedgeye | Replay%", by="10:00",
         t="v_clean_hedgeye_the_call", c="signal_date", any=True, how=_p("parser_the_call")),
    dict(name="Macro Show summary notes", src="Hedgeye", kind="mail", subj="THE MACRO SHOW: Summary Notes%", by="11:30",
         t="hedgeye_macro_show_notes", c="publish_date", how="py -m tools.fill_empty_tables"),
    dict(name="Portfolio Solutions re-rank", src="Hedgeye", kind="mail", cls="portfolio_solutions", by="14:00",
         t="hedgeye_portfolio_solutions", c="snapshot_date", tol=0.7,  # 12/16: list shrank 20->18 as Keith sold equities (18/23 usual = PARTIAL false alarm)
         how=_p("parser_portfolio_solutions")),
    dict(name="Signal Strength lists", src="Hedgeye", kind="mail", cls="signal_strength", by="14:30",
         t="ss_roster_anchor", c="anchor_date", how=_p("parser_signal_strength")),
    dict(name="Real-Time Alerts", src="Hedgeye", kind="mail", cls="rta", per_mail=True,
         t="v_clean_hedgeye_rta", c="signal_date_et", how=_p("parser_rta")),
    dict(name="ETF Pro changes", src="Hedgeye", kind="mail", cls="etf_pro", subj="UPDATE:%", event=True,
         t="hedgeye_etf_pro_changes", c="signal_date", any=True, how=_p("parser_etf_pro")),
    dict(name="Research notes", src="Hedgeye", kind="mail", cls="research_note", event=True,
         t="v_clean_hedgeye_research_notes", c="signal_date", any=True, how=_p("parser_research_notes")),
    dict(name="Retail callouts", src="Hedgeye", kind="mail", cls="retail",
         t="v_clean_hedgeye_retail", c="signal_date", any=True, how=_p("parser_retail")),
    dict(name="HedgAI signals", src="Hedgeye", kind="mail", cls="hedgai",
         t="v_clean_hedgeye_hedgai", c="signal_date_et", any=True, how=_p("parser_hedgai")),
    dict(name="ETF Pro weekly ranges", src="Hedgeye", kind="week", t="hedgeye_etf_pro_ranges", c="week_of",
         bf="mail", how=_p("parser_etf_pro")),
    # ---- Hedgeye pages and digests
    dict(name="Research digest (reports read)", src="Hedgeye", kind="count", t="research_digest", c="signal_date", any=True,
         bf="yes", how="py -m tools.report_capture queue, then run, then ingest; then research_digest.py"),
    dict(name="Hedgeye product pages (PS, ETF Pro, Signal Strength positions)", src="Hedgeye", kind="count",
         t="hedgeye_dashboard_positions", c="as_of", tol=0.8, due=(0, "18:00"),
         bf=GONE, how="the page shows only its current state"),
    dict(name="Capital Allocation dashboard", src="Hedgeye", kind="count", t="hedgeye_cap_alloc_dashboard", c="as_of",
         due=(1, "10:00"), bf=GONE, how="the page shows only its current state"),
    dict(name="Quads dashboard header", src="Hedgeye", kind="count", t="hedgeye_quad", c="as_of", where="source = 'dashboard_view'",
         floor=1, bf=GONE, how="the page shows only its current read; restart the daily page read"),
    dict(name="The Call transcript", src="Hedgeye", kind="file", path="data/transcripts/the_call/{d}.txt",
         bf="yes", how="py -m tools.transcribe_audio_file (audio in the portal replay)"),
    dict(name="Macro Show transcript", src="Hedgeye", kind="file", path="data/transcripts/macro_show/{d}.txt",
         bf="yes", how="py -m tools.transcribe_audio_file (audio in the portal replay)"),
    # ---- MFR (Railway pulls these; 7:02 PM snapshot, 1:00 AM indicators, then correlations)
    dict(name="MFR snapshot (ranges, IV) names", src="MFR", kind="count", t="v_clean_mfr_snapshots", c="market_date", names="ticker",
         due=(0, "20:00"), bf="part", how="MFR returns only the latest range: back-fillable until the next session's read replaces it"),
    dict(name="MFR indicators (Trade/Trend/cloud) names", src="MFR", kind="count", t="mfr_indicators", c="bar_date", names="ticker",
         due=(1, "06:00"), bf="yes", how="py -m tools.mfr_indicators --group core --bars 5"),
    dict(name="MFR signals (track group) names", src="MFR", kind="count", t="mfr_indicators", c="bar_date", names="ticker",
         where="track_fetched_at IS NOT NULL", due=(1, "06:00"), bf="yes", how="py -m tools.mfr_indicators --group all --bars 5"),
    dict(name="MFR book correlations", src="MFR", kind="count", t="mfr_book_corr", c="as_of", tol=0.6,
         due=(1, "06:00"), bf="yes", how="py -m tools.mfr_correlations --bars 5"),
    dict(name="MFR sector + pair correlations", src="MFR", kind="count", t="mfr_pair_corr", c="as_of",
         due=(1, "06:00"), bf="yes", how="py -m tools.mfr_correlations --bars 5"),
    # ---- SpotGamma
    dict(name="SpotGamma index levels (Founder's Note)", src="SpotGamma", kind="count", t="sg_index_levels", c="note_date", names="sym",
         w="parsed_at", due=(0, "20:00"), bf="yes", how="py -m tools.sg_index_levels --from-reports --date {d}"),
    dict(name="SpotGamma index page numbers", src="SpotGamma", kind="count", t="sg_index_daily", c="trade_date",
         due=(1, "10:00"), bf=GONE, how="the page shows only the latest session"),
    dict(name="SpotGamma gamma tilt", src="SpotGamma", kind="count", t="sg_tilt", c="trade_date",
         due=(1, "10:00"), bf=GONE, how="the page shows only the latest session"),
    dict(name="SpotGamma Equity Hub CSV (all names)", src="SpotGamma", kind="count", t="v_clean_spotgamma_snapshots", c="market_date",
         where="capture_type = 'equityhub_csv'", names="ticker", w="fetched_at", due=(0, "20:00"),
         bf=GONE, how="the export is the current day only (the sg_tap raw 'equityhub_all' grab may hold that day)"),
    dict(name="SpotGamma notes (AM, PM, FlowPatrol, Opening Setup)", src="SpotGamma", kind="count", t="sg_reports", c="report_date",
         names="kind", where="kind <> 'Sunday Note'", w="captured_at", wmax=True, due=(0, "20:00"), floor=4,
         bf="yes", how="tools/sg_report_capture.js in the SpotGamma tab, then py -m tools.sg_reports --ingest"),
    dict(name="SpotGamma dashboard pages (daily run)", src="SpotGamma", kind="count", t="sg_page_captures", c="captured_at", tol=0.7,
         due=(0, "18:30"), bf=GONE, how="pages show only their current state"),
    dict(name="SpotGamma scanner rows", src="SpotGamma", kind="count", t="sg_scanner_rows", c="captured_date", any=True,
         due=(0, "18:30"), bf=GONE, how="pages show only their current state"),
    dict(name="SpotGamma vol dashboard, end-of-day names", src="SpotGamma", kind="count", t="sg_vol_daily", c="trade_date", names="sym",
         tol=0.8, due=(0, "18:30"), bf=GONE, how="not kept by SpotGamma per day"),
    dict(name="SpotGamma vol dashboard intraday (30 min)", src="SpotGamma", kind="slots", t="sg_vol_intraday", c="as_of",
         every=30, start="09:30", end="close", bf=GONE, how="intraday vol reads cannot be fetched later"),
    dict(name="SpotGamma tape reads (15 min)", src="SpotGamma", kind="slots", t="sg_tape_reads", c="read_at",
         every=15, start="09:30", end="close+15", bf=GONE, how="the tape page holds only the latest prints"),
    dict(name="SpotGamma tape prints", src="SpotGamma", kind="count", t="sg_tape_prints", c="ts", tol=0.7, intraday=True,
         due=(0, "16:45"), bf=GONE, how="the tape page holds only the latest prints"),
    dict(name="SpotGamma watcher TRACE/HIRO reads (10 min)", src="SpotGamma", kind="slots", t="sg_watch_reads", c="read_at",
         every=10, start="09:30", end="close", bf="files", how="py -m tools.sg_watch_load"),
    dict(name="SpotGamma watcher HIRO name reads (30 min)", src="SpotGamma", kind="slots", t="sg_watch_reads", c="read_at",
         where="alerts ILIKE '%%names%%'", every=30, start="09:45", end="close-15", bf=GONE,
         how="HIRO per name is live only (the raw listener files may hold the screener)"),
    dict(name="SpotGamma raw listener index (sg_tap, 30 min)", src="SpotGamma", kind="slots", t="sg_tap_index", c="captured_at",
         every=30, start="09:30", end="close", folder="data/sg_tap/{d}", bf="files", how="py -m tools.sg_tap --ingest-downloads"),
    # ---- FRED (a business day behind: credit ~9 AM, Treasuries ~3:15 PM for the prior day)
    dict(name="FRED credit spreads", src="FRED", kind="count", t="fred_observations", c="obs_date", names="series_id",
         where="series_id LIKE 'BAML%%'", due=(1, "10:00"), bf="yes", how="railway run py -m tools.fred_load --group credit"),
    dict(name="FRED Treasuries, breakevens, funding", src="FRED", kind="count", t="fred_observations", c="obs_date", names="series_id",
         where="(series_id LIKE 'DGS%%' OR series_id LIKE 'T10%%' OR series_id LIKE 'T5%%' OR series_id IN ('DFII10','DFF','SOFR','RRPONTSYD','VIXCLS'))",
         due=(1, "16:00"), bf="yes", how="railway run py -m tools.fred_load"),
    dict(name="FRED slow dailies (oil, natgas, broad dollar)", src="FRED", kind="count", t="fred_observations", c="obs_date", names="series_id",
         where="series_id IN ('DCOILWTICO','DHHNGSP','DTWEXBGS')", due=(6, "16:00"), floor=3,
         bf="yes", how="railway run py -m tools.fred_load"),
    # ---- TradingView, prices, book
    dict(name="TradingView levels names", src="TradingView", kind="count", t="tv_levels", c="bar_date", names="ticker",
         due=(1, "07:00"), bf="part", how="the chart keeps history: py -m tools.tv_levels --pairs, run tools/tv_levels.js, --ingest (ranges for a past bar: --range-pairs --bar {d})"),
    dict(name="Daily prices, symbols", src="prices", kind="count", t="prices_daily", c="bar_date", names="symbol", tol=0.97,
         w="loaded_at", due=(0, "20:00"), bf="yes", how="py -m tools.prices daily"),
    dict(name="5-minute bars, symbols", src="prices", kind="count", t="prices_intraday", c="bar_start", names="symbol", tol=0.95,
         where="bar_size = '5m'", w="loaded_at", due=(0, "20:00"), bf="60d", how="py -m tools.prices intraday"),
    dict(name="5-minute bars, SPY slots", src="prices", kind="slots", t="prices_intraday", c="bar_start",
         where="symbol = 'SPY' AND bar_size = '5m'", every=5, start="09:30", end="close", due=(0, "20:00"),
         bf="60d", how="py -m tools.prices intraday"),
    dict(name="Quote polls (watch list)", src="prices", kind="count", t="quote_snapshots", c="quote_at", tol=0.7, intraday=True,
         due=(0, "16:30"), bf=GONE, how="live polls only (the 5-minute bars cover the prices)"),
    dict(name="Book positions (Fidelity download)", src="Fidelity", kind="count", t="book_positions", c="snapshot_date", any=True, floor=1,
         due=(0, "09:30"), bf=GONE, how="Fidelity exports only today's positions (book_activity can rebuild them)"),
    # ---- own calculations that later studies read
    dict(name="Global macro morning read", src="own", kind="count", t="global_macro_morning", c="report_date",
         w="created_at", due=(0, "07:00"), bf=GONE, how="a morning read of live markets"),
    dict(name="Level lines (Trade/Trend/cloud)", src="own", kind="count", t="level_lines", c="bar_date",
         due=(1, "10:00"), bf="yes", how="py -m tools.level_lines --refresh"),
    dict(name="Volume picture", src="own", kind="count", t="volume_snapshots", c="snapshot_date", bf="yes", how="built from prices: re-run the volume job"),
    dict(name="Vol index regime", src="own", kind="count", t="vol_regime_daily", c="as_of", floor=7, bf="yes", how="py -m tools.vol_regime --backfill"),
    dict(name="CTA tracker", src="own", kind="count", t="sys_flow_cta", c="bar_date", due=(1, "09:00"), bf="yes", how="py -m tools.sys_flows"),
    dict(name="Vol-control tracker", src="own", kind="count", t="sys_flow_volcontrol", c="bar_date", due=(1, "09:00"), bf="yes", how="py -m tools.sys_flows"),
    dict(name="Managed-futures fund holdings", src="other", kind="count", t="sys_flow_fund_holdings", c="as_of", tol=0.8,
         due=(1, "12:00"), bf=GONE, how="the fund sites post only the latest holdings file"),
    dict(name="S&P realized vol", src="own", kind="count", t="spx_realized_vol", c="trade_date", due=(1, "10:00"), bf="yes", how="built from prices"),
    # ---- decision logs (data/stalk)
    dict(name="Conviction log outcomes", src="decisions", kind="log", fn="conviction",
         bf="yes", how="py -m tools.conviction_outcomes --commit"),
    dict(name="Options study exits", src="decisions", kind="log", fn="options",
         bf="part", how="fill exit_date, stock_exit and option_mid_exit by hand (the option quote on the exit day is gone)"),
    dict(name="Reflex study exits", src="decisions", kind="log", fn="reflex",
         bf="yes", how="fill exit_time and exit_px from the 5-minute S&P bars"),
]


# --------------------------------------------------------------------------------------------
# calendar helpers
# --------------------------------------------------------------------------------------------
def half_day(d: dt.date) -> bool:
    """NYSE 1:00 PM closes: the day after Thanksgiving and Christmas Eve."""
    if d == _nth_weekday(d.year, 11, 3, 4) + dt.timedelta(days=1):
        return True
    return (d.month, d.day) == (12, 24)


def close_dt(d: dt.date) -> dt.datetime:
    return dt.datetime.combine(d, dt.time(13 if half_day(d) else 16, 0), ET)


def sessions_before(d: dt.date, n: int) -> list[dt.date]:
    out, c = [], d
    for _ in range(n):
        c = previous_trading_day(c)
        out.append(c)
    return out


def session_after(d: dt.date, k: int) -> dt.date:
    c = d
    while k > 0:
        c += dt.timedelta(days=1)
        if is_trading_day(c):
            k -= 1
    return c


def _hm(s: str) -> dt.time:
    return dt.time(int(s[:2]), int(s[3:5]))


def due_dt(d: dt.date, due) -> dt.datetime:
    k, hm = due
    return dt.datetime.combine(session_after(d, k), _hm(hm), ET)


def _edge(d: dt.date, spec: str) -> dt.datetime:
    """'09:30', 'close', 'close+15', 'close-15' -> ET datetime on d."""
    if spec.startswith("close"):
        off = int(spec[5:] or 0)
        return close_dt(d) + dt.timedelta(minutes=off)
    return dt.datetime.combine(d, _hm(spec), ET)


def _fmt_late(minutes: float) -> str:
    if minutes < 90:
        return f"{minutes:.0f} min late"
    if minutes < 48 * 60:
        return f"{minutes / 60:.1f} h late"
    return f"{minutes / 1440:.1f} days late"


# --------------------------------------------------------------------------------------------
# database helpers
# --------------------------------------------------------------------------------------------
_DTYPE: dict = {}


def _day_expr(cur, table: str, col: str) -> str:
    """ET day of a column: timestamptz is converted, a date or a zone-less ET clock time is taken as is."""
    key = (table, col)
    if key not in _DTYPE:
        cur.execute("SELECT data_type FROM information_schema.columns WHERE table_name=%s AND column_name=%s", key)
        r = cur.fetchone()
        if not r:
            raise LookupError(f"{table}.{col} not found")
        _DTYPE[key] = r[0]
    return f"({col} AT TIME ZONE 'America/New_York')::date" if "with time zone" in _DTYPE[key] else f"{col}::date"


def _ts_expr(cur, table: str, col: str) -> str:
    _day_expr(cur, table, col)
    return f"({col} AT TIME ZONE 'America/New_York')" if "with time zone" in _DTYPE[(table, col)] else col


def _history(cur, f: dict, first: dt.date, last: dt.date) -> dict:
    """{ET day: (metric, first write, last write)} from first to last."""
    d = _day_expr(cur, f["t"], f["c"])
    agg = f"count(DISTINCT {f['names']})" if f.get("names") else "count(*)"
    w = f"min({f['w']}), max({f['w']})" if f.get("w") else "NULL, NULL"
    where = f" AND {f['where']}" if f.get("where") else ""
    cur.execute(f"SELECT {d} AS d, {agg}, {w} FROM {f['t']} "
                f"WHERE {f['c']} >= %s AND {f['c']} < %s{where} GROUP BY 1",
                (first - dt.timedelta(days=1), last + dt.timedelta(days=2)))
    return {r[0]: (r[1], r[2], r[3]) for r in cur.fetchall()}


def _usual(hist: dict, day: dt.date, key=lambda v: v[0]):
    """Median of the non-empty sessions among the LOOKBACK before day, and how many had data."""
    vals = [key(hist[s]) for s in sessions_before(day, LOOKBACK) if s in hist and key(hist[s])]
    return (statistics.median(vals) if vals else None), len(vals)


def _grade(stored, expected, tol: float, any_: bool) -> str:
    if not stored:
        return "MISSING"
    if any_ or not expected or stored >= tol * expected:
        return "FULL"
    return "PARTIAL"


def _row(f: dict, day: dt.date, status: str, stored="", expected="", unit="rows", missing="", late="", note="") -> dict:
    return {"date": day.isoformat(), "source": f["src"], "feed": f["name"], "status": status,
            "stored": stored, "expected": expected, "unit": unit, "missing": missing, "late": late,
            "backfill": "", "how": "", "note": note, "_f": f}


# --------------------------------------------------------------------------------------------
# checks, one per kind. Each returns one row per day.
# --------------------------------------------------------------------------------------------
def check_count(cur, f: dict, days: list[dt.date], now: dt.datetime) -> list[dict]:
    hist = _history(cur, f, days[0] - dt.timedelta(days=HISTORY_DAYS), days[-1])
    tol, due = f.get("tol", 0.9), f.get("due", (0, "20:00"))
    unit = "names" if f.get("names") else "rows"
    out = []
    for day in days:
        stored, w_first, w_last = hist.get(day, (0, None, None))
        usual, hits = _usual(hist, day)
        if usual is not None and f.get("intraday") and half_day(day):
            usual = usual * 3.5 / 6.5
        expected = max(f.get("floor", 0), usual or 0) or None
        dd = due_dt(day, due)
        if expected is None and not stored:
            out.append(_row(f, day, "N/A", 0, "", unit, note="no history in the last 20 sessions"))
            continue
        if not stored and not f.get("floor") and hits < LOOKBACK / 2:
            out.append(_row(f, day, "N/A", 0, f"{expected:g}", unit, note=f"irregular: data on {hits} of the last {LOOKBACK} sessions"))
            continue
        status = _grade(stored, expected, tol, f.get("any", False))
        late = ""
        wt = w_last if f.get("wmax") else w_first
        if stored and wt is not None:
            mins = (wt.astimezone(ET) - dd).total_seconds() / 60
            if mins > LATE_GRACE_H * 60:
                late = f"landed {wt.astimezone(ET):%m/%d %H:%M}, {_fmt_late(mins)} (due {dd:%m/%d %H:%M})"
        missing = ""
        if status != "FULL":
            if now < dd:
                status = "PENDING"
                missing = f"due {dd:%a %m/%d %H:%M} ET"
            else:
                missing = f"{(expected or 0) - stored:g} {unit} short" if stored else f"no {unit} for the day"
        exp_txt = "1+" if f.get("any") and not f.get("floor") else f"{expected:g}"
        out.append(_row(f, day, status, stored, exp_txt, unit, missing, late))
    return out


def _mail_history(cur, f: dict, first: dt.date, last: dt.date) -> dict:
    cond, args = [], [first - dt.timedelta(days=1), last + dt.timedelta(days=2)]
    if f.get("cls"):
        cond.append("classified_as = %s")
        args.append(f["cls"])
    if f.get("subj"):
        cond.append(r"regexp_replace(subject, '\s+', ' ', 'g') ILIKE %s")
        args.append(f["subj"])
    cur.execute("SELECT (received_at AT TIME ZONE 'America/New_York')::date, count(*), "
                "min((received_at AT TIME ZONE 'America/New_York')::time) "
                f"FROM {MAILS} WHERE received_at >= %s AND received_at < %s AND " + " AND ".join(cond) + " GROUP BY 1", args)
    return {r[0]: (r[1], r[2]) for r in cur.fetchall()}


def check_mail(cur, f: dict, days: list[dt.date], now: dt.datetime) -> list[dict]:
    first = days[0] - dt.timedelta(days=HISTORY_DAYS)
    mails = _mail_history(cur, f, first, days[-1])
    hist = _history(cur, f, first, days[-1])
    unit = "names" if f.get("names") else "rows"
    out = []
    for day in days:
        n_mail, t_mail = mails.get(day, (0, None))
        stored = hist.get(day, (0,))[0]
        usual, _ = _usual(hist, day)
        back = sessions_before(day, LOOKBACK)
        mail_hits = sum(1 for s in back if s in mails)
        times = sorted(mails[s][1] for s in back if s in mails)
        usual_t = times[len(times) // 2] if times else None
        daily = not f.get("event") and not f.get("per_mail") and mail_hits >= 0.7 * LOOKBACK
        if f.get("per_mail"):
            expected, exp_txt = n_mail, f"{n_mail}"
        elif f.get("any"):
            expected, exp_txt = 1, "1+"
        else:
            expected, exp_txt = usual or 1, f"{usual or 1:g}"
        note = f"mail {t_mail:%H:%M}" if t_mail else "no mail in hedgeye_emails_raw"
        if usual_t and f.get("by"):
            note += f" (usual {usual_t:%H:%M}, by {f['by']})"
        if not n_mail and not stored and not daily:
            why = "no alert sent" if f.get("per_mail") else f"not a daily mail (arrived on {mail_hits} of the last {LOOKBACK} sessions)"
            out.append(_row(f, day, "N/A", 0, "", unit, note=why))
            continue
        status = _grade(stored, expected, f.get("tol", 0.9), f.get("any", False)) if expected else "FULL"
        late, missing = "", ""
        if f.get("by"):
            by = dt.datetime.combine(day, _hm(f["by"]), ET)
            if t_mail:
                mins = (dt.datetime.combine(day, t_mail, ET) - by).total_seconds() / 60
                if mins > LATE_GRACE_MIN:
                    late = f"mail arrived {t_mail:%H:%M}, {_fmt_late(mins)} (by {f['by']})"
            elif now < by and status != "FULL":
                status, missing = "PENDING", f"due {f['by']} ET"
        if status in ("PARTIAL", "MISSING"):
            if not n_mail:
                missing = "the mail never arrived in hedgeye_emails_raw" + ("" if stored else f"; no {unit} in {f['t']}")
            elif not stored:
                missing = f"mail arrived {t_mail:%H:%M} but {f['t']} has no {unit} for the day"
            else:
                missing = f"{expected - stored:g} {unit} short in {f['t']}"
        r = _row(f, day, status, stored, exp_txt, unit, missing, late, note)
        r["_mail"] = bool(n_mail)
        out.append(r)
    return out


def _ranges(bins: list[dt.datetime], empty: list[int], every: int, reads: list[dt.datetime]) -> str:
    """Empty slot indexes -> 'missing 11:10-11:50 (no read 11:02 to 11:58)': the slots, then the real reads around them."""
    parts, i = [], 0
    while i < len(empty):
        j = i
        while j + 1 < len(empty) and empty[j + 1] == empty[j] + 1:
            j += 1
        a, b = bins[empty[i]], bins[empty[j]] + dt.timedelta(minutes=every)
        before = [m for m in reads if m < a]
        after = [m for m in reads if m >= b]
        around = (f" (no read {before[-1]:%H:%M}" if before else " (no read from the start") + (f" to {after[0]:%H:%M})" if after else " to the end)")
        parts.append(f"{a:%H:%M}-{b:%H:%M}" + (around if every >= 10 else ""))
        i = j + 1
    return "missing " + ", ".join(parts) if parts else ""


def check_slots(cur, f: dict, days: list[dt.date], now: dt.datetime) -> list[dict]:
    ts = _ts_expr(cur, f["t"], f["c"])
    where = f" AND {f['where']}" if f.get("where") else ""
    every = f["every"]
    slack = dt.timedelta(minutes=min(every * 0.3, 3))      # a read a little early or late still fills its slot
    out = []
    for day in days:
        cur.execute(f"SELECT date_trunc('minute', {ts}) m, count(*) FROM {f['t']} "
                    f"WHERE {ts} >= %s AND {ts} < %s{where} GROUP BY 1 ORDER BY 1",
                    (dt.datetime.combine(day, dt.time(0)), dt.datetime.combine(day + dt.timedelta(days=1), dt.time(0))))
        reads = [(r[0].replace(tzinfo=ET), r[1]) for r in cur.fetchall()]
        start, end = _edge(day, f["start"]), _edge(day, f["end"])
        bins, t = [], start
        while t < end:
            bins.append(t)
            t += dt.timedelta(minutes=every)
        empty = [i for i, b in enumerate(bins)
                 if not any(b - slack <= m < b + dt.timedelta(minutes=every) + slack for m, _ in reads)]
        have = len(bins) - len(empty)
        total = sum(n for _, n in reads)
        dd = due_dt(day, f["due"]) if f.get("due") else end + dt.timedelta(minutes=45)
        status = "FULL" if not empty else ("MISSING" if have == 0 else "PARTIAL")
        missing = _ranges(bins, empty, every, [m for m, _ in reads if start - slack <= m])
        if status != "FULL" and now < dd:
            status, missing = "PENDING", f"due {dd:%a %m/%d %H:%M} ET"
        note = f"{total} rows in the day"
        if f.get("folder"):
            p = ROOT / f["folder"].format(d=day.isoformat())
            if p.is_dir():
                files = [x for x in p.iterdir() if x.is_file()]
                note += f"; raw folder {len(files)} files, {sum(x.stat().st_size for x in files) / 1e9:.1f} GB"
            else:
                note += "; no raw folder on disk"
        out.append(_row(f, day, status, have, len(bins), "slots", missing, "", note))
    return out


def check_week(cur, f: dict, days: list[dt.date], now: dt.datetime) -> list[dict]:
    """Weekly table keyed on the Monday of the week: checked on the week's first session."""
    cur.execute(f"SELECT {f['c']}, count(*) FROM {f['t']} WHERE {f['c']} >= %s GROUP BY 1",
                (days[0] - dt.timedelta(days=70),))
    weeks = {r[0]: r[1] for r in cur.fetchall()}
    out = []
    for day in days:
        monday = day - dt.timedelta(days=day.weekday())
        if previous_trading_day(day) >= monday:
            out.append(_row(f, day, "N/A", note=f"weekly: checked on the first session of the week ({monday:%m/%d})"))
            continue
        prior = [weeks[w] for w in sorted(weeks) if w < monday][-6:]
        expected = statistics.median(prior) if prior else None
        stored = weeks.get(monday, 0)
        status = _grade(stored, expected, f.get("tol", 0.8), False)
        missing = "" if status == "FULL" else (f"no rows for the week of {monday:%m/%d}" if not stored
                                               else f"{expected - stored:g} rows short for the week of {monday:%m/%d}")
        r = _row(f, day, status, stored, f"{expected:g}" if expected else "", "rows", missing)
        cur.execute(f"SELECT count(*) FROM {MAILS} WHERE subject ILIKE %s AND received_at >= %s AND received_at < %s",
                    ("%ETF Pro%Weekly%", monday - dt.timedelta(days=2), monday + dt.timedelta(days=2)))
        r["_mail"] = cur.fetchone()[0] > 0
        out.append(r)
    return out


def check_file(cur, f: dict, days: list[dt.date], now: dt.datetime) -> list[dict]:
    out = []
    for day in days:
        p = ROOT / f["path"].format(d=day.isoformat())
        ok = p.exists() and p.stat().st_size > 2000
        dd = dt.datetime.combine(day, dt.time(11, 45), ET)
        status = "FULL" if ok else ("PENDING" if now < dd else "MISSING")
        late = ""
        if ok:
            mt = dt.datetime.fromtimestamp(p.stat().st_mtime, ET)
            if (mt - dd).total_seconds() > 3600:
                late = f"file written {mt:%m/%d %H:%M}, {_fmt_late((mt - dd).total_seconds() / 60)} (due {dd:%H:%M})"
        out.append(_row(f, day, status, int(ok), 1, "file", "" if ok else f"no {p.name} in {p.parent.name}", late))
    return out


def _read_csv(name: str) -> list[dict]:
    p = STALK / name
    if not p.exists():
        return []
    with open(p, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


NOT_SCORED = ("superseded", "cancel", "withdrawn", "not_triggered", "not triggered", "never")


def check_log(cur, f: dict, days: list[dt.date], now: dt.datetime) -> list[dict]:
    today = now.date()
    out = []
    for day in days:
        d = day.isoformat()
        age = sessions_since(day, today if now.hour >= 18 else today - dt.timedelta(days=1))   # closes that are in
        if f["fn"] == "conviction":
            rows = [r for r in _read_csv("conviction_log.csv") if r.get("date") == d
                    and not any(w in (r.get("outcome", "") + " " + r.get("taken", "")).lower() for w in NOT_SCORED)]
            owed = [r for r in rows if any(age >= n and not (r.get(c) or "").strip()
                                           for n, c in ((1, "ret_1d"), (5, "ret_5d"), (20, "ret_20d")))]
            no_out = sum(1 for r in rows if not (r.get("outcome") or "").strip())
            if not rows:
                out.append(_row(f, day, "N/A", 0, "", "calls", note="no scoreable calls logged that day"))
                continue
            wins = [n for n in (1, 5, 20) if age >= n]
            status = "FULL" if not owed else "PARTIAL"
            miss = (f"{len(owed)} calls missing a return that is due ({', '.join(f'{n}d' for n in wins)} closes are in)"
                    if owed else "")
            out.append(_row(f, day, status, len(rows) - len(owed), len(rows), "calls", miss,
                            note=f"{no_out} of {len(rows)} with no 3% outcome yet (open calls are normal; the returns are the test)"))
        elif f["fn"] == "options":
            allr = _read_csv("options_study.csv")
            rows = [r for r in allr if r.get("date") == d]
            if not rows:
                last = max((r.get("date", "") for r in allr), default="none")
                out.append(_row(f, day, "N/A", 0, "", "rows", note=f"no study rows that day (last row {last}: the study is stalled)"))
                continue
            done = [r for r in rows if (r.get("exit_date") or "").strip()]
            due = age >= 5      # an exit is owed once the 5-session look is in
            status = "FULL" if len(done) == len(rows) else ("PARTIAL" if due else "PENDING")
            miss = "" if status == "FULL" else (f"{len(rows) - len(done)} rows with no exit after {age} sessions"
                                                if due else "exit due after 5 sessions")
            out.append(_row(f, day, status, len(done), len(rows), "rows", miss))
        else:
            rows = [r for r in _read_csv("reflex_study.csv") if r.get("date") == d]
            if not rows:
                out.append(_row(f, day, "N/A", 0, "", "rows", note="no reflex setups logged that day"))
                continue
            # 12/14: only real paper trades need an exit. "ARMED, no entry yet" plan lines and the H12 drift line never
            # opened a position. A PAPER BUY/SELL logged without its entry still counts, so it shows as a hole.
            rows = [r for r in rows if (r.get("entry") or "").strip()
                    or (r.get("paper_action") or "").strip().upper().startswith("PAPER")]
            if not rows:
                out.append(_row(f, day, "N/A", 0, "", "rows", note="setups logged, none became a paper trade"))
                continue
            done = [r for r in rows if (r.get("exit_time") or "").strip() and (r.get("exit_px") or "").strip()]
            over = now >= close_dt(day) + dt.timedelta(minutes=30)
            status = "FULL" if len(done) == len(rows) else ("PARTIAL" if over else "PENDING")
            miss = "" if status == "FULL" else (f"{len(rows) - len(done)} setups with no exit time or price "
                                                f"({', '.join(r.get('time', '?') for r in rows if r not in done)})")
            out.append(_row(f, day, status, len(done), len(rows), "rows", miss))
    return out


CHECKS = {"count": check_count, "mail": check_mail, "slots": check_slots, "week": check_week,
          "file": check_file, "log": check_log}


# --------------------------------------------------------------------------------------------
# back-fill verdict, output
# --------------------------------------------------------------------------------------------
def _backfill(r: dict, now: dt.datetime) -> None:
    f = r["_f"]
    if r["status"] not in ("PARTIAL", "MISSING"):
        return
    how = f.get("how", "").format(d=r["date"])
    bf = f.get("bf", "mail" if f["kind"] == "mail" else GONE)
    day = dt.date.fromisoformat(r["date"])
    if bf == "mail":
        if r.get("_mail"):
            r["backfill"], r["how"] = "yes", how
        else:
            r["backfill"], r["how"] = "check", ("no raw mail in hedgeye_emails_raw: look in the inbox and on the portal; "
                                                "if Hedgeye sent none that day it is not a hole")
    elif bf == "60d":
        left = 60 - (now.date() - day).days
        r["backfill"] = "yes" if left > 0 else "no"
        r["how"] = f"{how} (Yahoo keeps 5-minute bars about 60 days: {max(left, 0)} days left)"
    elif bf == "files":
        r["backfill"], r["how"] = "part", f"only what is already in the day's files on disk: {how}; reads never taken are gone"
    elif bf == "part":
        r["backfill"], r["how"] = "part", how
    else:
        r["backfill"], r["how"] = bf, how


def run(days: list[dt.date], now: dt.datetime | None = None) -> list[dict]:
    import db_pg
    now = now or dt.datetime.now(ET)
    rows = []
    with db_pg.get_conn() as conn, conn.cursor() as cur:
        for f in FEEDS:
            try:
                got = CHECKS[f["kind"]](cur, f, days, now)
            except Exception as e:  # one broken feed must not stop the report
                conn.rollback()
                got = [_row(f, d, "MISSING", note=f"check failed: {str(e)[:90]}", missing="could not be checked") for d in days]
            for r in got:
                _backfill(r, now)
            rows.extend(got)
    order = {f["name"]: i for i, f in enumerate(FEEDS)}
    rows.sort(key=lambda r: (r["date"], order[r["feed"]]))
    return rows


COLS = ["date", "source", "feed", "status", "stored", "expected", "unit", "missing", "late", "backfill", "how", "note"]
HOLE_COLS = ["date", "feed", "status", "what_missing", "backfillable", "found_at"]


def write_files(rows: list[dict], now: dt.datetime) -> tuple[list[pathlib.Path], int]:
    OUT.mkdir(parents=True, exist_ok=True)
    paths = []
    for day in sorted({r["date"] for r in rows}):
        p = OUT / f"completeness_{day}.csv"
        with open(p, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=COLS, extrasaction="ignore")
            w.writeheader()
            w.writerows(r for r in rows if r["date"] == day)
        paths.append(p)
    log = OUT / "holes_log.csv"
    seen = set()
    if log.exists():
        with open(log, encoding="utf-8", newline="") as fh:
            seen = {(r["date"], r["feed"], r["status"]) for r in csv.DictReader(fh)}
    new = []
    for r in rows:
        if r["status"] in ("PARTIAL", "MISSING"):
            item = (r["date"], r["feed"], r["status"], r["missing"] or r["note"], r["backfill"])
        elif r["status"] == "FULL" and r["late"]:
            item = (r["date"], r["feed"], "LATE", r["late"], "n/a")
        else:
            continue
        if item[:3] not in seen:
            seen.add(item[:3])
            new.append(dict(zip(HOLE_COLS, item + (now.strftime("%Y-%m-%d %H:%M ET"),))))
    if new:
        fresh = not log.exists()
        with open(log, "a", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=HOLE_COLS)
            if fresh:
                w.writeheader()
            w.writerows(new)
    return paths, len(new)


def line(r: dict) -> str:
    amount = f"{r['stored']}/{r['expected']} {r['unit']}" if r["expected"] != "" else (f"{r['stored']} {r['unit']}" if r["stored"] != "" else "")
    parts = [f"{r['status']:8}{r['source']:12}{r['feed'][:58]:59}{amount:20}"]
    extra = [x for x in (r["missing"], r["late"]) if x]
    if r["backfill"]:
        extra.append(f"back-fill: {r['backfill']}" + (f" ({r['how']})" if r["backfill"] != "yes" and r["how"] else ""))
    if r["status"] in ("N/A", "FULL") and not extra and r["note"] and r["status"] == "N/A":
        extra.append(r["note"])
    return parts[0] + (" | ".join(extra))


def summary(rows: list[dict], paths: list[pathlib.Path], n_new: int) -> list[str]:
    c = {s: sum(1 for r in rows if r["status"] == s) for s in ("FULL", "PARTIAL", "MISSING", "PENDING", "N/A")}
    late = [r for r in rows if r["status"] == "FULL" and r["late"]]
    holes = [r for r in rows if r["status"] in ("PARTIAL", "MISSING")]
    many = len({r["date"] for r in rows}) > 1

    def names(sel):
        by: dict = {}
        for r in sel:
            by.setdefault(r["feed"], []).append(r["date"][5:].replace("-", "/"))
        return "; ".join(k + (f" ({', '.join(v)})" if many else "") for k, v in by.items()) or "none"

    gone = [r for r in holes if r["backfill"] == "no"]
    chk = [r for r in holes if r["backfill"] == "check"]
    part = [r for r in holes if r["backfill"] == "part"]
    yes = [r for r in holes if r["backfill"] == "yes"]
    cmds: dict = {}
    for r in yes + part:
        cmds.setdefault(r["how"], []).append(r["feed"])
    return [
        f"1. {c['FULL']} FULL ({len(late)} of them late), {c['PARTIAL']} PARTIAL, {c['MISSING']} MISSING; "
        f"{c['PENDING']} not due yet, {c['N/A']} not expected.",
        f"2. Gone for good: {names(gone)}",
        f"3. Can be back-filled: {names(yes)}" + (f" | only in part: {names(part)}" if part else "")
        + (f" | to check, no mail stored: {names(chk)}" if chk else ""),
        "4. Commands: " + (" || ".join(f"{k}  [{', '.join(dict.fromkeys(v))}]" for k, v in cmds.items()) or "none needed"),
        f"5. Late but complete: {names(late)} | files: {', '.join(p.name for p in paths)}; {n_new} new line(s) in holes_log.csv",
    ]


def _cli() -> int:
    ap = argparse.ArgumentParser(description="Evening completeness report")
    ap.add_argument("--day", help="session date YYYY-MM-DD (default: today, or the last session)")
    ap.add_argument("--days", type=int, default=1, help="the last N sessions ending at --day")
    ap.add_argument("--holes", action="store_true", help="print only the lines that are not FULL or are late")
    ap.add_argument("--no-write", action="store_true", help="print only; write no files")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    import db_pg
    db_pg._load_dotenv_fallback()
    now = dt.datetime.now(ET)
    last = dt.date.fromisoformat(a.day) if a.day else now.date()
    if not is_trading_day(last):
        last = previous_trading_day(last)
    days = sorted([last] + sessions_before(last, max(a.days, 1) - 1))
    rows = run(days, now)
    for day in days:
        print(f"\n== Completeness {day:%a %m/%d/%Y}" + (" (1:00 PM close)" if half_day(day) else "")
              + f"  (run {now:%m/%d %H:%M} ET; usual = median of the {LOOKBACK} sessions before)")
        for r in rows:
            if r["date"] == day.isoformat() and (not a.holes or r["status"] in ("PARTIAL", "MISSING") or r["late"]):
                print(line(r))
    paths, n_new = ([], 0) if a.no_write else write_files(rows, now)
    print(f"\n== Summary, {days[0]:%m/%d}" + (f" to {days[-1]:%m/%d}" if len(days) > 1 else "") + f": {len(FEEDS)} feeds")
    for s in summary(rows, paths, n_new):
        print(s)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
