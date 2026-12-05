"""Render a ranked "Top N" vertical Short from a plan file.

plan.json:
{
  "title": "...",
  "voice": "en-US-AndrewMultilingualNeural",
  "intro": {"text": "spoken hook", "card": "ON-SCREEN HOOK"},
  "outro": {"text": "spoken outro", "card": "ON-SCREEN OUTRO"},
  "picks": [   # in the order they play (#5 first, #1 last)
    {"rank": 5, "label": "MOTORCYCLE INCIDENT", "narration": "...",
     "clipUrl": "https://www.twitch.tv/.../clip/ID", "start": 3.0, "end": 14.0,
     "words": [{"start": 3.2, "end": 3.5, "word": "no"}, ...]}   # clip-relative times
  ]
}
Output: out/short.mp4 (1080x1920, 30 fps)
"""
import asyncio
import json
import pathlib
import re
import subprocess
import sys

import edge_tts

W, H, FPS = 1080, 1920, 30
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
VIDEO_OUT = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS)]
AUDIO_OUT = ["-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2"]

plan = json.loads(pathlib.Path(sys.argv[1]).read_text())
voice = plan.get("voice", "en-US-AndrewMultilingualNeural")
work = pathlib.Path("work")
work.mkdir(exist_ok=True)
out = pathlib.Path("out")
out.mkdir(exist_ok=True)

# ---------------------------------------------------------------- text safety
# Transcription can mishear words as slurs. Any word matching these is dropped from captions.
BLOCKLIST = re.compile(r"(n+[i1]+g+|f+a+g+|r+e+t+a+r+d|k+i+k+e|c+h+i+n+k|s+p+i+c+\b|t+r+a+n+n+y)", re.I)
# Swears stay in the audio; captions get an asterisk.
SWEARS = {"fuck": "f*ck", "fucking": "f*cking", "fucked": "f*cked", "shit": "sh*t", "bitch": "b*tch",
          "motherfucker": "motherf*cker", "bullshit": "bullsh*t", "asshole": "a**hole", "dick": "d*ck"}


def clean_word(w):
    core = re.sub(r"[^\w']", "", w).lower()
    if not core or BLOCKLIST.search(core):
        return None
    if core in SWEARS:
        return SWEARS[core]
    return w


def run(cmd):
    print("$", " ".join(map(str, cmd))[:400], flush=True)
    subprocess.run(cmd, check=True)


def duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


PIPER_VOICE = "en_US-ryan-high"
PIPER_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/high/en_US-ryan-high.onnx"


async def edge_once(text, path):
    await edge_tts.Communicate(text, voice, rate="+10%").save(str(path))


def edge_all(items):
    """Microsoft Edge voices, one at a time with retries. Returns False if any line fails."""
    import time
    for text, path in items:
        for attempt in range(4):
            try:
                asyncio.run(edge_once(text, path))
                if path.exists() and path.stat().st_size > 1000:
                    break
            except Exception as e:  # rate limit / blocked IP
                print(f"edge-tts attempt {attempt + 1} failed: {e}")
            time.sleep(4 * (attempt + 1))
        else:
            return False
    return True


def piper_all(items):
    """Offline fallback voice (Piper). Writes wav, converts to mp3."""
    import urllib.request
    import wave
    try:
        from piper_tts import PiperVoice
    except ImportError:
        from piper import PiperVoice
    model = work / f"{PIPER_VOICE}.onnx"
    if not model.exists():
        urllib.request.urlretrieve(PIPER_URL, model)
        urllib.request.urlretrieve(PIPER_URL + ".json", str(model) + ".json")
    pv = PiperVoice.load(str(model))
    for text, path in items:
        wav = path.with_suffix(".wav")
        with wave.open(str(wav), "wb") as wf:
            if hasattr(pv, "synthesize_wav"):
                pv.synthesize_wav(text, wf)
            else:
                pv.synthesize(text, wf)
        run(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-af", "atempo=1.08", "-c:a", "libmp3lame", "-q:a", "2", str(path)])


def ass_time(t):
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def write_captions(words, offset, length, path):
    """Burned-in captions: 3-word chunks, big and centered below the video."""
    head = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        "Style: Cap,DejaVu Sans,96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,8,2,2,50,50,500,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    kept = []
    for w in words:
        s, e = w["start"] - offset, w["end"] - offset
        if e <= 0 or s >= length:
            continue
        cw = clean_word(w["word"])
        if cw:
            kept.append((max(0, s), min(length, e), cw.upper()))
    lines = []
    for i in range(0, len(kept), 3):
        chunk = kept[i:i + 3]
        s = chunk[0][0]
        e = kept[i + 3][0] if i + 3 < len(kept) else chunk[-1][1] + 0.3
        text = " ".join(c[2] for c in chunk).replace("{", "(").replace("}", ")")
        lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(min(e, length))},Cap,,0,0,0,,{text}")
    path.write_text(head + "\n".join(lines) + "\n")


