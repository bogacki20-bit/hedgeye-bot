"""tools/sg_tape_full.py - load the whole SpotGamma tape above a premium floor (Kris 12/6/2026).

tools/sg_tape_full.js (run in the tape tab) saves Downloads/sg_tapefull_<YYYYMMDD>_<HHMM>.json: every trade of
$100K premium or more in a time window, as the tape's own feed returns it. This loads those files into
sg_tape_big (migration 159), deduped on SpotGamma's print id plus the leg (multi-leg trades share one id), then moves each file to data/sg_tape/full/<date>/.

    railway run py -m tools.sg_tape_full --ingest-downloads     # load every sg_tapefull_*.json in Downloads
    py -m tools.sg_tape_full --file <path>                       # load one file
    py -m tools.sg_tape_full --coverage [--day YYYY-MM-DD]       # premium stored vs the day's total, by read

Then: py -m tools.tape_tally --full [--day ...] [--commit]  (premium by expiry bucket, call/put and side).
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import shutil
import sys
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOWNLOADS = os.path.join(os.path.expanduser("~"), "Downloads")
RAW_DIR = os.path.join(ROOT, "data", "sg_tape", "full")
MIGRATION = os.path.join(ROOT, "migrations", "159_sg_tape_big.sql")
COLS = ("tns", "leg", "ts", "read_at", "trade_date", "sym", "aggressor", "side", "is_put", "strike", "expiry", "size",
        "premium", "spot", "price", "bid", "ask", "iv", "delta", "gamma", "vega", "day_vol", "prev_oi",
        "is_spread", "is_retail", "next_exp", "cond", "flags", "floor_usd")


def quote_side(price, bid, ask) -> str | None:
    """Pure: where the trade printed against the quote (aa above ask, a at ask, m between, b at bid, bb below)."""
    if price is None or bid is None or ask is None or ask <= 0 or bid > ask:
        return None
    if price > ask:
        return "aa"
    if price == ask and ask > bid:
        return "a"
    if price < bid:
        return "bb"
    if price == bid and ask > bid:
        return "b"
    return "m"


def slot(ts: dt.datetime) -> dt.datetime:
    """Pure: the trade time rounded up to the next quarter hour (the 15-minute read that would have held it)."""
    base = ts.replace(second=0, microsecond=0)
    if ts == base and ts.minute % 15 == 0:
        return base
    return base - dt.timedelta(minutes=base.minute % 15) + dt.timedelta(minutes=15)


def decode(r: list, floor) -> tuple:
    """Pure: one feed row (20 positional fields) -> a sg_tape_big row."""
    (sym, ts, delta, gamma, vega, spot, tns, expiry, strike, size, flags, cond, price, bid, ask, iv, _x16, vol, oi,
     premium) = r[:20]
    t = dt.datetime.fromtimestamp(ts / 1000, tz=dt.timezone.utc)
    f = int(flags or 0)
    agg = "buy" if f >> 3 & 1 else "sell" if f >> 4 & 1 else "n/a"
    leg = f"{expiry}|{strike}|{'P' if f & 1 else 'C'}|{price}|{size}"
    return (str(tns), leg, t, slot(t), t.astimezone(ET).date(), sym, agg, quote_side(price, bid, ask), bool(f & 1), strike,
            dt.datetime.fromtimestamp(expiry / 1000, tz=dt.timezone.utc) if expiry else None, size, premium, spot,
            price, bid, ask, iv, delta, gamma, vega, vol, oi, bool(f >> 8 & 1), bool(f >> 6 & 1), bool(f >> 5 & 1),
            cond or None, f, floor)


def load_file(cur, path: str) -> tuple[int, int]:
    with open(path, encoding="utf-8") as fh:
        j = json.load(fh)
    rows = [decode(r, j.get("floor")) for r in j.get("rows", []) if r and len(r) >= 20]
    rows = list({(r[0], r[1]): r for r in rows}.values())
    if not rows:
        return 0, 0
    from psycopg2.extras import execute_values
    cur.execute("SELECT count(*) FROM sg_tape_big")
    before = cur.fetchone()[0]
    execute_values(cur, f"INSERT INTO sg_tape_big ({', '.join(COLS)}) VALUES %s ON CONFLICT (tns, leg) DO NOTHING", rows,
                   page_size=2000)
    cur.execute("SELECT count(*) FROM sg_tape_big")
    return len(rows), cur.fetchone()[0] - before


def coverage(cur, day: dt.date | None) -> str:
    if day is None:
        cur.execute("SELECT max(trade_date) FROM sg_tape_big")
        day = cur.fetchone()[0]
    if day is None:
        return "sg_tape_big is empty"
    cur.execute("SELECT count(*), coalesce(sum(premium), 0), min(ts), max(ts), "
                "sum(premium) FILTER (WHERE aggressor = 'n/a') FROM sg_tape_big WHERE trade_date = %s", (day,))
    n, prem, t0, t1, unk = cur.fetchone()
    cur.execute("SELECT prem_put + prem_call FROM sg_tape_reads WHERE (read_at AT TIME ZONE 'America/New_York')::date"
                " = %s ORDER BY read_at DESC LIMIT 1", (day,))
    tot = cur.fetchone()
    line = f"{day}: {n:,} trades of $100K+, ${float(prem) / 1e9:.2f}B"
    if tot and tot[0]:
        line += f" = {float(prem) / float(tot[0]) * 100:.0f}% of the day's ${float(tot[0]) / 1e9:.1f}B"
    if n:
        line += (f"; {t0.astimezone(ET):%H:%M} to {t1.astimezone(ET):%H:%M} ET; "
                 f"no side label on {float(unk or 0) / float(prem) * 100:.1f}% of premium")
    cur.execute("SELECT read_at, count(*) FROM sg_tape_big WHERE trade_date = %s GROUP BY 1 ORDER BY 1", (day,))
    have = {r[0].astimezone(ET).strftime("%H:%M") for r in cur.fetchall()}
    want = [(dt.datetime(2000, 1, 1, 9, 45) + dt.timedelta(minutes=15 * i)).strftime("%H:%M") for i in range(26)]
    miss = [w for w in want if w not in have]
    return line + ("\n  quarter hours with no trades stored: " + ", ".join(miss) if miss else "\n  every quarter hour 9:45 to 16:00 has trades")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ingest-downloads", action="store_true")
    ap.add_argument("--file")
    ap.add_argument("--coverage", action="store_true")
    ap.add_argument("--day")
    a = ap.parse_args()
    sys.path.insert(0, ROOT)
    from db_pg import get_conn
    with get_conn() as conn, conn.cursor() as cur:
        with open(MIGRATION, encoding="utf-8") as fh:
            cur.execute(fh.read())
        files = [a.file] if a.file else sorted(glob.glob(os.path.join(DOWNLOADS, "sg_tapefull_*.json"))) \
            if a.ingest_downloads else []
        for path in files:
            n, new = load_file(cur, path)
            conn.commit()
            print(f"{os.path.basename(path)}: {n:,} trades in the file, {new:,} new")
            if a.ingest_downloads:
                day = os.path.basename(path).split("_")[2]      # sg_tapefull_<YYYYMMDD>_<HHMM>.json
                dest = os.path.join(RAW_DIR, day)
                os.makedirs(dest, exist_ok=True)
                shutil.move(path, os.path.join(dest, os.path.basename(path)))
        if a.ingest_downloads and not files:
            print("no sg_tapefull_*.json in Downloads")
        if a.coverage or files:
            print(coverage(cur, dt.date.fromisoformat(a.day) if a.day else None))
        conn.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
