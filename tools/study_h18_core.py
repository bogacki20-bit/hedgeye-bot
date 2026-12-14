"""H18: list in at one unit, trade around a core to get larger, out when it comes off the list (Kris 12/14/2026).
  py -m tools.study_h18_core     -> prints and writes data/reviews/study_h18_<today>.md
Design is in docs/playbook/HYPOTHESIS_REGISTER.md (H18), written before this was run.
Arms: A core held | B core + trade around | B+T same, a close through the Trade stand-in closes all | R recycle, no core.
Second half (6/29/2026 on): ss_roster_history, stored MFR ranges ("real") and the 10-session stand-in beside them.
First half (10/2025 to 6/26/2026): data/stalk/ss_spells_from_mail.csv, stand-in ranges only, longs only.
P&L is in % of ONE unit of dollars; a unit bought at price p is 1/p shares.
"""
import bisect, csv, datetime as dt, pathlib, statistics as st, sys
from collections import defaultdict
from db_pg import get_conn
from tools.study_h14_card import rng
from tools.study_h17_stops import cloud

HAND = dt.date(2026, 6, 26); MAXU = 4


def load():
    D = dt.date.fromisoformat
    first = [(r["ticker"], "long", D(r["added_on"]), min(D(r["removed_on"]), HAND) if r["removed_on"] else None)
             for r in csv.DictReader(open("data/stalk/ss_spells_from_mail.csv", encoding="utf-8")) if r["known_start"] == "1" and D(r["added_on"]) < HAND]
    with get_conn() as c:
        cur = c.cursor()
        cur.execute("select ticker, coalesce(side,'long'), added_on, removed_on from ss_roster_history where add_source='delta' and added_on is not null")
        second = cur.fetchall()
        syms = sorted({r[0] for r in first} | {r[0] for r in second})
        cur.execute("select symbol, bar_date, close, adj_close from prices_daily where symbol = any(%s) and bar_date >= '2025-06-01' and close is not null order by 1,2", (syms,))
        px = defaultdict(list)
        for s, d, cl, a in cur.fetchall(): px[s].append((d, float(cl), float(a or cl)))
        cur.execute("select ticker, snapshot_date, range_low, range_high, trend_signal from v_clean_mfr_snapshots where ticker = any(%s) and range_low is not null and range_high is not null", (syms,))
        rg = defaultdict(dict)
        for t, d, lo, hi, tr in cur.fetchall(): rg[t][d] = (float(lo), float(hi), (tr or "").lower())
        cur.execute("select distinct on (ticker) ticker, hedgeye_bucket_0629 from v_screener")
        bucket = dict(cur.fetchall())
    return first, second, px, rg, bucket


def state(bars, k, rg, t, real):
    """(rp, trend_ok_long, trend_ok_short) on day k, or None."""
    c = bars[k][1]
    if real:
        r = rng(rg, t, bars[k][0])
        if not r or r[1] <= r[0]: return None
        return (c - r[0]) / (r[1] - r[0]), "bear" not in r[2], "bull" not in r[2]
    if k < 63: return None
    w = [b[1] for b in bars[k - 10:k]]; lo, hi = min(w), max(w)
    if hi <= lo: return None
    cl = cloud(bars, k)
    return (c - lo) / (hi - lo), c >= cl[0], c <= cl[1]


def sim(bars, i, j, rg, t, long, real, arm):
    """return (pnl in % of a unit, unit-days, adds, trims)."""
    sign = 1 if long else -1
    sh = 1 / bars[i][2]; units = 1; cash = -1.0; ud = 0; na = nt = 0; dead = False; lastp = bars[i][2]
    for k in range(i + 1, j):
        ud += units; p = bars[k][2]
        if arm == "A" or dead: continue
        if arm in ("P", "PT"):           # add only when it is working: 5% in favour of the last entry, no trims
            if arm == "PT":
                s = state(bars, k, rg, t, real)
                if s and ((long and s[0] < 0) or (not long and s[0] > 1)):
                    cash += sh * p; sh = 0; units = 0; dead = True; continue
            if units < MAXU and sign * (p / lastp - 1) >= 0.05:
                sh += 1 / p; cash -= 1; units += 1; na += 1; lastp = p
            continue
        s = state(bars, k, rg, t, real)
        if s is None: continue
        rp, okl, oks = s; up = bars[k][2] > bars[k - 1][2]; dn = bars[k][2] < bars[k - 1][2]
        if arm == "BT" and ((long and rp < 0) or (not long and rp > 1)):
            cash += sh * p; sh = 0; units = 0; dead = True; continue
        add = (dn and rp <= 0.35 and okl) if long else (up and rp >= 0.65 and oks)
        trim = (up and rp >= 0.85) if long else (dn and rp <= 0.35)
        floor = 0 if arm == "R" else 1
        if add and units < MAXU:
            sh += 1 / p; cash -= 1; units += 1; na += 1
        elif trim and units > floor:
            x = sh / units; sh -= x; cash += x * p; units -= 1; nt += 1
    ud += units
    cash += sh * bars[j][2]
    return sign * cash * 100, ud, na, nt


