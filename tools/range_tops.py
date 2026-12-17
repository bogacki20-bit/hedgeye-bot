"""Which sector, factor and asset funds are at the TOP of their range, and what to short inside each.

Kris 12/16/2026: "when XLP is at the top of the range we should be looking for shorts in that sector...
that should be second nature to you." Run it at every check-in. It only suggests; the rule card decides.

    py -m tools.range_tops              # funds at 0.80+ of their range, with listed shorts under each
    py -m tools.range_tops --min 0.7    # a lower bar
    py -m tools.range_tops --all        # one line per fund, high to low
    py -m tools.range_tops --book       # the names on ANY Hedgeye list that best offset the book, both sides

Prices are live: the last 1-minute quote, never the daily bar (Yahoo leaves the newest daily close blank at
times: 12/15 and 12/16). A name with no quote from the latest session is left out and counted. A fund's range is Keith's own when he has one for today
(index, yield and commodity rows go through rule_scanner.INDEX_FUND), else v_screener (MFR / TradingView).
Names come from the whole Hedgeye universe (Kris 12/16: "we should be reaching for them when we want to
hedge the book"): the Position Monitor as of its latest snapshot, Signal Strength, ETF Pro, then every other
source rule_scanner reads. Signal Strength decides a name's side; a name on both sides elsewhere is left out. Sector funds use the
sector tag; the rest use the 60-day correlation with the fund after taking SPY out. NOT checked here:
volume, earnings within 2 days, borrow, sizes. READY = passes trend, Trade, cloud, 0.70, green day 3+, 1-month.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import sys
import warnings

import numpy as np

import db_pg
from tools import level_lines
from tools.rule_scanner import CASH, EXTRA_SRC, INDEX_FUND, extra_inventory

NEW_SHORT_RP = 0.70          # Kris 12/16 ("lower than is not ok"); the card still says 0.65
MIN_PARTIAL = 0.35
# fund -> (what it is, gics_sector tag or None, subsector words or None)
FUNDS = {
    "XLP": ("staples", "Consumer Staples", None), "XLU": ("utilities", "Utilities", None),
    "XLV": ("healthcare", "Health Care", None), "XLRE": ("real estate", "Real Estate", None),
    "XLF": ("financials", "Financials", None), "IAK": ("insurers", None, None),
    "XLI": ("industrials", "Industrials", None), "XLB": ("materials", "Materials", None),
    "XLE": ("energy", "Energy", None), "XOP": ("oil producers", "Energy", ("ep",)),
    "OIH": ("oil services", None, None), "XLK": ("tech", "Technology", None),
    "SMH": ("chips", "Technology", ("semi",)), "XLC": ("communications", "Communication Services", None),
    "XLY": ("consumer discretionary", "Consumer Discretionary", None), "ITB": ("homebuilders", None, None),
    "XHB": ("housing", None, None), "IHI": ("medical devices", None, None),
    "GDX": ("gold miners", "Materials", ("precious",)), "XME": ("metals and mining", "Materials", ("metal", "steel")),
    "ITA": ("defense", "Industrials", ("aerospace", "defense")), "PAVE": ("infrastructure", None, None),
    "PHO": ("water", None, None), "JETS": ("airlines", None, None), "URA": ("uranium", None, None),
    "QQQ": ("Nasdaq 100", None, None), "SPY": ("S&P 500", None, None), "IWM": ("small caps", None, None),
    "IWO": ("small growth", None, None), "RSP": ("average stock", None, None),
    "SPHB": ("high beta", None, None), "SPLV": ("low vol", None, None), "USMV": ("min vol", None, None),
    "MTUM": ("momentum", None, None), "QUAL": ("quality", None, None),
    "TLT": ("long Treasuries", None, None), "IEF": ("7-10 yr Treasuries", None, None),
    "LQD": ("corporate bonds", None, None), "HYG": ("junk bonds", None, None), "PFF": ("preferreds", None, None),
    "TIP": ("inflation bonds", None, None), "GLD": ("gold", None, None), "SLV": ("silver", None, None),
    "CPER": ("copper", None, None), "USO": ("oil", None, None), "UNG": ("natural gas", None, None),
    "UUP": ("dollar", None, None), "IBIT": ("bitcoin", "Digital Assets", None),
    "ETHA": ("ether", "Digital Assets", None), "EWG": ("Germany", None, None), "EWJ": ("Japan", None, None),
    "EWY": ("Korea", None, None), "FXI": ("China", None, None), "INDA": ("India", None, None),
}


def place(price, lo, hi, inverted=False):
    """Place in the range: 0 = bottom, 1 = top. None when it cannot be worked out."""
    if price is None or lo is None or hi is None or not hi > lo or price != price:
        return None
    rp = (price - lo) / (hi - lo)
    return 1 - rp if inverted else rp


def pick_side(t, ss_l, ss_s, longs, shorts):
    """'long', 'short' or None. Signal Strength outranks the rest; a conflict elsewhere is no side."""
    if (t in ss_l) != (t in ss_s):
        return "long" if t in ss_l else "short"
    if (t in longs) != (t in shorts):
        return "long" if t in longs else "short"
    return None


def streak(closes) -> int:
    """+3 = third up close in a row, -2 = second down close in a row."""
    s = 0
    for a, b in zip(closes[::-1], closes[-2::-1]):
        step = 1 if a > b else -1 if a < b else 0
        if step == 0 or (s and (s > 0) != (step > 0)):
            break
        s += step
    return s


def misses(bear, below_trade, under_cloud, rp, day, m1) -> list[str]:
    """Card checks a NEW short fails. A missing line counts as a fail, never as a pass."""
    out = []
    if not bear: out.append("trend not bearish")
    if not below_trade: out.append("not below Trade")
    if not under_cloud: out.append("not 2% under Trend")
    if rp is None or rp < NEW_SHORT_RP: out.append("range %s" % ("?" if rp is None else f"{rp:.2f}"))
    if day < 3: out.append(f"day {day:+d}")
    if m1 is None or m1 >= 0: out.append("1-month up" if m1 is not None else "1-month ?")
    return out


def partial_corr(x, f, spy):
    """Correlation of x with f after removing SPY from both."""
    m = np.isfinite(x) & np.isfinite(f) & np.isfinite(spy)
    if m.sum() < 45:
        return None
    A = np.column_stack([np.ones(m.sum()), spy[m]])
    res = lambda y: y[m] - A @ np.linalg.lstsq(A, y[m], rcond=None)[0]
    a, b = res(x), res(f)
    return float(np.corrcoef(a, b)[0, 1]) if a.std() > 0 and b.std() > 0 else None


def splice(daily, quotes, session):
    """Daily closes with the latest session's row replaced by live quotes. Names without one become NaN there."""
    import pandas as pd
    d = daily[[ts.date() < session for ts in daily.index]].copy()
    d.loc[pd.Timestamp(session)] = [quotes.get(c, float("nan")) for c in d.columns]
    return d


