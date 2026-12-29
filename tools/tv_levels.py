"""TradingView TRADE/TREND levels — the bot's Alpha Code blend (Kris, 9/26).

    TREND = MFR Trend daily band   (bullish: lower edge · bearish: upper edge)
    TRADE = Vola2vola Trade line   (vola_b on every name, Kris 11/2)

Tested 9/26 against 11 of Keith's published levels: TREND exact on SPX/Gold,
TRADE exact on SPX. Every tested code was bullish; the bearish mirror is an
assumption until the Alpha Code scorecard says otherwise.

Overnight path (docs/TV_LEVELS.md): scheduled task injects tools/tv_levels.js
into Kris's TradingView tab, collects rows into data/tv_levels/<date>.jsonl,
then:
    py -m tools.tv_levels --pairs            # JSON [[ticker, tv_symbol], ...] for the job
    py -m tools.tv_levels --ingest <jsonl>   # upsert tv_levels + misses, print coverage
    py -m tools.tv_levels --show XLE SPX     # latest derived TRADE/TREND
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib

OUT_DIR = pathlib.Path(__file__).resolve().parent.parent / "data" / "tv_levels"
MISMATCH_PCT = 0.25
STALE_BAR_DAYS = 10


def pairs() -> list[list[str]]:
    import db_pg
    from tools.tv_symbols import tv_symbol
    with db_pg.get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT ticker FROM v_screener ORDER BY held DESC NULLS LAST, ticker")
        tickers = [t for (t,) in cur.fetchall()]
        # + Hedgeye Risk Range names (SPX, BRENT, UST10Y, ...) — Keith's Alpha
        # Codes are quoted on these, and MARKET prints VIX / UST10Y from them
        cur.execute("SELECT DISTINCT ticker FROM hedgeye_risk_ranges "
                    "WHERE signal_date >= CURRENT_DATE - 30 ORDER BY 1")
        tickers += [t for (t,) in cur.fetchall() if t not in set(tickers)]
    out = [[t, tv_symbol(t)] for t in tickers if tv_symbol(t)]
    have = {t for t, _ in out}
    # Macro Sunday + factor board extras (10/25): foreign 10y yields, CNY, and
    # factor/country ETFs the screener doesn't cover yet.
    MACRO_EXTRAS = [["GB10Y", "TVC:GB10Y"], ["JP10Y", "TVC:JP10Y"], ["CA10Y", "TVC:CA10Y"],
                    ["DE10Y", "TVC:DE10Y"], ["USD/CNY", "FX_IDC:USDCNY"],
                    ["JOET", "BATS:JOET"], ["SPHB", "BATS:SPHB"], ["IVE", "BATS:IVE"],
                    ["IVW", "BATS:IVW"], ["LVHI", "BATS:LVHI"], ["KWEB", "BATS:KWEB"],
                    ["EWT", "BATS:EWT"], ["CYB", "BATS:CYB"], ["EWI", "BATS:EWI"], ["FXA", "BATS:FXA"], ["CEW", "BATS:CEW"], ["UDN", "BATS:UDN"],
                    ["EWO", "BATS:EWO"], ["ECH", "BATS:ECH"], ["GXG", "BATS:GXG"], ["EEM", "BATS:EEM"], ["EZU", "BATS:EZU"], ["EFNL", "BATS:EFNL"], ["GREK", "BATS:GREK"], ["EIDO", "BATS:EIDO"], ["EIRL", "BATS:EIRL"], ["EWN", "BATS:EWN"], ["EPU", "BATS:EPU"], ["EPOL", "BATS:EPOL"], ["PGAL", "BATS:PGAL"], ["KSA", "BATS:KSA"], ["EWP", "BATS:EWP"], ["EWD", "BATS:EWD"], ["THD", "BATS:THD"], ["TUR", "BATS:TUR"]]
    out += [p for p in MACRO_EXTRAS if p[0] not in have]
    # Desk adds not yet in the screener (12/18: UTHY, Kris allowed it for the long-bond call).
    out += [[t, f"BATS:{t}"] for t in ["UTHY"] if t not in {x for x, _ in out}]
    # Bond-proxy stalk names (11/6) the screener doesn't carry yet.
    out += [[t, f"BATS:{t}"] for t in "XEL KMB DUK PG CL JNJ ABBV MRK CB PGR TRV CHD".split() if t not in have]
    out.append(["USD_SEMI", "BATS:USD"])          # the book's USD is the 2x semis ETF
    # 11/10: key USD mismatched every night (v_screener's USD price is the semis ETF),
    # so the dollar index was never stored. Store it under DXY instead; EXPN's bot
    # price isn't Experian's London line, so the London chart goes in under EXPN.L.
    out += [["DXY", "TVC:DXY"], ["EXPN.L", "LSE:EXPN"]]
    # no chart / gone: cash fund, delisted, liquidated ETFs
    # 11/19: PSKY renamed to SKYD (book: PSKY 10/6 -> SKYD 10/14 -> SKYDWS), SKYD is pulled under its own key;
    # PSKY's 9.775 "bot price" is a frozen 10/28 MFR snapshot, so it failed as a mismatch every night.
    DEAD = {"FDRXX", "NKLA", "CYB", "PGAL", "USD", "PSKY"}
    out = [p for p in out if p[0] not in DEAD]
    have = {k for k, _ in out}
    from tools.macro_symbols import tv_pairs      # every country's index, 10y, FX
    return out + [p for p in tv_pairs() if p[0] not in have and p[0] not in DEAD]


def _parse_line(ln: str) -> dict:
    """JSON object, or the compact pipe form __tvLines() emits:
    t|bar|close|mu|ml|va|vb|tvsym[|rh|rl|lth|ltl]   or   t|MISS|tvsym|reason
    The optional tail is the "MFR Range" indicator (short- and long-term
    range high/low) — added 9/29, the screener's last-resort range tier."""
    ln = ln.strip()
    if ln.startswith("{"):
        return json.loads(ln)
    p = ln.split("|")
    if len(p) >= 2 and p[1] == "MISS":
        return {"t": p[0], "s": p[2] if len(p) > 2 else None, "miss": "|".join(p[3:]) or "miss"}
    num = lambda x: None if x in ("", "null", "None", "undefined") else float(x)
    rng = [num(x) for x in p[8:12]] + [None] * (4 - len(p[8:12]))
    return {"t": p[0], "bar": p[1], "close": num(p[2]), "mu": num(p[3]), "ml": num(p[4]),
            "va": num(p[5]), "vb": num(p[6]), "s": (p[7] or None) if len(p) > 7 else None,
            "rh": rng[0], "rl": rng[1], "lh": rng[2], "ll": rng[3]}


