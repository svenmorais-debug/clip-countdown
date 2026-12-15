"""Render a "Ranking the craziest ..." Short in the edited 'peak' style.

Layout (1080x1920):
  header 0..HEAD  : two-line condensed title (Anton), multi-colour
  below the header: gameplay full-bleed, streamer facecam small in the top-right
  reaction beats  : split screen (big facecam top, gameplay bottom); "bw" = same in black and white
  left side       : 1. to 5. list, labels with emoji fill in as clips play (#5 first)
  bottom          : word-by-word pop captions with one highlighted word
  extras          : whoosh + white flash on every cut, bass boom on each beat, subscribe pop-up, watermark

plan.json:
{
  "style": "peak",
  "title": [[["RANKING ", "green"], ["THE CRAZIEST", "white"]],
            [["NICK EH 30 GTA 6 ", "red"], ["MOMENTS", "blue"]]],
  "facecam": {"x": 0.0, "y": 0.2, "w": 0.218, "h": 0.41},      # fraction of the source frame
  "watermark": "@theclipcountdownyt",
  "picks": [   # play order, #5 first
    {"rank": 5, "label": "evil laugh 😈", "clipUrl": "...", "start": 1.0, "end": 13.0,
     "beats": [{"t": 6.0, "dur": 2.0, "mode": "split"}],          # seconds from clip start; "auto" picks loudest moment
     "words": [{"start": 1.2, "end": 1.5, "word": "tell"}],      # source-clip times (from transcripts.json)
     "subscribe": false}
  ]
}
"""
import json
import math
import pathlib
import re
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
HEAD = 250                                   # header height
BODY = H - HEAD
ROOT = pathlib.Path(__file__).resolve().parent.parent
FONTS = ROOT / "assets" / "fonts"
ANTON = FONTS / "Anton-Regular.ttf"
MONT = FONTS / "Montserrat[wght].ttf"
SFX = ROOT / "assets" / "sfx"
EMOJI_PATHS = ["/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
               "/usr/share/fonts/truetype/noto-color-emoji/NotoColorEmoji.ttf"]
COLORS = {"white": (255, 255, 255), "red": (235, 30, 45), "green": (40, 220, 70), "yellow": (255, 215, 0),
          "blue": (40, 150, 255), "black": (0, 0, 0)}
NUM_COLORS = {1: "red", 2: "green", 3: "yellow", 4: "white", 5: "white"}
VIDEO_OUT = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS)]
AUDIO_OUT = ["-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2"]
BLOCKLIST = re.compile(r"(n+[i1]+g+|f+a+g+|r+e+t+a+r+d|k+i+k+e|c+h+i+n+k|t+r+a+n+n+y)", re.I)
SWEARS = {"fuck": "f*ck", "fucking": "f*cking", "shit": "sh*t", "bitch": "b*tch", "asshole": "a**hole"}

plan = json.loads(pathlib.Path(sys.argv[1]).read_text())
LAYOUTS = json.loads((ROOT / "calib" / "layouts.json").read_text()) if (ROOT / "calib" / "layouts.json").exists() else {}
work = pathlib.Path("work")
work.mkdir(exist_ok=True)
out = pathlib.Path("out")
out.mkdir(exist_ok=True)


def run(cmd):
    print("$", " ".join(map(str, cmd))[:300], flush=True)
    subprocess.run(cmd, check=True)


def mont(size, weight="Black"):
    f = ImageFont.truetype(str(MONT), size)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    return f


EMOJI_FONT = next((ImageFont.truetype(p, 109) for p in EMOJI_PATHS if pathlib.Path(p).exists()), None)
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]+")


def emoji_strip(chars, height):
    imgs = []
    for ch in chars.replace("️", "").replace("‍", ""):
        im = Image.new("RGBA", (140, 140), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((0, 0), ch, font=EMOJI_FONT, embedded_color=True)
        if im.getbbox():
            im = im.crop(im.getbbox())
            imgs.append(im.resize((max(1, int(im.width * height / im.height)), height), Image.LANCZOS))
    if not imgs:
        return None
    strip = Image.new("RGBA", (sum(i.width for i in imgs) + 4 * (len(imgs) - 1), height), (0, 0, 0, 0))
    x = 0
    for i in imgs:
        strip.paste(i, (x, 0), i)
        x += i.width + 4
    return strip


def draw_mixed(img, x, y, text, f, fill, stroke, emoji_h):
    """Text with inline colour emoji, left-aligned at x."""
    d = ImageDraw.Draw(img)
    pos = 0
    for m in list(EMOJI_RE.finditer(text)) + [None]:
        chunk = text[pos:m.start()] if m else text[pos:]
        if chunk:
            d.text((x, y), chunk, font=f, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))
            x += d.textlength(chunk, font=f)
        if m and EMOJI_FONT:
            e = emoji_strip(m.group(), emoji_h)
            if e:
                img.paste(e, (int(x + 4), int(y + (f.size - emoji_h) * 0.6)), e)
                x += e.width + 8
        if m:
            pos = m.end()


