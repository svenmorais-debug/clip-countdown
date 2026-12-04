"""Download VOD sections around clip hot spots, transcribe them and find each peak.

Input:  hotspots.json -> list of {rank, vodId, startSec, endSec, bestClipTitle, ...}
Output: out/hotspots/<rank>.mp4             (section with PAD seconds either side)
        out/hotspots.json                    (input + transcript, words, loudness peak)
"""
import json
import pathlib
import subprocess
import sys

import numpy as np
from faster_whisper import WhisperModel

PAD = 15          # seconds of lead-in / lead-out around the hot spot
MAX_LEN = 300     # never pull more than 5 minutes per spot
PEAK_WIN = 30     # length of the "peak" window we look for (seconds)

spots = json.loads(pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "hotspots.json").read_text())
out = pathlib.Path("out")
(out / "hotspots").mkdir(parents=True, exist_ok=True)
model = WhisperModel("base", device="cpu", compute_type="int8")


def loudness_curve(path, rate=16000, hop=0.5):
    """Mono RMS loudness in dB every `hop` seconds."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"],
        capture_output=True, check=True,
    ).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    n = int(rate * hop)
    frames = a[: len(a) // n * n].reshape(-1, n)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-10)
    return 20 * np.log10(rms), hop


results = []
for s in spots:
    start = max(0, int(s["startSec"]) - PAD)
    end = min(int(s["endSec"]) + PAD, start + MAX_LEN)
    mp4 = out / "hotspots" / f"{int(s['rank']):02d}.mp4"
    dl = subprocess.run(
        ["yt-dlp", "-q", "--no-warnings", "-f", "best[height<=720]/best",
         "--download-sections", f"*{start}-{end}", "--force-keyframes-at-cuts",
         "-o", str(mp4), f"https://www.twitch.tv/videos/{s['vodId']}"],
        capture_output=True, text=True,
    )
    if dl.returncode != 0 or not mp4.exists():
        print(f"[skip] #{s['rank']} download failed: {dl.stderr.strip()[:300]}")
        results.append({**s, "error": "download_failed"})
        continue

    db, hop = loudness_curve(mp4)
    win = max(1, int(PEAK_WIN / hop))
    if len(db) > win:
        smooth = np.convolve(db, np.ones(win) / win, mode="valid")
        i = int(smooth.argmax())
    else:
        i = 0
    peak_start = round(i * hop, 1)
    peak_end = round(min(len(db) * hop, peak_start + PEAK_WIN), 1)

    segments, info = model.transcribe(str(mp4), word_timestamps=True, vad_filter=True)
    segs, words = [], []
    for seg in segments:
        segs.append({"start": round(seg.start, 2), "end": round(seg.end, 2), "text": seg.text.strip()})
        for w in seg.words or []:
            words.append({"start": round(w.start, 2), "end": round(w.end, 2), "word": w.word.strip()})

    text = " ".join(x["text"] for x in segs).strip()
    print(f"[ok] #{s['rank']} {s.get('bestClipTitle')}: peak {peak_start}-{peak_end}s | {text[:120]}")
    results.append({
        **s,
        "sectionStartSec": start, "sectionEndSec": end, "file": mp4.name,
        "peakStartInSection": peak_start, "peakEndInSection": peak_end,
        "peakVodSec": start + peak_start,
        "transcript": text, "segments": segs, "words": words,
    })

(out / "hotspots.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))
print(f"done: {sum('transcript' in r for r in results)}/{len(results)} processed")
