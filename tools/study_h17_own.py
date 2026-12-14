"""H17 fourth cut: Kris's OWN long trading in Signal Strength names, rotation included (Kris 12/14: "are you
taking into account us rotating the capital, I have done well with Signal Strength on the long side").
  py -m tools.study_h17_own     -> prints and writes data/reviews/study_h17_own_<today>.md (LOCAL: his trades)

For every Signal Strength LONG spell (add day to removal day; seed rows start 6/26) in a name he traded long:
  his P&L = sells - buys inside the spell + shares held at the end x end close - shares held at the start x start close.
  That counts every trim and re-buy, so rotation is in the number.
  peak = the most dollars he had in the name during the spell (at cost of the day's close).
  hold = what the same peak dollars would have made bought at the spell's start close and held to its end.
Also the same sums for his long trading in names while they were NOT on the list, for a base.
"""
import bisect, csv, datetime as dt, pathlib, statistics as st, sys
from collections import defaultdict
from db_pg import get_conn

CUT = dt.date(2026, 10, 30)
PRE = "--pre" in sys.argv          # first half: spells rebuilt from the mailbox (tools.ss_rebuild_from_mail), 10/6/2025 to 6/26/2026
HAND = dt.date(2026, 6, 26)
if PRE: CUT = dt.date(2026, 2, 1)


