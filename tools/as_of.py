"""The "as of" reader: at one moment, what did every gauge say? (step 6 of DATA_CLEANUP_WEEKEND.md, Kris 12/6)

    from tools.as_of import as_of
    rows = as_of("2026-12-03 10:30", tickers=["NVDA", "SPY"])     # ts is ET clock time
    # -> list of dicts: series, key, field, value, known_at (ET), basis

    py -m tools.as_of "2026-12-03 10:30" --tickers NVDA,SPY
    py -m tools.as_of "2026-12-03 10:30" --tickers NVDA --long          # one line per field
    py -m tools.as_of "2026-12-03 10:30" --csv out.csv                  # every name, to a file

No look-ahead. A row counts only if it was already known at ts, and each series says how "known" is
judged (the basis column):
  read time / mail arrival   the row's own clock (converted to ET) is at or before ts
  bar closed                 a daily bar counts after that day's close; a 5-minute bar after it ends
  arrival                    a daily table with only a date: the row's write time when it was written
                             within a few days of its date; else (history loaded later) the date plus
                             the time by which that table has normally arrived (9 days in 10)
  assumed                    no usable write time: taken as known at 9:30 ET the next morning, or after
                             the series' own publishing delay where that is longer (FRED)
For each series and key the newest data that passes is returned. Read-only.

tickers=None returns every name. With tickers, per-name series are cut to those names (prices go
through symbol_map, so SPX finds ^GSPC); market-wide series (index levels, Tier 1 Alpha, FRED, quads)
always come back. Risk Range keys are Hedgeye's spellings: USD there is the dollar index.

To add a gauge: one entry in REGISTRY (20 lines or fewer). An entry is
  series   plain name                    rel     view or table (or a sub-select) to read
  key      SQL for the name column       fields  {output field: SQL expression}
  known    SQL giving the ET time the row was known; use a helper: read_time(), bar_close(), arrival(), assumed()
  basis    SQL text saying which rule applied (the helpers fill it)
  order    SQL for "newest data" (default: known)
  prune    optional SQL filter that keeps the scan small; %(ts)s = the moment, %(d)s = its date.
           It also sets how old a value may be and still be returned.
  scope    "name" (cut by tickers) or "market" (always returned)
  always   keys of a per-name series to return whatever tickers were asked
  use_map  True if the key is a symbol_map symbol (prices)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import sys
from decimal import Decimal

from db_pg import get_conn

ET = "America/New_York"
TS_TZ = f"(%(ts)s::timestamp at time zone '{ET}')"      # the moment as a zoned time, for pruning zoned columns


def et(col):
    """A zoned time column as ET clock time."""
    return f"({col} at time zone '{ET}')"


def read_time(expr, basis="read time"):
    """The row carries its own clock: expr is already ET clock time (wrap zoned columns in et())."""
    return dict(known=expr, basis=f"'{basis}'")


def bar_close(date_col, sym_col):
    """A daily bar is known after its close: 4 PM ET; futures 6 PM ET; coins and currencies at the end of the UTC day."""
    return dict(basis="'bar closed'", known=f"""case
        when {sym_col} like '%%-USD' or {sym_col} like '%%=X'
            then (({date_col} + 1)::timestamp at time zone 'UTC') at time zone '{ET}'
        when {sym_col} like '%%=F' then {date_col}::timestamp + interval '18 hours'
        else {date_col}::timestamp + interval '16 hours' end""")


def arrival(rel, date_col, write_expr, fresh_days=3):
    """Date-only table with a write time (ET). Written within fresh_days of its date: the write time.
    Else: the date + the lag by which this table has normally arrived (90th percentile of the fresh rows)."""
    fresh = f"{write_expr} >= {date_col}::timestamp and {write_expr} < {date_col}::timestamp + interval '{fresh_days} days'"
    usual = (f"coalesce((select percentile_cont(0.9) within group (order by {write_expr} - {date_col}::timestamp) "
             f"from {rel} where {fresh}), interval '1 day 9 hours 30 minutes')")
    return dict(known=f"case when {fresh} then {write_expr} else {date_col}::timestamp + {usual} end",
                basis=f"case when {fresh} then 'arrival (write time)' else 'arrival (usual time; loaded later)' end")


def assumed(date_col, days="1"):
    """No usable write time: known at 9:30 ET, `days` (a number or SQL) after the date."""
    return dict(known=f"{date_col}::timestamp + ({days}) * interval '1 day' + interval '9 hours 30 minutes'",
                basis=f"'assumed: 9:30 ET, ' || ({days}) || ' day(s) after the date'")


RISK_RANGE = ("(select r.*, coalesce(e.received_at, r.parsed_at) at time zone 'America/New_York' as got_et "
              "from hedgeye_risk_ranges r left join hedgeye_emails_raw e on e.message_id = r.source_email_id) rr")
# mfr_snapshots is read through the same date rule as v_clean_mfr_snapshots (market_date = the payload's
# range date) but row by row: the view keeps one read per range date, often a later one, and "as of"
# needs every read with its own time.
MFR = ("(select m.*, left(m.full_payload->>'latestRangeDate', 10)::date as market_date from mfr_snapshots m) mf")
# FRED: fetched_at is rewritten on every fetch, so it cannot say when a value first arrived. lag = how many
# days the series' newest value trails the newest fetch today; used as the publishing delay (at least 1 day).
FRED = ("(select o.series_id, o.obs_date, o.value, m.frequency, l.lag from fred_observations o "
        "join fred_series_meta m using (series_id) "
        "join (select series_id, (max(fetched_at) at time zone 'America/New_York')::date - max(obs_date) as lag "
        "from fred_observations group by 1) l using (series_id)) fr")

REGISTRY = [
    dict(series="Hedgeye Risk Range", rel=RISK_RANGE, key="ticker", scope="name", order="signal_date",
         fields={"for_date": "signal_date", "range_low": "buy_trade", "range_high": "sell_trade", "trend": "trend",
                 "prev_close": "prev_close"},
         prune="signal_date between %(d)s::date - 10 and %(d)s::date",
         **arrival(RISK_RANGE, "signal_date", "got_et", fresh_days=1)),
    dict(series="Hedgeye Real-Time Alert (last)", rel="v_clean_hedgeye_rta", key="ticker", scope="name",
         fields={"alert_time": et("signal_ts"), "action": "action", "side": "side", "type": "signal_type", "price": "price"},
         prune="signal_date between %(d)s::date - 30 and %(d)s::date",
         **read_time(f"coalesce({et('mail_received_at')}, {et('signal_ts')})", "mail arrival")),
    dict(series="MFR snapshot", rel=MFR, key="ticker", scope="name", order="market_date",
         fields={"for_date": "market_date", "range_low": "range_low", "range_high": "range_high", "trend": "trend_signal",
                 "momentum": "momentum_signal", "hurst": "hurst", "hurst_3mo": "hurst_3mo", "iv": "iv", "rv": "rv",
                 "iv30": "iv30_mfr"},
         prune=f"fetched_at between {TS_TZ} - interval '10 days' and {TS_TZ}",
         **read_time(et("fetched_at"))),
    dict(series="Price: last daily close", rel="prices_daily", key="symbol", scope="name", use_map=True,
         always=("^GSPC", "^VIX"), order="bar_date", fields={"bar_date": "bar_date", "close": "close"},
         prune="bar_date between %(d)s::date - 10 and %(d)s::date", **bar_close("bar_date", "symbol")),
    dict(series="Price: last 5-minute bar", rel="prices_intraday", key="symbol", scope="name", use_map=True,
         always=("^GSPC", "^VIX"), fields={"bar_start": et("bar_start"), "close": "close"},
         prune=f"bar_size = '5m' and bar_start between {TS_TZ} - interval '5 days' and {TS_TZ}",
         **read_time(f"{et('bar_start')} + interval '5 minutes'", "bar closed")),
    dict(series="SpotGamma index levels (Founder's Note)", rel="sg_index_levels", key="sym", scope="market",
         order="note_date",
         fields={"note_date": "note_date", "ref_price": "ref_price", "vol_trigger": "vol_trigger", "zero_gamma": "zero_gamma",
                 "call_wall": "call_wall", "put_wall": "put_wall", "abs_gamma": "abs_gamma_strike", "gamma_tilt": "gamma_tilt",
                 "rr25": "rr25", "move_low": "implied_move_low", "move_high": "implied_move_high", "risk_pivot": "risk_pivot"},
         prune="note_date between %(d)s::date - 10 and %(d)s::date",
         **arrival("sg_index_levels", "note_date", et("parsed_at"))),
    dict(series="SpotGamma watcher read", rel="sg_watch_reads", key="'SPX'", scope="market",
         fields={"spx": "spx", "vs_vol_trigger": "vs_vol_trigger", "gamma_zone": "gamma_zone", "floor": "floor_below",
                 "ceiling": "ceiling_above", "hiro_usd": "hiro_usd", "hiro_30m": "hiro_30m", "charm_pin": "charm_pin",
                 "drift": "drift", "hiro_vs_map": "hiro_vs_map", "vix": "vix"},
         prune="read_date between %(d)s::date - 7 and %(d)s::date", **read_time("read_at")),
    dict(series="SpotGamma vol dashboard", rel="sg_vol_intraday", key="sym", scope="name", always=("SPX",),
         order="as_of",
         fields={"data_time": et("as_of"), "px": "px", "iv30": "iv30", "iv30_pos": "iv30_pos", "front_iv": "front_iv",
                 "iv90": "iv90", "slope": "slope", "atm_iv": "atm_iv", "atm_pos": "atm_pos", "put_skew": "put_skew"},
         prune=f"captured_at between {TS_TZ} - interval '7 days' and {TS_TZ}", **read_time(et("captured_at"))),
    dict(series="Tier 1 Alpha daily", rel="t1a_snapshots", key="'SPX'", scope="market", order="report_date",
         fields={"report_date": "report_date", "data_date": "data_date", "gamma": "gamma_exposure",
                 "flow_risk": "systematic_flow_risk", "spx_last": "spx_last", "gex_flip": "gex_flip",
                 "gex_throttle": "gex_throttle", "upper_band": "upper_pv_band", "lower_band": "lower_pv_band",
                 "implied_move_pct": "implied_move_pct", "positioning_z": "sys_positioning_z", "cta": "cta_position",
                 "vol_control_bn": "vc_notional_bn"},
         prune="report_date between %(d)s::date - 10 and %(d)s::date",
         **arrival("t1a_snapshots", "report_date", et("parsed_at"), fresh_days=1)),
    dict(series="FRED daily series", rel=FRED, key="series_id", scope="market", order="obs_date",
         fields={"obs_date": "obs_date", "value": "value"},
         prune="frequency = 'D' and obs_date between %(d)s::date - 30 and %(d)s::date",
         **assumed("obs_date", "greatest(lag, 1)")),
    dict(series="FRED weekly series", rel=FRED, key="series_id", scope="market", order="obs_date",
         fields={"obs_date": "obs_date", "value": "value"},
         prune="frequency = 'W' and obs_date between %(d)s::date - 60 and %(d)s::date",
         **assumed("obs_date", "greatest(lag, 7)")),
    dict(series="Hedgeye quad (dashboard header)", rel="hedgeye_quad", key="'US'", scope="market",
         fields={"monthly_quad": "monthly_quad", "quarterly_quad": "quarterly_quad", "global_quad": "global_quad"},
         **read_time(et("scraped_at"))),
    dict(series="Hedgeye monthly quad probabilities", rel="hedgeye_monthly_quad_probs", key="month", scope="market",
         order="as_of", fields={"as_of": "as_of", "quad": "quad", "p1": "p1", "p2": "p2", "p3": "p3", "p4": "p4"},
         prune="as_of between %(d)s::date - 21 and %(d)s::date",
         **arrival("hedgeye_monthly_quad_probs", "as_of", et("loaded_at"), fresh_days=10)),
]


def _clean(v):
    if isinstance(v, Decimal):
        v = float(v)
    if isinstance(v, float):
        return round(v, 6)
    if isinstance(v, dt.datetime):
        return v.replace(tzinfo=None, microsecond=0)
    return v


def _query(cur, e, ts, keys):
    names = list(e["fields"])
    sel = ", ".join(f"{expr} as f{i}" for i, expr in enumerate(e["fields"].values()))
    where = [e["prune"]] if e.get("prune") else []
    if keys is not None:
        where.append(f"{e['key']} = any(%(keys)s)")
    sql = (f"select distinct on (k) k, known_at, basis, {', '.join(f'f{i}' for i in range(len(names)))} from ("
           f"select ({e['key']})::text as k, ({e['known']}) as known_at, ({e['basis']}) as basis, "
           f"({e.get('order') or e['known']}) as ord, {sel} from {e['rel']}"
           f"{' where ' + ' and '.join(where) if where else ''}) x "
           f"where known_at <= %(ts)s::timestamp order by k, ord desc, known_at desc")
    cur.execute(sql, dict(ts=ts, d=ts.date(), keys=keys))
    for row in cur.fetchall():
        k, known, basis = row[0], _clean(row[1]), row[2]
        for name, v in zip(names, row[3:]):
            if v is not None:
                yield dict(series=e["series"], key=k, field=name, value=_clean(v), known_at=known, basis=basis)


def as_of(ts, tickers=None, series=None):
    """Latest value of every gauge already known at ts (ET). Returns tidy rows, newest known_at never after ts.
    series: optional list of words; only registry entries whose name contains one of them are read."""
    if isinstance(ts, str):
        ts = dt.datetime.fromisoformat(ts)
    ts = ts.replace(tzinfo=None)
    tickers = [t.strip().upper() for t in tickers if t.strip()] if tickers else None
    out = []
    with get_conn() as c:
        cur = c.cursor()
        mapped = []
        if tickers:
            cur.execute("select symbol from symbol_map where spelling = any(%s) and scope = '' and symbol is not null",
                        (tickers,))
            mapped = [r[0] for r in cur.fetchall()]
        for e in REGISTRY:
            if series and not any(w.lower() in e["series"].lower() for w in series):
                continue
            keys = None
            if tickers and e.get("scope") == "name":
                keys = sorted(set((mapped or tickers) if e.get("use_map") else tickers) | set(e.get("always", ())))
            try:
                out.extend(_query(cur, e, ts, keys))
            except Exception as ex:          # one broken gauge must not hide the others
                c.rollback()
                out.append(dict(series=e["series"], key="", field="ERROR", value=f"{type(ex).__name__}: {str(ex)[:120]}",
                                known_at=None, basis="not read"))
    late = [r for r in out if r["known_at"] is not None and r["known_at"] > ts]
    if late:
        raise AssertionError(f"look-ahead: {len(late)} rows known after {ts}: {late[:3]}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="What every gauge said at one moment (ET), with no look-ahead.")
    ap.add_argument("ts", help='ET time, e.g. "2026-12-03 10:30"')
    ap.add_argument("--tickers", default="", help="comma list; leave out for every name")
    ap.add_argument("--series", default="", help="comma list of words; only series whose name contains one")
    ap.add_argument("--long", action="store_true", help="one line per field")
    ap.add_argument("--limit", type=int, default=12, help="keys printed per series (default 12; 0 = all)")
    ap.add_argument("--csv", default="", help="also write every row to this file")
    a = ap.parse_args()
    ts = dt.datetime.fromisoformat(a.ts)
    rows = as_of(ts, [t for t in a.tickers.split(",") if t] or None, [s for s in a.series.split(",") if s] or None)
    if a.csv:
        with open(a.csv, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["series", "key", "field", "value", "known_at", "basis"])
            w.writeheader()
            w.writerows(rows)
    print(f"As of {ts:%a %Y-%m-%d %H:%M} ET" + (f", tickers {a.tickers}" if a.tickers else ", every name"))
    groups = {}
    for r in rows:
        groups.setdefault(r["series"], {}).setdefault(r["key"], []).append(r)
    for e in REGISTRY:
        keys = groups.get(e["series"])
        if a.series and not keys and not any(w.lower() in e["series"].lower() for w in a.series.split(",")):
            continue
        if not keys:
            print(f"\n{e['series']}: nothing known yet (or nothing inside its look-back window)")
            continue
        print(f"\n{e['series']} ({len(keys)} key{'s' if len(keys) != 1 else ''})")
        shown = sorted(keys)[:a.limit] if a.limit else sorted(keys)
        for k in shown:
            rs = keys[k]
            head = f"  {k:<10} known {rs[0]['known_at']:%m/%d %H:%M}  [{rs[0]['basis']}]" if rs[0]["known_at"] else f"  {k}"
            if a.long:
                print(head)
                for r in rs:
                    print(f"      {r['field']:<18} {r['value']}")
            else:
                print(head + "  " + "  ".join(f"{r['field']}={r['value']}" for r in rs))
        if len(keys) > len(shown):
            print(f"  ... and {len(keys) - len(shown)} more (use --limit 0 or --csv)")
    known = [r["known_at"] for r in rows if r["known_at"]]
    if known:
        print(f"\nCheck: {len(rows)} values, newest known_at {max(known):%Y-%m-%d %H:%M:%S} <= {ts:%Y-%m-%d %H:%M}: "
              f"{'OK, no look-ahead' if max(known) <= ts else 'FAIL'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
