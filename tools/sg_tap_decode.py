"""Decode the two SpotGamma feeds that tools/sg_tap.js keeps whole but packed (data clean-up, 11/28/2026).

Both arrive as MessagePack (binary JSON), kept base64 in data/sg_tap/<date>/sg_tap_*.jsonl.gz:

  /v2/latest_greeks?sym=X   the whole option chain of one name
        { expiry (ms since 1970) : { strike : [ call, put ] } }
        call / put = [ bid, ask, delta, gamma, theta, vega, implied vol, quote time (ms) ]
        -> sg_chain_quotes, one row per contract per distinct read; sg_chain_reads lists every read.

  /v1/iv_stats?sym=X        implied-vol history statistics (the page's "Statistical Mode" / z-score inputs)
        { look-back days (30 / 60 / 90) : { time to expiry (ms) : { option delta : [9 numbers] } } }
        9 numbers = min, max, 10th, 25th, 75th, 90th percentile, average, median, standard deviation.
        Checked against the skew page's own percentiles (sg_vol_skew, NVDA 11/24, look-back 90): min, max,
        p10, p25, p75, p90 and median match; "average" and "standard deviation" are read from their size
        and are not shown on the page.
        -> sg_iv_stats, one row per cell per distinct read; sg_iv_stats_reads lists every read.

The page asks for the same answer several times within seconds, and a quiet name sends identical bytes
again later. Every read is listed in the *_reads table; the rows are stored once, under the first read that
carried those bytes (data_at). Nothing is overwritten, and a raw file is never changed.

Not a daily job (Kris 11/30): the chain is about 0.5 GB a day in the database, so the raw files are the
record and a day is loaded only when a study needs it (--day).

    py -m tools.sg_tap_decode                 # read-only: what the kept files hold
    py -m tools.sg_tap_decode --commit        # load the tables (files already loaded are skipped)
    py -m tools.sg_tap_decode --day 2026-11-27 [--commit]
    py -m tools.sg_tap_decode --check SPX     # latest chain read of one name, near-the-money rows

Tables: migration 154. Needs the msgpack package (py -m pip install msgpack).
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
import sys
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

import msgpack

RAW_DIR = os.path.join("data", "sg_tap")
ET = ZoneInfo("America/New_York")
GREEKS, STATS = "/v2/latest_greeks", "/v1/iv_stats"
UTC = dt.timezone.utc


def _ms(x):
    """Milliseconds since 1970 -> UTC ISO text, or '' when it is not a usable time."""
    try:
        return dt.datetime.fromtimestamp(float(x) / 1000, UTC).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _num(x):
    if x is None or isinstance(x, bool):
        return ""
    try:
        f = float(x)
    except (TypeError, ValueError):
        return ""
    return "" if f != f or f in (float("inf"), float("-inf")) else repr(f)


def _real(x):
    """For the 4-byte columns: a value too small to hold is 0, one too large is left empty."""
    v = _num(x)
    if v == "":
        return v
    f = abs(float(v))
    return "0" if f < 1e-37 else "" if f > 3e38 else v


def answers(path, skipped=None):
    """(line, record) for the two packed feeds in one raw file. Answers with an error status or an empty
    body hold nothing to decode: they are counted in `skipped` and left out."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for i, line in enumerate(f):
            head = line[:400]
            if GREEKS not in head and STATS not in head:
                continue
            r = json.loads(line)
            if r.get("path") not in (GREEKS, STATS):
                continue
            if str(r.get("status")) != "200" or not r.get("body"):
                if skipped is not None:
                    skipped["error status" if str(r.get("status")) != "200" else "empty answers"] += 1
                continue
            yield i, r


def _sym(q: str) -> str:
    for part in (q or "").split("&"):
        if part.startswith("sym="):
            return part[4:]
    return ""


def chain_rows(sym, t, o):
    """Rows for sg_chain_quotes from one decoded chain. Returns (rows, expiries)."""
    rows = []
    for ex, strikes in o.items():
        ex_iso = _ms(ex)
        if not ex_iso or not isinstance(strikes, dict):
            continue
        day = dt.datetime.fromtimestamp(float(ex) / 1000, UTC).astimezone(ET).date().isoformat()
        for k, pair in strikes.items():
            if not isinstance(pair, (list, tuple)):
                continue
            for cp, s in zip("CP", pair):
                if not s or len(s) < 8:
                    continue
                rows.append((sym, t, day, repr(float(k)), cp, _num(s[0]), _num(s[1]), _real(s[2]), _real(s[3]),
                             _real(s[4]), _real(s[5]), _real(s[6]), _ms(s[7]), ex_iso))
    return rows, len(o)


