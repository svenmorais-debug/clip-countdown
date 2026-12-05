"""Download Twitch clips and transcribe them.

Input:  clips.json  -> list of {clipId, url, title, views, durationSec, ...}
Output: out/clips/<clipId>.mp4
        out/transcripts.json -> same list + transcript text, segments and word timings
"""
import json
import pathlib
import subprocess
import sys

from faster_whisper import WhisperModel

clips_path = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "clips.json")
out = pathlib.Path("out")
(out / "clips").mkdir(parents=True, exist_ok=True)

clips = json.loads(clips_path.read_text())
model = WhisperModel("base", device="cpu", compute_type="int8")

results = []
for c in clips:
    mp4 = out / "clips" / f"{c['clipId']}.mp4"
    dl = subprocess.run(
        ["yt-dlp", "-q", "--no-warnings", "-f", "best[ext=mp4]/best", "-o", str(mp4), c["url"]],
        capture_output=True, text=True,
    )
    if dl.returncode != 0 or not mp4.exists():
        print(f"[skip] download failed for {c['clipId']}: {dl.stderr.strip()[:300]}")
        results.append({**c, "error": "download_failed"})
        continue

    segs, words, lang = [], [], None
    for vad in (True, False):          # the VAD filter can crash on near-silent clips; retry without it
        try:
            segments, info = model.transcribe(str(mp4), word_timestamps=True, vad_filter=vad)
            segs, words = [], []
            for s in segments:
                segs.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()})
                for w in s.words or []:
                    words.append({"start": round(w.start, 2), "end": round(w.end, 2), "word": w.word.strip()})
            lang = info.language
            break
        except Exception as e:
            print(f"[warn] transcribe failed for {c['clipId']} (vad={vad}): {e}")

    text = " ".join(s["text"] for s in segs).strip()
    print(f"[ok] {c['clipId']} ({c.get('views')} views): {text[:120]}")
    results.append({**c, "language": lang, "transcript": text, "segments": segs, "words": words})

(out / "transcripts.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))
print(f"done: {sum('transcript' in r for r in results)}/{len(results)} transcribed")
