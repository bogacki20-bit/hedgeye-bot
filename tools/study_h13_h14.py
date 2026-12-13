"""First back-test of H13 (Signal Strength removals) and H14 (adds: add day vs pullback). Sun 12/13/2026.

  py -m tools.study_h13_h14          -> prints the tables and writes data/reviews/study_h13_h14_<today>.md

Source: ss_roster_history (adds/removals with add_source / remove_source = 'delta', i.e. a dated list change,
not the seed rows) and prices_daily (adj_close). All returns are signed by side (a short's fall is a plus).
PRICE-ONLY PROXY for the card's pullback setup (no risk-range history for most names):
  long : 3+ red closes in a row AND the close in the bottom 35% of its own 21-session high-low range
  short: 3+ green closes in a row AND the close in the top 35% of that range
Hold-out: the most recent third of events by date is reported apart.
"""
from __future__ import annotations
import bisect, datetime as dt, pathlib, statistics as st, sys
from db_pg import get_conn

H = (1, 5, 10, 20)
COST = 0.10  # round-trip cost in %, a flat guess


def load():
    with get_conn() as c:
        cur = c.cursor()
        cur.execute("select ticker, side, added_on, removed_on, add_source, remove_source from ss_roster_history")
        ros = cur.fetchall()
        syms = sorted({r[0] for r in ros} | {"SPY"})
        cur.execute("select symbol, bar_date, high, low, close, adj_close from prices_daily "
                    "where symbol = any(%s) and bar_date >= '2026-01-01' order by symbol, bar_date", (syms,))
        px = {}
        for s, d, h, l, cl, a in cur.fetchall():
            if cl is None: continue
            px.setdefault(s, []).append((d, float(h or cl), float(l or cl), float(cl), float(a or cl)))
    return ros, px


def idx(bars, d):
    i = bisect.bisect_left([b[0] for b in bars], d)
    return i if i < len(bars) and bars[i][0] == d else None


def fwd(bars, i, n, sign):
    return None if i + n >= len(bars) else sign * (bars[i + n][4] / bars[i][4] - 1) * 100


def setup_day(bars, i, long):
    if i < 21: return False
    run = 0
    for k in range(i, i - 6, -1):
        down = bars[k][4] < bars[k - 1][4]
        if down == long: run += 1
        else: break
    if run < 3: return False
    hi = max(b[1] for b in bars[i - 20:i + 1]); lo = min(b[2] for b in bars[i - 20:i + 1])
    if hi == lo: return False
    rp = (bars[i][3] - lo) / (hi - lo)
    return rp <= 0.35 if long else rp >= 0.65


def summ(v):
    v = [x for x in v if x is not None]
    if not v: return "n=0"
    return f"n={len(v)} avg {st.mean(v):+.2f}% med {st.median(v):+.2f}% win {100*sum(x>0 for x in v)/len(v):.0f}%"


