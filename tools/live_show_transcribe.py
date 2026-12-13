"""Transcribe a Hedgeye show WHILE IT IS LIVE, in rolling chunks (Kris 12/13/2026).

Kris: "you dont need to wait for the replay... just click to listen to the live show".
The capture desk clicks the live player in Kris's signed-in Chrome, reads the player's
stream manifest (.m3u8) and hands it to this tool. The tool follows the live stream,
and every CHUNK_MIN minutes of audio it transcribes that piece and APPENDS it to
    data/transcripts/<show>/<date>_live.txt
so the desk can read the show as it happens. When the stream ends (or --max-min is
reached) it writes a last line "LIVE COMPLETE HH:MM ET, N min". Only text is kept.

The replay transcript (<date>.txt, tools.tms_stream_transcribe / tools.jw_audio) stays
the clean copy of record: the live file is the fast copy.

  py -m tools.live_show_transcribe --show the_call   --date 2026-12-14 <manifest.m3u8 url>
  py -m tools.live_show_transcribe --show macro_show --date 2026-12-14 --chunk-min 5 <url>
  options: --max-min 120 (stop after this much audio), --model small.en

Works on a replay manifest too (it then runs as fast as the audio downloads), which is
how to test it or to catch up when a show was joined late.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pathlib
import queue
import sys
import threading
import time
import urllib.request
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import numpy as np

SR = 16000
_TRANSCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "data" / "transcripts"
SHOWS = {"macro_show": "THE MACRO SHOW", "the_call": "THE CALL @ HEDGEYE",
         "special_webcast": "WEBCAST", "capital_allocation": "CAPITAL ALLOCATION"}
ET = ZoneInfo("America/New_York")


def _now() -> str:
    return dt.datetime.now(ET).strftime("%H:%M")


def _ts(sec: float) -> str:
    s = int(sec)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _audio_variant(manifest_url: str) -> str:
    """Lowest-bandwidth rendition of a master playlist; a media playlist is returned as is."""
    try:
        import ssl, certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        ctx = None
    lines = urllib.request.urlopen(manifest_url, timeout=30, context=ctx).read().decode().splitlines()
    best = None
    for i, ln in enumerate(lines):
        if ln.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
            bw = int(ln.split("BANDWIDTH=")[1].split(",")[0]) if "BANDWIDTH=" in ln else 0
            if best is None or bw < best[0]:
                best = (bw, lines[i + 1].strip())
    return urljoin(manifest_url, best[1]) if best else manifest_url


def _reader(url: str, q: "queue.Queue", chunk_sec: float, max_sec: float) -> None:
    """Follow the stream; put (offset_sec, int16 pcm) on the queue every chunk_sec; None at the end."""
    import av
    sent, buf, n = 0.0, [], 0
    retries = 0
    try:
        while True:
            try:
                c = av.open(_audio_variant(url), options={"reconnect": "1", "reconnect_streamed": "1"})
                rs = av.AudioResampler(format="s16", layout="mono", rate=SR)
                for fr in c.decode(c.streams.audio[0]):
                    for o in rs.resample(fr):
                        a = o.to_ndarray().flatten()
                        buf.append(a)
                        n += len(a)
                    if n >= chunk_sec * SR:
                        q.put((sent, np.concatenate(buf).astype(np.int16)))
                        sent += n / SR
                        buf, n = [], 0
                    if sent >= max_sec:
                        break
                c.close()
                break                        # stream ended cleanly
            except Exception as e:           # a live stream can drop: try again a few times
                retries += 1
                print(f"{_now()} stream error ({e}); retry {retries}/5", flush=True)
                if retries > 5:
                    break
                time.sleep(15)
        if n:
            q.put((sent, np.concatenate(buf).astype(np.int16)))
    finally:
        q.put(None)


def run(url: str, show: str, date: str, chunk_min: float, max_min: float, model_name: str) -> pathlib.Path:
    from faster_whisper import WhisperModel
    try:
        from tools.transcribe import VOCAB
    except Exception:
        VOCAB = None
    out_dir = _TRANSCRIPTS / show
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / f"{date}_live.txt"
    if not dest.exists():
        dest.write_text(f"{SHOWS.get(show, show.upper())} — {date} · LIVE copy, started {_now()} ET · "
                        f"transcribed locally ({model_name}; auto speech-to-text, names/numbers can be misheard). "
                        f"The replay transcript {date}.txt is the clean copy.\n\n", encoding="utf-8")
    model = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
    q: "queue.Queue" = queue.Queue()
    threading.Thread(target=_reader, args=(url, q, chunk_min * 60, max_min * 60), daemon=True).start()
    total = 0.0
    while True:
        item = q.get()
        if item is None:
            break
        off, pcm = item
        t = time.time()
        audio = pcm.astype(np.float32) / 32768.0
        segments, _ = model.transcribe(audio, beam_size=1, vad_filter=True, initial_prompt=VOCAB,
                                       condition_on_previous_text=False)
        para, start, lines = [], None, []
        for seg in segments:
            if start is None:
                start = seg.start
            para.append(seg.text.strip())
            if seg.end - start >= 30:
                lines.append(f"[{_ts(off + start)}] {' '.join(para)}\n\n")
                para, start = [], None
        if para:
            lines.append(f"[{_ts(off + start)}] {' '.join(para)}\n\n")
        with dest.open("a", encoding="utf-8") as f:
            f.writelines(lines)
        total = off + len(pcm) / SR
        print(f"{_now()} chunk to {_ts(total)} written ({time.time() - t:.0f}s to transcribe; "
              f"{q.qsize()} waiting)", flush=True)
    with dest.open("a", encoding="utf-8") as f:
        f.write(f"LIVE COMPLETE {_now()} ET, {total / 60:.0f} min\n")
    print(f"LIVE COMPLETE {dest} ({total / 60:.1f} min)", flush=True)
    return dest


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("--show", required=True, choices=sorted(SHOWS))
    ap.add_argument("--date", default=dt.datetime.now(ET).strftime("%Y-%m-%d"))
    ap.add_argument("--chunk-min", type=float, default=5.0)
    ap.add_argument("--max-min", type=float, default=150.0)
    ap.add_argument("--model", default="small.en")
    a = ap.parse_args()
    run(a.url, a.show, a.date, a.chunk_min, a.max_min, a.model)