def stats_rows(sym, t, o):
    rows = []
    for lb, tenors in o.items():
        if not isinstance(tenors, dict):
            continue
        for ten, deltas in tenors.items():
            if not isinstance(deltas, dict):
                continue
            for dk, v in deltas.items():
                if not v or len(v) < 9:
                    continue
                rows.append((sym, t, int(lb), int(ten), repr(round(float(ten) / 86400000, 4)), repr(float(dk)),
                             *[_real(x) for x in v[:9]]))
    return rows


def _copy(cur, table, cols, rows):
    """Bulk insert through a temp table; rows already there are left alone."""
    if not rows:
        return 0
    buf = io.StringIO()
    for r in rows:
        buf.write("\t".join("\\N" if x == "" else str(x) for x in r) + "\n")
    buf.seek(0)
    cur.execute(f"CREATE TEMP TABLE _stage (LIKE {table} INCLUDING DEFAULTS)")
    cur.copy_from(buf, "_stage", columns=cols)
    cur.execute(f"INSERT INTO {table} ({', '.join(cols)}) SELECT {', '.join(cols)} FROM _stage ON CONFLICT DO NOTHING")
    n = cur.rowcount
    cur.execute("DROP TABLE _stage")
    return n


Q_COLS = ("sym", "captured_at", "expiry", "strike", "cp", "bid", "ask", "delta", "gamma", "theta", "vega", "iv",
          "quote_at", "expiry_at")
S_COLS = ("sym", "captured_at", "lookback_days", "tenor_ms", "tenor_days", "delta_key", "iv_min", "iv_max", "p10",
          "p25", "p75", "p90", "iv_mean", "iv_median", "iv_std")
R_COLS = ("sym", "captured_at", "data_at", "sha1", "expiries", "contracts", "file", "line")
SR_COLS = ("sym", "captured_at", "data_at", "sha1", "cells", "file", "line")


def run(day: str | None, commit: bool) -> str:
    files = sorted(glob.glob(os.path.join(RAW_DIR, day or "*", "sg_tap_*.jsonl.gz")))
    conn = cur = cm = None
    done, first_seen = set(), {GREEKS: {}, STATS: {}}
    if commit:
        import db_pg
        db_pg._load_dotenv_fallback()
        cm = db_pg.get_conn()
        conn = cm.__enter__()
        cur = conn.cursor()
        with open(os.path.join("migrations", "154_sg_chain_iv_stats.sql"), encoding="utf-8") as f:
            cur.execute(f.read())
        conn.commit()
        cur.execute("SELECT DISTINCT file FROM sg_chain_reads UNION SELECT DISTINCT file FROM sg_iv_stats_reads")
        done = {r[0] for r in cur.fetchall()}
        # bytes already stored: (sym, sha1) -> the read that holds the rows
        cur.execute("SELECT sym, sha1, min(data_at) FROM sg_chain_reads GROUP BY 1, 2")
        first_seen[GREEKS] = {(s, h): t.isoformat() for s, h, t in cur.fetchall()}
        cur.execute("SELECT sym, sha1, min(data_at) FROM sg_iv_stats_reads GROUP BY 1, 2")
        first_seen[STATS] = {(s, h): t.isoformat() for s, h, t in cur.fetchall()}

    tot = Counter()
    syms = {GREEKS: set(), STATS: set()}
    by_day = defaultdict(Counter)
    expiries, tmin, tmax, bad = set(), None, None, []
    try:
        for p in files:
            rel = p.replace("\\", "/")
            if rel in done:
                tot["files skipped (already loaded)"] += 1
                continue
            q_rows, s_rows, r_rows, sr_rows = [], [], [], []
            for i, r in answers(p, tot):
                sym, t, feed = _sym(r.get("q")), r["t"], r["path"]
                raw = base64.b64decode(r["body"]) if r.get("b64") else r["body"].encode("utf-8")
                sha = hashlib.sha1(raw).hexdigest()
                d = dt.datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(ET).date().isoformat()
                tmin, tmax = min(tmin or t, t), max(tmax or t, t)
                syms[feed].add(sym)
                name = "chain" if feed == GREEKS else "stats"
                tot[f"{name} reads"] += 1
                by_day[d][f"{name} reads"] += 1
                seen = first_seen[feed]
                if (sym, sha) in seen:
                    if feed == GREEKS:
                        r_rows.append((sym, t, seen[(sym, sha)], sha, "", "", rel, i))
                    else:
                        sr_rows.append((sym, t, seen[(sym, sha)], sha, "", rel, i))
                    continue
                try:
                    o = msgpack.unpackb(raw, raw=False, strict_map_key=False)
                    if not isinstance(o, dict):
                        raise ValueError(f"top level is {type(o).__name__}")
                except Exception as e:
                    bad.append(f"{os.path.basename(p)} line {i} {feed} {sym}: {type(e).__name__} {str(e)[:80]}")
                    continue
                seen[(sym, sha)] = t
                tot[f"{name} distinct"] += 1
                by_day[d][f"{name} distinct"] += 1
                if feed == GREEKS:
                    rows, n_exp = chain_rows(sym, t, o)
                    expiries.update(x[2] for x in rows)
                    q_rows += rows
                    r_rows.append((sym, t, t, sha, n_exp, len(rows), rel, i))
                    tot["chain rows"] += len(rows)
                    by_day[d]["chain rows"] += len(rows)
                else:
                    rows = stats_rows(sym, t, o)
                    s_rows += rows
                    sr_rows.append((sym, t, t, sha, len(rows), rel, i))
                    tot["stats rows"] += len(rows)
                    by_day[d]["stats rows"] += len(rows)
            tot["files read"] += 1
            if commit:
                _copy(cur, "sg_chain_quotes", Q_COLS, q_rows)
                _copy(cur, "sg_iv_stats", S_COLS, s_rows)
                _copy(cur, "sg_chain_reads", R_COLS, r_rows)
                _copy(cur, "sg_iv_stats_reads", SR_COLS, sr_rows)
                conn.commit()      # one raw file = one transaction; its reads rows mark it done
    finally:
        if cm is not None:
            cm.__exit__(None, None, None)

    L = [f"sg_tap_decode {'(loaded)' if commit else '(read-only; --commit to load)'}: {len(files)} raw files"
         + (f", day {day}" if day else "")]
    for k in ("files read", "files skipped (already loaded)", "chain reads", "chain distinct", "chain rows",
              "stats reads", "stats distinct", "stats rows", "empty answers", "error status"):
        if tot[k]:
            L.append(f"  {k:<32} {tot[k]:>12,}")
    L.append(f"  names: chain {len(syms[GREEKS])}, stats {len(syms[STATS])}; expiries {len(expiries)}"
             + (f" ({min(expiries)} to {max(expiries)})" if expiries else ""))
    if tmin:
        L.append(f"  reads from {tmin} to {tmax} (UTC)")
    for d in sorted(by_day):
        b = by_day[d]
        L.append(f"  {d}: chain {b['chain reads']:,} reads / {b['chain distinct']:,} distinct / {b['chain rows']:,} rows; "
                 f"stats {b['stats reads']:,} reads / {b['stats distinct']:,} distinct / {b['stats rows']:,} rows")
    if bad:
        L.append(f"  DID NOT DECODE: {len(bad)}")
        L += ["    " + b for b in bad[:20]]
    return "\n".join(L)


