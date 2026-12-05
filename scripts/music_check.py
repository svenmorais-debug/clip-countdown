"""Flag background music in clips so we can pick music-free moments (Content ID safety).

Splits each clip's audio into vocals vs accompaniment with Demucs, then reports per-second
music level. A second counts as "music" when the accompaniment is loud and not just quiet
game noise. Output: <out>/music.json = {key: {"musicSec": [..], "musicShare": 0.4, "quietWindows": [[a,b],..]}}

Usage: music_check.py <list.json [{key,url}]> <outdir>
"""
import json, pathlib, subprocess, sys
import numpy as np, soundfile as sf

items = json.loads(pathlib.Path(sys.argv[1]).read_text())
out = pathlib.Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
work = pathlib.Path("/tmp/mc"); work.mkdir(exist_ok=True)

def rms_per_sec(x, sr):
    x = x.mean(axis=1) if x.ndim > 1 else x
    n = len(x) // sr
    return np.array([np.sqrt(np.mean(x[i*sr:(i+1)*sr] ** 2)) for i in range(n)])

def windows(flags, min_len=6):
    res, start = [], None
    for i, f in enumerate(list(flags) + [True]):
        if not f and start is None: start = i
        if f and start is not None:
            if i - start >= min_len: res.append([start, i])
            start = None
    return res

results = {}
for it in items:
    key = it["key"]; mp4 = work / f"{key}.mp4"; wav = work / f"{key}.wav"
    subprocess.run(["yt-dlp", "-q", "--no-warnings", "-f", "best[ext=mp4]/best", "-o", str(mp4), it["url"]])
    if not mp4.exists():
        results[key] = {"error": "download"}; continue
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-ac", "2", "-ar", "44100", str(wav)])
    r = subprocess.run(["python", "-m", "demucs", "--two-stems=vocals", "-n", "htdemucs", "-o", str(work / "sep"), str(wav)],
                       capture_output=True, text=True)
    sep = work / "sep" / "htdemucs" / key
    try:
        acc, sr = sf.read(sep / "no_vocals.wav"); voc, _ = sf.read(sep / "vocals.wav")
    except Exception as e:
        results[key] = {"error": f"demucs: {r.stderr[-200:]}"}; continue
    a, v = rms_per_sec(acc, sr), rms_per_sec(voc, sr)
    # music = accompaniment clearly audible (> -30 dBFS) and at least half as loud as the voice
    music = (a > 0.03) & (a > 0.5 * v)
    results[key] = {"musicSec": [int(i) for i in np.where(music)[0]],
                    "musicShare": round(float(music.mean()) if len(music) else 0, 2),
                    "quietWindows": windows(music)}
    print(key, results[key]["musicShare"], results[key]["quietWindows"])

(out / "music.json").write_text(json.dumps(results, indent=1))