def live_quotes(yf, syms):
    """{symbol: last 1-minute price} from the latest US session, that session's date, and SPY's quote time (ET).
    24-hour markets may carry a later date; they count as live too."""
    m = yf.download(syms, period="5d", interval="1m", progress=False)["Close"]
    m.index = m.index.tz_convert("America/New_York")
    if "SPY" not in m or not m["SPY"].notna().any():
        raise SystemExit("No live SPY quote: not printing anything on old prices.")
    at = m["SPY"].dropna().index[-1]
    out = {}
    for s in m.columns:
        c = m[s].dropna()
        if len(c) and c.index[-1].date() >= at.date():
            out[s] = float(c.iloc[-1])
    return out, at.date(), at


def _rows(cur, sql, args=()):
    cur.execute(sql, args)
    return [list(r.values()) if isinstance(r, dict) else list(r) for r in cur.fetchall()]


def load():
    other = extra_inventory()
    with db_pg.get_conn() as c:
        k = c.cursor()
        lists = {("PM", sd): set() for sd in ("long", "short")}
        for t, sd, tier in _rows(k, "select ticker,side,tier from hedgeye_position_monitor_snapshot where "
                                    "snapshot_date=(select max(snapshot_date) from hedgeye_position_monitor_snapshot)"):
            lists[("PM", sd)].add(t)
            TIER[t] = tier
        for sd in ("long", "short"):
            lists[("SS", sd)] = {r[0] for r in _rows(k, "select ticker from ss_roster_history where removed_on is null "
                                                        "and side=%s", (sd,))}
            lists[("ETF Pro", sd)] = {r[0] for r in _rows(k, "select ticker from hedgeye_etf_pro_ranges where week_of="
                                      "(select max(week_of) from hedgeye_etf_pro_ranges) and bias=%s", (sd,))}
        gone = {tuple(r) for r in _rows(k, "select ticker,side from (select distinct on (ticker,side) ticker,side,removed_on "
                                           "from ss_roster_history order by ticker,side,added_on desc) x where removed_on is not null")}
        L = lists[("PM", "long")] | lists[("ETF Pro", "long")]
        S = lists[("PM", "short")] | lists[("ETF Pro", "short")]
        for t, sd in other.items():                  # fills in only names the three main lists don't carry
            if t not in L | S and (t, sd) not in gone:
                (L if sd == "long" else S).add(t)
                EXTRA.add(t)
        every = sorted((L | S | lists[("SS", "long")] | lists[("SS", "short")]) - PRIVATE)
        side = {t: pick_side(t, lists[("SS", "long")], lists[("SS", "short")], L, S) for t in every}
        names = [t for t in every if side[t]]
        rng = {r[0]: r[1:] for r in _rows(k, "select ticker,range_low::float,range_high::float,trend_dir,band_source,"
                                             "range_asof from v_screener where ticker=any(%s)", (names + list(FUNDS),))}
        tag = {r[0]: (r[1], r[2] or "") for r in _rows(k, "select ticker,gics_sector,subsector from ticker_tags where "
                                                          "ticker=any(%s)", (names,))}
        day, = _rows(k, "select max(signal_date) from hedgeye_risk_ranges")[0]
        rr = {r[0]: r[1:] for r in _rows(k, "select ticker,buy_trade::float,sell_trade::float,trend from "
                                            "hedgeye_risk_ranges where signal_date=%s", (day,))}
        held = {s: q for s, q in _rows(k, "select symbol,sum(quantity)::float from book_positions where quantity is not "
                                          "null and snapshot_date=(select max(snapshot_date) from book_positions) group by 1")
                if s not in CASH}
    src = {t: "/".join(n + (f" {TIER[t]}" if n == "PM" else "") for n in ("PM", "SS", "ETF Pro") if t in lists[(n, side[t])])
              or EXTRA_SRC.get(t, "?") for t in names}
    return names, side, src, rng, tag, rr, day, held


