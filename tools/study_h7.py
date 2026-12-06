"""Back-test of H7: the short tests again with the Trade line (34-day EMA stand-in) and the Trend cloud (MFR 63-day
formula) rebuilt from daily prices. As registered in docs/playbook/HYPOTHESIS_REGISTER.md 12/6/2026. Read-only.

    py -m tools.study_h7
"""
from __future__ import annotations

import datetime as dt
import math
import os
import statistics as st
import sys
from collections import defaultdict

from tools.study_h1_h2 import HOLDOUT, ROOT, SKIP, VIA, stats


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
        need = set()
        for t in rr:
            a, b, _ = VIA.get(t, (t, t, False))
            need |= {a, b}
        cur.execute("select symbol, bar_date, high, low, close from prices_daily where symbol = any(%s) "
                    "and bar_date >= '2022-09-01' and close is not null order by symbol, bar_date", (list(need),))
        bars = defaultdict(list)
        for s, d, h, l, cl in cur.fetchall():
            cl = float(cl)
            bars[s].append((d, float(h) if h else cl, float(l) if l else cl, cl))
    return rr, bars


def lines(b):
    """date -> (Trade = EMA 34, cloud bottom, cloud top, green-day count), each as known at that day's close."""
    out, ema, k, up = {}, None, 2 / 35, 0
    for i, (d, h, l, c) in enumerate(b):
        ema = c if ema is None else ema + k * (c - ema)
        if i:
            up = up + 1 if c > b[i - 1][3] else 0
        if i < 63:
            continue
        w = b[i - 62:i + 1]
        mid = (max(x[1] for x in w) + min(x[2] for x in w)) / 2
        rets = [math.log(b[j][3] / b[j - 1][3]) for j in range(i - 62, i + 1)]
        sd = st.pstdev(rets)
        out[d] = (ema, mid * (1 - sd), mid * (1 + sd), up)
    return out


def series(t, rows, bars):
    sig, trd, inv = VIA.get(t, (t, t, False))
    if not bars.get(sig) or not bars.get(trd):
        return None
    ps = {d: c for d, _, _, c in bars[sig]}
    ln = lines(bars[trd])
    pt = {d: c for d, _, _, c in bars[trd]}
    out = []
    for d, tr, lo, hi in rows:
        if d not in ps or d not in ln or hi <= lo:
            continue
        rp = (ps[d] - lo) / (hi - lo)
        if inv:
            tr = {"BULLISH": "BEARISH", "BEARISH": "BULLISH"}.get(tr, tr)
            rp = 1 - rp
        trade, _, top, up = ln[d]
        out.append({"d": d, "tr": tr, "rp": rp, "p": pt[d], "trade": trade, "top": top, "up": up})
    return out


def entry(r):
    return r["tr"] == "BEARISH" and r["up"] >= 2 and r["rp"] >= 0.65 and r["p"] < r["trade"] and r["p"] < r["top"]


def pieces(s, stops):
    out, i = [], 0
    while i < len(s):
        r = s[i]
        if not entry(r):
            i += 1
            continue
        size, ret, j, done = 1.0, 0.0, i + 1, False
        while j < len(s):
            q = s[j]
            mv = -(q["p"] / r["p"] - 1) * 100
            if stops and q["p"] > q["top"]:
                done = True
            elif stops and size == 1.0 and (q["p"] > q["trade"] or mv <= -4):
                ret += 0.5 * mv
                size = 0.5
            if done or q["rp"] <= 0.5 or j - i >= 10:
                ret += size * mv
                done = True
                break
            j += 1
        if not done:
            break
        out.append((r["d"], ret, j - i))
        i = j + 1
    return out


def h6(s):
    rows, on = [], False
    for i in range(1, len(s)):
        a, b = s[i - 1], s[i]
        ok = a["tr"] == "BEARISH" and a["p"] < a["trade"]
        if not ok:
            on = False
        elif not on and entry(a):
            on = True
        elif on and a["rp"] <= 0.15:
            on = False
        if (b["d"] - a["d"]).days > 5:
            on = False
            continue
        if ok:
            rows.append((b["d"], -(b["p"] / a["p"] - 1) * 100, on))
    return rows


def main() -> int:
    rr, bars = load()
    S = {}
    for t, rows in rr.items():
        s = series(t, rows, bars)
        if s and len(s) > 60:
            S[t] = s
    nb = sum(r["tr"] == "BEARISH" for s in S.values() for r in s)
    nbt = sum(r["tr"] == "BEARISH" and r["p"] < r["trade"] for s in S.values() for r in s)
    L = [f"# H7 back-test, run {dt.datetime.now():%m/%d/%Y %H:%M}", "",
         f"{len(S)} names. Trade = 34-day EMA stand-in; Trend = top of the rebuilt 63-day cloud. Of {nb} BEARISH name-days, "
         f"{nbt} ({nbt / nb * 100:.0f}%) closed below Trade.", ""]
    for nm, stp in (("a. bearish, green day 2+, rp 0.65+, below Trade and below the cloud top", False),
                    ("b. the same with the card's stops (half off above Trade or 4% against, all off above the cloud top)", True)):
        P = [e for s in S.values() for e in pieces(s, stp)]
        L.append(f"## Variant {nm}")
        for label, keep in (("study period (to 6/30/2026)", lambda e: e[0] < HOLDOUT), ("HOLDOUT (7/1/2026 on)", lambda e: e[0] >= HOLDOUT)):
            L.append(f"- {label}: {stats([e[1] for e in P if keep(e)])}")
        w = sorted(e[1] for e in P)
        L.append(f"- worst tenth of pieces: {w[len(w) // 10]:+.1f}% or worse; worst piece {w[0]:+.1f}%")
        L.append("")
    L.append("## Variant c. Flat at rp 0.15 and restart at the top, against holding every bearish day below Trade")
    for label, keep in (("study period (to 6/30/2026)", lambda d: d < HOLDOUT), ("HOLDOUT (7/1/2026 on)", lambda d: d >= HOLDOUT)):
        hold, var, better, dh, dv = [], [], 0, 0, 0
        for s in S.values():
            r = [x for x in h6(s) if keep(x[0])]
            if len(r) < 20:
                continue
            h, v = sum(x[1] for x in r), sum(x[1] for x in r if x[2])
            hold.append(h)
            var.append(v)
            better += v > h
            dh += len(r)
            dv += sum(x[2] for x in r)
        L.append(f"- {label}: {len(hold)} names | hold: avg {st.mean(hold):+.1f}% a name, {sum(hold) / dh:+.3f}% a day | "
                 f"flat-and-restart: avg {st.mean(var):+.1f}% a name, {sum(var) / max(dv, 1):+.3f}% a day short, "
                 f"short {dv / dh * 100:.0f}% of those days | restart beat holding in {better} of {len(hold)} names")
    L += ["", "Tests run here: 3. Running total 22."]
    text = "\n".join(L)
    print(text)
    with open(os.path.join(ROOT, "data", "reviews", f"study_h7_{dt.date.today():%Y-%m-%d}.md"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
