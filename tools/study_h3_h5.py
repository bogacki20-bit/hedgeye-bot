"""Back-test of H3 (short cycle top-up), H4 (day-2 adds to owned positions) and H5 (inverse funds), exactly as
written in docs/playbook/HYPOTHESIS_REGISTER.md on 12/6/2026 before any result. Read-only.

    py -m tools.study_h3_h5            # prints the tables and writes data/reviews/study_h3_h5_<date>.md
"""
from __future__ import annotations

import datetime as dt
import os
import statistics as st
import sys
from collections import defaultdict

from tools.study_h1_h2 import HOLDOUT, ROOT, SKIP, VIA, stats

# Risk Range row -> (inverse fund, leverage)
FUND = {"SPX": ("SH", 1), "COMPQ": ("PSQ", 1), "RUT": ("RWM", 1), "NVDA": ("NVDD", 1), "META": ("METD", 1),
        "MSFT": ("MSFD", 1), "ORCL": ("ORCS", 1), "WTIC": ("SCO", 2), "SILVER": ("ZSL", 2), "XLE": ("ERY", 2)}
STOP = 0.04


def load():
    sys.path.insert(0, ROOT)
    from db_pg import get_conn
    with get_conn() as c, c.cursor() as cur:
        cur.execute("select ticker, signal_date, trend, buy_trade, sell_trade from hedgeye_risk_ranges "
                    "where buy_trade is not null and sell_trade is not null order by ticker, signal_date")
        rr = defaultdict(list)
        for t, d, tr, lo, hi in cur.fetchall():
            if t in SKIP or "/" in t:
                continue
            rr[t].append((d, (tr or "").upper(), float(lo), float(hi)))
        need = {f for f, _ in FUND.values()}
        for t in rr:
            a, b, _ = VIA.get(t, (t, t, False))
            need |= {a, b}
        cur.execute("select symbol, bar_date, close, volume from prices_daily where symbol = any(%s) "
                    "and bar_date >= '2023-03-01' order by symbol, bar_date", (list(need),))
        px, vol = defaultdict(dict), defaultdict(dict)
        for s, d, cl, v in cur.fetchall():
            px[s][d] = float(cl)
            vol[s][d] = float(v) if v else None
    return rr, px, vol


def series(t, rows, px, vol):
    """Per Risk Range day: dict with date, trend and rp read for the TRADED asset, its close, its green/red day count
    (from the full price history, not only the days the row was on the sheet) and the two volume reads."""
    sig, trd, inv = VIA.get(t, (t, t, False))
    if not px.get(sig) or not px.get(trd):
        return None
    up, dn, lighter, fade3 = {}, {}, {}, {}
    days = sorted(px[trd])
    u = d_ = 0
    for i, d in enumerate(days):
        if i:
            c, p = px[trd][d], px[trd][days[i - 1]]
            u, d_ = (u + 1, 0) if c > p else (0, d_ + 1) if c < p else (0, 0)
            v = [vol[trd].get(days[k]) for k in (i, i - 1, i - 2)] if i >= 2 else [None] * 3
            lighter[d] = bool(v[0] and v[1] and v[0] < v[1])
            fade3[d] = bool(all(v) and v[0] < v[1] < v[2])
        up[d], dn[d] = u, d_
    out = []
    for d, tr, lo, hi in rows:
        s, p = px[sig].get(d), px[trd].get(d)
        if s is None or p is None or hi <= lo:
            continue
        rp = (s - lo) / (hi - lo)
        if inv:
            tr = {"BULLISH": "BEARISH", "BEARISH": "BULLISH"}.get(tr, tr)
            rp = 1 - rp
        out.append({"d": d, "tr": tr, "rp": rp, "p": p, "up": up.get(d, 0), "dn": dn.get(d, 0),
                    "lighter": lighter.get(d, False), "fade3": fade3.get(d, False)})
    return out


def pieces(s, side, trig, stop=None, fund=None):
    """(entry date, return %, sessions, worst close against the entry %, green/red run reached, fund return %)."""
    out, i = [], 0
    while i < len(s):
        r = s[i]
        if not ((r["tr"] == "BEARISH") if side == "short" else (r["tr"] == "BULLISH")) or not trig(r):
            i += 1
            continue
        j, worst, run = i + 1, 0.0, r["up"] if side == "short" else r["dn"]
        while j < len(s):
            q = s[j]
            mv = (q["p"] / r["p"] - 1) * 100 * (1 if side == "long" else -1)
            worst = min(worst, mv)
            if j == i + (run - (r["up"] if side == "short" else r["dn"])) + 1 and (q["up"] if side == "short" else q["dn"]) > run:
                run = q["up"] if side == "short" else q["dn"]
            if (side == "short" and q["rp"] <= 0.5) or (side == "long" and q["rp"] >= 0.5) or j - i >= 10:
                break
            if stop and mv <= -stop * 100:
                break
            j += 1
        if j >= len(s):
            break
        q = s[j]
        ret = (q["p"] / r["p"] - 1) * 100 * (1 if side == "long" else -1)
        fr = None
        if fund and fund.get(r["d"]) and fund.get(q["d"]):
            fr = (fund[q["d"]] / fund[r["d"]] - 1) * 100
        out.append((r["d"], ret, j - i, worst, run, fr))
        i = j + 1
    return out


def baseline(S, side, n=7):
    v = []
    for s in S.values():
        for i in range(len(s) - n):
            if s[i]["tr"] == ("BEARISH" if side == "short" else "BULLISH"):
                v.append((s[i + n]["p"] / s[i]["p"] - 1) * 100 * (1 if side == "long" else -1))
    return f"n {len(v)} | won {sum(x > 0 for x in v) / len(v) * 100:.0f}% | avg {st.mean(v):+.2f}%"


