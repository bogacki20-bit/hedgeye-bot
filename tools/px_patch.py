"""Fill daily bars that Yahoo's history is missing from the bot's own prices_daily table.

Before the open, Yahoo's daily series (yfinance history / download) can end one session short while
prices_daily, loaded the evening before, already holds that session (found 12/22 and 12/23/2026:
the scanner and sys_flows priced every name on Monday's close on Wednesday morning).
Rows are only ever ADDED after the last Yahoo bar; a bar Yahoo already has is never changed.
"""
from __future__ import annotations

import datetime as dt


def recent_bars(symbols, days: int = 10) -> dict:
    """{symbol: [(bar_date, open, high, low, close, volume), ...]} oldest first, from prices_daily."""
    import db_pg
    syms = sorted({s for s in symbols if s})
    if not syms:
        return {}
    out: dict = {}
    try:
        with db_pg.get_conn() as c, c.cursor() as cur:
            cur.execute("""select symbol, bar_date, open, high, low, close, volume from prices_daily
                           where symbol = any(%s) and bar_date >= current_date - %s and close is not null
                           order by symbol, bar_date""", (syms, days))
            for s, d, o, h, l, cl, v in cur.fetchall():
                out.setdefault(s, []).append((d, o, h, l, cl, v))
    except Exception as e:      # the fallback must never break the tool it serves
        print(f"px_patch: prices_daily not read ({type(e).__name__})")
    return out


def _stamp(index, d: dt.date):
    import pandas as pd
    ts = pd.Timestamp(d)
    tz = getattr(index, "tz", None)
    return ts.tz_localize(tz) if tz is not None else ts


def patch_ohlcv(h, bars):
    """h = one ticker's daily frame (Open/High/Low/Close/Volume). Returns (frame, rows added)."""
    import pandas as pd
    if h is None or len(h) == 0 or not bars:
        return h, 0
    last = h.index[-1].date()
    today = dt.date.today()
    add = [b for b in bars if last < b[0] <= today]
    if not add:
        return h, 0
    rows = {}
    for d, o, hi, lo, cl, v in add:
        cl = float(cl)
        row = {col: float("nan") for col in h.columns}
        for col, val in (("Open", o), ("High", hi), ("Low", lo), ("Close", cl), ("Adj Close", cl), ("Volume", v)):
            if col in row:
                row[col] = float(val) if val is not None else (cl if col != "Volume" else 0.0)
        rows[_stamp(h.index, d)] = row
    extra = pd.DataFrame.from_dict(rows, orient="index")[list(h.columns)]
    return pd.concat([h, extra]), len(add)


def patch_closes(c, bars_by_symbol):
    """c = frame of closes, one column per symbol. Returns (frame, cells added)."""
    import pandas as pd
    if c is None or c.empty or not bars_by_symbol:
        return c, 0
    n = 0
    today = dt.date.today()
    for sym in list(c.columns):
        col = c[sym].dropna()
        if col.empty:
            continue
        last = col.index[-1].date()
        for d, _o, _h, _l, cl, _v in bars_by_symbol.get(sym, []):
            if last < d <= today:
                c.loc[_stamp(c.index, d), sym] = float(cl)
                n += 1
    return c.sort_index(), n
