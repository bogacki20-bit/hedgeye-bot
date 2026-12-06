"""S1: where the money has come from in Kris's own fills. As registered in docs/playbook/HYPOTHESIS_REGISTER.md
on 12/6/2026 before any result. Read-only.

    py -m tools.study_s1_fills        # writes data/reviews/study_s1_fills_<date>.md (local: it holds his fills)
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
ACCT = {"X96383748": "Individual", "244859926": "Rollover", "245734604": "Roth"}


def load():
    sys.path.insert(0, ROOT)
    from db_pg import get_conn
    with get_conn() as c, c.cursor() as cur:
        cur.execute("select ticker, account_number, run_date, side, action, price, abs(amount), rp_at_fill, trend_at_fill "
                    "from fills where price > 0 and amount is not null")
        F = cur.fetchall()
        syms = list({f[0] for f in F} | {"SPY"})
        cur.execute("select symbol, bar_date, close from prices_daily where symbol = any(%s) and bar_date >= '2025-12-15' "
                    "order by symbol, bar_date", (syms,))
        px = defaultdict(lambda: ([], []))
        for s, d, cl in cur.fetchall():
            px[s][0].append(d)
            px[s][1].append(float(cl))
    return F, px


def fwd(px, s, d, n):
    """close n sessions after date d, or None."""
    if s not in px:
        return None
    ds, cs = px[s]
    i = bisect.bisect_left(ds, d)
    if i >= len(ds) or ds[i] != d or i + n >= len(ds):
        return None
    return cs[i + n], cs[i]


def band(rp):
    if rp is None:
        return "no stamp"
    return ("below the low" if rp < 0 else "0-0.15" if rp < 0.15 else "0.15-0.35" if rp < 0.35 else
            "0.35-0.65" if rp < 0.65 else "0.65-0.85" if rp < 0.85 else "0.85 and up")


def trend(t):
    t = (t or "").upper()
    return "bullish" if "BULL" in t else "bearish" if "BEAR" in t else "neutral" if "NEUT" in t else "no stamp"


def line(name, rows):
    """rows: (date, usd, {5: (ret, excess), 10: ..., 20: ...})"""
    out = []
    for label, keep in (("to 9/30", lambda r: r[0] < HOLD), ("10/1 on", lambda r: r[0] >= HOLD)):
        R = [r for r in rows if keep(r)]
        cells = []
        for n in (5, 10, 20):
            v = [(r[2][n], r[1]) for r in R if r[2].get(n)]
            if len(v) < 20:
                cells.append(f"{n}d: too few ({len(v)})")
                continue
            w = sum(u for _, u in v)
            cells.append(f"{n}d: {st.mean(x[0] for x, _ in v):+.2f}% (vs SPY avg {st.mean(x[1] for x, _ in v):+.2f}%, "
                         f"median {st.median(x[1] for x, _ in v):+.2f}%, $-wtd {sum(x[1] * u for x, u in v) / w:+.2f}%, "
                         f"won {sum(x[1] > 0 for x, _ in v) / len(v) * 100:.0f}%)")
        out.append(f"  - {label}: n {len(R)}, ${sum(r[1] for r in R):,.0f} | " + " | ".join(cells))
    return [f"- **{name}**"] + out


def main() -> int:
    F, px = load()
    ent, ex, bad = [], [], set()
    for t, acct, d, side, action, p, usd, rp, tr in F:
        p, usd = float(p), float(usd)
        res = {}
        for n in (5, 10, 20):
            a, b = fwd(px, t, d, n), fwd(px, "SPY", d, n)
            if not a or not b:
                continue
            if abs(a[1] / p - 1) > 0.10:      # fill price and that day's close disagree: a split or a bad symbol
                bad.add((t, d))
                res = {}
                break
            sgn = 1 if side == "long" else -1
            r = (a[0] / p - 1) * 100 * sgn
            res[n] = (r, r - (b[0] / b[1] - 1) * 100 * sgn)
        if not res and (t, d) in bad:
            continue
        row = (d, usd, res, side, action, None if rp is None else float(rp), trend(tr), ACCT.get(acct, acct[-4:]))
        (ent if action in ("open", "add") else ex).append(row)
    L = [f"# S1: Kris's own fills, run {dt.datetime.now():%m/%d/%Y %H:%M}", "",
         "Entries: the move in the trade's direction after the fill; 'vs SPY' takes out the market's move; '$-wtd' weights "
         "by dollars; 'won' = beat SPY. Exits: the move in the OLD position's direction after the fill "
         "(plus = it kept going your way, so the exit was early).", "",
         f"{len(ent)} entries, {len(ex)} exits, 1/2/2026 to 12/1/2026. Left out: {len(bad)} ticker-days where the fill price "
         "and that day's close differ by more than 10% (a split or a wrong symbol).", ""]

    def cut(title, rows, key, order=None):
        L.append(f"## {title}")
        g = defaultdict(list)
        for r in rows:
            g[key(r)].append(r)
        for k in (order or sorted(g)):
            if k in g:
                L.extend(line(k, g[k]))
        L.append("")

    cut("1. Side and action", ent, lambda r: f"{r[3]} {r[4]}")
    bands = ["below the low", "0-0.15", "0.15-0.35", "0.35-0.65", "0.65-0.85", "0.85 and up", "no stamp"]
    for s in ("long", "short"):
        cut(f"2. Range position at the fill, {s} entries", [r for r in ent if r[3] == s], lambda r: band(r[5]), bands)
        cut(f"3. Trend at the fill, {s} entries", [r for r in ent if r[3] == s], lambda r: r[6])
    def card(r):
        if r[5] is None or r[6] == "no stamp":
            return "no stamp"
        ok = (r[3] == "long" and r[6] == "bullish" and r[5] < 0.35) or (r[3] == "short" and r[6] == "bearish" and r[5] > 0.65)
        return f"{r[3]}: with the trend, right end of the range" if ok else f"{r[3]}: everything else"
    cut("4. With the trend and at the right end of the range, against the rest", ent, card)
    cut("5. Account (entries)", ent, lambda r: f"{r[7]} {r[3]}")
    for s in ("long", "short"):
        cut(f"6. Exits of {s}s by range position (plus = the name kept going your way after you got out)",
            [r for r in ex if r[3] == s], lambda r: band(r[5]), bands)
    text = "\n".join(L)
    print(text)
    with open(os.path.join(ROOT, "data", "reviews", f"study_s1_fills_{dt.date.today():%Y-%m-%d}.md"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