def block(L, name, P):
    for label, keep in (("study period (to 6/30/2026)", lambda e: e[0] < HOLDOUT), ("HOLDOUT (7/1/2026 on)", lambda e: e[0] >= HOLDOUT)):
        L.append(f"- {name} {label}: {stats([e[1] for e in P if keep(e)])}")


def main() -> int:
    rr, px, vol = load()
    S = {}
    for t, rows in rr.items():
        s = series(t, rows, px, vol)
        if s and len(s) > 60:
            S[t] = s
    L = [f"# H3, H4, H5 back-test, run {dt.datetime.now():%m/%d/%Y %H:%M}", "",
         f"As registered in docs/playbook/HYPOTHESIS_REGISTER.md before any result. Read-only. {len(S)} names. "
         "Every piece is closed at the middle of the range or after 10 sessions. 'helped' = the piece made money.", "",
         f"Baselines, any day, 7 sessions: short any bearish name: {baseline(S, 'short')}; buy any bullish name: {baseline(S, 'long')}.", ""]

    h3 = lambda r: r["up"] >= 2 and r["rp"] >= 0.65
    L += ["## H3. Short cycle top-up: bearish, green day 2+, rp 0.65+, no volume check"]
    for nm, stp in (("(a) no stop", None), ("(b) 4% stop", STOP)):
        P = [e for s in S.values() for e in pieces(s, "short", h3, stp)]
        block(L, nm, P)
        w = sorted(e[3] for e in P)
        L.append(f"  - worst close against the entry: median {st.median(w):+.1f}%, worst tenth {w[len(w) // 10]:+.1f}% or more; "
                 f"closed 4% or more against at some point: {sum(e[3] <= -4 for e in P) / len(P) * 100:.0f}% of pieces" if P else "")
    L.append("")

    L += ["## H4. Day-2 adds against waiting for day 3"]
    tests = [("shorts day 2 (lighter volume)", "short", lambda r: r["up"] == 2 and r["rp"] >= 0.65 and r["lighter"]),
             ("shorts day 3+ (volume fading 3 days)", "short", lambda r: r["up"] >= 3 and r["rp"] >= 0.65 and r["fade3"]),
             ("longs day 2", "long", lambda r: r["dn"] == 2 and r["rp"] <= 0.35),
             ("longs day 3+", "long", lambda r: r["dn"] >= 3 and r["rp"] <= 0.35)]
    for nm, side, trig in tests:
        P = [e for s in S.values() for e in pieces(s, side, trig)]
        block(L, nm, P)
        if "day 2" in nm and P:
            w = sorted(e[3] for e in P)
            # how far the run went after the day-2 entry: count straight from the rows
            ext = []
            for s in S.values():
                for i, r in enumerate(s):
                    if (r["tr"] == ("BEARISH" if side == "short" else "BULLISH")) and trig(r):
                        k, m = "up" if side == "short" else "dn", 2
                        for q in s[i + 1:i + 8]:
                            if q[k] > m:
                                m = q[k]
                            else:
                                break
                        ext.append(m)
            L.append(f"  - after a day-2 entry the run went on to day 3: {sum(x >= 3 for x in ext) / len(ext) * 100:.0f}%, "
                     f"day 4 or more: {sum(x >= 4 for x in ext) / len(ext) * 100:.0f}%, day 5 or more: {sum(x >= 5 for x in ext) / len(ext) * 100:.0f}%")
            L.append(f"  - worst close against the day-2 entry: median {st.median(w):+.1f}%, worst tenth {w[len(w) // 10]:+.1f}% or more")
    L.append("")

    L += ["## H5. Inverse funds: the H3 trigger on the underlying, the piece bought in the fund"]
    allp = []
    for t, (f, lev) in FUND.items():
        if t not in S or not px.get(f):
            L.append(f"- {t}→{f}: no fund prices loaded")
            continue
        P = [e for e in pieces(S[t], "short", h3, None, px[f]) if e[5] is not None]
        allp += [(e, lev) for e in P]
        if P:
            L.append(f"- {t}→{f} ({lev}x): n {len(P)} | fund helped {sum(e[5] > 0 for e in P) / len(P) * 100:.0f}% | "
                     f"fund avg {st.mean(e[5] for e in P):+.2f}% | direct short avg {st.mean(e[1] for e in P):+.2f}%"
                     f"{'  (under 30: too few)' if len(P) < 30 else ''}")
        else:
            L.append(f"- {t}→{f}: no pieces (never bearish with the fund trading)")
    for lev in (1, 2):
        for label, keep in (("study period", lambda e: e[0] < HOLDOUT), ("HOLDOUT", lambda e: e[0] >= HOLDOUT)):
            P = [e for e, l in allp if l == lev and keep(e)]
            if P:
                L.append(f"- ALL {lev}x funds, {label}: fund {stats([e[5] for e in P])}")
                L.append(f"  - same pieces as a direct short: avg {st.mean(e[1] for e in P):+.2f}%; "
                         f"fund minus {lev} x direct: {st.mean(e[5] - lev * e[1] for e in P):+.2f}% a piece (plus = the fund did better than the short)")
    L += ["", "Tests run here: 7 (H3: 2, H4: 4, H5: 1). Running total with H1/H2: 17. With 17 tests, one or two can look good or bad by luck."]
    text = "\n".join(x for x in L if x is not None)
    print(text)
    out = os.path.join(ROOT, "data", "reviews", f"study_h3_h5_{dt.date.today():%Y-%m-%d}.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(f"\nwritten: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