def check(sym: str) -> str:
    import db_pg
    db_pg._load_dotenv_fallback()
    with db_pg.get_conn() as c, c.cursor() as cur:
        cur.execute("SELECT max(captured_at) FROM sg_chain_quotes WHERE sym = %s", (sym,))
        t = cur.fetchone()[0]
        if not t:
            return f"{sym}: no chain rows"
        cur.execute("""SELECT expiry FROM sg_chain_quotes WHERE sym = %s AND captured_at = %s
                       AND expiry >= (%s AT TIME ZONE 'America/New_York')::date + 20
                       GROUP BY 1 ORDER BY 1 LIMIT 1""", (sym, t, t))
        ex = (cur.fetchone() or [None])[0]
        cur.execute("""SELECT strike, cp, bid, ask, delta, gamma, theta, vega, iv, quote_at FROM sg_chain_quotes
                       WHERE sym = %s AND captured_at = %s AND expiry = %s AND abs(delta) BETWEEN 0.4 AND 0.6
                       ORDER BY strike, cp""", (sym, t, ex))
        rows = cur.fetchall()
    L = [f"{sym} chain read {t.astimezone(ET):%m/%d %H:%M:%S} ET, expiry {ex}: contracts with delta 0.4 to 0.6",
         f"  {'strike':>9} cp {'bid':>9} {'ask':>9} {'delta':>7} {'gamma':>8} {'theta':>8} {'vega':>8} {'iv':>7}  quote (ET)"]
    for k, cp, b, a, d, g, th, v, iv, qa in rows:
        when = f"{qa.astimezone(ET):%m/%d %H:%M:%S}" if qa else ""
        L.append(f"  {float(k):>9.2f} {cp}  {b:>9.2f} {a:>9.2f} {d:>7.3f} {g:>8.5f} {th:>8.3f} {v:>8.3f} {iv:>7.4f}  {when}")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--day")
    ap.add_argument("--check")
    a = ap.parse_args()
    print(check(a.check) if a.check else run(a.day, a.commit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
