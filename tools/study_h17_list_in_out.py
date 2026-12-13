"""H17: in the book the day a name comes on Signal Strength, out the day it comes off; the card only adds. (Kris 12/13)
  py -m tools.study_h17_list_in_out
Base: enter at the add-day close at 1 unit, exit at the removal-day close (still on the list = marked at the last close).
Card add: +1 unit at the close of each day the card's entry setup shows while on the list (max 2 adds), same exit.
"""
import bisect, statistics as st, sys, pathlib, datetime as dt
from tools.study_h14_card import load, rng, gates

def main():
    adds, px, rg = load(); spy = px["SPY"]; sd = [b[0] for b in spy]
    ev = sorted((a, t, s, r) for t, s, a, r in adds if t in px)
    cut = ev[int(len(ev) * 2 / 3)][0]
    out = []; P = lambda *a: out.append(" ".join(str(x) for x in a))
    P(f"# H17 list in / list out, card adds only ({dt.date.today()})\n")
    for side in ("long", "short"):
        long = side == "long"; sign = 1 if long else -1
        for label, sel in (("ALL", lambda d: True), ("earlier two thirds", lambda d: d < cut), ("HOLD-OUT last third", lambda d: d >= cut)):
            base = []; ex = []; days = []; withadd = []; addonly = []; nadd = 0; open_n = 0
            for d, t, s, rem in ev:
                if s != side or not sel(d): continue
                bars = px[t]; dates = [b[0] for b in bars]
                i = bisect.bisect_left(dates, d)
                if i >= len(bars) or bars[i][0] != d: continue
                if rem:
                    j = bisect.bisect_left(dates, rem)
                    if j >= len(bars): j = len(bars) - 1
                else:
                    j = len(bars) - 1; open_n += 1
                if j <= i: continue
                r = sign * (bars[j][2] / bars[i][2] - 1) * 100
                a = bisect.bisect_left(sd, bars[i][0]); b = bisect.bisect_left(sd, bars[j][0])
                m = (spy[min(b, len(spy)-1)][2] / spy[a][2] - 1) * 100 if a < len(spy) else 0
                base.append(r); ex.append(r - sign * m); days.append(j - i)
                pnl = r; units = 1; k_adds = 0
                for k in range(i + 1, j):
                    gr = gates(bars, k, rng(rg, t, bars[k][0]), long)
                    if gr and all(gr[0].values()) and k_adds < 2:
                        ra = sign * (bars[j][2] / bars[k][2] - 1) * 100
                        pnl += ra; units += 1; k_adds += 1; addonly.append(ra)
                nadd += k_adds
                withadd.append(pnl)          # in % of ONE unit, so adds raise the stake
            if not base: continue
            f = lambda v: f"avg {st.mean(v):+.2f}% med {st.median(v):+.2f}% win {100*sum(x>0 for x in v)/len(v):.0f}%"
            P(f"## {side.upper()}, {label}: {len(base)} names ({open_n} still on the list, marked at the last close); median {st.median(days):.0f} sessions held")
            P(f"- In on the add day, out on the removal day: {f(base)}; total {sum(base):+.0f} units-%")
            P(f"- Same, minus SPY over the same days (for shorts: over shorting SPY): {f(ex)}")
            if addonly: P(f"- The card's adds on their own ({len(addonly)} adds on {nadd} tries): {f(addonly)}; total {sum(addonly):+.0f}")
            P(f"- Base plus card adds, total: {sum(withadd):+.0f} units-% (base alone {sum(base):+.0f})")
            for lo, hi in ((1, 5), (6, 14), (15, 40), (41, 999)):
                v = [x for x, n in zip(base, days) if lo <= n <= hi]
                if v: P(f"  - held {lo}-{hi if hi < 999 else '+'} sessions: n={len(v)} {f(v)}")
            P("")
    txt = "\n".join(out); p = pathlib.Path("data/reviews") / f"study_h17_{dt.date.today()}.md"
    p.write_text(txt, encoding="utf-8"); sys.stdout.reconfigure(encoding="utf-8"); print(txt)

if __name__ == "__main__":
    main()
