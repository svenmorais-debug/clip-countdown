"""Render a "Top 5 ... (best is last)" Short in the ranked-list style.

Layout (1080x1920, black background):
  - fixed multi-colour title at the top
  - clip in the middle, cropped taller than 16:9
  - 1. to 5. down the left side; each label appears once its clip has played (#5 plays first)
  - one quote caption per clip (emoji supported)
  - no narration: original clip audio only

plan.json:
{
  "style": "ranked",
  "title": [[["TOP 5 ", "white"], ["MOST UNHINGED", "red"]],
            [["NICKEH30", "green"], [" GTA 6 CLIPS", "white"]]],
  "subtitle": "(BEST IS LAST)",
  "picks": [   # play order: #5 first, #1 last
    {"rank": 5, "label": "evil", "caption": "“tell me where Charles is” \U0001F480",
     "clipUrl": "https://www.twitch.tv/.../clip/ID", "start": 1.0, "end": 13.0, "cropX": 0.5}
  ]
}
"""
import json
import pathlib
import re
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
CLIP_Y, CLIP_H = 315, 1150            # clip box on screen
ROOT = pathlib.Path(__file__).resolve().parent.parent
FONT_PATH = ROOT / "assets" / "fonts" / "Montserrat[wght].ttf"
EMOJI_PATHS = ["/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
               "/usr/share/fonts/truetype/noto-color-emoji/NotoColorEmoji.ttf"]
COLORS = {"white": (255, 255, 255), "red": (255, 40, 40), "green": (57, 255, 20), "yellow": (255, 230, 0),
          "cyan": (0, 229, 255), "orange": (255, 154, 0), "black": (0, 0, 0)}
RANK_COLORS = {1: "cyan", 2: "green", 3: "yellow", 4: "orange", 5: "red"}
VIDEO_OUT = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS)]
AUDIO_OUT = ["-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2"]

BLOCKLIST = re.compile(r"(n+[i1]+g+|f+a+g+|r+e+t+a+r+d|k+i+k+e|c+h+i+n+k|t+r+a+n+n+y)", re.I)

plan = json.loads(pathlib.Path(sys.argv[1]).read_text())
work = pathlib.Path("work")
work.mkdir(exist_ok=True)
out = pathlib.Path("out")
out.mkdir(exist_ok=True)


def run(cmd):
    print("$", " ".join(map(str, cmd))[:300], flush=True)
    subprocess.run(cmd, check=True)


def font(size, weight="Black"):
    f = ImageFont.truetype(str(FONT_PATH), size)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    return f


EMOJI_FONT = None
for p in EMOJI_PATHS:
    if pathlib.Path(p).exists():
        EMOJI_FONT = ImageFont.truetype(p, 109)   # Noto Color Emoji only renders at 109px
        break

EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]+")


def runs(text):
    """Split text into (is_emoji, chunk) runs."""
    pos, out_runs = 0, []
    for m in EMOJI_RE.finditer(text):
        if m.start() > pos:
            out_runs.append((False, text[pos:m.start()]))
        out_runs.append((True, m.group()))
        pos = m.end()
    if pos < len(text):
        out_runs.append((False, text[pos:]))
    return out_runs


