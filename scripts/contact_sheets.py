"""One contact sheet per clip: 6 evenly spaced frames in a 3x2 grid with timestamps.
Usage: contact_sheets.py <list.json> <outdir>   list = [{"key": "...", "url": "..."}]
"""
import json, pathlib, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
items = json.loads(pathlib.Path(sys.argv[1]).read_text())
out = pathlib.Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)

def one(it):
    key = it["key"]; mp4 = pathlib.Path(f"/tmp/cs_{key}.mp4")
    r = subprocess.run(["yt-dlp", "-q", "--no-warnings", "-f", "best[ext=mp4]/best", "-o", str(mp4), it["url"]],
                       capture_output=True, text=True)
    if r.returncode or not mp4.exists():
        return f"skip {key} {r.stderr[:150]}"
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                               capture_output=True, text=True).stdout.strip() or 30)
    fps = 6 / dur
    vf = (f"fps={fps:.4f},scale=480:-2,drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:"
          f"text='%{{pts\\:hms}}':x=6:y=6:fontsize=22:fontcolor=yellow:box=1:boxcolor=black@0.6,tile=3x2")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-vf", vf, "-frames:v", "1", "-q:v", "4",
                    str(out / f"{key}.jpg")])
    return f"ok {key}"

with ThreadPoolExecutor(6) as ex:
    for m in ex.map(one, items): print(m)
