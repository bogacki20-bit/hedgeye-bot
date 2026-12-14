"""H17 second cut: list in, then the card's own stops IN FRONT of the list removal (Kris 12/14: "Yes, test it").
  py -m tools.study_h17_stops     -> prints and writes data/reviews/study_h17_stops_<today>.md

One unit in at the add-day close. Exit = the first of: a stop (at that day's close), the removal-day close,
or the last close if still on the list. All stops are read on the close, as the card's 3:45 check does.
Stops tested, one at a time and together:
  LONG : -5% from entry (card) and -3% (the 11/21 candidate); close under the stored range low (STAND-IN for
         the Trade line: no Vola Trade history is stored); close under the MFR Trend cloud bottom, computed
         with the solved formula (mid of 63-day high/low minus mid x 63-day stdev of log returns, on closes).
  SHORT: 4% against = cover HALF (card); close above the stored range high (Trade stand-in) = cover;
         close above the cloud top = cover all.
Entry variants: add-day close; next-day close; first green (long) / red (short) close after the add.
Cost: 0.10% a round trip, shown on the totals line.
"""
import bisect, datetime as dt, math, pathlib, statistics as st, sys
from tools.study_h14_card import load, rng

COST = 0.10


def cloud(bars, k):
    if k < 63: return None
    w = [b[1] for b in bars[k - 62:k + 1]]
    mid = (max(w) + min(w)) / 2
    lr = [math.log(w[n] / w[n - 1]) for n in range(1, len(w)) if w[n - 1] > 0]
    sd = st.pstdev(lr)
    return mid * (1 - sd), mid * (1 + sd)


def run(bars, i, j, rg, t, long, stops):
    """return (pnl % of one unit, exit index, reason). stops = set of names."""
    sign = 1 if long else -1
    e = bars[i][2]; half = None
    for k in range(i + 1, j):
        r = sign * (bars[k][2] / e - 1) * 100
        rr = rng(rg, t, bars[k][0]); cl = cloud(bars, k); c = bars[k][1]
        if long:
            if "pct5" in stops and r <= -5: return r, k, "pct"
            if "pct3" in stops and r <= -3: return r, k, "pct"
            if "trade" in stops and rr and c < rr[0]: return r, k, "trade"
            if "trend" in stops and cl and c < cl[0]: return r, k, "trend"
        else:
            if "trade" in stops and rr and c > rr[1]: return (r if half is None else (half + r) / 2), k, "trade"
            if "trend" in stops and cl and c > cl[1]: return (r if half is None else (half + r) / 2), k, "trend"
            if "pct4" in stops and half is None and r <= -4: half = r
    r = sign * (bars[j][2] / e - 1) * 100
    return (r if half is None else (half + r) / 2), j, ("half+list" if half is not None else "list")


def main():
    adds, px, rg = load()
    ev = sorted((a, t, s, r) for t, s, a, r in adds if t in px)
    cut = ev[int(len(ev) * 2 / 3)][0]
    out = []; P = lambda *a: out.append(" ".join(str(x) for x in a))
    f = lambda v: "n=0" if not v else f"n={len(v)} avg {st.mean(v):+.2f}% med {st.median(v):+.2f}% win {100*sum(x>0 for x in v)/len(v):.0f}% total {sum(v):+.0f} (after cost {sum(v)-COST*len(v):+.0f})"
    P(f"# H17 second cut: the card's stops in front of the removal ({dt.date.today()})\n")
    for side in ("long", "short"):
        long = side == "long"; sign = 1 if long else -1
        arms = ([("list only", set()), ("-5% stop", {"pct5"}), ("-3% stop", {"pct3"}), ("Trade stand-in (under range low)", {"trade"}),
                 ("Trend cloud bottom", {"trend"}), ("ALL card stops (-5%, Trade, Trend)", {"pct5", "trade", "trend"}),
                 ("-3% + Trade + Trend", {"pct3", "trade", "trend"})] if long else
                [("list only", set()), ("4% against = half", {"pct4"}), ("Trade stand-in (above range high)", {"trade"}),
                 ("Trend cloud top", {"trend"}), ("ALL card stops", {"pct4", "trade", "trend"})])
        for label, sel in (("ALL", lambda d: True), ("earlier two thirds", lambda d: d < cut), ("HOLD-OUT last third", lambda d: d >= cut)):
            pos = []
            for d, t, s, rem in ev:
                if s != side or not sel(d): continue
                bars = px[t]; dates = [b[0] for b in bars]
                i = bisect.bisect_left(dates, d)
                if i >= len(bars) or bars[i][0] != d: continue
                j = min(bisect.bisect_left(dates, rem), len(bars) - 1) if rem else len(bars) - 1
                if j <= i: continue
                pos.append((t, bars, i, j))
            if not pos: continue
            P(f"## {side.upper()}, {label}: {len(pos)} names")
            P("| exit rule | result | stopped | median sessions held | stop vs waiting for the list (stopped names) | stopped names: later came back above the stop price by removal |")
            P("|---|---|---|---|---|---|")
            for name, stops in arms:
                res = []; held = []; saved = []; back = 0; nstop = 0
                for t, bars, i, j in pos:
                    r, k, why = run(bars, i, j, rg, t, long, stops)
                    res.append(r); held.append(k - i)
                    if k < j:
                        nstop += 1
                        base = sign * (bars[j][2] / bars[i][2] - 1) * 100
                        saved.append(r - base); back += r < base
                P(f"| {name} | {f(res)} | {nstop} ({100*nstop/len(pos):.0f}%) | {st.median(held):.0f} | {('%+.2f%% a name' % st.mean(saved)) if saved else '-'} | {('%d of %d' % (back, nstop)) if nstop else '-'} |")
            # entry variants, with all card stops and with the list only
            allst = arms[-2][1] if long else arms[-1][1]
            for ename in ("next-day close", "first green close" if long else "first red close"):
                for sname, stops in (("list only", set()), ("all card stops", allst)):
                    res = []; skipped = 0
                    for t, bars, i, j in pos:
                        if ename == "next-day close": k0 = i + 1
                        else:
                            k0 = next((k for k in range(i + 1, j) if (bars[k][2] > bars[k - 1][2]) == long and bars[k][2] != bars[k - 1][2]), None)
                        if k0 is None or k0 >= j: skipped += 1; continue
                        res.append(run(bars, k0, j, rg, t, long, stops)[0])
                    P(f"- Entry at the {ename}, {sname}: {f(res)}; {skipped} never entered")
            P("")
    txt = "\n".join(out); p = pathlib.Path("data/reviews") / f"study_h17_stops_{dt.date.today()}.md"
    p.write_text(txt, encoding="utf-8"); sys.stdout.reconfigure(encoding="utf-8"); print(txt)


if __name__ == "__main__":
    main()