def main():
    ros, px = load()
    spy = px["SPY"]
    out = []
    P = lambda *a: out.append(" ".join(str(x) for x in a))
    # ---------------- H14
    adds = [(r[2], r[0], r[1] or "long", r[3]) for r in ros if r[4] == "delta" and r[2] and r[0] in px]
    adds.sort()
    cut = adds[int(len(adds) * 2 / 3)][0] if adds else None
    P(f"# H13 / H14 first back-test ({dt.date.today()})\n")
    P(f"## H14: {len(adds)} dated additions ({adds[0][0]} to {adds[-1][0]}); hold-out starts {cut}\n")
    for side in ("long", "short"):
        for label, sel in (("ALL", lambda d: True), ("earlier two thirds", lambda d: d < cut), ("HOLD-OUT last third", lambda d: d >= cut)):
            A = {n: [] for n in H}; B = {n: [] for n in H}; Bz = {n: [] for n in H}; Ax = {n: [] for n in H}
            miss = tot = 0; wait = []; edge = []
            for d, t, s, rem in adds:
                if s != side or not sel(d): continue
                bars = px[t]; i = idx(bars, d); j = idx(spy, d)
                if i is None or j is None: continue
                sign = 1 if side == "long" else -1
                tot += 1
                for n in H:
                    a = fwd(bars, i, n, sign); m = fwd(spy, j, n, 1)
                    A[n].append(a)
                    Ax[n].append(None if a is None or m is None else a - sign * m)
                k = next((x for x in range(i + 1, min(i + 21, len(bars))) if setup_day(bars, x, side == "long")), None)
                if k is None:
                    miss += 1
                    for n in H: Bz[n].append(0.0)
                else:
                    wait.append(k - i)
                    edge.append(sign * (bars[i][4] / bars[k][4] - 1) * 100)   # + = pullback entry was a better price
                    for n in H:
                        b = fwd(bars, k, n, sign); B[n].append(b); Bz[n].append(b)
            if not tot: continue
            P(f"### {side.upper()} adds, {label}: {tot} events; pullback setup never came within 20 sessions on {miss} ({100*miss/tot:.0f}%)")
            if wait: P(f"- wait for the setup: median {st.median(wait):.0f} sessions; pullback entry price better than the add-day close by avg {st.mean(edge):+.2f}% (med {st.median(edge):+.2f}%)")
            P("| sessions | A: add-day close | A minus SPY | B: pullback entry (filled only) | B per addition (miss = 0) |")
            P("|---|---|---|---|---|")
            for n in H: P(f"| {n} | {summ(A[n])} | {summ(Ax[n])} | {summ(B[n])} | {summ(Bz[n])} |")
            P("")
    # ---------------- H13
    rems = [(r[3], r[0], r[1] or "long", r[2], r[4]) for r in ros if r[5] == "delta" and r[3] and r[0] in px]
    rems.sort()
    cut = rems[int(len(rems) * 2 / 3)][0]
    P(f"## H13: {len(rems)} dated removals ({rems[0][0]} to {rems[-1][0]}); hold-out starts {cut}")
    P("Return AFTER the removal-day close, signed by side: a PLUS means the name kept working, so selling all cost money; a MINUS means the exit was right.\n")
    onlist = lambda d, side: [r[0] for r in ros if (r[1] or 'long') == side and r[2] and r[2] <= d and (r[3] is None or r[3] > d) and r[0] in px]
    for side in ("long", "short"):
        for label, sel in (("ALL", lambda d: True), ("earlier two thirds", lambda d: d < cut), ("HOLD-OUT last third", lambda d: d >= cut)):
            R = {n: [] for n in H}; X = {n: [] for n in H}; S = {n: [] for n in H}; tot = 0
            short_stay = {n: [] for n in H}; long_stay = {n: [] for n in H}
            for d, t, s, added, asrc in rems:
                if s != side or not sel(d): continue
                bars = px[t]; i = idx(bars, d); j = idx(spy, d)
                if i is None or j is None: continue
                sign = 1 if side == "long" else -1; tot += 1
                stay = onlist(d, side)
                days = (d - added).days if added and asrc == "delta" else None
                for n in H:
                    r = fwd(bars, i, n, sign); m = fwd(spy, j, n, 1)
                    R[n].append(r); X[n].append(None if r is None or m is None else r - sign * m)
                    sv = [fwd(px[u], idx(px[u], d), n, sign) for u in stay if idx(px[u], d) is not None]
                    sv = [v for v in sv if v is not None]
                    S[n].append(None if r is None or not sv else r - st.mean(sv))
                    if days is not None and r is not None: (short_stay if days <= 14 else long_stay)[n].append(r)
            if not tot: continue
            P(f"### {side.upper()} removals, {label}: {tot} events")
            P("| sessions after | removed name | minus SPY | minus names that stayed on the list | on list 14 days or less | on list longer |")
            P("|---|---|---|---|---|---|")
            for n in H: P(f"| {n} | {summ(R[n])} | {summ(X[n])} | {summ(S[n])} | {summ(short_stay[n])} | {summ(long_stay[n])} |")
            P("")
    txt = "\n".join(out)
    p = pathlib.Path("data/reviews") / f"study_h13_h14_{dt.date.today()}.md"
    p.write_text(txt, encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8"); print(txt); print("\nwrote", p)


if __name__ == "__main__":
    main()
