"""H17 third cut: split the Signal Strength adds by what the add day looked like (Kris 12/14: "Yes, split them").
  py -m tools.study_h17_split     -> prints and writes data/reviews/study_h17_split_<today>.md

Each add: one unit in at the add-day close. Two results per name: out at the list removal ("list"), and out at
the first card stop or the removal ("stops", as in tools/study_h17_stops.py). Everything in a split is known at
the add-day close, except "on a Position Monitor now", which is today's list and is marked as hindsight.
A group only counts if it has 15+ names AND the same sign in the earlier two thirds and the hold-out third.
About 45 groups are cut here, so two or three will look good by luck alone.
"""
import bisect, datetime as dt, pathlib, statistics as st, sys
from db_pg import get_conn
from tools.study_h14_card import load, rng
from tools.study_h17_stops import run


def extra():
    with get_conn() as c:
        cur = c.cursor()
        cur.execute("select symbol, bar_date, close from prices_daily where symbol in ('^VXN','^VIX') and bar_date >= '2026-03-01' order by 1,2")
        vol = {}
        for s, d, cl in cur.fetchall(): vol.setdefault(s, []).append((d, float(cl)))
        cur.execute("select effective_at::date, monthly_quad, quarterly_quad from quad_regime_history order by effective_at")
        quad = cur.fetchall()
        cur.execute("select distinct on (ticker) ticker, gics_sector, hedgeye_bucket_0629 from v_screener")
        sec = {t: (g, b) for t, g, b in cur.fetchall()}
        cur.execute("select ticker, snapshot_date, momentum_signal from v_clean_mfr_snapshots where momentum_signal is not null")
        mom = {}
        for t, d, m in cur.fetchall(): mom.setdefault(t, {})[d] = m
        cur.execute("select distinct ticker, side from hedgeye_position_monitor_snapshot")
        pm = {}
        for t, s in cur.fetchall(): pm.setdefault(t, set()).add(s)
        cur.execute("select ticker, coalesce(side,'long'), added_on from ss_roster_history where added_on is not null")
        prior = {}
        for t, s, a in cur.fetchall(): prior.setdefault((t, s), []).append(a)
    return vol, quad, sec, mom, pm, prior


def asof(series, d):
    i = bisect.bisect_right([x[0] for x in series], d) - 1
    return series[i] if i >= 0 else None