def ingest(path: str) -> dict:
    import db_pg
    rows = [_parse_line(ln) for ln in pathlib.Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    today = dt.date.today()
    with db_pg.get_conn() as conn, conn.cursor() as cur:
        # symbol sanity (9/26: bare "CORN" resolved to a corn-futures CFD at 533,
        # not the $19.70 Teucrium ETF). A close > MISMATCH_PCT away from the
        # bot's own price is the wrong instrument -> miss, never stored.
        # 12/16 capture desk: price first (newest of Yahoo/MFR); mfr_price can be a frozen snapshot (BTC 11/28 59,818).
        cur.execute("SELECT ticker, COALESCE(price, mfr_price) FROM v_screener "
                    "WHERE ticker = ANY(%s)", ([r["t"] for r in rows],))
        ref = {t: float(p) for t, p in cur.fetchall() if p}
        for r in rows:
            p, c = ref.get(r["t"]), r.get("close")
            if not r.get("miss") and p and c and abs(float(c) / p - 1) > MISMATCH_PCT:
                r["miss"] = f"symbol mismatch: {r.get('s')} closed {c} vs bot price {p:g}"
            # a delisted symbol still resolves, on a bar from months ago (NKLA 2025-02-25)
            if not r.get("miss") and r.get("bar") and \
                    (today - dt.date.fromisoformat(r["bar"])).days > STALE_BAR_DAYS:
                r["miss"] = f"stale bar {r['bar']} (delisted/halted?)"
        ok, miss = [r for r in rows if not r.get("miss")], [r for r in rows if r.get("miss")]
        for r in ok:
            cur.execute(
                "INSERT INTO tv_levels (ticker, bar_date, tv_symbol, mfr_trend_upper, mfr_trend_lower, "
                "vola_a, vola_b, bar_close, range_high, range_low, lt_range_high, lt_range_low) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (ticker, bar_date) DO UPDATE SET "
                "tv_symbol=COALESCE(EXCLUDED.tv_symbol, tv_levels.tv_symbol), "
                "mfr_trend_upper=EXCLUDED.mfr_trend_upper, mfr_trend_lower=EXCLUDED.mfr_trend_lower, "
                "vola_a=EXCLUDED.vola_a, vola_b=EXCLUDED.vola_b, bar_close=EXCLUDED.bar_close, "
                "range_high=COALESCE(EXCLUDED.range_high, tv_levels.range_high), "
                "range_low=COALESCE(EXCLUDED.range_low, tv_levels.range_low), "
                "lt_range_high=COALESCE(EXCLUDED.lt_range_high, tv_levels.lt_range_high), "
                "lt_range_low=COALESCE(EXCLUDED.lt_range_low, tv_levels.lt_range_low), captured_at=now()",
                (r["t"], r["bar"], r.get("s"), r.get("mu"), r.get("ml"), r.get("va"), r.get("vb"),
                 r.get("close"), r.get("rh"), r.get("rl"), r.get("lh"), r.get("ll")))
        for r in miss:
            cur.execute(
                "INSERT INTO tv_levels_misses (ticker, run_date, tv_symbol, reason) VALUES (%s,%s,%s,%s) "
                "ON CONFLICT (ticker, run_date) DO UPDATE SET tv_symbol=EXCLUDED.tv_symbol, reason=EXCLUDED.reason",
                (r["t"], today, r.get("s"), r["miss"][:200]))
        conn.commit()
    return {"rows": len(rows), "stored": len(ok), "misses": len(miss),
            "missed": [r["t"] for r in miss][:40]}


def range_pairs(bar_date: str | None = None) -> list[list[str]]:
    """11/11: [ticker, tv_symbol] for screener names that lean on TradingView ranges
    (band_source 'tv' or null) and have no range on the latest bar — book names first.
    Feed to __tvStart(pairs, {rangesOnly: true}) in a freshly loaded chart tab."""
    import db_pg
    from tools.tv_symbols import tv_symbol
    with db_pg.get_conn() as conn, conn.cursor() as cur:
        if not bar_date:
            # 11/19 (capture desk): was max(bar_date) <= yesterday, so after the close (the main run had written
            # today's bar) the pass targeted yesterday's and gave 9 names while feed_health checked today's (19/51
            # STALE). Same bar as feed_health "TradingView MFR ranges": the newest bar with a full run's rows.
            from tools.feed_health import MIN_ROWS
            cur.execute("SELECT max(bar_date) FROM (SELECT bar_date FROM tv_levels GROUP BY 1 "
                        "HAVING count(*) >= %s) x", (MIN_ROWS["tv_levels"],))
            bar_date = str(cur.fetchone()[0])
        # covered = a range on the bar or bar+1 (Asian listings carry the next session's date), as feed_health counts
        cur.execute(
            "SELECT s.ticker FROM v_screener s "
            "WHERE (s.band_source IS NULL OR s.band_source = 'tv') "
            "  AND NOT EXISTS (SELECT 1 FROM tv_levels t WHERE t.ticker = s.ticker "
            "    AND t.range_high IS NOT NULL AND t.range_low IS NOT NULL "
            "    AND t.bar_date BETWEEN %s AND %s::date + 1) "
            "ORDER BY s.held DESC NULLS LAST, s.ticker", (bar_date, bar_date))
        tickers = [t for (t,) in cur.fetchall()]
    return [[t, tv_symbol(t)] for t in tickers if tv_symbol(t)]


def ingest_ranges(path: str) -> dict:
    """Ranges-only rows (ro:1) -> fill range_* on tv_levels; never touches TRADE/TREND.
    A row with no tv_levels row yet for that bar is inserted with ranges only."""
    import db_pg
    rows = [_parse_line(ln) for ln in pathlib.Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    today = dt.date.today()
    with db_pg.get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT ticker, COALESCE(price, mfr_price) FROM v_screener WHERE ticker = ANY(%s)",
                    ([r["t"] for r in rows],))
        ref = {t: float(p) for t, p in cur.fetchall() if p}
        for r in rows:
            p, c = ref.get(r["t"]), r.get("close")
            if not r.get("miss") and p and c and abs(float(c) / p - 1) > MISMATCH_PCT:
                r["miss"] = f"symbol mismatch: {r.get('s')} closed {c} vs bot price {p:g}"
            if not r.get("miss") and r.get("rh") is None and r.get("rl") is None:
                r["miss"] = "no range values"
        ok = [r for r in rows if not r.get("miss")]
        miss = [r for r in rows if r.get("miss")]
        for r in ok:
            cur.execute(
                "INSERT INTO tv_levels (ticker, bar_date, tv_symbol, bar_close, range_high, range_low, "
                "lt_range_high, lt_range_low) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (ticker, bar_date) DO UPDATE SET "
                "range_high=EXCLUDED.range_high, range_low=EXCLUDED.range_low, "
                "lt_range_high=EXCLUDED.lt_range_high, lt_range_low=EXCLUDED.lt_range_low, "
                "bar_close=COALESCE(tv_levels.bar_close, EXCLUDED.bar_close), captured_at=now()",
                (r["t"], r["bar"], r.get("s"), r.get("close"), r.get("rh"), r.get("rl"),
                 r.get("lh"), r.get("ll")))
        conn.commit()
    return {"rows": len(rows), "stored": len(ok), "misses": len(miss),
            "missed": [f"{r['t']}: {r['miss']}" for r in miss][:40]}


def derive(mu, ml, va, vb, trend_dir: str | None) -> dict:
    """Pure: raw indicator values + trend direction -> {trend, trade, basis}."""
    bear = (trend_dir or "").upper().startswith("BEAR")
    out = {"trend": None, "trade": None, "basis": "bear-mirror" if bear else "bull"}
    if mu is not None and ml is not None:
        out["trend"] = float(mu) if bear else float(ml)
    if vb is not None:
        out["trade"] = float(vb)
    return out


def latest(tickers: list[str]) -> dict:
    """{ticker: {trend, trade, basis, bar_date}} from the newest tv_levels row."""
    import db_pg
    if not tickers:
        return {}
    with db_pg.get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT ON (l.ticker) l.ticker, l.bar_date, l.mfr_trend_upper, l.mfr_trend_lower, "
            "l.vola_a, l.vola_b, s.trend_dir FROM tv_levels l LEFT JOIN v_screener s USING (ticker) "
            "WHERE l.ticker = ANY(%s) ORDER BY l.ticker, l.bar_date DESC", (tickers,))
        out = {}
        for t, bd, mu, ml, va, vb, td in cur.fetchall():
            d = derive(mu, ml, va, vb, td)
            d["bar_date"] = bd
            out[t] = d
        return out


def _cli() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pairs", action="store_true")
    g.add_argument("--ingest")
    g.add_argument("--show", nargs="+")
    g.add_argument("--range-pairs", action="store_true",
                   help="names missing an MFR Range on the latest bar (tv/null band_source)")
    ap.add_argument("--bar", help="with --range-pairs: bar date YYYY-MM-DD (default: the bar feed_health checks)")
    g.add_argument("--ingest-ranges", help="ranges-only jsonl (from __tvStart(pairs,{rangesOnly:true}))")
    a = ap.parse_args()
    import db_pg
    db_pg._load_dotenv_fallback()
    if a.pairs:
        print(json.dumps(pairs(), separators=(",", ":")))
    elif a.range_pairs:
        print(json.dumps(range_pairs(a.bar), separators=(",", ":")))
    elif a.ingest_ranges:
        print(json.dumps(ingest_ranges(a.ingest_ranges)))
    elif a.ingest:
        print(json.dumps(ingest(a.ingest)))
    else:
        for t, d in latest([x.upper() for x in a.show]).items():
            print(f"{t:8} TREND {d['trend']:.2f}  TRADE {d['trade']:.2f}  ({d['basis']}, bar {d['bar_date']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