def emoji_img(chars, height):
    """Render emoji characters with the colour font, scaled to `height`."""
    chars = chars.replace("️", "").replace("‍", "")
    imgs = []
    for ch in chars:
        im = Image.new("RGBA", (140, 140), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((0, 0), ch, font=EMOJI_FONT, embedded_color=True)
        bbox = im.getbbox()
        if bbox:
            im = im.crop(bbox)
            imgs.append(im.resize((max(1, int(im.width * height / im.height)), height), Image.LANCZOS))
    if not imgs:
        return None
    strip = Image.new("RGBA", (sum(i.width for i in imgs) + 6 * (len(imgs) - 1), height), (0, 0, 0, 0))
    x = 0
    for i in imgs:
        strip.paste(i, (x, 0), i)
        x += i.width + 6
    return strip


def draw_segments(img, segments, y, size, stroke=8, center=True, x=0):
    """Draw [(text, colour), ...] on one line. Emoji runs use the colour emoji font."""
    d = ImageDraw.Draw(img)
    f = font(size)
    pieces = []
    for text, colour in segments:
        for is_emoji, chunk in runs(text):
            if is_emoji and EMOJI_FONT:
                e = emoji_img(chunk, int(size * 1.0))
                if e:
                    pieces.append(("img", e, e.width))
            elif not is_emoji:
                pieces.append(("txt", (chunk, colour), d.textlength(chunk, font=f)))
    total = sum(p[2] for p in pieces)
    cx = (W - total) / 2 if center else x
    for kind, val, width in pieces:
        if kind == "txt":
            d.text((cx, y), val[0], font=f, fill=COLORS.get(val[1], val[1]), stroke_width=stroke, stroke_fill=(0, 0, 0))
        else:
            img.paste(val, (int(cx), int(y + size * 0.08)), val)
        cx += width


def wrap_caption(text, size, max_w=W - 120):
    f = font(size)
    d = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if d.textlength(test, font=f) > max_w and cur:
            lines.append(cur)
            cur = w
        else:
            cur = test
    if cur:
        lines.append(cur)
    return lines


def overlay(revealed, caption, path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # Title
    y = 58
    for line in plan["title"]:
        draw_segments(img, [(t, c) for t, c in line], y, 74, stroke=7)
        y += 90
    if plan.get("subtitle"):
        draw_segments(img, [(plan["subtitle"], "yellow")], y - 2, 34, stroke=5)
    # Ranked list
    d = ImageDraw.Draw(img)
    num_f, lab_f = font(96), font(44, "ExtraBold")
    for r in range(1, 6):
        ny = 440 + (r - 1) * 122
        col = COLORS[RANK_COLORS[r]]
        d.text((48, ny), f"{r}.", font=num_f, fill=col, stroke_width=8, stroke_fill=(0, 0, 0))
        if r in revealed:
            d.text((165, ny + 34), revealed[r], font=lab_f, fill=col, stroke_width=6, stroke_fill=(0, 0, 0))
    # Caption
    if caption:
        lines = wrap_caption(caption, 62)
        cy = int(plan.get("captionY", 1130 if plan.get("facecam") else 1170)) - (len(lines) - 1) * 76
        for line in lines:
            draw_segments(img, [(line, "white")], cy, 62, stroke=7)
            cy += 76
    img.save(path)


def safe_caption(text):
    return " ".join(w for w in (text or "").split() if not BLOCKLIST.search(re.sub(r"[^\w]", "", w)))


picks = plan["picks"]
revealed = {}
segments = []
for i, p in enumerate(picks):
    clip = work / f"clip_{p['rank']}.mp4"
    if not clip.exists():
        run(["yt-dlp", "-q", "--no-warnings", "-f", "best[ext=mp4]/best", "-o", str(clip), p["clipUrl"]])
    revealed[p["rank"]] = p.get("label", "")
    ov = work / f"overlay_{i}.png"
    overlay(dict(revealed), safe_caption(p.get("caption", "")), ov)

    crop_x = float(p.get("cropX", 0.5))
    length = p["end"] - p["start"]
    cam = p.get("facecam", plan.get("facecam"))
    if cam:
        # Gameplay box gets shorter; streamer's facecam sits centred underneath with a white border.
        clip_h = int(plan.get("clipHeightWithCam", 1000))
        cam_y = CLIP_Y + clip_h + 14
        cam_h = H - cam_y - 26
        fc = (
            f"color=c=black:s={W}x{H}:r={FPS}[bg];"
            f"[0:v]split[g][c];"
            f"[g]scale=-2:{clip_h},crop={W}:{clip_h}:(in_w-{W})*{crop_x}:0,setsar=1[clip];"
            f"[c]crop=iw*{cam['w']}:ih*{cam['h']}:iw*{cam['x']}:ih*{cam['y']},scale=-2:{cam_h - 12},"
            f"pad=iw+12:ih+12:6:6:color=white,setsar=1[cam];"
            f"[bg][clip]overlay=0:{CLIP_Y}:shortest=1[b1];"
            f"[b1][cam]overlay=(W-w)/2:{cam_y}[b2];"
            f"[b2][1:v]overlay=0:0[v]"
        )
    else:
        fc = (
            f"color=c=black:s={W}x{H}:r={FPS}[bg];"
            f"[0:v]scale=-2:{CLIP_H},crop={W}:{CLIP_H}:(in_w-{W})*{crop_x}:0,setsar=1[clip];"
            f"[bg][clip]overlay=0:{CLIP_Y}:shortest=1[base];"
            f"[base][1:v]overlay=0:0[v]"
        )
    seg = work / f"seg_{i:02d}.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-ss", str(p["start"]), "-t", f"{length:.2f}", "-i", str(clip),
         "-loop", "1", "-i", str(ov), "-filter_complex", fc, "-map", "[v]", "-map", "0:a?",
         "-t", f"{length:.2f}", *VIDEO_OUT, *AUDIO_OUT, str(seg)])
    segments.append(seg)

lst = work / "list.txt"
lst.write_text("".join(f"file '{s.resolve()}'\n" for s in segments))
run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), *VIDEO_OUT, *AUDIO_OUT,
     "-movflags", "+faststart", str(out / "short.mp4")])
dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                      str(out / "short.mp4")], capture_output=True, text=True).stdout.strip()
print(f"rendered out/short.mp4: {dur}s")