def run(P, title, spells, px, rg, bucket, real, sides=("long", "short")):
    ev = sorted((a, t, s, r) for t, s, a, r in spells if t in px)
    for side in sides:
        long = side == "long"
        pos = []
        for d, t, s, rem in ev:
            if s != side: continue
            bars = px[t]; dates = [b[0] for b in bars]
            i = bisect.bisect_left(dates, d)
            if i >= len(bars) or (bars[i][0] - d).days > 5 or i < 1: continue
            end = rem or (HAND if d < HAND else None)
            j = min(bisect.bisect_left(dates, end), len(bars) - 1) if end else len(bars) - 1
            if j <= i: continue
            b = bucket.get(t) or ""
            fights = ("short" in b) if long else ("long" in b)
            s0 = state(bars, i, rg, t, real); day = bars[i][2] / bars[i - 1][2] - 1
            chased = (s0 is not None and (s0[0] > 1 if long else s0[0] < 0)) or (day >= .03 if long else day <= -.03)
            pos.append((d, t, bars, i, j, fights or chased))
        if not pos: continue
        cut = pos[int(len(pos) * 2 / 3)][0]
        P(f"\n## {title}, {side.upper()}: {len(pos)} names ({'stored ranges' if real else '10-session stand-in ranges'}); hold-out starts {cut}\n")
        P("| arm | total | per name | names right | per 100 unit-days | adds | trims | earlier two thirds | hold-out third |")
        P("|---|---|---|---|---|---|---|---|---|")
        res = {}
        for arm, name in (("A", "A core, held"), ("B", "B core + trade around"), ("BT", "B+T, Trade break closes all"), ("R", "R recycle, no core"), ("P", "P core + add only when 5% in favour, no trims"), ("PT", "P+T, Trade break closes all")):
            v = [(p[0], *sim(p[2], p[3], p[4], rg, p[1], long, real, arm)) for p in pos]
            tot = sum(x[1] for x in v); ud = sum(x[2] for x in v); res[arm] = v
            e = sum(x[1] for x in v if x[0] < cut); h = sum(x[1] for x in v if x[0] >= cut)
            P(f"| {name} | {tot:+.0f} | {tot/len(v):+.2f}% | {100*sum(x[1]>0 for x in v)/len(v):.0f}% | {100*tot/ud:+.2f} | {sum(x[3] for x in v)} | {sum(x[4] for x in v)} | {e:+.0f} | {h:+.0f} |")
        ta = [b[1] - a[1] for a, b in zip(res["A"], res["B"])]
        P(f"\n- The trade-around part on its own (B minus A): total {sum(ta):+.0f}; it helped on {sum(x>0 for x in ta)} names, hurt on {sum(x<0 for x in ta)}, no trade on {sum(x==0 for x in ta)}")
        keep = [n for n, p in enumerate(pos) if not p[5]]
        if len(keep) < len(pos):
            for arm in ("A", "B"):
                v = [res[arm][n] for n in keep]; w = [res[arm][n] for n in range(len(pos)) if n not in set(keep)]
                P(f"- Skip filter, arm {arm}: kept {len(v)} names {sum(x[1] for x in v)/len(v):+.2f}% a name (total {sum(x[1] for x in v):+.0f}); skipped {len(w)} names {sum(x[1] for x in w)/len(w):+.2f}% a name")


def main():
    first, second, px, rg, bucket = load()
    out = []; P = lambda *a: out.append(" ".join(str(x) for x in a))
    P(f"# H18: list in, trade around a core, out on removal ({dt.date.today()})")
    run(P, "SECOND HALF (6/29 to 12/11/2026)", second, px, rg, bucket, True)
    run(P, "SECOND HALF, same names with the stand-in", second, px, rg, bucket, False)
    run(P, "FIRST HALF (10/2025 to 6/26/2026)", first, px, rg, bucket, False, sides=("long",))
    txt = "\n".join(out); p = pathlib.Path("data/reviews") / f"study_h18_{dt.date.today()}.md"
    p.write_text(txt, encoding="utf-8"); sys.stdout.reconfigure(encoding="utf-8"); print(txt)


if __name__ == "__main__":
    main()
