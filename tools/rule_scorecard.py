"""Scorecard per rule: what each rule on the card did when it FIRED and when it BLOCKED (Kris 11/28).

Two halves, one page:

  FIRED   from data/stalk/conviction_log.csv. Each call is grouped by its `rule` cell when the desk
          filled one; otherwise by the card section its kind belongs to (long_trim -> "Longs: recycle
          on green"). Shows calls, how many were taken, the 3%-before-3% hit rate, and the average
          move our way after 1, 5 and 20 sessions. Reads the columns tools.conviction_outcomes fills,
          so run that first.

  BLOCKED from data/stalk/blocked_log.csv. For each action a rule stopped, what the trade WOULD have
          done: the same 3%-before-3% test, in the would-be direction, from the price at the block.
          Would-be trade wrong -> the rule HELPED. Would-be trade right -> the rule COST.
          The free-text blocking rule is folded into a rule family (all the "3+ day selloff" wordings
          count as one rule).

Percent moves only: sizes in both logs are free text, so dollars are not added up.

Read-only by default. --commit fills the blank px_1d / px_5d / px_20d / would_pnl_pct / verdict
cells of the blocked log (a dated backup is saved first). Filled cells are never changed.

    py -m tools.rule_scorecard            # report only
    py -m tools.rule_scorecard --commit   # also fill the blocked log
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import shutil
import sys
from collections import defaultdict

from tools.conviction_outcomes import HORIZONS, LOG, OUT_DIR, SKIP_SIDE, SKIP_TAKEN, YF, first_number, score
from tools.execution_report import daily_bars

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLOCKED = os.path.join(ROOT, "data", "stalk", "blocked_log.csv")

# kind of call -> card section, used when a row has no `rule` cell
SECTION = {
    "long_entry": "Longs: when to buy", "long_add": "Longs: when to buy",
    "long_trim": "Longs: recycle on green",
    "long_exit": "Longs: exits", "long_stop": "Longs: exits", "stop_sell": "Longs: exits",
    "short_entry": "Shorts: entry", "short_add": "Shorts: entry",
    "short_cover": "Shorts: recycle on red",
    "short_stop": "Shorts: exits", "stop_cover": "Shorts: exits", "list_removal_cover": "Shorts: exits",
}

# blocked log: first match wins, so the order matters
FAMILIES = [
    (("trims only on green", "never trim below"), "Longs: trims only on green, never below MIN"),
    (("3+ day selloff", "red day"), "Longs: 3+ day selloff on a red day"),
    (("profit covers stop", "covers need"), "Shorts: profit covers stop at the 0.5% MIN"),
    (("never add", "going against"), "Never add to a position going against you"),
    (("ccc ripple",), "CCC ripple: no new high-beta or credit longs"),
    (("air pocket",), "AIR POCKET: dip-buys wait"),
    (("below trade",), "Shorts: must be below Trade"),
    (("trade breaking",), "Longs: Trade breaking"),
    (("exhaustion", "volume"), "Volume check (selling / buying exhaustion)"),
    (("day 3+ bounce", "green day"), "Shorts: day 3+ bounce on a green day"),
    (("rp ", "bottom of the range"), "Shorts: range position (rp)"),
    (("1-month return",), "Shorts: 1-month return must be negative"),
    (("keith holds",), "Exit exception: hold at MIN while Keith holds"),
]


def family(text: str) -> str:
    t = (text or "").lower()
    for keys, name in FAMILIES:
        if any(k in t for k in keys):
            return name
    return (text or "(no rule named)").strip()[:48]


def would_way(row):
    """+1 when the blocked action wanted the price higher afterwards, -1 lower, None unknown."""
    word = ((row.get("would_be") or "").strip().upper().split() or [""])[0].strip(":,")
    short_side = (row.get("side") or "").strip().lower() == "short"
    if word in ("BUY", "COVER"):
        return 1
    if word in ("SHORT", "SHORT/ADD", "SELL", "TRIM"):
        return -1
    if word == "ADD":
        return -1 if short_side else 1
    return None


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def avg(xs):
    xs = [x for x in xs if x is not None]
    return (sum(xs) / len(xs), len(xs)) if xs else (None, 0)


def fired_block(L):
    with open(LOG, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    groups, named = defaultdict(list), 0
    for r in rows:
        if (r.get("taken") or "").strip() in SKIP_TAKEN or (r.get("side") or "").strip() in SKIP_SIDE:
            continue
        if (r.get("outcome") or "").strip() in ("superseded", "cancelled"):
            continue
        kind = (r.get("side") or "").strip()
        rule = (r.get("rule") or "").strip()
        named += bool(rule)
        groups[rule or SECTION.get(kind, f"(kind: {kind or 'none'})")].append(r)

    L.append("RULES THAT FIRED  (conviction log; percent our way)")
    L.append(f"  {'rule':<34} {'calls':>5} {'taken':>5}  {'right':<13} {'1 session':<12} {'5 sessions':<12} {'20 sessions'}")
    for name in sorted(groups, key=lambda k: -len(groups[k])):
        g = groups[name]
        taken = sum(1 for r in g if (r.get("taken") or "").strip() in ("yes", "partial"))
        right = sum(1 for r in g if (r.get("outcome") or "").startswith("right"))
        wrong = sum(1 for r in g if (r.get("outcome") or "").startswith("wrong"))
        rate = f"{right}/{right + wrong} ({100 * right / (right + wrong):.0f}%)" if right + wrong else "none yet"
        cells = []
        for n in HORIZONS:
            a, k = avg([num(r.get(f"ret_{n}d")) for r in g])
            cells.append(f"{a:+.1f}% ({k})" if k else "none yet")
        L.append(f"  {name[:34]:<34} {len(g):>5} {taken:>5}  {rate:<13} {cells[0]:<12} {cells[1]:<12} {cells[2]}")
    L.append(f"  ({named} of {sum(len(g) for g in groups.values())} rows carry the desk's own rule cell; the rest are grouped by kind of call.)")
    L.append("")


def blocked_block(L, commit: bool):
    with open(BLOCKED, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        fields = rd.fieldnames
        rows = list(rd)
    todo = []
    for r in rows:
        way, ref = would_way(r), first_number(r.get("price_at_block"))
        try:
            day = dt.date.fromisoformat((r.get("date") or "").strip())
        except ValueError:
            continue
        if way is None or not ref:
            continue
        todo.append((r, way, ref, day))
    syms = sorted({YF.get(r["ticker"].strip().upper(), r["ticker"].strip().upper()) for r, _, _, _ in todo})
    daily = daily_bars(syms, min(d for _, _, _, d in todo)) if todo else {}

    groups, no_price = defaultdict(list), []
    for r, way, ref, day in todo:
        bars = daily.get(YF.get(r["ticker"].strip().upper(), r["ticker"].strip().upper()))
        # a block price far from that day's close is on another instrument's scale: leave it out
        if not bars or (day in bars and abs(ref / bars[day][2] - 1) > 0.30):
            no_price.append(r["ticker"])
            continue
        out, _, _, _ = score(bars, day, ref, way)
        later = sorted(d for d in bars if d > day)
        closes = {n: bars[later[n - 1]][2] for n in HORIZONS if len(later) >= n}
        moves = {n: 100 * way * (c / ref - 1) for n, c in closes.items()}
        verdict = ("rule cost" if out.startswith("right") else "rule helped" if out.startswith("wrong")
                   else "unclear" if out.startswith("unclear") else "open")
        for n, c in closes.items():
            if not (r.get(f"px_{n}d") or "").strip():
                r[f"px_{n}d"] = f"{c:.2f}"
        if moves:
            last = moves[max(moves)]
            if verdict != "open" or not (r.get("would_pnl_pct") or "").strip():
                r["would_pnl_pct"] = f"{last:+.2f}"
        had = (r.get("verdict") or "").strip()
        if verdict != "open" and (not had or had == "open"):
            r["verdict"] = verdict
        groups[family(r.get("blocking_rule"))].append((verdict, moves))

    L.append("RULES THAT BLOCKED  (blocked log; what the stopped trade would have done)")
    L.append(f"  {'rule':<44} {'blocks':>6} {'helped':>6} {'cost':>5} {'open':>5}  {'would-be 1 session':<19} {'5 sessions'}")
    tot = defaultdict(int)
    for name in sorted(groups, key=lambda k: -len(groups[k])):
        g = groups[name]
        h = sum(1 for v, _ in g if v == "rule helped")
        c = sum(1 for v, _ in g if v == "rule cost")
        o = len(g) - h - c
        tot["h"] += h
        tot["c"] += c
        tot["o"] += o
        cells = []
        for n in HORIZONS[:2]:
            a, k = avg([m.get(n) for _, m in g])
            cells.append(f"{a:+.1f}% ({k})" if k else "none yet")
        L.append(f"  {name[:44]:<44} {len(g):>6} {h:>6} {c:>5} {o:>5}  {cells[0]:<19} {cells[1]}")
    L.append(f"  ALL BLOCKS: helped {tot['h']}, cost {tot['c']}, open or unclear {tot['o']}. "
             "A negative would-be move means the block saved money.")
    left = len(rows) - len(todo)
    if left:
        L.append(f"  Not scored: {left} rows (no price at the block, or the action is not a buy / sell / short / cover).")
    if no_price:
        L.append("  No usable price: " + ", ".join(sorted(set(no_price))))
    L.append("")

    if commit:
        bak = BLOCKED + f".bak_{dt.date.today().isoformat()}_scorecard"
        shutil.copy2(BLOCKED, bak)
        for r in rows:
            for k in fields:
                if r.get(k) is None:
                    r[k] = ""
        with open(BLOCKED, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        L.append(f"Blocked log updated (blank cells only). Backup: {os.path.basename(bak)}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", action="store_true", help="fill the blank outcome cells of the blocked log")
    a = ap.parse_args()
    L = [f"RULE SCORECARD  ({dt.datetime.now():%a %m/%d/%Y %H:%M} local)",
         "Test: 3% the trade's way before 3% against, daily bars after the day. Small samples: read the counts.", ""]
    fired_block(L)
    blocked_block(L, a.commit)
    text = "\n".join(L)
    print(text)
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, f"rule_scorecard_{dt.date.today().isoformat()}.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
