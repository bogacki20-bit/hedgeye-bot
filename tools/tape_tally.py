"""tools/tape_tally.py - options flow by expiry and side, from the stored SpotGamma tape (Kris 12/4/2026).

  py -m tools.tape_tally                      latest session, print only
  py -m tools.tape_tally --day 2026-12-04     one session
  py -m tools.tape_tally --day 2026-12-04 --reads     also one line per read time and name
  py -m tools.tape_tally --day 2026-12-04 --commit    store in sg_tape_tally (migration 158)

For each 15-minute read and each underlying (plus ALL): premium by expiry bucket (0-1 / 2-30 / 31+ calendar
days from the trade date to expiry) x call or put x side (bought / sold / unknown), with the print count.

Side = SpotGamma's own aggressor label on each print (buy / sell / "n/a"). About 4 prints in 10 trade between
bid and ask; SpotGamma still labels those, so every cell also carries the part that printed AT the quote
(bought at the ask or above, sold at the bid or below). That part is the firm one.

COVERAGE LIMIT: sg_tape_prints holds only the ~500 latest prints the Flow Data grid shows at each read,
about 0.1% of the day's premium. This is a tally of a sample that leans to the seconds just before each
read. Each print is counted once, in the read that first showed it.

The "Largest Daily Trades" list (sg_tape_reads.lists.premium) has no side field. --largest shows the list
with the side wherever the same trade is also among the stored prints.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from collections import defaultdict
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
BUCKETS = ("0-1d", "2-30d", "31d+")
CPS = ("call", "put")
SIDES = ("bought", "sold", "unknown")
INDEX_NAMES = ("SPX", "SPY", "QQQ")
MIGRATION = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "migrations",
                         "158_sg_tape_tally.sql")


def bucket(trade_day: dt.date, expiry_day: dt.date) -> str:
    """Pure: calendar days from the trade date to the expiry date."""
    d = (expiry_day - trade_day).days
    return "0-1d" if d <= 1 else "2-30d" if d <= 30 else "31d+"


def side_of(aggressor: str | None) -> str:
    return {"buy": "bought", "sell": "sold"}.get((aggressor or "").lower(), "unknown")


def at_quote(side: str, quote_side: str | None) -> bool:
    """Pure: did the print trade at the quote on the side its label says?"""
    q = (quote_side or "").lower()
    return (side == "bought" and q in ("a", "aa")) or (side == "sold" and q in ("b", "bb"))


def tally(prints: list[dict]) -> dict:
    """Pure: {(read_at, underlying, bucket, cp, side): [premium, n, at_quote_premium, at_quote_n]}.
    Each print adds to its own underlying and to 'ALL'."""
    out: dict = defaultdict(lambda: [0.0, 0, 0.0, 0])
    for p in prints:
        if p["expiry"] is None or p["ts"] is None:
            continue
        b = bucket(p["ts"].astimezone(ET).date(), p["expiry"].astimezone(ET).date())
        cp = "put" if p["is_put"] else "call"
        s = side_of(p["aggressor"])
        prem = float(p["premium"] or 0)
        aq = at_quote(s, p["side"])
        for u in (p["sym"], "ALL"):
            c = out[(p["read_at"], u, b, cp, s)]
            c[0] += prem
            c[1] += 1
            if aq:
                c[2] += prem
                c[3] += 1
    return dict(out)


def _m(x: float) -> str:
    x = float(x or 0)
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(x) >= div:
            return f"${x / div:,.1f}{suf}"
    return f"${x:,.0f}"


def cells(t: dict, underlying: str, read_at=None) -> dict:
    """Pure: {(bucket, cp): {side: [premium, n, at_quote_premium, at_quote_n]}} for one name, one read or the session."""
    out: dict = defaultdict(lambda: {s: [0.0, 0, 0.0, 0] for s in SIDES})
    for (r, u, b, cp, s), v in t.items():
        if u == underlying and (read_at is None or r == read_at):
            c = out[(b, cp)][s]
            for i in range(4):
                c[i] += v[i]
    return out


def one_line(t: dict, underlying: str, read_at=None) -> str:
    """Pure: 'SPX | 0-1d calls: sold $1.2M vs bought $0.9M | ...' with the lopsided cells tagged."""
    c = cells(t, underlying, read_at)
    parts = []
    for b in BUCKETS:
        for cp in CPS:
            if (b, cp) not in c:
                continue
            bo, so = c[(b, cp)]["bought"][0], c[(b, cp)]["sold"][0]
            if bo + so <= 0:
                continue
            txt = (f"{b} {cp}s: sold {_m(so)} vs bought {_m(bo)}" if so >= bo
                   else f"{b} {cp}s: bought {_m(bo)} vs sold {_m(so)}")
            hi, lo = max(bo, so), min(bo, so)
            if hi >= 1.5 * lo and hi >= 250_000:
                txt += f" = {cp} {'selling' if so > bo else 'buying'}"
            parts.append(txt)
    n = sum(v[1] for (r, u, *_), v in t.items() if u == underlying and (read_at is None or r == read_at))
    return f"{underlying} ({n} prints) | " + (" | ".join(parts) if parts else "no prints")


def names_for(t: dict) -> list[str]:
    """Pure: SPX, SPY, QQQ and the five other names with the most premium in the session."""
    tot: dict = defaultdict(float)
    for (r, u, b, cp, s), v in t.items():
        tot[u] += v[0]
    rest = sorted((u for u in tot if u not in INDEX_NAMES and u != "ALL"), key=lambda u: -tot[u])[:5]
    return [u for u in INDEX_NAMES if u in tot] + rest


def unknown_share(t: dict, underlying: str = "ALL", read_at=None) -> tuple[float, float]:
    """Pure: (share of prints with no side label, share of prints that traded between bid and ask)."""
    n = unk = aq = 0
    for (r, u, b, cp, s), v in t.items():
        if u == underlying and (read_at is None or r == read_at):
            n += v[1]
            aq += v[3]
            if s == "unknown":
                unk += v[1]
    return (unk / n if n else 0.0, (n - aq) / n if n else 0.0)


# ---------- database ----------

PRINTS, TALLY = "sg_tape_prints", "sg_tape_tally"      # --full switches these to sg_tape_big / sg_tape_tally_full


def latest_day(cur) -> dt.date | None:
    cur.execute(f"SELECT max((read_at AT TIME ZONE 'America/New_York')::date) FROM {PRINTS}")
    return cur.fetchone()[0]


def load_prints(cur, day: dt.date) -> list[dict]:
    cur.execute(f"SELECT read_at, ts, sym, aggressor, side, is_put, expiry, premium FROM {PRINTS} "
                "WHERE (read_at AT TIME ZONE 'America/New_York')::date = %s", (day,))
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def load_reads(cur, day: dt.date) -> list[dict]:
    cur.execute("SELECT read_at, prem_put, prem_call, n_prints, lists FROM sg_tape_reads "
                "WHERE (read_at AT TIME ZONE 'America/New_York')::date = %s ORDER BY read_at", (day,))
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def commit(conn, cur, day: dt.date, t: dict) -> int:
    """Create the table if needed, then replace this day's rows only."""
    with open(MIGRATION, encoding="utf-8") as fh:
        cur.execute(fh.read())
    cur.execute(f"DELETE FROM {TALLY} WHERE trade_date = %s", (day,))
    rows = [(r, day, u, b, cp, s, v[0], v[1], v[2], v[3]) for (r, u, b, cp, s), v in sorted(t.items())]
    from psycopg2.extras import execute_values
    execute_values(
        cur,
        f"INSERT INTO {TALLY} (read_at, trade_date, underlying, bucket, cp, side, premium, n_prints, "
        "at_quote_premium, at_quote_prints) VALUES %s "
        "ON CONFLICT (read_at, underlying, bucket, cp, side) DO UPDATE SET premium = EXCLUDED.premium, "
        "n_prints = EXCLUDED.n_prints, at_quote_premium = EXCLUDED.at_quote_premium, "
        "at_quote_prints = EXCLUDED.at_quote_prints, trade_date = EXCLUDED.trade_date, loaded_at = now()", rows, page_size=1000)
    conn.commit()
    return len(rows)


