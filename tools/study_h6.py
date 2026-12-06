"""Back-test of H6 (shorts: flat at the low and restart at the top, against holding through), as registered in
docs/playbook/HYPOTHESIS_REGISTER.md on 12/6/2026 before any result. Read-only.

    py -m tools.study_h6
"""
from __future__ import annotations

import datetime as dt
import os
import statistics as st
import sys

from tools.study_h1_h2 import HOLDOUT, ROOT
from tools.study_h3_h5 import load, series


def run(s, out_rp):
    """Per bearish day: (date, short return that day %, was the variant short coming into the day)."""
    rows, on = [], False
    for i in range(1, len(s)):
        a, b = s[i - 1], s[i]
        gap = (b["d"] - a["d"]).days > 5
        if a["tr"] != "BEARISH":
            on = False
            continue
        if not on and a["up"] >= 2 and a["rp"] >= 0.65:
            on = True
        elif on and a["rp"] <= out_rp:
            on = False
        if gap:
            on = False
            continue
        rows.append((b["d"], -(b["p"] / a["p"] - 1) * 100, on))
    return rows


def main() -> int:
    rr, px, vol = load()
    S = {}
    for t, rows in rr.items():
        s = series(t, rows, px, vol)
        if s and len(s) > 60:
            S[t] = s
    L = [f"# H6 back-test, run {dt.datetime.now():%m/%d/%Y %H:%M}", "",
         "Shorts on bearish-trend days only. Returns are sums of daily close-to-close moves, per name.", ""]
    for nm, out_rp in (("A: out at rp 0.15", 0.15), ("B: out at the middle (rp 0.5)", 0.5)):
        L.append(f"## Variant {nm}")
        for label, keep in (("study period (to 6/30/2026)", lambda d: d < HOLDOUT), ("HOLDOUT (7/1/2026 on)", lambda d: d >= HOLDOUT)):
            hold, var, better, dh, dv = [], [], 0, 0, 0
            for s in S.values():
                r = [x for x in run(s, out_rp) if keep(x[0])]
                if len(r) < 20:
                    continue
                h, v = sum(x[1] for x in r), sum(x[1] for x in r if x[2])
                hold.append(h)
                var.append(v)
                better += v > h
                dh += len(r)
                dv += sum(x[2] for x in r)
            n = len(hold)
            L.append(f"- {label}: {n} names | hold through: avg {st.mean(hold):+.1f}% a name, {sum(hold) / dh:+.3f}% a day short | "
                     f"flat-and-restart: avg {st.mean(var):+.1f}% a name, {sum(var) / dv:+.3f}% a day short, "
                     f"short {dv / dh * 100:.0f}% of the bearish days | restart beat holding in {better} of {n} names")
        L.append("")
    L.append("Tests run here: 2. Running total 19.")
    text = "\n".join(L)
    print(text)
    with open(os.path.join(ROOT, "data", "reviews", f"study_h6_{dt.date.today():%Y-%m-%d}.md"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
