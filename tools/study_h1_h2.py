"""Back-test of H1 (street-fighter: reduce when the range steps against, add back when it turns) and H2 (add at
the extreme), exactly as written in docs/playbook/HYPOTHESIS_REGISTER.md on 12/6/2026. Read-only.

    py -m tools.study_h1_h2            # prints the tables and writes data/reviews/study_h1_h2_<date>.md
"""
from __future__ import annotations

import datetime as dt
import os
import statistics as st
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOLDOUT = dt.date(2026, 7, 1)
# Risk Range row -> (symbol whose close sits in the range, symbol traded, upside down)
VIA = {"SPX": ("^GSPC", "SPY", False), "COMPQ": ("^IXIC", "QQQ", False), "RUT": ("^RUT", "IWM", False),
       "WTIC": ("CL=F", "USO", False), "COPPER": ("HG=F", "CPER", False), "GOLD": ("GC=F", "GLD", False),
       "SILVER": ("SI=F", "SLV", False), "NATGAS": ("NG=F", "UNG", False), "BITCOIN": ("BTC-USD", "BTC-USD", False),
       "UST30Y": ("^TYX", "TLT", True), "UST10Y": ("^TNX", "IEF", True)}
SKIP = {"VIX", "USD", "DAX", "NIKK", "SSEC", "KOSPI", "BSE", "BRENT", "UST2Y"}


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
        cur.execute("select symbol, bar_date, close from prices_daily where symbol = any(%s) and bar_date >= '2023-04-01'",
                    (list(need),))
        px = defaultdict(dict)
        for s, d, cl in cur.fetchall():
            px[s][d] = float(cl)
    return rr, px


def series(t, rows, px):
    """Per day: date, trend as it reads for the TRADED asset, range low/top and position in asset terms, trade close."""
    sig, trd, inv = VIA.get(t, (t, t, False))
    if not px.get(sig) or not px.get(trd):
        return None, trd
    out = []
    for d, tr, lo, hi in rows:
        s, p = px[sig].get(d), px[trd].get(d)
        if s is None or p is None or hi <= lo:
            continue
        rp = (s - lo) / (hi - lo)
        if inv:     # a yield row read for its bond fund: flip everything
            tr = {"BULLISH": "BEARISH", "BEARISH": "BULLISH"}.get(tr, tr)
            lo, hi, rp = -hi, -lo, 1 - rp
        out.append((d, tr, lo, hi, rp, p))
    return out, trd


def h1(s, n, turn):
    """Episodes: (side, start date, reduce px, add-back date, add-back px, saving %)."""
    eps, i = [], 1
    run_dn = run_up = 0
    while i < len(s):
        d, tr, lo, hi, rp, p = s[i]
        _, _, plo, phi, _, _ = s[i - 1]
        gap = (d - s[i - 1][0]).days > 5            # the row left the sheet for a while: reset the count
        run_dn = 0 if gap else (run_dn + 1 if lo < plo and hi < phi else 0)
        run_up = 0 if gap else (run_up + 1 if lo > plo and hi > phi else 0)
        side = "long" if run_dn >= n and tr == "BULLISH" else "short" if run_up >= n and tr == "BEARISH" else None
        if side:
            j = i + 1
            while j < len(s):
                _, _, lo2, hi2, _, p2 = s[j]
                _, _, plo2, phi2, _, _ = s[j - 1]
                if side == "long":
                    turned = lo2 > plo2 and (turn == "T1" or hi2 > phi2)
                else:
                    turned = hi2 < phi2 and (turn == "T1" or lo2 < plo2)
                if turned:
                    sav = (p - p2) / p * 100 if side == "long" else (p2 - p) / p * 100
                    eps.append((side, d, p, s[j][0], p2, sav, (s[j][0] - d).days))
                    break
                j += 1
            i = j + 1
            run_dn = run_up = 0
            continue
        i += 1
    return eps


def h2(s):
    """Pieces: (side, entry date, entry px, exit date, exit px, return %, sessions held)."""
    out, i = [], 0
    while i < len(s):
        d, tr, lo, hi, rp, p = s[i]
        side = "long" if tr == "BULLISH" and rp < 0 else "short" if tr == "BEARISH" and rp > 1 else None
        if side:
            j = i + 1
            while j < len(s) and j - i < 10:
                r2 = s[j][4]
                if (side == "long" and r2 >= 0.5) or (side == "short" and r2 <= 0.5):
                    break
                j += 1
            if j >= len(s):
                break
            p2 = s[j][5]
            ret = (p2 / p - 1) * 100 if side == "long" else (1 - p2 / p) * 100
            out.append((side, d, p, s[j][0], p2, ret, j - i))
            i = j + 1
            continue
        i += 1
    return out