def main():
    adds, px, rg = load(); vol, quad, sec, mom, pm, prior = extra()
    spy = px["SPY"]; sd = [b[0] for b in spy]
    ev = sorted((a, t, s, r) for t, s, a, r in adds if t in px)
    cut = ev[int(len(ev) * 2 / 3)][0]
    out = []; P = lambda *a: out.append(" ".join(str(x) for x in a))
    P(f"# H17 third cut: adds split by add-day conditions ({dt.date.today()}); hold-out starts {cut}\n")
    for side in ("long", "short"):
        long = side == "long"; sign = 1 if long else -1
        stops = {"pct5", "trade", "trend"} if long else {"pct4", "trade", "trend"}
        rows = []
        for d, t, s, rem in ev:
            if s != side: continue
            bars = px[t]; dates = [b[0] for b in bars]
            i = bisect.bisect_left(dates, d)
            if i >= len(bars) or bars[i][0] != d: continue
            j = min(bisect.bisect_left(dates, rem), len(bars) - 1) if rem else len(bars) - 1
            if j <= i: continue
            base = sign * (bars[j][2] / bars[i][2] - 1) * 100
            stp = run(bars, i, j, rg, t, long, stops)[0]
            g = {}
            v = asof(vol.get("^VXN", []), d); g["VXN at the add"] = None if not v else ("under 20" if v[1] < 20 else "20 to 29" if v[1] < 30 else "30+")
            v = asof(vol.get("^VIX", []), d); g["VIX at the add"] = None if not v else ("under 16" if v[1] < 16 else "16 to 19" if v[1] < 20 else "20 to 29" if v[1] < 30 else "30+")
            q = asof(quad, d); g["monthly Quad at the add"] = q[1] if q else None; g["quarterly Quad at the add"] = q[2] if q else None
            a = bisect.bisect_right(sd, d) - 1
            if a >= 50:
                g["SPY vs its 50-day average"] = "above" if spy[a][2] > st.mean(x[2] for x in spy[a - 49:a + 1]) else "below"
                r20 = spy[a][2] / spy[a - 20][2] - 1
                g["SPY last 20 sessions"] = "up 3%+" if r20 >= .03 else "up 0-3%" if r20 >= 0 else "down 0-3%" if r20 > -.03 else "down 3%+"
            se = sec.get(t, (None, None)); g["sector"] = se[0]; g["Hedgeye bucket"] = se[1]
            r0 = rng(rg, t, d)
            if r0 and r0[1] > r0[0]:
                rp = (bars[i][1] - r0[0]) / (r0[1] - r0[0])
                g["range position on the add day"] = "under 0.35" if rp <= .35 else "0.35 to 0.65" if rp < .65 else "0.65 to 1.0" if rp <= 1 else "above the range"
                tr = r0[2]; g["MFR trend on the add day"] = "bullish" if "bull" in tr else "bearish" if "bear" in tr else "neutral"
            m = None
            for k in range(4):
                m = mom.get(t, {}).get(d - dt.timedelta(days=k))
                if m: break
            if m: g["MFR momentum on the add day"] = m.replace("momentum", "")
            if i >= 21:
                r1 = bars[i][2] / bars[i - 21][2] - 1
                g["name's last month before the add"] = "down 5%+" if r1 <= -.05 else "down 0-5%" if r1 < 0 else "up 0-10%" if r1 < .10 else "up 10%+"
            if i >= 1:
                r1 = bars[i][2] / bars[i - 1][2] - 1
                g["name's move on the add day"] = "down 1%+" if r1 <= -.01 else "flat" if r1 < .01 else "up 1-3%" if r1 < .03 else "up 3%+"
            g["time on the list before"] = "first time" if min(prior.get((t, side), [d])) >= d else "re-add"
            g["on a Position Monitor now (HINDSIGHT)"] = ("same side" if side in pm.get(t, ()) else "other side") if t in pm else "not on one"
            g["weekday of the add"] = d.strftime("%a")
            rows.append((d, t, base, stp, g))
        P(f"## {side.upper()} adds: {len(rows)} names; list only avg {st.mean(r[2] for r in rows):+.2f}%, with card stops {st.mean(r[3] for r in rows):+.2f}%")
        keys = []
        for r in rows:
            for k in r[4]:
                if k not in keys: keys.append(k)
        good = []
        for k in keys:
            P(f"\n**{k}**\n\n| group | names | list only | right | with card stops | earlier two thirds (stops) | hold-out (stops) |\n|---|---|---|---|---|---|---|")
            vals = {}
            for r in rows:
                v = r[4].get(k)
                if v is not None: vals.setdefault(v, []).append(r)
            for v, rs in sorted(vals.items(), key=lambda x: -len(x[1])):
                if len(rs) < 5: continue
                e = [r[3] for r in rs if r[0] < cut]; h = [r[3] for r in rs if r[0] >= cut]
                fm = lambda x: f"{st.mean(x):+.2f}% (n={len(x)})" if x else "-"
                P(f"| {v} | {len(rs)} | {st.mean(r[2] for r in rs):+.2f}% | {100*sum(r[2]>0 for r in rs)/len(rs):.0f}% | {st.mean(r[3] for r in rs):+.2f}% | {fm(e)} | {fm(h)} |")
                if len(rs) >= 15 and len(e) >= 5 and len(h) >= 5 and st.mean(e) > 0 and st.mean(h) > 0:
                    good.append(f"{k} = {v}: {len(rs)} names, stops {st.mean(r[3] for r in rs):+.2f}%, list only {st.mean(r[2] for r in rs):+.2f}%, earlier {st.mean(e):+.2f}% (n={len(e)}), hold-out {st.mean(h):+.2f}% (n={len(h)})")
        P(f"\n**Groups of 15+ names positive in BOTH periods (with card stops):** " + ("none" if not good else ""))
        for x in good: P(f"- {x}")
        P("")
    txt = "\n".join(out); p = pathlib.Path("data/reviews") / f"study_h17_split_{dt.date.today()}.md"
    p.write_text(txt, encoding="utf-8"); sys.stdout.reconfigure(encoding="utf-8"); print(txt)


if __name__ == "__main__":
    main()
