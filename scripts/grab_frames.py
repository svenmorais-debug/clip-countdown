"""Download one clip per streamer and save 3 stills each (for facecam / caption-crop calibration).
Input: calib/streamers.json -> [{"streamer": "...", "url": "https://www.twitch.tv/.../clip/..."}]
Output: calib/frames/<streamer>_<n>.jpg (1280px wide)
"""
import json, pathlib, subprocess, sys
items = json.loads(pathlib.Path(sys.argv[1]).read_text())
out = pathlib.Path("calib/frames"); out.mkdir(parents=True, exist_ok=True)
for it in items:
    name = it["streamer"].lower()
    mp4 = pathlib.Path(f"/tmp/{name}.mp4")
    r = subprocess.run(["yt-dlp", "-q", "--no-warnings", "-f", "best[ext=mp4]/best", "-o", str(mp4), it["url"]],
                       capture_output=True, text=True)
    if r.returncode or not mp4.exists():
        print("skip", name, r.stderr[:200]); continue
    for n, t in enumerate(("2", "8", "15")):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", t, "-i", str(mp4), "-frames:v", "1",
                        "-vf", "scale=1280:-2", "-q:v", "3", str(out / f"{name}_{n}.jpg")])
    print("ok", name)