def stats(vals):
    if not vals:
        return "none"
    n, m = len(vals), st.mean(vals)
    t = m / (st.stdev(vals) / n ** 0.5) if n > 2 and st.stdev(vals) > 0 else 0
    return (f"n {n:4d} | helped {sum(v > 0 for v in vals) / n * 100:3.0f}% | avg {m:+.2f}% | median {st.median(vals):+.2f}%"
            f" | t {t:+.1f}{'  (under 30: too few)' if n < 30 else ''}")


def main() -> int:
    rr, px = load()
    S, used, missing = {}, [], []
    for t, rows in rr.items():
        s, trd = series(t, rows, px)
        if s and len(s) > 60:
            S[t] = (s, trd)
            used.append(f"{t}→{trd}" if trd != t else t)
        else:
            missing.append(t)
    L = [f"# H1 and H2 back-test, run {dt.datetime.now():%m/%d/%Y %H:%M}", "",
         "As registered in docs/playbook/HYPOTHESIS_REGISTER.md before any result. Read-only. "
         f"Names ({len(used)}): {', '.join(sorted(used))}. No usable prices or too short: {', '.join(sorted(missing)) or 'none'}.", ""]
    L += ["## H1. Reduce half when the range steps against the position, add back when it turns",
          "Saving = how much lower the half was bought back than it was sold (short: re-shorted higher). Minus = the "
          "half came back at a WORSE price than it left.", ""]
    for n in (2, 3):
        for turn in ("T1", "T2"):
            eps = {t: h1(s, n, turn) for t, (s, _) in S.items()}
            L.append(f"**N = {n} days, turn = {turn}**")
            for side in ("long", "short"):
                for label, keep in (("study period (to 6/30/2026)", lambda e: e[1] < HOLDOUT),
                                    ("HOLDOUT (7/1/2026 on)", lambda e: e[1] >= HOLDOUT)):
                    v = [e[5] for es in eps.values() for e in es if e[0] == side and keep(e)]
                    L.append(f"- {side:5s} {label}: {stats(v)}")
            days = [e[6] for es in eps.values() for e in es]
            L.append(f"- time out of the half: median {st.median(days):.0f} calendar days, longest {max(days)}" if days else "")
            if "UST30Y" in eps:
                tl = [e for e in eps["UST30Y"] if e[0] == "long"]
                L.append(f"- TLT longs alone: {stats([e[5] for e in tl])}")
                if n == 2 and turn == "T1":
                    L.append("  - last TLT episodes: " + "; ".join(
                        f"sold half {e[1]:%m/%d/%y} at {e[2]:.2f}, back {e[3]:%m/%d} at {e[4]:.2f} ({e[5]:+.1f}%)" for e in tl[-6:]))
            L.append("")
    L += ["## H2. Add a half step when a bullish name closes below the range low (short: bearish, above the top)",
          "The piece is closed at the middle of the range or after 10 sessions.", ""]
    pcs = {t: h2(s) for t, (s, _) in S.items()}
    for side in ("long", "short"):
        for label, keep in (("study period (to 6/30/2026)", lambda e: e[1] < HOLDOUT),
                            ("HOLDOUT (7/1/2026 on)", lambda e: e[1] >= HOLDOUT)):
            v = [e[5] for es in pcs.values() for e in es if e[0] == side and keep(e)]
            L.append(f"- {side:5s} {label}: {stats(v)}")
    if "UST30Y" in pcs:
        tl = [e for e in pcs["UST30Y"] if e[0] == "long"]
        L.append(f"- TLT longs alone: {stats([e[5] for e in tl])}")
        L.append("  - last TLT pieces: " + "; ".join(
            f"bought {e[1]:%m/%d/%y} at {e[2]:.2f}, out {e[3]:%m/%d} at {e[4]:.2f} ({e[5]:+.1f}%, {e[6]} sessions)" for e in tl[-6:]))
    L += ["", "Tests run: 10 (H1: 4 variants x 2 sides; H2: 2 sides). With 10 tests, one can look good by luck alone."]
    text = "\n".join(x for x in L if x is not None)
    print(text)
    out = os.path.join(ROOT, "data", "reviews", f"study_h1_h2_{dt.date.today():%Y-%m-%d}.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(f"\nwritten: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