def largest_with_side(reads: list[dict], prints_full: list[dict]) -> list[str]:
    """The last read's Largest Daily Trades, with the side where the same trade is among the stored prints."""
    if not reads:
        return []
    lists = reads[-1]["lists"] or {}
    if isinstance(lists, str):
        lists = json.loads(lists)
    idx: dict = {}
    for p in prints_full:
        if p["expiry"] is None:
            continue
        idx[(p["sym"], bool(p["is_put"]), float(p["strike"] or 0), p["expiry"].astimezone(ET).date(),
             round(float(p["premium"] or 0)))] = p
    out = []
    for b in lists.get("premium") or []:
        try:
            ex = dt.datetime.fromisoformat(str(b["expiry"]).replace("Z", "+00:00")).astimezone(ET).date()
        except (KeyError, ValueError):
            continue
        p = idx.get((b.get("underlying"), bool(b.get("is_put")), float(b.get("strike") or 0), ex,
                     round(float(b.get("premium") or 0))))
        side = f"{side_of(p['aggressor'])} (quote side {p['side']})" if p else "side not captured"
        out.append(f"  {b.get('underlying')} {float(b.get('strike') or 0):g}{'P' if b.get('is_put') else 'C'} {ex} "
                   f"{_m(b.get('premium'))}: {side}")
    return out


