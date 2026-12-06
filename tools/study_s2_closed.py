"""S2: closed-trade profit by days held and position size, from the Fidelity activity. As registered in
docs/playbook/HYPOTHESIS_REGISTER.md on 12/6/2026 before any result. Read-only.

    py -m tools.study_s2_closed      # writes data/reviews/study_s2_closed_<date>.md (local: his trades)
"""
from __future__ import annotations

import datetime as dt
import os
import statistics as st
import sys
from collections import defaultdict, deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOLD = dt.date(2026, 10, 1)
ACCT = {"X96383748": "Individual", "244859926": "Rollover", "245734604": "Roth"}


def load():
    sys.path.insert(0, ROOT)
    from db_pg import get_conn
    with get_conn() as c, c.cursor() as cur:
        cur.execute("select account_number, symbol, run_date, action_raw, action_type, quantity, amount from book_activity "
                    "where not is_option and symbol is not null and action_type in ('buy','sell','reinvest') "
                    "and quantity is not null and quantity <> 0 and amount is not null and amount <> 0 order by run_date, id")
        return cur.fetchall()


def match(rows):
    g = defaultdict(list)
    for a, s, d, raw, typ, q, amt in rows:
        raw = raw.upper()
        kind = ("short_open" if "SHORT SALE" in raw else "short_close" if "SHORT COVER" in raw else
                "long_open" if typ in ("buy", "reinvest") else "long_close")
        g[(a, s)].append((d, 0 if kind.endswith("open") else 1, kind, abs(float(q)), abs(float(amt))))
    out, orphan, split = [], 0, 0
    for (a, s), ev in g.items():
        ev.sort(key=lambda e: (e[0], e[1]))
        lots = {"long": deque(), "short": deque()}
        for d, _, kind, q, usd in ev:
            side = kind.split("_")[0]
            px = usd / q
            if kind.endswith("open"):
                held = sum(l[1] * l[2] for l in lots[side]) + usd
                lots[side].append([d, q, px, held])
                continue
            while q > 1e-6:
                if not lots[side]:
                    orphan += 1
                    break
                l = lots[side][0]
                n = min(q, l[1])
                ret = (px / l[2] - 1) * (1 if side == "long" else -1)
                if abs(ret) > 0.70:
                    split += 1
                else:
                    out.append({"acct": ACCT.get(a, a[-4:]), "sym": s, "side": side, "open": l[0], "close": d,
                                "days": (d - l[0]).days, "cost": n * l[2], "pl": n * l[2] * ret, "ret": ret * 100, "held": l[3]})
                l[1] -= n
                q -= n
                if l[1] <= 1e-6:
                    lots[side].popleft()
    return out, orphan, split


def dband(n):
    return ("same day" if n == 0 else "1-2 days" if n <= 2 else "3-5 days" if n <= 5 else "6-10 days" if n <= 10 else
            "11-20 days" if n <= 20 else "21-60 days" if n <= 60 else "over 60 days")


def sband(u):
    return ("under $100" if u < 100 else "$100-250" if u < 250 else "$250-500" if u < 500 else
            "$500-1,000" if u < 1000 else "over $1,000")


def cell(P):
    if not P:
        return "none"
    cost = sum(p["cost"] for p in P)
    return (f"n {len(P):5d} | ${sum(p['pl'] for p in P):+9,.0f} | won {sum(p['pl'] > 0 for p in P) / len(P) * 100:3.0f}% | "
            f"avg {st.mean(p['ret'] for p in P):+.2f}% | per $100 put to work {sum(p['pl'] for p in P) / cost * 100:+.2f}")


def main() -> int:
    P, orphan, split = match(load())
    L = [f"# S2: closed pieces by days held and position size, run {dt.datetime.now():%m/%d/%Y %H:%M}", "",
         f"{len(P)} closed pieces, 7/1/2025 to 12/4/2026. Left out: {orphan} sells or covers with no matching open in the files, "
         f"{split} pairs with a move beyond 70% (splits). Each line: earlier period (closed to 9/30/2026) then the check period (10/1 on).", ""]

    def cut(title, key, order, rows=P):
        L.append(f"## {title}")
        g = defaultdict(list)
        for p in rows:
            g[key(p)].append(p)
        for k in (order or sorted(g)):
            if k in g:
                L.append(f"- **{k}**")
                L.append(f"  - to 9/30: {cell([p for p in g[k] if p['close'] < HOLD])}")
                L.append(f"  - 10/1 on: {cell([p for p in g[k] if p['close'] >= HOLD])}")
        L.append("")

    D = ["same day", "1-2 days", "3-5 days", "6-10 days", "11-20 days", "21-60 days", "over 60 days"]
    Z = ["under $100", "$100-250", "$250-500", "$500-1,000", "over $1,000"]
    cut("1. Long against short", lambda p: p["side"], ["long", "short"])
    for s in ("long", "short"):
        cut(f"2. Days held, {s}s", lambda p: dband(p["days"]), D, [p for p in P if p["side"] == s])
    cut("3. Dollars held in the name after the opening fill", lambda p: sband(p["held"]), Z)
    L.append("## 4. How long winners were held against losers")
    for s in ("long", "short"):
        for label, keep in (("to 9/30", lambda p: p["close"] < HOLD), ("10/1 on", lambda p: p["close"] >= HOLD)):
            R = [p for p in P if p["side"] == s and keep(p)]
            w, l = [p for p in R if p["pl"] > 0], [p for p in R if p["pl"] < 0]
            if w and l:
                L.append(f"- {s}s {label}: winners held a median {st.median(p['days'] for p in w):.0f} days, avg win {st.mean(p['ret'] for p in w):+.2f}% "
                         f"(${st.mean(p['pl'] for p in w):+.2f}) | losers held a median {st.median(p['days'] for p in l):.0f} days, "
                         f"avg loss {st.mean(p['ret'] for p in l):+.2f}% (${st.mean(p['pl'] for p in l):+.2f})")
    L.append("")
    L.append("## 5. By the month the piece was closed")
    g = defaultdict(list)
    for p in P:
        g[f"{p['close']:%Y-%m}"].append(p)
    for k in sorted(g):
        L.append(f"- {k}: {cell(g[k])}")
    L.append("")
    cut("6. Account", lambda p: f"{p['acct']} {p['side']}", None)
    text = "\n".join(L)
    print(text)
    with open(os.path.join(ROOT, "data", "reviews", f"study_s2_closed_{dt.date.today():%Y-%m-%d}.md"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
