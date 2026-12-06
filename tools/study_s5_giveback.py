"""S5: did the winners get bigger and then give it back? As registered in docs/playbook/HYPOTHESIS_REGISTER.md
12/6/2026. Read-only.

    py -m tools.study_s5_giveback      # writes data/reviews/study_s5_giveback_<date>.md (local: his trades)
"""
from __future__ import annotations

import bisect
import datetime as dt
import os
import statistics as st
import sys
from collections import defaultdict

from tools.study_s2_closed import ACCT, HOLD, ROOT, load


def main() -> int:
    rows = load()
    g = defaultdict(list)
    for a, s, d, raw, typ, q, amt in rows:
        raw = raw.upper()
        if "SHORT SALE" in raw or "SHORT COVER" in raw:
            continue
        g[(a, s)].append((d, 0 if typ in ("buy", "reinvest") else 1, abs(float(q)), abs(float(amt))))
    from db_pg import get_conn
    with get_conn() as c, c.cursor() as cur:
        cur.execute("select symbol, bar_date, close from prices_daily where symbol = any(%s) and bar_date >= '2025-06-25' "
                    "order by symbol, bar_date", (list({k[1] for k in g}),))
        px = defaultdict(lambda: ([], []))
        for s, d, cl in cur.fetchall():
            px[s][0].append(d)
            px[s][1].append(float(cl))
    runs, skipped = [], 0
    for (a, s), ev in g.items():
        ev.sort(key=lambda e: (e[0], e[1]))
        cur_run = None
        for d, is_sell, q, usd in ev:
            if cur_run is None:
                if is_sell:
                    continue
                cur_run = {"ev": [], "first": usd / q, "up": False, "qty": 0.0}
            r = cur_run
            if not is_sell and r["ev"] and usd / q > r["first"] * 1.001:
                r["up"] = True
            r["ev"].append((d, is_sell, q, usd))
            r["qty"] += -q if is_sell else q
            if r["qty"] <= 1e-4:
                runs.append((a, s, r))
                cur_run = None
    out = []
    for a, s, r in runs:
        ds, cs = px.get(s, ([], []))
        ev = r["ev"]
        start, end = ev[0][0], ev[-1][0]
        final = sum(u if sl else -u for _, sl, _, u in ev)
        i0, i1 = bisect.bisect_left(ds, start), bisect.bisect_right(ds, end)
        if i1 - i0 < 1:
            skipped += 1
            continue
        k, cash, qty, cost_in, maxin, peak, peak_d = 0, 0.0, 0.0, 0.0, 0.0, 0.0, start
        ok = True
        for i in range(i0, i1):
            while k < len(ev) and ev[k][0] <= ds[i]:
                _, sl, q, u = ev[k]
                if abs((u / q) / cs[i] - 1) > 0.5 and ev[k][0] == ds[i]:
                    ok = False
                cash += u if sl else -u
                qty += -q if sl else q
                k += 1
            maxin = max(maxin, qty * cs[i])
            v = cash + qty * cs[i]
            if v > peak:
                peak, peak_d = v, ds[i]
        if not ok or maxin <= 0 or abs(final) > 0.7 * max(maxin, 1):
            skipped += 1
            continue
        out.append({"acct": ACCT.get(a, a[-4:]), "sym": s, "start": start, "end": end, "final": final, "peak": max(peak, final),
                    "peak_d": peak_d, "maxin": maxin, "up": r["up"], "buys": sum(1 for e in ev if not e[1])})

    def cell(R):
        if not R:
            return "none"
        win = [r for r in R if r["peak"] >= 0.03 * r["maxin"]]
        lost = [r for r in win if r["final"] < 0]
        return (f"runs {len(R)} | finished ${sum(r['final'] for r in R):+,.0f} | best point ${sum(r['peak'] for r in R):+,.0f} | "
                f"were winners (up 3%+) {len(win)}, of those finished under zero {len(lost)} ({len(lost) / max(len(win), 1) * 100:.0f}%), "
                f"those cost ${sum(r['final'] for r in lost):+,.0f} after being up ${sum(r['peak'] for r in lost):+,.0f} | "
                f"median days {st.median((r['end'] - r['start']).days for r in R):.0f}, median buys {st.median(r['buys'] for r in R):.0f}")

    L = [f"# S5: winners that grew and gave it back, run {dt.datetime.now():%m/%d/%Y %H:%M}", "",
         f"{len(out)} closed long runs (flat to flat). Left out {skipped} with no prices or a split.", ""]
    for title, keep in (("All runs", lambda r: True), ("Runs with adds ABOVE the first price", lambda r: r["up"]),
                        ("Runs with no add above the first price", lambda r: not r["up"])):
        L.append(f"## {title}")
        L.append(f"- to 9/30: {cell([r for r in out if keep(r) and r['end'] < HOLD])}")
        L.append(f"- 10/1 on: {cell([r for r in out if keep(r) and r['end'] >= HOLD])}")
        L.append("")
    L.append("## The 20 runs that gave back the most from their best point")
    for r in sorted(out, key=lambda r: r["final"] - r["peak"])[:20]:
        L.append(f"- {r['sym']} ({r['acct']}), {r['start']:%m/%d/%y} to {r['end']:%m/%d/%y}, {r['buys']} buys, most in it ${r['maxin']:,.0f}: "
                 f"best ${r['peak']:+,.0f} on {r['peak_d']:%m/%d}, finished ${r['final']:+,.0f}{', added up' if r['up'] else ''}")
    text = "\n".join(L)
    print(text)
    with open(os.path.join(ROOT, "data", "reviews", f"study_s5_giveback_{dt.date.today():%Y-%m-%d}.md"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
