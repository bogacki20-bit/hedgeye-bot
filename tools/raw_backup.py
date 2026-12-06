"""tools/raw_backup.py - copy every raw capture file to Kris's private Google Drive (Kris 11/24/2026: "all the data
should go to the bot or this Google Drive ... if the computer ever dies there goes all the data").

The nightly tools/db_backup.py covers the DATABASE. This covers the FILES: everything under data/ (SpotGamma raw
captures, Hedgeye reports and pages, transcripts, snapshots, TradingView and MFR files, the desk's logs) plus outputs/.
It only ever adds or updates files on the Drive side and never deletes there. The local copies are touched by
--clear --commit only: the big SpotGamma raw days (data/sg_tap/<date>) older than KEEP_DAYS, and only when every
file of that day is on the Drive with the same size.

    py -m tools.raw_backup            # copy what is new or changed, then print what moved
    py -m tools.raw_backup --check    # what would be copied, nothing written
    py -m tools.raw_backup --sizes    # size of each folder here and on the Drive
    py -m tools.raw_backup --clear    # list SpotGamma raw days older than 14 days that match the Drive copy
    py -m tools.raw_backup --clear --commit   # ...and remove those days from this computer (Kris 12/6)

Target: G:\\My Drive\\Hedgeye Backups\\raw\\ (the same private, unshared folder the database backups use; never point
an outside model at it). Capture desk: run it after every evening database backup, and at midday on market days.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TARGET = pathlib.Path(r"G:\My Drive\Hedgeye Backups\raw")
FOLDERS = ["data", "outputs"]
LOG = ROOT / "data" / "raw_backup.log"


def _robocopy(src: pathlib.Path, dst: pathlib.Path, check: bool) -> tuple[int, str]:
    # /E subfolders, /XO skip files older than the Drive copy, /FFT 2-second time tolerance (cloud drives),
    # /R:1 /W:2 one retry, /XJ no junctions, /NFL /NDL /NP short output. No /PURGE or /MIR: nothing is ever deleted.
    cmd = ["robocopy", str(src), str(dst), "/E", "/XO", "/FFT", "/R:1", "/W:2", "/XJ", "/MT:8", "/NFL", "/NDL", "/NP",
           "/XF", "*.crdownload", "*.tmp", "/XD", "__pycache__"]
    if check:
        cmd.append("/L")
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    tail = [l.strip() for l in p.stdout.splitlines() if l.strip().startswith(("Dirs :", "Files :", "Bytes :"))]
    return p.returncode, " | ".join(tail)


def _size(p: pathlib.Path) -> tuple[int, int]:
    n = b = 0
    for dp, _, fs in os.walk(p):
        for f in fs:
            try:
                b += os.path.getsize(os.path.join(dp, f))
                n += 1
            except OSError:
                pass
    return n, b


def run(check: bool = False) -> int:
    if not TARGET.parent.exists():
        print(f"Google Drive folder not found: {TARGET.parent} (is Drive running?)")
        return 2
    worst = 0
    lines = []
    for name in FOLDERS:
        src = ROOT / name
        if not src.exists():
            continue
        rc, tail = _robocopy(src, TARGET / name, check)
        worst = max(worst, rc)
        lines.append(f"{name}: {'ok' if rc < 8 else 'FAILED rc=' + str(rc)} | {tail}")
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    out = f"raw_backup {stamp}{' (check only)' if check else ''} -> {TARGET}\n  " + "\n  ".join(lines)
    print(out)
    if not check:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(out + "\n")
    return 0 if worst < 8 else 1   # robocopy: 0-7 are success codes


def sizes() -> int:
    for name in FOLDERS:
        for where, p in (("here", ROOT / name), ("drive", TARGET / name)):
            if p.exists():
                n, b = _size(p)
                print(f"{name:8s} {where:6s} {n:8d} files {b / 1073741824:8.2f} GB")
            else:
                print(f"{name:8s} {where:6s} (missing)")
    return 0


KEEP_DAYS = 14
CLEAR_DIRS = ["data/sg_tap"]            # day folders named YYYY-MM-DD; the only folder big enough to matter


def clear(commit: bool = False) -> int:
    """Remove local day folders older than KEEP_DAYS once the Drive copy matches file for file (name + size)."""
    import shutil
    cutoff = dt.date.today() - dt.timedelta(days=KEEP_DAYS)
    freed = 0
    lines = []
    for rel in CLEAR_DIRS:
        src, dst = ROOT / rel, TARGET / rel
        if not src.exists():
            continue
        for day in sorted(p for p in src.iterdir() if p.is_dir()):
            try:
                d = dt.date.fromisoformat(day.name)
            except ValueError:
                continue
            if d >= cutoff:
                continue
            files = [f for f in day.rglob("*") if f.is_file()]
            bad = [f for f in files
                   if not (dst / day.name / f.relative_to(day)).is_file()
                   or (dst / day.name / f.relative_to(day)).stat().st_size != f.stat().st_size]
            size = sum(f.stat().st_size for f in files)
            if bad or not files:
                lines.append(f"{rel}/{day.name}: KEPT, {len(bad)} of {len(files)} files not matched on the Drive")
                continue
            if commit:
                shutil.rmtree(day)
            freed += size
            lines.append(f"{rel}/{day.name}: {'removed' if commit else 'would remove'} {len(files)} files, "
                         f"{size / 1073741824:.2f} GB")
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    out = (f"raw_backup clear {stamp}{'' if commit else ' (list only)'}: older than {cutoff}, "
           f"{freed / 1073741824:.2f} GB\n  " + "\n  ".join(lines or ["nothing old enough"]))
    print(out)
    if commit:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(out + "\n")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--sizes", action="store_true")
    ap.add_argument("--clear", action="store_true")
    ap.add_argument("--commit", action="store_true")
    a = ap.parse_args()
    sys.exit(sizes() if a.sizes else clear(a.commit) if a.clear else run(a.check))
