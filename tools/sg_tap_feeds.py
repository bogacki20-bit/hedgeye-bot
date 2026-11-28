"""Typed tables from the other SpotGamma feeds kept whole by tools/sg_tap.js (data clean-up, 11/28/2026).

tools/sg_tap_decode.py reads the two packed /ivol feeds (option chain, iv stats). This module reads the rest
of the list in docs/playbook/DATA_CLEANUP_WEEKEND.md step 3, from data/sg_tap/<date>/sg_tap_*.jsonl.gz:

  feed (path)                               format            table
  /state/hiro_screener (page state)         JSON list         sg_hiro_screener      whole screen per read
  /v4/latestHiro                            JSON              sg_hiro_flow          5-second flow, calls / puts
  /delta_signal (stream)                    JSON candles      sg_hiro_candles       [time, 0, high, low, close, n]
  /prices (stream)                          JSON candles      sg_stream_prices      [time, o, h, l, c, v]
  /v2/open_interest/intraday_gamma          Parquet (zstd)    sg_trace_heatmap      time x price level -> gamma
  /v2/open_interest/intraday_strike_bars    Parquet (zstd)    sg_trace_strike_bars  per strike, per market actor
  /v2/open_interest/intraday_stats          JSON (nested)     sg_trace_stats        look-back distributions
  /synth_oi/v1/chart_data                   JSON              sg_eh_strikes, sg_eh_curves
  /v1/rr                                    JSON list         sg_eh_rr              risk reversal history
  /v1/compass, /v1/compass_hist             JSON              sg_compass, sg_compass_hist
  /v1/earnings, /v1/free_earnings           JSON list         sg_earnings           implied move per report

Not built here: /v1/equityScanners (the 40-field scanner rows) already lands once a day in sg_scanner_rows;
this tool only counts how many different answers a day the tap holds for it.

How rows are kept: captured_at is the first read that showed a value. A later read with a DIFFERENT value
for the same key becomes a new row; a read that repeats a stored value adds nothing. Every read is listed
in sg_tap_feed_reads. Raw files are never changed.

    py -m tools.sg_tap_feeds                  # read-only: what the kept files hold, rows per table
    py -m tools.sg_tap_feeds --commit         # load (files already loaded are skipped)
    py -m tools.sg_tap_feeds --day 2026-11-27 [--commit]

Tables: migration 155. Needs pyarrow for the two Parquet feeds (py -m pip install pyarrow).
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import glob
import gzip
import hashlib
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

from tools.sg_tap_decode import _ms, _num

RAW_DIR = os.path.join("data", "sg_tap")
ET = ZoneInfo("America/New_York")
DECODER = "feeds_155"
PATH_RE = re.compile(r'"path":"([^"]*)"')
QKEYS = ("symbol", "sym", "syms", "date", "ts", "mkt_actor", "bar_type", "greek", "option_accumulation_type",
         "option_origin", "is_filtered", "time_gte", "time_lt", "candle_duration_ms", "limit", "all", "x",
         "lookback", "start", "end")
Q_RE = re.compile(r"(?:^|&)(" + "|".join(QKEYS) + r")=")

# table -> (columns, key columns, value columns compared to decide "same value"; None = plain snapshot)
T = {
    "sg_hiro_screener": (("sym", "captured_at", "company", "sector", "signal", "d1_low", "d1_cur", "d1_high", "d5_low",
                          "d5_high", "d30_low", "d30_high", "price", "last_close", "price_chg_pct"), None, None),
    "sg_hiro_flow": (("sym", "series", "point_at", "cp", "mid_signal", "gamma_signal", "vega_signal", "stock_price",
                      "captured_at"), 4, 4),
    "sg_hiro_candles": (("symbol", "acc_type", "origin", "filtered", "candle_ms", "candle_at", "o", "h", "l", "c", "n",
                         "captured_at"), 6, 5),
    "sg_stream_prices": (("symbol", "candle_ms", "candle_at", "o", "h", "l", "c", "v", "captured_at"), 3, 5),
    "sg_trace_heatmap": (("sym", "actor", "model_at", "proj_at", "spot", "gamma", "captured_at"), 5, 1),
    "sg_trace_strike_bars": (("sym", "bar_type", "model_at", "strike", "bd", "cust", "firm", "mm", "procust", "bd_0",
                              "cust_0", "firm_0", "mm_0", "procust_0", "captured_at"), 4, 10),
    "sg_trace_stats": (("sym", "stat_date", "metric", "lookback", "actor", "series", "stat", "value", "captured_at"), 7, 1),
    "sg_eh_strikes": (("sym", "captured_at", "strike", "asof_date", "oi_puts", "oi_calls", "oi_chg_puts", "oi_chg_calls",
                       "netpos_puts", "netpos_calls", "delta_all_puts", "delta_all_calls", "delta_monthly_puts",
                       "delta_monthly_calls", "delta_ne_puts", "delta_ne_calls", "gamma_all_puts", "gamma_all_calls",
                       "gamma_monthly_puts", "gamma_monthly_calls", "gamma_ne_puts", "gamma_ne_calls"), None, None),
    "sg_eh_curves": (("sym", "captured_at", "spot", "asof_date", "delta_all", "delta_monthly", "delta_ne", "gamma_all",
                      "gamma_monthly", "gamma_ne"), None, None),
    "sg_eh_rr": (("sym", "trade_date", "rr", "upx", "captured_at"), 2, 2),
    "sg_compass": (("sym", "x_param", "price", "rsi", "bollinger_band", "captured_at"), 2, 3),
    "sg_compass_hist": (("sym", "trade_date", "iv_rank", "skew_rank", "cws", "pws", "atm_iv30", "rv30", "captured_at"), 2, 6),
    "sg_earnings": (("sym", "earn_day", "earn_utc", "company", "period", "confirmed", "implied_move", "cv", "pv",
                     "activity_factor", "in_hiro", "source", "captured_at"), 2, 9),
}
READ_COLS = ("feed", "captured_at", "sym", "q", "sha1", "data_at", "n_rows", "file", "line")


def qparams(q: str) -> dict:
    """The page sends 'symbol=S&P 500&...' with a bare '&' inside the name, so split on known keys only."""
    out, hits = {}, list(Q_RE.finditer(q or ""))
    for i, m in enumerate(hits):
        end = hits[i + 1].start() if i + 1 < len(hits) else len(q)
        out.setdefault(m.group(1), q[m.end():end])
    return out


def _txt(x) -> str:
    if x is None:
        return ""
    return str(x).replace("\\", "/").replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()


def _day(x) -> str:
    s = str(x or "")[:10]
    return s if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else ""


def _iso(x) -> str:
    try:
        return x.isoformat()
    except AttributeError:
        return ""


def _g(lst, i):
    try:
        return _num(lst[i])
    except (IndexError, TypeError, KeyError):
        return ""


# ---- one decoder per feed: (t, params, body) -> {table: [row tuples in T[table] column order]} -------------

def d_screener(t, p, o):
    rows = []
    for x in o if isinstance(o, list) else []:
        d1, d5, d30 = x.get("1 day") or {}, x.get("5 day") or {}, x.get("30 day") or {}
        if not x.get("instrument"):
            continue
        rows.append((_txt(x["instrument"]), t, _txt(x.get("companyName")), _txt(x.get("sector")), _num(x.get("signal")),
                     _num(d1.get("low")), _num(d1.get("current")), _num(d1.get("high")), _num(d5.get("low")),
                     _num(d5.get("high")), _num(d30.get("low")), _num(d30.get("high")), _num(x.get("price")),
                     _num(x.get("lastClose")), _num(x.get("priceChange"))))
    return {"sg_hiro_screener": rows}


def d_latest_hiro(t, p, o):
    rows = []
    for sym, groups in (o or {}).items() if isinstance(o, dict) else []:
        for series, pts in (groups or {}).items() if isinstance(groups, dict) else []:
            for x in pts or []:
                at = _ms(x.get("utc_time"))
                if at:
                    rows.append((_txt(sym), _txt(series), at, _txt(x.get("option_type")), _num(x.get("mid_signal")),
                                 _num(x.get("gamma_signal")), _num(x.get("vega_signal")), _num(x.get("stock_price")), t))
    return {"sg_hiro_flow": rows}


def _candles(o):
    return o.get("candles") or [] if isinstance(o, dict) else []


def d_delta_signal(t, p, o):
    sym = _txt(o.get("symbol") if isinstance(o, dict) else "") or p.get("symbol", "")
    acc = _txt(o.get("option_accumulation_type") if isinstance(o, dict) else "") or p.get("option_accumulation_type", "")
    org = _txt(o.get("option_origin") if isinstance(o, dict) else "") or p.get("option_origin", "")
    flt = p.get("is_filtered", "")
    ms = int(p.get("candle_duration_ms") or 0)
    return {"sg_hiro_candles": [(sym, acc, org, flt, ms, _ms(c[0]), _g(c, 1), _g(c, 2), _g(c, 3), _g(c, 4), _g(c, 5), t)
                                for c in _candles(o) if c and _ms(c[0])]}


def d_prices(t, p, o):
    sym = _txt(o.get("symbol") if isinstance(o, dict) else "") or p.get("symbol", "")
    ms = int(p.get("candle_duration_ms") or 0)
    return {"sg_stream_prices": [(sym, ms, _ms(c[0]), _g(c, 1), _g(c, 2), _g(c, 3), _g(c, 4), _g(c, 5), t)
                                 for c in _candles(o) if c and _ms(c[0])]}


def _parquet(raw):
    import pyarrow.parquet as pq
    return pq.read_table(io.BytesIO(raw)).to_pydict()


def d_heatmap(t, p, raw):
    d = _parquet(raw)
    sym, actor = p.get("symbol", ""), p.get("mkt_actor", "")
    return {"sg_trace_heatmap": [(sym, actor, _iso(m), _iso(a), _num(s), _num(g), t)
                                 for a, s, m, g in zip(d["time"], d["spot"], d["timestamp"], d["gamma"])
                                 if _iso(m) and _iso(a) and _num(s) != ""]}


def d_strike_bars(t, p, raw):
    d = _parquet(raw)
    sym, bt = p.get("symbol", ""), p.get("bar_type", "")
    names = [f"{a}_{bt}{z}" for z in ("", "_0") for a in ("bd", "cust", "firm", "mm", "procust")]
    cols = [d.get(n) for n in names]
    rows = []
    for i, (k, m) in enumerate(zip(d["strike_price"], d["timestamp"])):
        if _iso(m) and _num(k) != "":
            rows.append((sym, bt, _iso(m), _num(k), *[_num(c[i]) if c else "" for c in cols], t))
    return {"sg_trace_strike_bars": rows}


def d_trace_stats(t, p, o):
    sym, day = p.get("sym") or p.get("symbol", ""), _day(p.get("date")) or t[:10]
    rows = []

    def leaf(metric, lb, actor, series, node):
        for k, v in node.items():
            if isinstance(v, dict):
                for pk, pv in v.items():
                    rows.append((sym, day, metric, lb, actor, series, f"p{pk}" if k == "percentiles" else f"{k}.{pk}", _num(pv), t))
            else:
                rows.append((sym, day, metric, lb, actor, series, _txt(k), _num(v), t))

    for metric, lbs in (o or {}).items() if isinstance(o, dict) else []:
        for lb, actors in (lbs or {}).items() if isinstance(lbs, dict) else []:
            for actor, sers in (actors or {}).items() if isinstance(actors, dict) else []:
                for series, node in (sers or {}).items() if isinstance(sers, dict) else []:
                    if isinstance(node, dict):
                        leaf(_txt(metric), _txt(lb), _txt(actor), _txt(series), node)
    return {"sg_trace_stats": rows}


def d_chart_data(t, p, o):
    if not isinstance(o, dict):
        return {}
    sym, asof = _txt(o.get("sym")) or p.get("sym", ""), _day(p.get("date"))
    bars, cur = o.get("bars") or {}, o.get("curves") or {}
    cust = bars.get("cust") or {}

    def side(node, s):
        return (node or {}).get(s) or []

    srows = []
    lists = [side(bars.get("oi"), "puts"), side(bars.get("oi"), "calls"),
             side(bars.get("oi_change"), "puts"), side(bars.get("oi_change"), "calls"),
             side(cust.get("net_positioning"), "puts"), side(cust.get("net_positioning"), "calls")]
    for greek in ("delta", "gamma"):
        for span in ("all", "monthly", "next_exp"):
            node = (cust.get(greek) or {}).get(span)
            lists += [side(node, "puts"), side(node, "calls")]
    for i, k in enumerate(bars.get("strikes") or []):
        if _num(k) != "":
            srows.append((sym, t, _num(k), asof, *[_g(x, i) for x in lists]))
    crows = []
    cc = cur.get("cust") or {}
    clists = [(cc.get(g) or {}).get(s) or [] for g in ("delta", "gamma") for s in ("all", "monthly", "next_exp")]
    for i, s in enumerate(cur.get("spot_prices") or []):
        if _num(s) != "":
            crows.append((sym, t, _num(s), asof, *[_g(x, i) for x in clists]))
    return {"sg_eh_strikes": srows, "sg_eh_curves": crows}


def d_rr(t, p, o):
    sym = p.get("sym", "")
    return {"sg_eh_rr": [(sym, _day(x.get("trade_date")), _num(x.get("rr")), _num(x.get("upx")), t)
                         for x in (o if isinstance(o, list) else []) if _day(x.get("trade_date"))]}


def d_compass(t, p, o):
    return {"sg_compass": [(_txt(x.get("sym")), p.get("x", ""), _num(x.get("price")), _num(x.get("rsi")),
                            _num(x.get("bollingerBand")), t)
                           for x in (o if isinstance(o, list) else []) if x.get("sym")]}


def d_compass_hist(t, p, o):
    rows = []
    for sym, lst in (o or {}).items() if isinstance(o, dict) else []:
        for x in lst or []:
            if _day(x.get("trade_date")):
                rows.append((_txt(sym), _day(x["trade_date"]), _num(x.get("iv_rank")), _num(x.get("skew_rank")),
                             _num(x.get("cws")), _num(x.get("pws")), _num(x.get("atm_iv30")), _num(x.get("rv30")), t))
    return {"sg_compass_hist": rows}


def _earn(source):
    def f(t, p, o):
        rows = []
        for x in o if isinstance(o, list) else []:
            if x.get("sym") and _day(x.get("day")):
                rows.append((_txt(x["sym"]), _day(x["day"]), _txt(x.get("utc")), _txt(x.get("company_name")),
                             _txt(x.get("period")), _txt(x.get("confirmed")), _num(x.get("implied_move")),
                             _num(x.get("cv")), _num(x.get("pv")), _num(x.get("activity_factor")),
                             _txt(x.get("inHiro")), source, t))
        return {"sg_earnings": rows}
    return f


FEEDS = {
    "/state/hiro_screener": ("hiro_screener", d_screener, "json"),
    "/v4/latestHiro": ("latest_hiro", d_latest_hiro, "json"),
    "/delta_signal": ("delta_signal", d_delta_signal, "json"),
    "/prices": ("stream_prices", d_prices, "json"),
    "/v2/open_interest/intraday_gamma": ("trace_heatmap", d_heatmap, "raw"),
    "/v2/open_interest/intraday_strike_bars": ("trace_strike_bars", d_strike_bars, "raw"),
    "/v2/open_interest/intraday_stats": ("trace_stats", d_trace_stats, "json"),
    "/synth_oi/v1/chart_data": ("eh_chart_data", d_chart_data, "json"),
    "/v1/rr": ("eh_rr", d_rr, "json"),
    "/v1/compass": ("compass", d_compass, "json"),
    "/v1/compass_hist": ("compass_hist", d_compass_hist, "json"),
    "/v1/earnings": ("earnings", _earn("earnings"), "json"),
    "/v1/free_earnings": ("free_earnings", _earn("free_earnings"), "json"),
    "/v1/equityScanners": ("equity_scanners", None, "count"),      # counted only: lands in sg_scanner_rows
}
# /prices is also a path on the main server (/v1/prices is different); only the stream host's is wanted
STREAM_ONLY = {"/prices", "/delta_signal"}


def records(path, tot):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for i, line in enumerate(f):
            m = PATH_RE.search(line[:8000])
            if not m or m.group(1) not in FEEDS:
                continue
            r = json.loads(line)
            if r.get("path") not in FEEDS:
                continue
            if r["path"] in STREAM_ONLY and "stream" not in (r.get("host") or ""):
                continue
            feed = FEEDS[r["path"]][0]
            if str(r.get("status")) != "200":
                tot[feed, "error status"] += 1
                continue
            if not r.get("body") or r["body"] in ("[]", "{}", "null"):
                tot[feed, "empty answers"] += 1
                continue
            yield i, r


def _dedupe(table, rows, store):
    """Keep one row per (key, value), the earliest read. `store`: (key, value) -> row."""
    cols, nk, nv = T[table]
    for r in rows:
        if nk is None:
            store[r[:3]] = r
            continue
        kv = r[:nk + nv]
        old = store.get(kv)
        if old is None or r[-1] < old[-1]:
            store[kv] = r


def _stage(cur, table, cols, rows, nk=3):
    """Empty cells go in as NULL, except in the key columns (text keys default to '')."""
    buf = io.StringIO()
    for r in rows:
        buf.write("\t".join("\\N" if x == "" and i >= nk else str(x) for i, x in enumerate(r)) + "\n")
    buf.seek(0)
    cur.execute(f"CREATE TEMP TABLE _stage (LIKE {table} INCLUDING DEFAULTS)")
    cur.copy_from(buf, "_stage", columns=cols)


def _insert(cur, table, rows):
    """Snapshot tables: plain insert. Versioned tables: only rows whose value is not already stored for the key."""
    if not rows:
        return 0
    cols, nk, nv = T[table]
    _stage(cur, table, cols, rows, nk or 3)
    c = ", ".join(cols)
    if nk is None:
        cur.execute(f"INSERT INTO {table} ({c}) SELECT {c} FROM _stage ON CONFLICT DO NOTHING")
    else:
        keys, vals = cols[:nk], cols[nk:nk + nv]
        same = " AND ".join([f"x.{k} = s.{k}" for k in keys] + [f"x.{v} IS NOT DISTINCT FROM s.{v}" for v in vals])
        cur.execute(f"INSERT INTO {table} ({c}) SELECT {c} FROM _stage s "
                    f"WHERE NOT EXISTS (SELECT 1 FROM {table} x WHERE {same}) ON CONFLICT DO NOTHING")
    n = cur.rowcount
    cur.execute("DROP TABLE _stage")
    return n


def run(day: str | None, commit: bool) -> str:
    files = sorted(glob.glob(os.path.join(RAW_DIR, day or "*", "sg_tap_*.jsonl.gz")))
    conn = cur = cm = None
    done, seen = set(), {}
    if commit:
        import db_pg
        db_pg._load_dotenv_fallback()
        cm = db_pg.get_conn()
        conn = cm.__enter__()
        cur = conn.cursor()
        with open(os.path.join("migrations", "155_sg_tap_feeds.sql"), encoding="utf-8") as f:
            cur.execute(f.read())
        conn.commit()
        cur.execute("SELECT file FROM sg_tap_decoded_files WHERE decoder = %s", (DECODER,))
        done = {r[0] for r in cur.fetchall()}
        cur.execute("SELECT feed, sym, sha1, min(data_at) FROM sg_tap_feed_reads GROUP BY 1, 2, 3")
        seen = {(f, s, h): t.isoformat() for f, s, h, t in cur.fetchall()}

    tot, by_day, bad = Counter(), defaultdict(Counter), []
    dry = {t: {} for t in T}                       # read-only: unique rows over the whole run
    names = defaultdict(set)
    scan_distinct = defaultdict(set)
    try:
        for p in files:
            rel = p.replace("\\", "/")
            if rel in done:
                tot["files skipped (already loaded)"] += 1
                continue
            per_file = {t: {} for t in T}
            reads = []
            for i, r in records(p, tot):
                feed, fn, kind = FEEDS[r["path"]]
                t, q = r["t"], r.get("q") or ""
                prm = qparams(q)
                sym = prm.get("symbol") or prm.get("sym") or ""
                raw = base64.b64decode(r["body"]) if r.get("b64") else r["body"].encode("utf-8")
                sha = hashlib.sha1(raw).hexdigest()
                d = dt.datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(ET).date().isoformat()
                tot[feed, "reads"] += 1
                by_day[d][feed] += 1
                if kind == "count":
                    scan_distinct[d].add(sha)
                    continue
                key = (feed, sym, sha)
                if key in seen:
                    reads.append((feed, t, sym, _txt(q)[:500], sha, seen[key], "", rel, i))
                    continue
                try:
                    out = fn(t, prm, raw if kind == "raw" else json.loads(raw))
                except Exception as e:
                    bad.append(f"{os.path.basename(p)} line {i} {feed} {sym}: {type(e).__name__} {str(e)[:90]}")
                    continue
                seen[key] = t
                tot[feed, "distinct answers"] += 1
                n = 0
                for table, rows in out.items():
                    n += len(rows)
                    tot[table, "rows decoded"] += len(rows)
                    _dedupe(table, rows, per_file[table] if commit else dry[table])
                    names[table].update(x[0] for x in rows)
                reads.append((feed, t, sym, _txt(q)[:500], sha, t, n, rel, i))
            tot["files read"] += 1
            if commit:
                for table, store in per_file.items():
                    tot[table, "rows stored"] += _insert(cur, table, list(store.values()))
                if reads:
                    buf = io.StringIO()
                    for x in reads:
                        buf.write("\t".join("\\N" if v == "" and k == 6 else str(v) for k, v in enumerate(x)) + "\n")
                    buf.seek(0)
                    cur.execute("CREATE TEMP TABLE _r (LIKE sg_tap_feed_reads INCLUDING DEFAULTS)")
                    cur.copy_from(buf, "_r", columns=READ_COLS)
                    cur.execute(f"INSERT INTO sg_tap_feed_reads ({', '.join(READ_COLS)}) SELECT {', '.join(READ_COLS)} "
                                "FROM _r ON CONFLICT DO NOTHING")
                    cur.execute("DROP TABLE _r")
                cur.execute("INSERT INTO sg_tap_decoded_files (file, decoder) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                            (rel, DECODER))
                conn.commit()          # one raw file = one transaction
    finally:
        if cm is not None:
            cm.__exit__(None, None, None)

    L = [f"sg_tap_feeds {'(loaded)' if commit else '(read-only; --commit to load)'}: {len(files)} raw files"
         + (f", day {day}" if day else ""),
         f"  files read {tot['files read']}, skipped (already loaded) {tot['files skipped (already loaded)']}", "",
         f"  {'feed':<20} {'reads':>7} {'distinct':>9} {'empty':>7} {'errors':>7}   reads by day"]
    for path, (feed, _, _) in FEEDS.items():
        days = "  ".join(f"{d[5:]}: {by_day[d][feed]}" for d in sorted(by_day) if by_day[d][feed])
        dist = len(set().union(*scan_distinct.values())) if feed == "equity_scanners" and scan_distinct else tot[feed, "distinct answers"]
        L.append(f"  {feed:<20} {tot[feed, 'reads']:>7,} {dist:>9,} {tot[feed, 'empty answers']:>7,} "
                 f"{tot[feed, 'error status']:>7,}   {days}")
    if scan_distinct:
        L.append("  equity_scanners is counted only (it lands in sg_scanner_rows once a day); different answers by day: "
                 + ", ".join(f"{d[5:]}: {len(s)}" for d, s in sorted(scan_distinct.items())))
    L += ["", f"  {'table':<22} {'rows decoded':>13} {'unique / stored':>16} {'names':>6}"]
    for table in T:
        kept = tot[table, "rows stored"] if commit else len(dry[table])
        L.append(f"  {table:<22} {tot[table, 'rows decoded']:>13,} {kept:>16,} {len(names[table]):>6}")
    if bad:
        L.append(f"  DID NOT DECODE: {len(bad)}")
        L += ["    " + b for b in bad[:20]]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--day")
    a = ap.parse_args()
    print(run(a.day, a.commit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