def main():
    with get_conn() as c:
        cur = c.cursor()
        cur.execute("select symbol, run_date, action_raw, action_type, quantity, amount from book_activity where not is_option and symbol is not null "
                    "and action_type in ('buy','sell','reinvest') and quantity is not null and quantity<>0 and amount is not null and amount<>0 order by run_date, id")
        act = defaultdict(list)
        for s, d, raw, typ, q, amt in cur.fetchall():
            if "SHORT" in (raw or "").upper(): continue
            buy = typ in ("buy", "reinvest")
            act[s].append((d, abs(float(q)) * (1 if buy else -1), abs(float(amt)) * (-1 if buy else 1)))
        cur.execute("select ticker, added_on, removed_on, add_source from ss_roster_history where coalesce(side,'long')='long' and added_on is not null order by 1,2")
        spells = sorted(set(cur.fetchall()))
        if PRE:
            D = dt.date.fromisoformat; spells = []
            for r in csv.DictReader(open("data/stalk/ss_spells_from_mail.csv", encoding="utf-8")):
                a = D(r["added_on"]); e = D(r["removed_on"]) if r["removed_on"] else None
                if a >= HAND: continue
                spells.append((r["ticker"], a, min(e, HAND) if e else HAND, "delta" if r["known_start"] == "1" else "seed"))
        for s_ in act: act[s_].sort(key=lambda e: (e[0], e[1] < 0))   # same day: buys before sells
        syms = sorted(set(act))
        cur.execute("select symbol, bar_date, close from prices_daily where symbol = any(%s) and bar_date >= %s and close is not null order by 1,2", (syms, dt.date(2025, 9, 1) if PRE else dt.date(2026, 6, 1)))
        px = defaultdict(list)
        for s, d, cl in cur.fetchall(): px[s].append((d, float(cl)))
    last = HAND if PRE else max(b[-1][0] for b in px.values())

    def close_on(s, d):
        b = px.get(s)
        if not b: return None
        i = bisect.bisect_right([x[0] for x in b], d) - 1
        return b[i][1] if i >= 0 else None

    def window(s, d0, d1):
        """his long result in s from d0 close to d1 close."""
        ev = act.get(s, [])
        q0 = max(0.0, sum(q for d, q, _ in ev if d <= d0))
        inside = [(d, q, cash) for d, q, cash in ev if d0 < d <= d1]
        if q0 < 1e-6 and not inside: return None
        p0, p1 = close_on(s, d0), close_on(s, d1)
        if not p0 or not p1: return None
        q = q0; peak = q0 * p0; cash = 0.0; nb = ns = 0; bad = False
        for d, dq, c in inside:
            if q + dq < -0.5: bad = True
            q = max(0.0, q + dq); cash += c
            nb += dq > 0; ns += dq < 0
            pc = close_on(s, d) or p1
            peak = max(peak, q * pc)
        if peak < 25 or bad: return None   # bad = sold more than the file shows he held (split or missing history)
        pl = cash + q * p1 - q0 * p0
        return {"sym": s, "start": d0, "end": d1, "pl": pl, "peak": peak, "ret": 100 * pl / peak, "hold": 100 * (p1 / p0 - 1),
                "buys": nb, "sells": ns, "days": (d1 - d0).days}

    on = []; onspans = defaultdict(list)
    for t, a, r, src in spells:
        onspans[t].append((a, r or last))
        w = window(t, a, r or last)
        if w: w["seed"] = src == "seed"; w["open"] = r is None or (PRE and r >= HAND); on.append(w)
    # off-list base: each traded name, the stretches between its spells, from 6/26
    off = []
    start = dt.date(2025, 10, 6) if PRE else dt.date(2026, 6, 26)
    for s in syms:
        t0 = start
        for a, r in sorted(onspans.get(s, [])) + [(last, last)]:
            if a > t0:
                w = window(s, t0, a)
                if w: off.append(w)
            t0 = max(t0, r)

    out = []; P = lambda *a: out.append(" ".join(str(x) for x in a))

    def line(name, W):
        if not W: P(f"| {name} | 0 | - | - | - | - | - | - |"); return
        pk = sum(w["peak"] for w in W); pl = sum(w["pl"] for w in W); hold = sum(w["peak"] * w["hold"] / 100 for w in W)
        P(f"| {name} | {len(W)} | ${pl:+,.0f} | {100*pl/pk:+.2f}% | {100*sum(w['pl']>0 for w in W)/len(W):.0f}% | ${hold:+,.0f} ({100*hold/pk:+.2f}%) | ${pl-hold:+,.0f} | {st.median(w['buys']+w['sells'] for w in W):.0f} |")

    P(f"# H17 {'fifth cut (10/6/2025 to 6/26/2026, list rebuilt from the mailbox)' if PRE else 'fourth cut'}: his own long trading in Signal Strength names, rotation counted ({dt.date.today()}; prices to {last})\n")
    P("| group | name-spells | his P&L | on peak dollars | spells he made money | same peak dollars bought at the start and held | rotation added | median trades a spell |")
    P("|---|---|---|---|---|---|---|---|")
    line("ON the long list, all", on)
    line(f"ON, spell started before {CUT:%m/%d/%y}", [w for w in on if w["start"] < CUT])
    line(f"ON, spell started {CUT:%m/%d/%y} or later", [w for w in on if w["start"] >= CUT])
    if PRE:
        for y, m in ((2025, 10), (2025, 11), (2025, 12), (2026, 1), (2026, 2), (2026, 3), (2026, 4), (2026, 5), (2026, 6)):
            line(f"ON, spell started {y}-{m:02d}", [w for w in on if (w["start"].year, w["start"].month) == (y, m)])
    line("ON, dated adds only (not seed rows)", [w for w in on if not w["seed"]])
    line("ON, still on the list", [w for w in on if w["open"]])
    line("ON, removed", [w for w in on if not w["open"]])
    line("ON, he traded 4+ times in the spell", [w for w in on if w["buys"] + w["sells"] >= 4])
    line("ON, he traded 1-3 times", [w for w in on if 1 <= w["buys"] + w["sells"] <= 3])
    line("ON, name fell over the spell", [w for w in on if w["hold"] < 0])
    line("ON, name rose over the spell", [w for w in on if w["hold"] >= 0])
    line("OFF the list (same period, all his other long trading)", off)
    P("")
    P("Best and worst ON spells: " + "; ".join(f"{w['sym']} ${w['pl']:+,.0f} (name {w['hold']:+.1f}%)" for w in sorted(on, key=lambda w: -w["pl"])[:6])
      + " ... " + "; ".join(f"{w['sym']} ${w['pl']:+,.0f} (name {w['hold']:+.1f}%)" for w in sorted(on, key=lambda w: w["pl"])[:6]))
    txt = "\n".join(out); p = pathlib.Path("data/reviews") / f"study_h17_own_{'pre_' if PRE else ''}{dt.date.today()}.md"
    p.write_text(txt, encoding="utf-8"); sys.stdout.reconfigure(encoding="utf-8"); print(txt)


if __name__ == "__main__":
    main()
