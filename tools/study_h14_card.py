"""H14 second cut: Signal Strength adds, add-day entry against THE CARD'S OWN ENTRY SETUP (Kris 12/13:
"run the second part as how the card would do it, otherwise we are not measuring apples to apples").

  py -m tools.study_h14_card     -> prints and writes data/reviews/study_h14_card_<today>.md

Card setup, tested day by day after the add, while the name is still on the list, up to 20 sessions:
  LONG : MFR trend bullish, rp <= 0.35 on that day's stored range, red day, 3+ red closes in a row,
         volume lower on each of the last three days.
  SHORT: MFR trend bearish, rp >= 0.65, green day, 3+ green closes in a row, volume lower on each of the
         last three days, 1-month return not positive.
Not tested (no history): earnings within 2 days; "below Trade" for shorts; the 2% cloud-top room.
Ranges and trend: v_clean_mfr_snapshots (the day's row, else the latest of the 3 days before).
Each gate is also dropped one at a time, to show which one costs the trades.
"""
from __future__ import annotations
import bisect, datetime as dt, pathlib, statistics as st, sys
from db_pg import get_conn

H = (5, 10, 20)


def load():
    with get_conn() as c:
        cur = c.cursor()
        cur.execute("select ticker, coalesce(side,'long'), added_on, removed_on from ss_roster_history where add_source='delta' and added_on is not null")
        adds = cur.fetchall()
        syms = sorted({r[0] for r in adds} | {"SPY"})
        cur.execute("select symbol, bar_date, close, adj_close, volume from prices_daily where symbol = any(%s) and bar_date >= '2026-03-01' order by 1,2", (syms,))
        px = {}
        for s, d, cl, a, v in cur.fetchall():
            if cl is not None: px.setdefault(s, []).append((d, float(cl), float(a or cl), float(v or 0)))
        cur.execute("select ticker, snapshot_date, range_low, range_high, trend_signal from v_clean_mfr_snapshots where ticker = any(%s) and range_low is not null and range_high is not null", (syms,))
        rg = {}
        for t, d, lo, hi, tr in cur.fetchall(): rg.setdefault(t, {})[d] = (float(lo), float(hi), (tr or "").lower())
    return adds, px, rg


def rng(rg, t, d):
    m = rg.get(t, {})
    for k in range(0, 4):
        r = m.get(d - dt.timedelta(days=k))
        if r: return r
    return None


def gates(bars, i, r, long):
    """dict of gate -> pass, for day i."""
    g = {}
    if r is None or i < 22: return None
    lo, hi, tr = r
    rp = (bars[i][1] - lo) / (hi - lo) if hi > lo else 0.5
    g["trend"] = ("bull" in tr) if long else ("bear" in tr)
    g["rp"] = rp <= 0.35 if long else rp >= 0.65
    run = 0
    for k in range(i, i - 8, -1):
        if (bars[k][2] < bars[k - 1][2]) == long and bars[k][2] != bars[k - 1][2]: run += 1
        else: break
    g["day3"] = run >= 3
    g["vol"] = bars[i][3] < bars[i - 1][3] < bars[i - 2][3]
    if not long: g["1m"] = bars[i][2] / bars[i - 21][2] - 1 <= 0
    return g, rp


def fwd(b, i, n, sign): return None if i + n >= len(b) else sign * (b[i + n][2] / b[i][2] - 1) * 100


def summ(v):
    v = [x for x in v if x is not None]
    return "n=0" if not v else f"n={len(v)} avg {st.mean(v):+.2f}% win {100*sum(x>0 for x in v)/len(v):.0f}%"


