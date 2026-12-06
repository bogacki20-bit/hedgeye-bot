"""S3: do the long trims cost money? As registered in docs/playbook/HYPOTHESIS_REGISTER.md 12/6/2026. Read-only.

    py -m tools.study_s3_trims      # writes data/reviews/study_s3_trims_<date>.md (local: his trades)
"""
from __future__ import annotations

import bisect
import datetime as dt
import os
import statistics as st
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOLD = dt.date(2026, 10, 1)


def main() -> int:
    sys.path.insert(0, ROOT)
    from db_pg import get_conn
    with get_conn() as c, c.cursor() as cur:
        cur.execute("select ticker, account_number, run_date, action, price, abs(amount), rp_at_fill, id from fills "
                    "where side = 'long' and price > 0 and amount is not null order by run_date, id")
        F = cur.fetchall()
        cur.execute("select symbol, bar_date, close from prices_daily where symbol = any(%s) and bar_date >= '2025-12-15' "
                    "order by symbol, bar_date", (list({f[0] for f in F} | {"SPY"}),))
        px = defaultdict(lambda: ([], []))
        for s, d, cl in cur.fetchall():
            px[s][0].append(d)
            px[s][1].append(float(cl))

    def at(s, d, n=0):
        if s not in px:
            return None
        ds, cs = px[s]
        i = bisect.bisect_left(ds, d)
        if i >= len(ds) or ds[i] != d:
            return None
        return cs[i + n] if i + n < len(ds) else None

    def on_or_before(s, d):
        ds, cs = px[s]
        i = bisect.bisect_right(ds, d) - 1
        return cs[i] if i >= 0 else None

    by = defaultdict(list)
    for f in F:
        by[(f[0], f[1])].append(f)
    T, bad = [], 0
    for (t, a), ev in by.items():
        opened = None
        for k, (_, _, d, action, p, usd, rp, _) in enumerate(ev):
            p, usd = float(p), float(usd)
            if action == "open":
                opened = d
            if action != "trim":
                if action == "close":
                    opened = None
                continue
            c0 = at(t, d)
            if c0 is None or abs(c0 / p - 1) > 0.10:
                bad += 1
                continue
            r = {"d": d, "usd": usd, "rp": None if rp is None else float(rp),
                 "age": None if opened is None else (d - opened).days}
            for n in (20, 60):
                c, s0, s1 = at(t, d, n), at("SPY", d), at("SPY", d, n)
                if c and s0 and s1:
                    r[n] = ((c / p - 1) * 100, (c / p - 1) * 100 - (s1 / s0 - 1) * 100)
            end = next((e[2] for e in ev[k + 1:] if e[3] == "close"), dt.date(2026, 12, 4))
            ce, s0, se = on_or_before(t, end), at("SPY", d), on_or_before("SPY", end)
            if ce and s0 and se and end > d:
                r["end"] = ((ce / p - 1) * 100, (ce / p - 1) * 100 - (se / s0 - 1) * 100)
            nxt = next((e for e in ev[k + 1:] if e[3] == "add" and (e[2] - d).days <= 28 and e[2] > d), None)
            r["back"] = None if nxt is None else (float(nxt[4]) / p - 1) * 100
            T.append(r)

    def cell(R, k):
        v = [(r[k], r["usd"]) for r in R if r.get(k)]
        if len(v) < 20:
            return f"too few ({len(v)})"
        return (f"n {len(v)} | held would be {st.mean(x[0] for x, _ in v):+.2f}% (median {st.median(x[0] for x, _ in v):+.2f}%), "
                f"vs SPY {st.mean(x[1] for x, _ in v):+.2f}% | higher later {sum(x[0] > 0 for x, _ in v) / len(v) * 100:.0f}% | "
                f"dollars given up ${sum(x[0] * u / 100 for x, u in v):+,.0f} (vs SPY ${sum(x[1] * u / 100 for x, u in v):+,.0f})")

    L = [f"# S3: long trims against just holding, run {dt.datetime.now():%m/%d/%Y %H:%M}", "",
         f"{len(T)} trims, ${sum(r['usd'] for r in T):,.0f} sold. Left out {bad} with a price mismatch. Plus = the shares sold "
         "would have been worth MORE if held (the trim cost money). 'vs SPY' = after taking out what the market did.", ""]

    def cut(title, key, order):
        L.append(f"## {title}")
        g = defaultdict(list)
        for r in T:
            g[key(r)].append(r)
        for k in order:
            if k not in g:
                continue
            L.append(f"- **{k}**")
            for label, keep in (("to 9/30", lambda r: r["d"] < HOLD), ("10/1 on", lambda r: r["d"] >= HOLD)):
                R = [r for r in g[k] if keep(r)]
                L.append(f"  - {label}, 20 sessions: {cell(R, 20)}")
                L.append(f"  - {label}, 60 sessions: {cell(R, 60)}")
                L.append(f"  - {label}, to the final close of the position: {cell(R, 'end')}")
                b = [r["back"] for r in R if r["back"] is not None]
                if R:
                    L.append(f"  - {label}, recycle: {len(b) / len(R) * 100:.0f}% of trims were added back within 20 sessions"
                             + (f"; {sum(x < 0 for x in b) / len(b) * 100:.0f}% of those LOWER than the trim, average gap {st.mean(b):+.2f}%" if len(b) >= 20 else ""))
        L.append("")

    cut("All trims", lambda r: "all", ["all"])
    rb = lambda r: ("no stamp" if r["rp"] is None else "0.85 and up" if r["rp"] >= 0.85 else "0.65-0.85" if r["rp"] >= 0.65
                    else "0.35-0.65" if r["rp"] >= 0.35 else "under 0.35")
    cut("By range position at the trim", rb, ["0.85 and up", "0.65-0.85", "0.35-0.65", "under 0.35", "no stamp"])
    cut("By age of the position at the trim", lambda r: "unknown" if r["age"] is None else "under 21 days" if r["age"] < 21 else "21 days and over",
        ["under 21 days", "21 days and over", "unknown"])
    text = "\n".join(L)
    print(text)
    with open(os.path.join(ROOT, "data", "reviews", f"study_s3_trims_{dt.date.today():%Y-%m-%d}.md"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
