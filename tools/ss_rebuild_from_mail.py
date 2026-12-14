"""Rebuild the Signal Strength LONG list before 6/26/2026 from the saved emails (Kris 12/14: "Yes, rebuild it").
  py -m tools.ss_rebuild_from_mail     -> data/stalk/ss_spells_from_mail.csv (local) + a check against the 6/28 anchor
Input: data/hedgeye_mail_ss/*.eml (read-only mailbox pull, "Signal Strength Stocks: N Stocks (x added, y removed)").
Old emails carry only the Added / Removed lines (the full list was a picture), so a name already on the list on the
first email (10/6/2025) and never removed is invisible; a name removed with no add seen gets start = first email, known_start = 0.
"""
import csv, email, email.policy, email.utils, pathlib, re, sys
from zoneinfo import ZoneInfo
from parser_signal_strength import parse_body, SUBJECT_RE

SRC = pathlib.Path("data/hedgeye_mail_ss"); OUT = pathlib.Path("data/stalk/ss_spells_from_mail.csv")
ET = ZoneInfo("America/New_York")


def main():
    mails = []
    for f in sorted(SRC.glob("*.eml")):
        m = email.message_from_bytes(f.read_bytes(), policy=email.policy.default)
        subj = str(m.get("Subject", "")).replace("\n", " ")
        if not re.match(r"\s*Signal\s+Strength\s+Stocks", subj, re.I): continue
        when = email.utils.parsedate_to_datetime(m.get("Date")).astimezone(ET)
        part = m.get_body(preferencelist=("html", "plain"))
        body = part.get_content() if part else ""
        d = parse_body(body)
        n = re.search(r"\((\d+)\s+added,\s*(\d+)\s+removed\)", subj, re.I); tot = re.search(r":\s*(\d+)\s+Stocks", subj)
        mails.append((when.date(), subj, d["added"], d["removed"], (int(n.group(1)), int(n.group(2))) if n else None, int(tot.group(1)) if tot else None))
    mails.sort(key=lambda x: x[0])
    first = mails[0][0]; open_ = {}; spells = []; bad = 0
    for day, subj, add, rem, n, tot in mails:
        if n and (len(add), len(rem)) != n:
            bad += 1; print(f"COUNT MISMATCH {day}: parsed {len(add)}/{len(rem)} vs subject {n}  {subj[:60]}")
        for t in rem:
            if t in open_: spells.append((t, open_.pop(t), day, 1))
            elif not any(s[0] == t and s[2] == day for s in spells): spells.append((t, first, day, 0))
        for t in add:
            open_.setdefault(t, day)
    last = mails[-1][0]
    for t, a in open_.items(): spells.append((t, a, "", 1))
    spells.sort(key=lambda s: (s[1], s[0]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows([("ticker", "added_on", "removed_on", "known_start")] + spells)
    print(f"{len(mails)} list emails {first} to {last}; {bad} with a count mismatch; {len(spells)} spells "
          f"({sum(1 for s in spells if s[3])} with a dated add, {sum(1 for s in spells if not s[2])} open at the end) -> {OUT}")
    try:
        from db_pg import get_conn
        with get_conn() as c:
            cur = c.cursor(); cur.execute("select tickers from ss_roster_anchor where coalesce(side,'long')='long' order by anchor_date limit 1")
            anchor = set(cur.fetchone()[0])
        mine = {s[0] for s in spells if not s[2]}
        print(f"check against the first stored full list ({len(anchor)} names): {len(mine & anchor)} match, "
              f"{len(mine - anchor)} I have open that are not on it, {len(anchor - mine)} on it that I never saw added")
        print("  open but not on the list:", sorted(mine - anchor)[:25]); print("  on the list, add not seen:", sorted(anchor - mine)[:25])
    except Exception as e: print("anchor check skipped:", e)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8"); main()