def text_file(name, text):
    p = work / name
    p.write_text(text)
    return p


def card(idx, frame, audio, big, small, extra_pad=0.4):
    """Still card: blurred frame, big text, small text, narration audio."""
    length = duration(audio) + extra_pad
    big_f = text_file(f"big_{idx}.txt", big)
    vf = (
        f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=25:2,eq=brightness=-0.3,"
        f"drawtext=fontfile={FONT}:textfile={big_f}:fontcolor=0xFFD400:fontsize=300:borderw=12:bordercolor=black:"
        f"x=(w-text_w)/2:y=(h-text_h)/2-220"
    )
    # One drawtext per line: newer ffmpeg draws a box glyph for embedded newlines.
    for n, line in enumerate(small.split("\n")):
        lf = text_file(f"small_{idx}_{n}.txt", line)
        vf += (f",drawtext=fontfile={FONT}:textfile={lf}:fontcolor=white:fontsize=72:borderw=6:bordercolor=black:"
               f"x=(w-text_w)/2:y=(h/2)+180+{n * 92}")
    seg = work / f"seg_{idx:02d}_card.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(frame), "-i", str(audio),
         "-vf", vf, "-t", f"{length:.2f}", "-af", "apad", *VIDEO_OUT, *AUDIO_OUT, "-shortest", str(seg)])
    return seg


def wrap(text, width=18):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return "\n".join(lines)


segments = []
picks = plan["picks"]

# Download clips
for p in picks:
    p["file"] = work / f"clip_{p['rank']}.mp4"
    if not p["file"].exists():
        run(["yt-dlp", "-q", "--no-warnings", "-f", "best[ext=mp4]/best", "-o", str(p["file"]), p["clipUrl"]])

# Narration audio: one voice for the whole video
tts_items = [(plan["intro"]["text"], work / "tts_intro.mp3"), (plan["outro"]["text"], work / "tts_outro.mp3")]
tts_items += [(p["narration"], work / f"tts_{p['rank']}.mp3") for p in picks]
if plan.get("tts") == "piper" or not edge_all(tts_items):
    print("using Piper voice for all narration")
    piper_all(tts_items)
else:
    print(f"using Edge voice {voice}")

# Intro card uses a frame from the #1 pick
top = min(picks, key=lambda p: p["rank"])
intro_frame = work / "frame_intro.png"
run(["ffmpeg", "-y", "-v", "error", "-ss", str(top["start"] + 1), "-i", str(top["file"]), "-frames:v", "1", str(intro_frame)])
segments.append(card(0, intro_frame, work / "tts_intro.mp3", plan["intro"].get("big", "TOP 5"), wrap(plan["intro"]["card"])))

for i, p in enumerate(picks, start=1):
    frame = work / f"frame_{p['rank']}.png"
    run(["ffmpeg", "-y", "-v", "error", "-ss", str(p["start"]), "-i", str(p["file"]), "-frames:v", "1", str(frame)])
    segments.append(card(i, frame, work / f"tts_{p['rank']}.mp3", f"#{p['rank']}", wrap(p["label"])))

    length = p["end"] - p["start"]
    caps = work / f"caps_{p['rank']}.ass"
    write_captions(p.get("words", []), p["start"], length, caps)
    badge = text_file(f"badge_{p['rank']}.txt", f"#{p['rank']}")
    vf = (
        f"[0:v]split[bg][fg];"
        f"[bg]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=25:2,eq=brightness=-0.2[bgb];"
        f"[fg]scale={W}:-2[fgs];"
        f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2-120,"
        f"drawtext=fontfile={FONT}:textfile={badge}:fontcolor=0xFFD400:fontsize=150:borderw=10:bordercolor=black:x=(w-text_w)/2:y=170,"
        f"subtitles={caps}[v]"
    )
    seg = work / f"seg_{i:02d}_clip.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-ss", str(p["start"]), "-t", f"{length:.2f}", "-i", str(p["file"]),
         "-filter_complex", vf, "-map", "[v]", "-map", "0:a?", *VIDEO_OUT, *AUDIO_OUT, str(seg)])
    segments.append(seg)

outro_frame = work / "frame_outro.png"
run(["ffmpeg", "-y", "-v", "error", "-ss", str(top["end"] - 1), "-i", str(top["file"]), "-frames:v", "1", str(outro_frame)])
segments.append(card(99, outro_frame, work / "tts_outro.mp3", plan["outro"].get("big", "?"), wrap(plan["outro"]["card"])))

lst = work / "list.txt"
lst.write_text("".join(f"file '{s.resolve()}'\n" for s in segments))
run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), *VIDEO_OUT, *AUDIO_OUT,
     "-movflags", "+faststart", str(out / "short.mp4")])
print(f"rendered out/short.mp4: {duration(out / 'short.mp4'):.1f}s")