def main():
    adds, px, rg = load()
    out = []; P = lambda *a: out.append(" ".join(str(x) for x in a))
    P(f"# H14 second cut: add day against the card's own setup ({dt.date.today()})\n")
    ev = sorted((a, t, s, r) for t, s, a, r in adds if t in px)
    cut = ev[int(len(ev) * 2 / 3)][0]
    for side in ("long", "short"):
        long = side == "long"; sign = 1 if long else -1
        for label, sel in (("ALL", lambda d: True), ("earlier two thirds", lambda d: d < cut), ("HOLD-OUT last third", lambda d: d >= cut)):
            variants = ["card", "no vol", "no day3", "no rp", "no trend"] + ([] if long else ["no 1m"])
            A = {n: [] for n in H}; A_low = {n: [] for n in H}; A_high = {n: [] for n in H}
            B = {v: {n: [] for n in H} for v in variants}; Bz = {v: {n: [] for n in H} for v in variants}
            filled = {v: 0 for v in variants}; wait = {v: [] for v in variants}; better = {v: [] for v in variants}
            tot = norange = 0; fails = {}
            for d, t, s, rem in ev:
                if s != side or not sel(d): continue
                bars = px[t]; dates = [b[0] for b in bars]
                i = bisect.bisect_left(dates, d)
                if i >= len(bars) or bars[i][0] != d: continue
                r0 = rng(rg, t, d)
                if r0 is None: norange += 1; continue
                tot += 1
                rp0 = (bars[i][1] - r0[0]) / (r0[1] - r0[0]) if r0[1] > r0[0] else 0.5
                good_side = rp0 <= 0.35 if long else rp0 >= 0.65
                for n in H:
                    a = fwd(bars, i, n, sign); A[n].append(a); (A_low if good_side else A_high)[n].append(a)
                found = {}
                last = min(i + 20, len(bars) - 1)
                for k in range(i + 1, last + 1):
                    if rem and bars[k][0] >= rem: break
                    gr = gates(bars, k, rng(rg, t, bars[k][0]), long)
                    if gr is None: continue
                    g, _ = gr
                    for name in g:
                        if not g[name]: fails[name] = fails.get(name, 0) + 1
                    fails["days checked"] = fails.get("days checked", 0) + 1
                    for v in variants:
                        if v in found: continue
                        skip = v[3:] if v != "card" else None
                        if all(p for nm, p in g.items() if nm != skip): found[v] = k
                for v in variants:
                    k = found.get(v)
                    if k is None:
                        for n in H: Bz[v][n].append(0.0)
                    else:
                        filled[v] += 1; wait[v].append(k - i); better[v].append(sign * (bars[i][2] / bars[k][2] - 1) * 100)
                        for n in H:
                            b = fwd(bars, k, n, sign); B[v][n].append(b); Bz[v][n].append(b)
            if not tot: continue
            P(f"## {side.upper()} adds, {label}: {tot} with a stored range ({norange} without, left out)")
            P(f"- A, enter at the add-day close: " + "; ".join(f"{n}d {summ(A[n])}" for n in H))
            P(f"- A when the add day was already at the right end of the range (rp {'<= 0.35' if long else '>= 0.65'}): " + "; ".join(f"{n}d {summ(A_low[n])}" for n in H))
            P(f"- A when it was not: " + "; ".join(f"{n}d {summ(A_high[n])}" for n in H))
            P("| setup | filled | missed | median wait | price vs add day | 5d filled | 20d filled | 5d per add (miss=0) | 20d per add (miss=0) |")
            P("|---|---|---|---|---|---|---|---|---|")
            for v in variants:
                f = filled[v]
                P(f"| {v} | {f} ({100*f/tot:.0f}%) | {100*(tot-f)/tot:.0f}% | {st.median(wait[v]) if wait[v] else '-'} | {('%+.1f%%' % st.mean(better[v])) if better[v] else '-'} | {summ(B[v][5])} | {summ(B[v][20])} | {summ(Bz[v][5])} | {summ(Bz[v][20])} |")
            dc = fails.get("days checked", 0)
            if dc: P("- Share of on-list days failing each gate: " + ", ".join(f"{k} {100*v/dc:.0f}%" for k, v in fails.items() if k != "days checked") + f" ({dc} days checked)")
            P("")
    txt = "\n".join(out)
    p = pathlib.Path("data/reviews") / f"study_h14_card_{dt.date.today()}.md"
    p.write_text(txt, encoding="utf-8"); sys.stdout.reconfigure(encoding="utf-8"); print(txt); print("wrote", p)


if __name__ == "__main__":
    main()