def report(day: dt.date, t: dict, reads: list[dict], show_reads: bool) -> str:
    lines = [f"TAPE TALLY {day} (stored sample of the SpotGamma tape)"]
    stored = sum(v[0] for (r, u, *_), v in t.items() if u == "ALL")
    n = sum(v[1] for (r, u, *_), v in t.items() if u == "ALL")
    day_total = max((float(r["prem_put"] or 0) + float(r["prem_call"] or 0) for r in reads), default=0.0)
    unk, mid = unknown_share(t)
    cov = f"{stored / day_total:.2%} of the day's {_m(day_total)}" if day_total else "day total not stored"
    lines.append(f"Coverage: {n} prints, {_m(stored)} premium = {cov}. Reads: {len({k[0] for k in t})}. "
                 f"No side label: {unk:.1%} of prints. Between bid and ask (label is SpotGamma's estimate): {mid:.0%}.")
    lines.append("SESSION")
    names = names_for(t)
    for u in ["ALL"] + names:
        lines.append("  " + one_line(t, u))
    c = cells(t, "ALL")
    lines.append("  ALL at the quote only: " + " | ".join(
        f"{b} {cp}s: sold {_m(c[(b, cp)]['sold'][2])} vs bought {_m(c[(b, cp)]['bought'][2])}"
        for b in BUCKETS for cp in CPS if (b, cp) in c))
    if show_reads:
        for r in sorted({k[0] for k in t}):
            u_, m_ = unknown_share(t, "ALL", r)
            lines.append(f"READ {r.astimezone(ET):%H:%M} ET (no side label {u_:.1%}, between bid and ask {m_:.0%})")
            for u in ["ALL"] + names:
                if any(k[0] == r and k[1] == u for k in t):
                    lines.append("  " + one_line(t, u, r))
    return "\n".join(lines)


def _cli() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--day", help="YYYY-MM-DD (New York date); default: the latest session with prints")
    ap.add_argument("--commit", action="store_true", help="store the tally in sg_tape_tally")
    ap.add_argument("--reads", action="store_true", help="also print one line per read time and name")
    ap.add_argument("--largest", action="store_true", help="show the Largest Daily Trades list with side where known")
    ap.add_argument("--full", action="store_true",
                    help="tally the whole tape above $100K (sg_tape_big, from tools/sg_tape_full) instead of the sample")
    a = ap.parse_args()
    if a.full:
        global PRINTS, TALLY
        PRINTS, TALLY = "sg_tape_big", "sg_tape_tally_full"
    from db_pg import get_conn
    with get_conn() as conn, conn.cursor() as cur:
        day = dt.date.fromisoformat(a.day) if a.day else latest_day(cur)
        if day is None:
            print("no tape prints stored")
            return 1
        prints = load_prints(cur, day)
        reads = load_reads(cur, day)
        if not prints:
            print(f"no tape prints stored for {day}")
            return 1
        t = tally(prints)
        print(report(day, t, reads, a.reads))
        if a.largest:
            cur.execute(f"SELECT sym, is_put, strike, expiry, premium, aggressor, side FROM {PRINTS} "
                        "WHERE (read_at AT TIME ZONE 'America/New_York')::date = %s", (day,))
            cols = [c[0] for c in cur.description]
            print("LARGEST DAILY TRADES (last read)")
            print("\n".join(largest_with_side(reads, [dict(zip(cols, r)) for r in cur.fetchall()])))
        if a.commit:
            print(f"stored {commit(conn, cur, day, t)} rows in {TALLY} for {day}")
        else:
            print("(print only; add --commit to store)")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    sys.exit(_cli())
