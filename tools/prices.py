"""One continuous daily price table and one intraday price table for the whole inventory (Kris 11/30).

symbol_map       every spelling a source table uses -> one symbol, its asset type, priced or not
prices_daily     open / high / low / close / adj_close / volume / dividend / split per symbol and day
prices_intraday  5-minute bars (Yahoo keeps only about the last 60 days, so this is pulled every day)

Source tables are never rewritten: they keep the spelling they arrived with and join through symbol_map.
close is adjusted for splits only; adj_close for splits and dividends; the split and dividend columns let a
study rebuild the price that was on the screen that day.

    py -m tools.prices map                  # rebuild symbol_map from every ticker column (read-only without --commit)
    py -m tools.prices daily --full         # whole history for every priced symbol
    py -m tools.prices daily                # the last 10 days, every priced symbol (the evening run)
    py -m tools.prices intraday             # 5-minute bars, last 60 days: files for every symbol, table for the core
    py -m tools.prices check                # holes: symbols with no data, stale symbols, missing sessions
Add --commit to map / daily / intraday to write.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import re
import sys
import time

from db_pg import get_conn

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INTRADAY_DIR = os.path.join(ROOT, "data", "prices_intraday")
HOLES_CSV = os.path.join(ROOT, "data", "prices_holes.csv")
BATCH = 100
START_ALL = "2015-01-01"        # every symbol
START_CORE = "1990-01-01"       # indexes, futures, currencies, coins, the main funds: the regime studies need it

# sources whose names are the inventory: a name in any of these is priced even if it shows up nowhere else
PRIMARY = ("mfr_indicators", "mfr_snapshots", "tv_levels", "level_lines", "book_positions", "px_daily",
           "sg_hiro_screener", "sys_flow_cta")

YF_FUTURES = {"ES", "NQ", "RTY", "YM", "CL", "NG", "HO", "RB", "PL", "PA", "GC", "SI", "HG", "ZB", "ZN", "ZF",
              "ZT", "UB", "ZQ", "ZC", "ZS", "ZW", "ZL", "ZM", "6E", "VX", "BTC", "BZ"}

# spelling -> (symbol, asset type, note). First stop; the rules below handle the rest.
FIXED = {
    "USD": ("USD", "equity", "ProShares Ultra Semiconductors (2x semis fund), NOT the dollar"),
    "CL": ("CL", "equity", "Colgate-Palmolive; crude oil is CL=F"),
    "SOL": ("SOL", "equity", "Emeren (stock); the coin is SOL-USD (Kinesis rows use scope 'kinesis')"),
    "BRK.B": ("BRK-B", "equity", ""), "BRK/B": ("BRK-B", "equity", ""), "BRKB": ("BRK-B", "equity", ""),
    "BF.B": ("BF-B", "equity", ""), "BF/B": ("BF-B", "equity", ""),
    "VSCO": ("VSXY", "equity", "Victoria's Secret rename, 7/2026"),
    "ATZ": ("ATZ.TO", "equity", "Aritzia; Signal Strength lists the Toronto line as ATZ"),
    "EL.FP": ("EL.PA", "equity", "EssilorLuxottica, Bloomberg spelling"),
    "SPX": ("^GSPC", "index", ""), "S&P 500": ("^GSPC", "index", ""), "SP500": ("^GSPC", "index", ""),
    "NDX": ("^NDX", "index", ""), "RUT": ("^RUT", "index", ""), "DJI": ("^DJI", "index", ""),
    "VIX": ("^VIX", "index", ""), "VVIX": ("^VVIX", "index", ""), "VXN": ("^VXN", "index", ""),
    "MOVE": ("^MOVE", "index", ""), "OVX": ("^OVX", "index", ""), "GVZ": ("^GVZ", "index", ""),
    "RVX": ("^RVX", "index", ""), "COMPQ": ("^IXIC", "index", ""), "NIKK": ("^N225", "index", ""),
    "DXY": ("DX-Y.NYB", "index", "US dollar index"), "DX-Y.NYB": ("DX-Y.NYB", "index", "US dollar index"),
    "UST10Y": ("^TNX", "rate", "10-year yield, in percent"), "UST30Y": ("^TYX", "rate", "30-year yield, in percent"),
    "UST2Y": (None, "rate", "no Yahoo series; FRED DGS2 is the source"),
    "COPPER": ("HG=F", "future", ""), "SILVER": ("SI=F", "future", ""), "NATGAS": ("NG=F", "future", ""),
    "GOLD": ("GC=F", "future", "the metal; Barrick trades as B"), "WTI": ("CL=F", "future", ""),
    "BRENT": ("BZ=F", "future", ""), "VXF": ("VX=F", "future", ""), "CLF": ("CLF", "equity", "Cleveland-Cliffs, not crude"),
    "BITCOIN": ("BTC-USD", "crypto", ""), "BTC": ("BTC-USD", "crypto", "MFR and Hedgeye mean the coin; Yahoo's BTC is a fund"),
    "ETH": ("ETH-USD", "crypto", "MFR and Hedgeye mean the coin; Yahoo's ETH is a fund"),
    "USD/YEN": ("USDJPY=X", "fx", ""), "USDJPY": ("USDJPY=X", "fx", ""), "EURUSD": ("EURUSD=X", "fx", ""),
    "GBPUSD": ("GBPUSD=X", "fx", ""), "AUDUSD": ("AUDUSD=X", "fx", ""), "USDCAD": ("USDCAD=X", "fx", ""),
    "EUR": ("EURUSD=X", "fx", ""), "GBP": ("GBPUSD=X", "fx", ""), "AUD": ("AUDUSD=X", "fx", ""),
    "CAD": ("USDCAD=X", "fx", "Canadian dollars per US dollar"), "CHF": ("USDCHF=X", "fx", "Swiss francs per US dollar"),
    "JPY": ("USDJPY=X", "fx", "yen per US dollar"),
    "AAVE": ("AAVE-USD", "crypto", ""), "ADA": ("ADA-USD", "crypto", ""), "DOGE": ("DOGE-USD", "crypto", ""),
    "AVAX": ("AVAX-USD", "crypto", ""), "XRP": ("XRP-USD", "crypto", ""),
    "HSI": ("^HSI", "index", ""), "KOSPI": ("^KS11", "index", ""), "NIFTY": ("^NSEI", "index", ""),
    "IBOV": ("^BVSP", "index", ""), "AEX": ("^AEX", "index", ""), "IPC": ("^MXX", "index", ""),
    "JKSE": ("^JKSE", "index", ""), "KLCI": ("^KLSE", "index", ""), "MERV": ("^MERV", "index", ""),
    "PSEI": ("PSEI.PS", "index", ""), "ATX": ("^ATX", "index", ""), "ISEQ": ("^ISEQ", "index", ""),
    "PX": (None, "index", "Prague index; Yahoo has no series"), "IMOEX": ("IMOEX.ME", "index", ""),
    "KAG": ("SI=F", "future", "Kinesis silver, priced off the future"), "KAU": ("GC=F", "future", "Kinesis gold, priced off the future"),
    "CORE": (None, "cash", "Fidelity core cash"),
    "SPAXX": (None, "cash", "Fidelity money market"), "SPAXX**": (None, "cash", "Fidelity money market"),
    "CORE**": (None, "cash", "Fidelity core cash"), "FDRXX": (None, "cash", "Fidelity money market"),
    "PENDING ACTIVITY": (None, "cash", "Fidelity line, not a holding"),
}
# the same letters meaning something else in one source
SCOPED = {
    ("SOL", "kinesis"): ("SOL-USD", "crypto", "Solana"), ("XAG", "kinesis"): ("SI=F", "future", "silver, priced off the future"),
    ("KAG", "kinesis"): ("SI=F", "future", "silver, priced off the future"),
    ("XAU", "kinesis"): ("GC=F", "future", "gold, priced off the future"),
    ("KAU", "kinesis"): ("GC=F", "future", "gold, priced off the future"),
    ("XRP", "kinesis"): ("XRP-USD", "crypto", ""), ("AVAX", "kinesis"): ("AVAX-USD", "crypto", ""),
}
CORE_FUNDS = """SPY QQQ IWM DIA MDY EFA EEM TLT IEF SHY LQD HYG GLD SLV USO UNG UUP DBC DBA XLB XLC XLE XLF XLI XLK XLP
XLRE XLU XLV XLY SMH KRE XHB ITB XOP OIH GDX FXI EWJ EWZ EWG EWU INDA VNQ TIP BKLN PFF JNK AGG BND VXX""".split()
COIN_ROOTS = {"BTC", "ETH", "SOL", "XRP", "AVAX", "RUNE", "TRX", "DOGE", "ADA", "LINK", "LTC", "BNB", "DOT", "SUI"}


def resolve(sp: str):
    """(symbol or None, asset type, note) for one source spelling."""
    t = (sp or "").strip().upper()
    if not t:
        return None, "unknown", "blank"
    if t in FIXED:
        return FIXED[t]
    if re.fullmatch(r"-?[A-Z]{1,6}\d{6}[CP][\d.]+", t):
        return None, "option", ""
    if t.startswith("/") or ":" in t:
        return None, "future", "dated contract; the continuous series is under the root"
    if t.startswith("^"):
        return t, "index", ""
    m = re.fullmatch(r"([0-9A-Z]+)(_F|=F)", t)
    if m:
        root = m.group(1)
        return (f"{root}=F", "future", "") if root in YF_FUTURES else (None, "future", "Eurex or other contract, no public daily history")
    m = re.fullmatch(r"([A-Z]{3})/([A-Z]{3})", t)
    if m:
        return f"{m.group(1)}{m.group(2)}=X", "fx", ""
    if re.fullmatch(r"[A-Z]{6}=X|[A-Z]{3}=X", t):
        return t, "fx", ""
    m = re.fullmatch(r"([A-Z]{2,5})-?USD", t)
    if m and m.group(1) in COIN_ROOTS:
        return f"{m.group(1)}-USD", "crypto", ""
    m = re.fullmatch(r"([A-Z]{1,5})/([A-Z])", t) or re.fullmatch(r"([A-Z]{1,5})\.([ABC])", t)
    if m:
        return f"{m.group(1)}-{m.group(2)}", "equity", "share class"
    if re.fullmatch(r"[A-Z]{1,5}(-[A-Z])?", t):
        return t, "equity", ""
    if re.fullmatch(r"[0-9A-Z-]{1,12}\.[A-Z]{1,2}", t):
        return t, "equity", "foreign listing, local currency"
    return None, "unknown", "not a tradable name"


def source_spellings():
    """{spelling: set(tables)} from every ticker / symbol / sym column."""
    out = {}
    with get_conn() as c:
        cur = c.cursor()
        cur.execute("""select c.table_name, c.column_name from information_schema.columns c
                       join information_schema.tables t on t.table_name = c.table_name and t.table_schema = c.table_schema
                       where c.table_schema = 'public' and t.table_type = 'BASE TABLE'
                         and c.column_name in ('ticker', 'symbol', 'sym', 'underlying')
                         and c.table_name not in ('symbol_map', 'prices_daily', 'prices_intraday')""")
        for t, col in cur.fetchall():
            try:
                cur.execute(f'select distinct "{col}" from "{t}" where "{col}" is not null')
                for (x,) in cur.fetchall():
                    out.setdefault(str(x).strip(), set()).add(t)
            except Exception:
                c.rollback()
    out.pop("", None)
    return out


def build_map(commit: bool) -> int:
    sp = source_spellings()
    rows = []
    for s, tabs in sorted(sp.items()):
        sym, kind, note = resolve(s)
        wanted = bool(sym) and (len(tabs) >= 2 or any(t in PRIMARY for t in tabs))
        rows.append((s, "", sym, kind, wanted, note or None))
    for (s, scope), (sym, kind, note) in SCOPED.items():
        rows.append((s, scope, sym, kind, bool(sym), note or None))
    for s in CORE_FUNDS:
        if s not in sp:
            rows.append((s, "", s, "equity", True, "core fund"))
    by = {}
    for r in rows:
        by[r[3]] = by.get(r[3], 0) + 1
    priced = sorted({r[2] for r in rows if r[4]})
    print(f"symbol_map: {len(rows)} spellings -> {len({r[2] for r in rows if r[2]})} symbols; {len(priced)} to price")
    print("  by type:", ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda x: -x[1])))
    multi = {}
    for r in rows:
        if r[2] and r[1] == "":
            multi.setdefault(r[2], []).append(r[0])
    multi = {k: v for k, v in multi.items() if len(v) > 1}
    print(f"  {len(multi)} symbols reached by more than one spelling, e.g. " +
          "; ".join(f"{k} <- {', '.join(v)}" for k, v in list(sorted(multi.items()))[:8]))
    if commit:
        import psycopg2.extras as ex
        with get_conn() as c:
            cur = c.cursor()
            with open(os.path.join(ROOT, "migrations", "156_prices.sql"), encoding="utf-8") as f:
                cur.execute(f.read())
            ex.execute_values(cur, """insert into symbol_map (spelling, scope, symbol, asset_type, priced, note)
                                      values %s on conflict (spelling, scope) do update set symbol = excluded.symbol,
                                      asset_type = excluded.asset_type, priced = excluded.priced,
                                      note = excluded.note, updated_at = now()""", rows, page_size=2000)
            c.commit()
        print("  written")
    return 0


def priced_symbols():
    with get_conn() as c:
        cur = c.cursor()
        cur.execute("select symbol, min(asset_type) from symbol_map where priced and symbol is not null group by 1 order by 1")
        return cur.fetchall()


def is_core(sym, kind):
    return kind in ("index", "future", "fx", "crypto", "rate") or sym in CORE_FUNDS


def _frames(df, batch):
    """yield (symbol, frame) from a yfinance download of one or many symbols."""
    import pandas as pd
    if df is None or df.empty:
        return
    if isinstance(df.columns, pd.MultiIndex):
        have = set(df.columns.get_level_values(0))
        for s in batch:
            if s in have:
                yield s, df[s].dropna(how="all")
    else:
        yield batch[0], df.dropna(how="all")


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if v != v else v


def et_now():
    from zoneinfo import ZoneInfo
    return dt.datetime.now(ZoneInfo("America/New_York"))


def load_daily(full: bool, commit: bool, only=None) -> int:
    import psycopg2.extras as ex
    import yfinance as yf
    syms = priced_symbols()
    if only:
        syms = [x for x in syms if x[0] in only]
    now = et_now()
    last_ok = now.date() if now.hour >= 17 else now.date() - dt.timedelta(days=1)   # never keep a bar still forming
    groups = {}
    for s, kind in syms:
        start = (START_CORE if is_core(s, kind) else START_ALL) if full else str(now.date() - dt.timedelta(days=10))
        groups.setdefault(start, []).append(s)
    got, rows_n, empty = set(), 0, []
    for start, names in groups.items():
        for i in range(0, len(names), BATCH):
            batch = names[i:i + BATCH]
            df = None
            for attempt in range(3):
                try:
                    df = yf.download(batch, start=start, auto_adjust=False, actions=True, group_by="ticker",
                                     progress=False, threads=True)
                    break
                except Exception as e:
                    print(f"  retry {attempt + 1} ({type(e).__name__})")
                    time.sleep(10 * (attempt + 1))
            rows = []
            for s, fr in _frames(df, batch):
                for idx, r in fr.iterrows():
                    d = idx.date()
                    cl = _f(r.get("Close"))
                    if cl is None or d > last_ok:
                        continue
                    rows.append((s, d, _f(r.get("Open")), _f(r.get("High")), _f(r.get("Low")), cl, _f(r.get("Adj Close")),
                                 _f(r.get("Volume")), _f(r.get("Dividends")) or 0.0, _f(r.get("Stock Splits")) or 0.0))
                if len(fr):
                    got.add(s)
            empty += [s for s in batch if s not in got]
            rows_n += len(rows)
            if commit and rows:
                with get_conn() as c:
                    cur = c.cursor()
                    ex.execute_values(cur, """insert into prices_daily (symbol, bar_date, open, high, low, close, adj_close,
                                              volume, dividend, split) values %s on conflict (symbol, bar_date) do update set
                                              open = excluded.open, high = excluded.high, low = excluded.low,
                                              close = excluded.close, adj_close = excluded.adj_close, volume = excluded.volume,
                                              dividend = excluded.dividend, split = excluded.split, loaded_at = now()""",
                                      rows, page_size=5000)
                    c.commit()
            print(f"  {start} {i + len(batch)}/{len(names)}: {len(rows):,} bars", flush=True)
            time.sleep(1)
    print(f"prices_daily {'(written)' if commit else '(dry run)'}: {len(got)} of {len(syms)} symbols, {rows_n:,} bars; "
          f"{len(empty)} returned nothing")
    if empty:
        print("  nothing for:", ", ".join(sorted(empty)[:80]) + (" ..." if len(empty) > 80 else ""))
    return 0


def core_intraday():
    """symbols whose 5-minute bars go in the table: the book (ever held), the macro core, the desk watch list."""
    with get_conn() as c:
        cur = c.cursor()
        cur.execute("""select distinct m.symbol from symbol_map m where m.priced and m.symbol is not null and (
                         m.asset_type in ('index', 'future', 'fx', 'crypto', 'rate')
                         or m.spelling in (select distinct symbol from book_positions where not coalesce(is_option, false)))""")
        out = {r[0] for r in cur.fetchall()}
    return out | set(CORE_FUNDS)


def load_intraday(commit: bool, only=None) -> int:
    import psycopg2.extras as ex
    import yfinance as yf
    syms = [s for s, _ in priced_symbols()]
    if only:
        syms = [s for s in syms if s in only]
    core = core_intraday()
    os.makedirs(INTRADAY_DIR, exist_ok=True)
    stamp = et_now().strftime("%Y-%m-%d_%H%M")
    got, files, rows_n = set(), 0, 0
    for i in range(0, len(syms), BATCH):
        batch = syms[i:i + BATCH]
        df = None
        for attempt in range(3):
            try:
                df = yf.download(batch, period="60d", interval="5m", auto_adjust=False, group_by="ticker",
                                 progress=False, threads=True, prepost=False)
                break
            except Exception as e:
                print(f"  retry {attempt + 1} ({type(e).__name__})")
                time.sleep(10 * (attempt + 1))
        if df is None or df.empty:
            print(f"  {i + len(batch)}/{len(syms)}: nothing", flush=True)
            continue
        if commit:      # the whole answer is kept as a file: nothing depends on the table having it
            df.to_parquet(os.path.join(INTRADAY_DIR, f"5m_{stamp}_{i // BATCH:03d}.parquet"), compression="zstd")
            files += 1
        rows = []
        for s, fr in _frames(df, batch):
            if len(fr):
                got.add(s)
            if s not in core:
                continue
            for idx, r in fr.iterrows():
                cl = _f(r.get("Close"))
                if cl is None:
                    continue
                rows.append((s, "5m", idx.to_pydatetime(), _f(r.get("Open")), _f(r.get("High")), _f(r.get("Low")), cl,
                             _f(r.get("Volume"))))
        rows_n += len(rows)
        if commit and rows:
            with get_conn() as c:
                cur = c.cursor()
                ex.execute_values(cur, """insert into prices_intraday (symbol, bar_size, bar_start, open, high, low, close, volume)
                                          values %s on conflict (symbol, bar_size, bar_start) do update set
                                          open = excluded.open, high = excluded.high, low = excluded.low, close = excluded.close,
                                          volume = excluded.volume, loaded_at = now()""", rows, page_size=5000)
                c.commit()
        print(f"  {i + len(batch)}/{len(syms)}: {len(rows):,} core bars", flush=True)
        time.sleep(1)
    print(f"prices_intraday {'(written)' if commit else '(dry run)'}: {len(got)} of {len(syms)} symbols answered; "
          f"{files} files in data/prices_intraday; {rows_n:,} bars in the table for {len(core & got)} core symbols")
    return 0


def check() -> int:
    """Holes in prices_daily. US names are held to the S&P 500's sessions; the rest to their own gaps."""
    syms = dict(priced_symbols())
    with get_conn() as c:
        cur = c.cursor()
        cur.execute("select symbol, min(bar_date), max(bar_date), count(*) from prices_daily group by 1")
        have = {r[0]: r[1:] for r in cur.fetchall()}
        cur.execute("select bar_date from prices_daily where symbol = '^GSPC' order by 1")
        cal = [r[0] for r in cur.fetchall()]
        holes = []
        for s in sorted(syms):
            if s not in have:
                holes.append((s, syms[s], "no data", "", ""))
        if cal:
            last = cal[-1]
            for s, (a, b, n) in sorted(have.items()):
                kind = syms.get(s, "")
                if (last - b).days > 5:
                    holes.append((s, kind, "stopped", str(b), f"{(last - b).days} days behind"))
            us = [s for s, k in syms.items() if k == "equity" and "." not in s and s in have]
            cur.execute("""select p.symbol, array_agg(p.bar_date) from prices_daily p where p.symbol = any(%s)
                           and p.bar_date >= %s group by 1""", (us, cal[0]))
            for s, days in cur.fetchall():
                d = set(days)
                first = min(d)
                miss = [x for x in cal if x >= first and x <= have[s][1] and x not in d]
                if miss:
                    holes.append((s, "equity", "missing sessions", str(miss[0]), f"{len(miss)} sessions, last {miss[-1]}"))
    with open(HOLES_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "asset_type", "hole", "from", "detail"])
        w.writerows(holes)
    kinds = {}
    for h in holes:
        kinds[h[2]] = kinds.get(h[2], 0) + 1
    tot = sum(v[2] for v in have.values())
    print(f"prices_daily: {len(have)} of {len(syms)} priced symbols have data, {tot:,} bars"
          + (f", S&P calendar {cal[0]} to {cal[-1]}" if cal else ""))
    print("holes: " + (", ".join(f"{k} {v}" for k, v in kinds.items()) or "none") + f" -> {os.path.relpath(HOLES_CSV, ROOT)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["map", "daily", "intraday", "check"])
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--symbols", help="comma list, to load only these")
    a = ap.parse_args()
    only = set(a.symbols.split(",")) if a.symbols else None
    if a.what == "map":
        return build_map(a.commit)
    if a.what == "daily":
        return load_daily(a.full, a.commit, only)
    if a.what == "intraday":
        return load_intraday(a.commit, only)
    return check()


if __name__ == "__main__":
    sys.exit(main())
