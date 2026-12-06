"""S4: are the biggest positions the ones built by adding on the way down? As registered in
docs/playbook/HYPOTHESIS_REGISTER.md 12/6/2026. Read-only.

    py -m tools.study_s4_adds      # writes data/reviews/study_s4_adds_<date>.md (local: his trades)
"""
from __future__ import annotations

import datetime as dt
import os
import sys
from collections import defaultdict, deque

from tools.study_s2_closed import HOLD, ROOT, cell, load


def match(rows):
    g = defaultdict(list)
    for a, s, d, raw, typ, q, amt in rows:
        raw = raw.upper()
        if "SHORT SALE" in raw or "SHORT COVER" in raw:
            continue
        g[(a, s)].append((d, 0 if typ in ("buy", "reinvest") else 1, abs(float(q)), abs(float(amt))))
    out = []
    for ev in g.values():
        ev.sort(key=lambda e: (e[0], e[1]))
        lots, first, k = deque(), None, 0
        for d, is_sell, q, usd in ev:
            px = usd / q
            if not is_sell:
                if not lots:
                    first, k = px, 0
                k += 1
                kind = "first buy" if k == 1 else "add below the first price" if px < first else "add above the first price"
                held = sum(l[1] * l[2] for l in lots) + usd
                lots.append([d, q, px, held, kind, k])
                continue
            while q > 1e-6 and lots:
                l = lots[0]
                n = min(q, l[1])
                ret = px / l[2] - 1
                if abs(ret) <= 0.70:
                    out.append({"close": d, "cost": n * l[2], "pl": n * l[2] * ret, "ret": ret * 100, "held": l[3], "kind": l[4], "k": l[5]})
                l[1] -= n
                q -= n
                if l[1] <= 1e-6:
                    lots.popleft()
    return out


def main() -> int:
    P = match(load())
    L = [f"# S4: first buys, adds down and adds up, run {dt.datetime.now():%m/%d/%Y %H:%M}", "", f"{len(P)} closed long pieces.", ""]

    def cut(title, key, order, rows):
        L.append(f"## {title}")
        g = defaultdict(list)
        for p in rows:
            g[key(p)].append(p)
        for k in order:
            if k in g:
                L.append(f"- **{k}**")
                L.append(f"  - to 9/30: {cell([p for p in g[k] if p['close'] < HOLD])}")
                L.append(f"  - 10/1 on: {cell([p for p in g[k] if p['close'] >= HOLD])}")
        L.append("")

    K = ["first buy", "add below the first price", "add above the first price"]
    cut("1. How the piece was bought", lambda p: p["kind"], K, P)
    nb = lambda p: "1st buy" if p["k"] == 1 else "2nd-3rd" if p["k"] <= 3 else "4th-6th" if p["k"] <= 6 else "7th or later"
    cut("2. Which buy of the run", nb, ["1st buy", "2nd-3rd", "4th-6th", "7th or later"], P)
    big = [p for p in P if p["held"] >= 1000]
    cut(f"3. The over-$1,000 pieces alone ({len(big)})", lambda p: p["kind"], K, big)
    L.append("Share of over-$1,000 pieces by which buy of the run: " + ", ".join(
        f"{k} {sum(nb(p) == k for p in big) / len(big) * 100:.0f}%" for k in ["1st buy", "2nd-3rd", "4th-6th", "7th or later"]))
    text = "\n".join(L)
    print(text)
    with open(os.path.join(ROOT, "data", "reviews", f"study_s4_adds_{dt.date.today():%Y-%m-%d}.md"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
