"""Stock-take of everything captured: every table and every raw folder, on one page (Kris 11/24, 11/28).

For every table in the bot's database: rows, the date column the data is keyed on, first and last
day, how many days have data, rows per day, the read-time column and reads per day (how many
separate reads landed on a typical day: 1 means a later read the same day replaces or is the only
one), and the primary key. For every folder under data/: files, size, first and last file date.

Read-only. Writes docs/playbook/DATA_STOCKTAKE.md (local file) and a CSV next to it in data/.

    py -m tools.data_stocktake              # everything
    py -m tools.data_stocktake --no-files   # tables only
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import sys

from db_pg import get_conn

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_MD = os.path.join(ROOT, "docs", "playbook", "DATA_STOCKTAKE.md")
OUT_CSV = os.path.join(ROOT, "data", "data_stocktake.csv")

# columns that say when the bot wrote the row, not what day the data is about
INGEST = ("loaded_at", "parsed_at", "created_at", "updated_at", "inserted_at", "ingested_at", "saved_at",
          "fetched_at", "captured_at", "scraped_at", "received_at", "written_at", "stored_at")
# preferred data-day columns, best first
PREFER = ("signal_date", "trade_date", "report_date", "data_date", "snapshot_date", "bar_date", "as_of_date",
          "obs_date", "pub_date", "published_date", "session_date", "read_date", "date", "day", "as_of", "ts",
          "read_at", "read_ts", "signal_ts", "published_at", "sent_at", "email_date")


def pick_columns(cols):
    """(data-day column, read-time column) from [(name, type)]."""
    dated = [(n, t) for n, t in cols if t in ("date", "timestamp without time zone", "timestamp with time zone")]
    if not dated:
        return None, None
    names = [n for n, _ in dated]
    day = next((p for p in PREFER if p in names), None)
    if not day:
        plain = [n for n, t in dated if t == "date"] or [n for n in names if n not in INGEST]
        day = (plain or names)[0]
    stamps = [n for n, t in dated if t != "date"]
    read = next((n for n in stamps if n != day and n not in INGEST), None) or next((n for n in stamps if n != day), None)
    if not read and dict(dated)[day] != "date":
        read = day
    return day, read


def tables():
    out = []
    with get_conn() as c:
        cur = c.cursor()
        cur.execute("select table_name from information_schema.tables where table_schema='public' "
                    "and table_type='BASE TABLE' order by 1")
        names = [r[0] for r in cur.fetchall()]
        cur.execute("""select tc.table_name, string_agg(kcu.column_name, ', ' order by kcu.ordinal_position)
                       from information_schema.table_constraints tc
                       join information_schema.key_column_usage kcu
                         on kcu.constraint_name = tc.constraint_name and kcu.table_schema = tc.table_schema
                       where tc.table_schema='public' and tc.constraint_type in ('PRIMARY KEY')
                       group by 1""")
        pk = dict(cur.fetchall())
        cur.execute("""select tc.table_name, tc.constraint_name,
                              string_agg(kcu.column_name, ', ' order by kcu.ordinal_position)
                       from information_schema.table_constraints tc
                       join information_schema.key_column_usage kcu
                         on kcu.constraint_name = tc.constraint_name and kcu.table_schema = tc.table_schema
                       where tc.table_schema='public' and tc.constraint_type = 'UNIQUE'
                       group by 1, 2""")
        uniq = {}
        for t, _, cols_ in cur.fetchall():
            uniq.setdefault(t, cols_)
        for t in names:
            cur.execute("select column_name, data_type from information_schema.columns "
                        "where table_schema='public' and table_name=%s order by ordinal_position", (t,))
            cols = cur.fetchall()
            day, read = pick_columns(cols)
            row = dict(table=t, rows=0, day_col=day or "", first="", last="", days=0, rows_per_day="",
                       read_col=read or "", reads_per_day="", max_reads="", key=uniq.get(t) or pk.get(t, ""),
                       cols=len(cols))
            try:
                cur.execute(f'select count(*) from "{t}"')
                row["rows"] = cur.fetchone()[0]
                if day and row["rows"]:
                    cur.execute(f'select min("{day}")::date, max("{day}")::date, count(distinct "{day}"::date) from "{t}"')
                    a, b, n = cur.fetchone()
                    row.update(first=str(a or ""), last=str(b or ""), days=n or 0,
                               rows_per_day=round(row["rows"] / n, 1) if n else "")
                    if read:
                        cur.execute(f'''select avg(k), max(k) from (
                                          select "{day}"::date d, count(distinct date_trunc('minute', "{read}")) k
                                          from "{t}" group by 1) x''')
                        av, mx = cur.fetchone()
                        row.update(reads_per_day=round(float(av), 1) if av is not None else "", max_reads=mx or "")
            except Exception as e:      # a table we cannot read is still listed
                c.rollback()
                row["key"] = f"ERROR {type(e).__name__}"
            out.append(row)
    return out


def folders():
    base = os.path.join(ROOT, "data")
    out = []
    for name in sorted(os.listdir(base)):
        p = os.path.join(base, name)
        if not os.path.isdir(p):
            continue
        n = size = 0
        first = last = None
        subs = set()
        for d, _, files in os.walk(p):
            rel = os.path.relpath(d, p).split(os.sep)[0]
            if rel != ".":
                subs.add(rel)
            for f in files:
                try:
                    st = os.stat(os.path.join(d, f))
                except OSError:
                    continue
                n += 1
                size += st.st_size
                m = dt.date.fromtimestamp(st.st_mtime)
                first = m if first is None or m < first else first
                last = m if last is None or m > last else last
        out.append(dict(folder=f"data/{name}", files=n, mb=round(size / 1e6, 1), subfolders=len(subs),
                        first=str(first or ""), last=str(last or "")))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-files", action="store_true")
    a = ap.parse_args()
    today = dt.date.today()
    T = tables()
    F = [] if a.no_files else folders()

    with open(OUT_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(T[0].keys()))
        w.writeheader()
        w.writerows(T)

    def age(r):
        try:
            return (today - dt.date.fromisoformat(r["last"])).days
        except ValueError:
            return None

    live = [r for r in T if r["rows"]]
    empty = [r for r in T if not r["rows"]]
    undated = [r for r in live if not r["day_col"]]
    stopped = [r for r in live if age(r) is not None and age(r) > 10]
    one_read = [r for r in live if r["reads_per_day"] != "" and r["max_reads"] == 1 and age(r) is not None and age(r) <= 10]

    L = [f"# Data stock-take ({today:%m/%d/%Y}, py -m tools.data_stocktake)", "",
         f"{len(T)} tables: {len(live)} with rows, {len(empty)} empty. {sum(r['rows'] for r in T):,} rows in all. "
         f"{len(stopped)} tables have no data newer than 10 days. {len(undated)} have no date column.", ""]
    if F:
        L.append(f"{len(F)} raw folders under data/: {sum(x['files'] for x in F):,} files, {sum(x['mb'] for x in F) / 1000:.1f} GB.")
        L.append("")
    hdr = "| Table | Rows | Day column | First | Last | Days | Rows/day | Reads/day (avg, max) | Key |"
    sep = "|---|---|---|---|---|---|---|---|---|"

    def trow(r):
        reads = f"{r['reads_per_day']}, {r['max_reads']}" if r["reads_per_day"] != "" else ""
        return (f"| {r['table']} | {r['rows']:,} | {r['day_col']} | {r['first']} | {r['last']} | {r['days']} | "
                f"{r['rows_per_day']} | {reads} | {r['key']} |")

    for title, rows in (("Tables that stopped (last data more than 10 days old)", sorted(stopped, key=lambda r: r["last"])),
                        ("Live tables", sorted([r for r in live if r not in stopped and r not in undated], key=lambda r: -r["rows"])),
                        ("Tables with no date column", sorted(undated, key=lambda r: -r["rows"]))):
        L += [f"## {title} ({len(rows)})", "", hdr, sep] + [trow(r) for r in rows] + [""]
    L += [f"## Empty tables ({len(empty)})", "", ", ".join(r["table"] for r in empty), ""]
    L += [f"## Live tables with only one read on any day ({len(one_read)})",
          "A second read the same day would not show as a second point in time here.", "",
          ", ".join(r["table"] for r in one_read), ""]
    if F:
        L += ["## Raw folders", "", "| Folder | Files | MB | Subfolders | First file | Last file |", "|---|---|---|---|---|---|"]
        L += [f"| {x['folder']} | {x['files']:,} | {x['mb']:,} | {x['subfolders']} | {x['first']} | {x['last']} |"
              for x in sorted(F, key=lambda x: -x["mb"])]
        L.append("")
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L[:4]))
    print(f"Written: {os.path.relpath(OUT_MD, ROOT)} and {os.path.relpath(OUT_CSV, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