TIER: dict = {}
EXTRA: set = set()
PRIVATE = {"ANT", "SHEIN"}       # no listed shares


def long_misses(bull, above_trade, above_cloud, rp, day) -> list[str]:
    """The long side of misses(): card entry for a NEW long (bullish, above both lines, low in range, 3-day selloff)."""
    out = []
    if not bull: out.append("trend not bullish")
    if not above_trade: out.append("not above Trade")
    if not above_cloud: out.append("not above Trend")
    if rp is None or rp > 0.35: out.append("range %s" % ("?" if rp is None else f"{rp:.2f}"))
    if day > -3: out.append(f"day {day:+d}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min", type=float, default=0.80)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--book", action="store_true")
    ap.add_argument("--show", type=int, default=6, help="shorts listed per fund")
    a = ap.parse_args()
    warnings.filterwarnings("ignore")
    import yfinance as yf
    names, side, src, rng, tag, rr, day, held = load()
    idx = {f: INDEX_FUND[f] for f in FUNDS if f in INDEX_FUND and INDEX_FUND[f][0] in rr and INDEX_FUND[f][1]}
    syms = sorted(set(names) | set(FUNDS) | set(held) | {"SPY"} | {v[1] for v in idx.values()})
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        q, session, at = live_quotes(yf, syms)
        daily = yf.download(syms, period="5mo", progress=False)["Close"]
    daily = daily[daily["SPY"].notna() | (daily.index >= daily.index[-1])]
    daily = daily[[ts.weekday() < 5 for ts in daily.index]]
    d = splice(daily, q, session)
    px = q.get
    stale = [s for s in names + list(FUNDS) if s not in q]
    ret = d.ffill(limit=2).pct_change(fill_method=None).tail(60)
    print(f"RANGE TOPS | prices pulled {dt.datetime.now():%m/%d %H:%M}, SPY {q['SPY']:.2f} at {at:%m/%d %H:%M} ET | Keith's ranges {day:%m/%d}")
    if stale: print(f"no live quote, left out ({len(stale)}):", " ".join(stale[:25]))
    n_l = sum(v == "long" for v in side.values())
    print(f"Hedgeye universe with a side: {len(names)} ({n_l} long, {len(names) - n_l} short); "
          f"{len(names) - len([t for t in names if t in EXTRA])} on the Position Monitor, Signal Strength or ETF Pro")
    board, none = [], []
    for f, (what, sec, sub) in FUNDS.items():
        if f in idx:
            row, sym, inv = idx[f]; lo, hi, tr = rr[row]; p = px(sym); rp = place(p, lo, hi, inv); who = f"Keith {row}"
            if inv and tr: tr = {"BULLISH": "BEARISH", "BEARISH": "BULLISH"}.get(tr, tr)
        elif f in rr:
            lo, hi, tr = rr[f]; rp = place(px(f), lo, hi); who = "Keith"
        else:
            lo, hi, tr, bs, asof = rng.get(f, (None,) * 5); rp = place(px(f), lo, hi); who = f"{bs} {asof:%m/%d}" if asof else "-"
        (board.append((rp, f, what, sec, sub, tr, who)) if rp is not None else none.append(f))
    board.sort(key=lambda r: -r[0])
    if a.all:
        for rp, f, what, *_r, tr, who in board: print(f"{rp:5.2f} {f:5} {what:22} {str(tr):8} {who}")
    if none: print("no range:", " ".join(none))
    tops = [b for b in board if b[0] >= a.min]
    if not tops:
        print(f"No fund at {a.min:.2f}+ of its range. Nearest: " + ", ".join(f"{b[1]} {b[0]:.2f}" for b in board[:5]))
        if not a.book:
            return
    LL = level_lines.lookup(names)
    info = {}
    for t in names:
        cl = d[t].dropna() if t in d else []
        if t not in q or len(cl) < 23: continue
        p = float(cl.iloc[-1]); lo, hi, tr, *_ = rng.get(t, (None,) * 5)
        g = lambda n: ((LL.get(t) or {}).get(n) or (None,))[0]
        trade, rp, m1, s = g("trade"), place(p, lo, hi), p / float(cl.iloc[-22]) - 1, streak(list(cl))
        if side[t] == "short":
            cloud = g("trend_short")
            miss = misses(tr == "BEARISH", bool(trade and p < trade), bool(cloud and p < cloud * .98), rp, s, m1)
        else:
            cloud = g("trend_long")
            miss = long_misses(tr == "BULLISH", bool(trade and p > trade), bool(cloud and p > cloud), rp, s)
        info[t] = (p, rp, s, m1, miss)
    spy = ret["SPY"].to_numpy()
    for rp, f, what, sec, sub, tr, who in tops:
        note = "trend bearish: the fund itself is a short candidate" if tr == "BEARISH" else "trend bullish: trim longs at 0.85+, hedge inside it" if tr == "BULLISH" else "trend not set"
        print(f"\n{f} {what} at {rp:.2f} ({who}) | {note}" + (f" | held {held[f]:+g} sh" if held.get(f) else ""))
        c = []
        for t, i in info.items():
            if side[t] != "short": continue
            if sec:
                g, u = tag.get(t, (None, "")); ok = g == sec and (not sub or any(w in u.lower() for w in sub)); w = None
            else:
                w = partial_corr(ret[t].to_numpy(), ret[f].to_numpy(), spy) if f != "SPY" else float(ret[t].corr(ret["SPY"])); ok = w is not None and w >= (MIN_PARTIAL if f != "SPY" else .6)
            if ok and t != f: c.append((len(i[4]), -(i[1] or 0), t, i, w))
        if not c: print("  no listed short fits"); continue
        for n, _, t, (p, r, s, m1, miss), w in sorted(c, key=lambda x: x[:3])[:a.show]:
            print(f"  {'READY' if not miss else 'stalk'} {t} {p:.2f} rp {'?' if r is None else f'{r:.2f}'} day {s:+d} 1m {m1:+.0%} from: {src[t]}"
                  + (f" corr {w:+.2f}" if w is not None else "") + (f" | HELD {held[t]:+g}" if held.get(t) else "") + (f" | misses: {', '.join(miss)}" if miss else " | check volume, earnings, borrow"))
    if a.book:
        # The book's own daily move: today's share counts on the last 60 sessions, then each name against it.
        w = {t: n * q[t] for t, n in held.items() if t in q}
        bk = sum(ret[t].fillna(0) * v for t, v in w.items())
        lost = [t for t in held if t not in q]
        print(f"\nBOOK HEDGES | book vs SPY {bk.corr(ret['SPY']):+.2f}, vs TLT {bk.corr(ret['TLT']):+.2f} (60 days)"
              + (f" | not priced: {' '.join(lost)}" if lost else ""))
        for sd in ("short", "long"):
            sign = 1 if sd == "short" else -1          # a short that moves WITH the book offsets it; a long must move against
            c = sorted(((sign * float(ret[t].corr(bk)), t) for t in info if side[t] == sd and ret[t].notna().sum() >= 45), reverse=True)
            c = [x for x in c if x[0] >= 0.25]
            print(f" {sd.upper()}S that offset it: {len(c)} of {sum(side[t] == sd for t in info)} on the {sd} side")
            for w_, t in sorted(c, key=lambda x: (len(info[x[1]][4]), -x[0]))[:a.show]:
                p, rp, s, m1, miss = info[t]
                print(f"  {'READY' if not miss else 'stalk'} {sd} {t} {p:.2f} rp {'?' if rp is None else f'{rp:.2f}'} day {s:+d} offset {w_:.2f} from: {src[t]}"
                      + (f" | HELD {held[t]:+g}" if held.get(t) else "") + (f" | misses: {', '.join(miss)}" if miss else " | check volume, earnings, borrow"))


if __name__ == "__main__":
    sys.exit(main())