def overlay_png(revealed, path, subscribe=False, current=None):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, HEAD], fill=(0, 0, 0, 255))
    # Title: centre each line
    f = ImageFont.truetype(str(ANTON), 98)
    y = 18
    for line in plan["title"]:
        total = sum(d.textlength(t, font=f) for t, _ in line)
        x = (W - total) / 2
        for t, c in line:
            d.text((x, y), t, font=f, fill=COLORS.get(c, c), stroke_width=3, stroke_fill=(0, 0, 0))
            x += d.textlength(t, font=f)
        y += 112
    # Reaction mode: no ranked list, just a name tag for the current clip
    if plan.get("mode") == "react":
        if current:
            tf = mont(54, "Black")
            tw = d.textlength(current, font=tf) + 60
            tx, ty = (W - tw) / 2, HEAD + 40
            d.rounded_rectangle([tx, ty, tx + tw + 20, ty + 92], radius=24, fill=(255, 214, 0, 255), outline=(0, 0, 0), width=5)
            draw_mixed(img, tx + 30, ty + 14, current, tf, (0, 0, 0), 0, 56)
        revealed = {}
    # Ranked list
    nf, lf = mont(64), mont(40, "ExtraBold")
    for r in (range(1, 6) if plan.get("mode") != "react" else []):
        ny = HEAD + 70 + (r - 1) * 150
        d.text((26, ny), f"{r}.", font=nf, fill=COLORS[NUM_COLORS[r]], stroke_width=6, stroke_fill=(0, 0, 0))
        if r in revealed:
            draw_mixed(img, 104, ny + 18, revealed[r], lf, (255, 255, 255), 5, 42)
    # Watermark
    if plan.get("watermark"):
        wf = mont(34, "Bold")
        tw = d.textlength(plan["watermark"], font=wf)
        d.text(((W - tw) / 2, H - 62), plan["watermark"], font=wf, fill=(255, 255, 255, 110))
    img.save(path)
    if subscribe:
        sub = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sub)
        bw, bh, by = 560, 120, H - 360
        bx = (W - bw) // 2
        sd.rounded_rectangle([bx, by, bx + bw, by + bh], radius=22, fill=(230, 20, 30, 255), outline=(255, 255, 255), width=4)
        sf = mont(58, "Black")
        cta = plan.get("cta", "SUBSCRIBE")
        tw = sd.textlength(cta, font=sf)
        sd.text((bx + (bw - tw) / 2 - 30, by + 26), cta, font=sf, fill=(255, 255, 255))
        if EMOJI_FONT:
            bell = emoji_strip("\U0001F514", 64)
            if bell:
                sub.paste(bell, (bx + bw - 100, by + 28), bell)
        sub.save(path.with_name(path.stem + "_sub.png"))


def note_png(text, path):
    """Our own commentary line for a clip: big yellow text near the bottom, shown for the first few seconds."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(str(ANTON), 70)
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        test = f"{cur} {w_}".strip()
        if d.textlength(test, font=f) > W - 140 and cur:
            lines.append(cur)
            cur = w_
        else:
            cur = test
    if cur:
        lines.append(cur)
    y = H - 330 - (len(lines) - 1) * 82
    for line in lines:
        # emoji-aware: measure text without emoji, draw emoji after
        plain = EMOJI_RE.sub("", line).strip()
        emo = "".join(EMOJI_RE.findall(line))
        tw = d.textlength(plain, font=f) + (80 if emo and EMOJI_FONT else 0)
        x = (W - tw) / 2
        d.text((x, y), plain, font=f, fill=(255, 215, 0), stroke_width=7, stroke_fill=(0, 0, 0))
        if emo and EMOJI_FONT:
            e = emoji_strip(emo, 66)
            if e:
                img.paste(e, (int(x + d.textlength(plain, font=f) + 14), int(y + 6)), e)
        y += 82
    img.save(path)


def ass_time(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def captions(words, offset, length, path):
    """Pop captions: 2-3 word chunks, longest word highlighted, quick scale-in."""
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding\n"
            "Style: Pop,Anton,92,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,7,3,2,60,60,430,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    kept = []
    for w in words:
        s, e = w["start"] - offset, w["end"] - offset
        if e <= 0 or s >= length:
            continue
        core = re.sub(r"[^\w']", "", w["word"]).lower()
        if not core or BLOCKLIST.search(core):
            continue
        kept.append((max(0, s), min(length, e), SWEARS.get(core, re.sub(r"[^\w'?!*]", "", w["word"])).lower()))
    lines, i = [], 0
    while i < len(kept):
        n = 2 if len(kept) - i in (2, 4) else 3
        chunk = kept[i:i + n]
        s = chunk[0][0]
        e = kept[i + n][0] if i + n < len(kept) else chunk[-1][1] + 0.35
        hi = max(range(len(chunk)), key=lambda k: len(chunk[k][2]))
        parts = []
        for k, c in enumerate(chunk):
            parts.append("{\\c&H2D1EEB&}" + c[2] + "{\\c&HFFFFFF&}" if k == hi and len(c[2]) > 3 else c[2])
        pop = "{\\fscx70\\fscy70\\t(0,90,\\fscx105\\fscy105)\\t(90,140,\\fscx100\\fscy100)}"
        lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(min(e, length))},Pop,,0,0,0,,{pop}{' '.join(parts)}")
        i += n
    path.write_text(head + "\n".join(lines) + "\n")


def make_sfx():
    """Generated sound effects (no licensing issues). Files in assets/sfx override these."""
    SFX.mkdir(parents=True, exist_ok=True)
    whoosh, boom = work / "whoosh.wav", work / "boom.wav"
    if (SFX / "whoosh.wav").exists():
        whoosh = SFX / "whoosh.wav"
    else:
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anoisesrc=c=pink:d=0.5:a=0.6:r=44100",
             "-af", "highpass=f=400,lowpass=f=4500,afade=t=in:d=0.22,afade=t=out:st=0.22:d=0.28,volume=1.4",
             "-ac", "2", str(whoosh)])
    if (SFX / "boom.wav").exists():
        boom = SFX / "boom.wav"
    else:
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", "aevalsrc=0.95*sin(2*PI*(70-40*t)*t)*exp(-4*t):d=1.2:s=44100",
             "-af", "volume=2.2,alimiter=limit=0.95", "-ac", "2", str(boom)])
    return whoosh, boom


def loudest(clip, start, length, win=1.5):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-t", str(length), "-i", str(clip),
                          "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
    import array
    a = array.array("h", raw)
    n = 2000                                          # 0.25 s at 8 kHz
    rms = [math.sqrt(sum(x * x for x in a[i:i + n]) / n + 1e-9) for i in range(0, len(a) - n, n)]
    k = max(1, int(win / 0.25))
    if len(rms) <= k:
        return 0.0
    sums = [sum(rms[i:i + k]) for i in range(len(rms) - k)]
    return sums.index(max(sums)) * 0.25


def layout_filters(crop_x, cam, cb, bright=0.0):
    """Three full-frame layouts built from one input: normal, split, split in black and white."""
    split_h = BODY // 2
    cb = float(cb or 0)       # trim the streamer's own burned-in subtitles
    trim = f"crop=iw:ih*{1 - cb:.3f}:0:0," if cb else ""
    pre = f"eq=brightness={bright:.2f}:gamma={1 + bright * 5:.2f}," if bright else ""
    f = [f"[0:v]{pre}split=4[g1][c1][g2][c2]",
         # normal: gameplay full-bleed under the header, small facecam top-right
         f"[g1]{trim}scale=-2:{BODY},crop={W}:{BODY}:(in_w-{W})*{crop_x}:0,setsar=1[gn]",
         f"color=c=black:s={W}x{H}:r={FPS}[bgn]",
         f"[bgn][gn]overlay=0:{HEAD}:shortest=1[n0]"]
    if cam:
        crop = f"crop=iw*{cam['w']}:ih*{cam['h']}:iw*{cam['x']}:ih*{cam['y']}"
        if cam["x"] + cam["w"] / 2 > 0.5:      # cam on the right: keep the gameplay left of it
            keep = f"crop=iw*{max(cam['x'], 0.3):.3f}:ih:0:0"
        else:                                  # cam on the left: keep the gameplay right of it
            right = min(cam["x"] + cam["w"], 0.7)
            keep = f"crop=iw*{1 - right:.3f}:ih:iw*{right:.3f}:0"
        f += [f"[c1]{crop},scale=330:-2,pad=iw+8:ih+8:4:4:color=white,setsar=1[cs]",
              f"[n0][cs]overlay=W-w-22:{HEAD + 24}[N]",
              # split: big facecam on top, gameplay bottom
              f"[c2]{crop},scale={W}:{split_h}:force_original_aspect_ratio=increase,crop={W}:{split_h}:(in_w-{W})/2:(in_h-{split_h})*0.35,setsar=1[ct]",
              # drop the streamer's own cam area from the gameplay half
              f"[g2]{trim}{keep},"
              f"scale={W}:{BODY - split_h}:force_original_aspect_ratio=increase,crop={W}:{BODY - split_h}:(in_w-{W})*0.45:0,setsar=1[gb]",
              f"color=c=black:s={W}x{H}:r={FPS}[bgs]",
              f"[bgs][ct]overlay=0:{HEAD}:shortest=1[s1]",
              f"[s1][gb]overlay=0:{HEAD + split_h}[S0]",
              f"[S0]split[S][Sb]",
              f"[Sb]hue=s=0,eq=contrast=1.15[B]"]
    else:
        f += ["[n0]null[N]", "[c1]nullsink", "[g2]nullsink", "[c2]nullsink"]
    return f



PIPER_VOICE = "en_US-ryan-high"
PIPER_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/high/en_US-ryan-high.onnx"
_piper = None


def say_wav(text, path):
    """Short hype line before a clip (Piper voice, offline). Returns duration in seconds."""
    global _piper
    import urllib.request, wave
    if _piper is None:
        try:
            from piper_tts import PiperVoice
        except ImportError:
            from piper import PiperVoice
        model = work / f"{PIPER_VOICE}.onnx"
        if not model.exists():
            urllib.request.urlretrieve(PIPER_URL, model)
            urllib.request.urlretrieve(PIPER_URL + ".json", str(model) + ".json")
        _piper = PiperVoice.load(str(model))
    raw = path.with_name(path.stem + "_raw.wav")
    with wave.open(str(raw), "wb") as wf:
        (_piper.synthesize_wav if hasattr(_piper, "synthesize_wav") else _piper.synthesize)(text, wf)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af",
         "atempo=1.12,highpass=f=90,acompressor=threshold=-18dB:ratio=3,volume=1.8", "-ar", "44100", "-ac", "2", str(path)])
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 1.5)

picks = plan["picks"]
whoosh, boom = make_sfx()
revealed = {}
segments = []
for i, p in enumerate(picks):
    clip = work / f"clip_{p['rank']}.mp4"
    if not clip.exists():
        run(["yt-dlp", "-q", "--no-warnings", "-f", "best[ext=mp4]/best", "-o", str(clip), p["clipUrl"]])
    if p.get("vocalsOnly"):
        # Background music in the clip: keep only the voices (Demucs vocals stem), drop the music entirely.
        vclip = work / f"clip_{p['rank']}_voc.mp4"
        if not vclip.exists():
            wav = work / f"clip_{p['rank']}.wav"
            run(["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-ac", "2", "-ar", "44100", str(wav)])
            run(["python", "-m", "demucs", "--two-stems=vocals", "-n", "htdemucs", "-o", str(work / "sep"), str(wav)])
            voc = work / "sep" / "htdemucs" / wav.stem / "vocals.wav"
            run(["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-i", str(voc), "-map", "0:v", "-map", "1:a",
                 "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(vclip)])
        clip = vclip
    start, length = float(p["start"]), float(p["end"]) - float(p["start"])
    revealed[p["rank"]] = p.get("label", "")
    ov = work / f"ov_{i}.png"
    overlay_png(dict(revealed), ov, subscribe=p.get("subscribe", False), current=p.get("label"))
    caps = work / f"caps_{i}.ass"
    captions(p.get("words", []), start, length, caps)
    note = work / f"note_{i}.png"
    if p.get("note"):
        note_png(p["note"], note)

    lay = LAYOUTS.get((p.get("streamer") or plan.get("streamer") or "").lower(), {})
    cam = p["facecam"] if "facecam" in p else plan["facecam"] if "facecam" in plan else lay.get("facecam")
    cb = p.get("cropBottom", plan.get("cropBottom", lay.get("cropBottom", 0)))
    beats = []
    for b in p.get("beats", [{"t": "auto", "dur": 2.0, "mode": "split"}] if cam else []):
        t = loudest(clip, start, length) if b["t"] == "auto" else float(b["t"])
        beats.append((max(0.0, t), min(length, t + float(b.get("dur", 2.0))), b.get("mode", "split")))

    fc = layout_filters(float(p.get("cropX", 0.5)), cam, cb, float(p.get("brighten", 0)))
    cur = "N"
    if cam:
        for mode, label in (("split", "S"), ("bw", "B")):
            spans = [f"between(t,{a:.2f},{b:.2f})" for a, b, m in beats if m == mode]
            if spans:
                fc.append(f"[{cur}][{label}]overlay=0:0:enable='{'+'.join(spans)}'[{cur}{label}]")
                cur = f"{cur}{label}"
            else:
                fc.append(f"[{label}]nullsink")
    fc.append(f"[{cur}][1:v]overlay=0:0[o1]")
    last = "o1"
    if p.get("subscribe"):
        fc.append(f"[o1][2:v]overlay=0:0:enable='between(t,{min(2.0, length / 3):.2f},{min(length, 5.0):.2f})'[o2]")
        last = "o2"
    if p.get("note"):
        fc.append(f"[{last}][{{NOTE_IDX}}:v]overlay=0:0:enable='between(t,0.25,{min(length, 3.8):.2f})'[o3]")
        last = "o3"
    fc.append(f"[{last}]drawbox=x=0:y=0:w=iw:h=ih:color=white@0.55:t=fill:enable='lt(t,0.09)',"
              f"subtitles={caps}:fontsdir={FONTS}[v]")

    # Audio: clip + whoosh at the cut + boom on each beat
    sub_png = ov.with_name(ov.stem + "_sub.png")
    inputs = ["-ss", str(start), "-t", f"{length:.2f}", "-i", str(clip), "-loop", "1", "-i", str(ov)]
    if p.get("subscribe"):
        inputs += ["-loop", "1", "-i", str(sub_png)]
    if p.get("note"):
        note_idx = len([x for x in inputs if x == "-i"])
        inputs += ["-loop", "1", "-i", str(note)]
        fc = [x.replace("{NOTE_IDX}", str(note_idx)) for x in fc]
    sfx_idx = len([x for x in inputs if x == "-i"])
    inputs += ["-i", str(whoosh)] + sum([["-i", str(boom)] for _ in beats], [])
    say_dur = 0.0
    if p.get("say"):
        sw = work / f"say_{i}.wav"
        say_dur = say_wav(p["say"], sw)
        inputs += ["-i", str(sw)]
    duck = f"volume='if(lt(t,{say_dur + 0.15:.2f}),0.22,1.0)':eval=frame" if say_dur else "volume=1.0"
    mix = [f"[0:a]{duck}[a0]", f"[{sfx_idx}:a]volume=0.55[w]"]
    names = ["[a0]", "[w]"]
    if say_dur:
        mix.append(f"[{sfx_idx + 1 + len(beats)}:a]adelay=120|120,volume=1.0[say]")
        names.append("[say]")
    for k, (a, _, _) in enumerate(beats):
        mix.append(f"[{sfx_idx + 1 + k}:a]adelay={int(a * 1000)}|{int(a * 1000)},volume=0.8[bm{k}]")
        names.append(f"[bm{k}]")
    mix.append(f"{''.join(names)}amix=inputs={len(names)}:duration=first:normalize=0,alimiter=limit=0.97[a]")
    seg = work / f"seg_{i:02d}.mp4"
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(fc + mix),
         "-map", "[v]", "-map", "[a]", "-t", f"{length:.2f}", *VIDEO_OUT, *AUDIO_OUT, str(seg)])
    segments.append(seg)

lst = work / "list.txt"
lst.write_text("".join(f"file '{s.resolve()}'\n" for s in segments))
run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), *VIDEO_OUT, *AUDIO_OUT,
     "-movflags", "+faststart", str(out / "short.mp4")])
dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                      str(out / "short.mp4")], capture_output=True, text=True).stdout.strip()
print(f"rendered out/short.mp4: {dur}s")
