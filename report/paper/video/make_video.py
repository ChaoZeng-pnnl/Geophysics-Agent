#!/usr/bin/env python3
"""Assemble the frontend demo video from recorded browser frames.

Input:  frames/fNN.jpg and frames.tsv (file, kind, seconds, caption), recorded on the
        deployed frontend (geophysics.pnnl.gov/sip-frontend), one conversation.
Output: sip_agent_demo.mp4 (1920x1080, 25 fps) and sip_agent_demo_q3.gif (one question,
        for slides).

Kinds: hold (upload steps), type (question being typed), wait (agent working: shown
fast-forwarded with the real time and tool-call count), read (the answer).

Needs Pillow and ffmpeg (MPEG-4 Part 2: this ffmpeg has no working H.264 encoder). Real waiting times are recorded in WAITS below and
come from the recording log, not from the frames.
"""
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
W, H, FPS = 1920, 1080, 25
XFADE = 0.35                     # seconds of crossfade between slides
READ_STRETCH = 1.35              # answers are text-heavy; give them time to read
BAR = 120                        # caption bar height

BG = (15, 23, 42)
BAR_BG = (11, 17, 32)
INK = (241, 245, 249)
MUTED = (148, 163, 184)
ACCENT = (59, 130, 246)
AMBER = (245, 158, 11)

FONT = "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf"
FONT_B = "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf"

# Real time the agent took per question, and the tool calls it made (recording log).
WAITS = {
    "Q1": ("about 35 s", "5 tool calls"),
    "Q2": ("about 1 min 30 s", "6 tool calls"),
    "Q3": ("about 1 min 40 s", "9 tool calls"),
    "Q4": ("about 2 min", "5+ tool calls, incl. literature search"),
}
QUESTIONS = {
    "Q1": "What did I upload, and which stages give a usable τ and chargeability?",
    "Q2": "Which pore water did each stage see? Where do effluent and bulk σ′ disagree?",
    "Q3": "Did the solid surface change between day 15 and day 55, or only the pore fluid?",
    "Q4": "What could cause this according to the literature, and what single measurement would make it firm?",
}


def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT, size)


def wrap(draw, text, f, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=f) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def card(title, subtitle_lines, kicker=None):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    y = y0 = 360
    if kicker:
        d.text((160, y - 60), kicker, font=font(34, True), fill=ACCENT)
    for line in wrap(d, title, font(64, True), W - 320):
        d.text((160, y), line, font=font(64, True), fill=INK)
        y += 84
    y += 30
    for s in subtitle_lines:
        for line in wrap(d, s, font(36), W - 320):
            d.text((160, y), line, font=font(36), fill=MUTED)
            y += 52
        y += 10
    d.rectangle([160, y0 - 90, 260, y0 - 84], fill=ACCENT)
    return im


def slide(frame_path, caption, badge=None):
    im = Image.new("RGB", (W, H), BG)
    shot = Image.open(frame_path).convert("RGB")
    avail_w, avail_h = W - 80, H - BAR - 40
    s = min(avail_w / shot.width, avail_h / shot.height)
    shot = shot.resize((round(shot.width * s), round(shot.height * s)), Image.LANCZOS)
    x0 = (W - shot.width) // 2
    y0 = 20 + (avail_h - shot.height) // 2
    im.paste(shot, (x0, y0))
    d = ImageDraw.Draw(im)
    d.rectangle([0, H - BAR, W, H], fill=BAR_BG)
    tag, _, text = caption.partition(" · ")
    if not text:
        tag, text = "", caption
    x = 60
    if tag:
        f = font(40, True)
        tw = d.textlength(tag, font=f)
        d.rounded_rectangle([x, H - BAR + 30, x + tw + 36, H - BAR + 90], 12, fill=ACCENT)
        d.text((x + 18, H - BAR + 36), tag, font=f, fill=INK)
        x += tw + 70
    d.text((x, H - BAR + 36), text, font=font(40), fill=INK)
    if badge:
        f = font(28, True)
        tw = d.textlength(badge, font=f)
        bx, by = x0 + shot.width - tw - 70, y0 + shot.height - 190
        d.rounded_rectangle([bx, by, bx + tw + 40, by + 56], 14, fill=AMBER)
        d.text((bx + 20, by + 11), badge, font=f, fill=BAR_BG)
    return im


def build_slides():
    rows = [l.split("\t") for l in (HERE / "frames.tsv").read_text().splitlines() if l.strip()]
    slides = [(card("SIP Agent: upload data, then ask",
                    ["Spectral induced polarization column, Hanford sediment after 100% SMI "
                     "(PNNL-30440, Fig 3.48 and the effluent record, digitized).",
                     "Deployed frontend, one conversation, four questions. Every number comes "
                     "from a tool; the model plans and explains.",
                     "Waiting is fast-forwarded; the real time is shown."],
                    kicker="Demo"), 5.0)]
    seen = set()
    for fname, kind, dur, cap in rows:
        dur = float(dur)
        q = cap.split(" · ")[0]
        if q in QUESTIONS and q not in seen:
            seen.add(q)
            slides.append((card(QUESTIONS[q], [], kicker=f"Question {q[1]}"), 2.6))
        if kind == "wait":
            real, calls = WAITS[q]
            badge = f"▶▶ fast-forward · real {real} · {calls}"
            slides.append((slide(HERE / "frames" / fname, cap, badge), dur))
        else:
            slides.append((slide(HERE / "frames" / fname, cap), dur * (READ_STRETCH if kind == "read" else 1.0)))
    slides.append((card("What the demo shows",
                        ["Uploaded files are ingested and immediately usable in conversation.",
                         "Follow-up questions build on earlier answers in the same conversation.",
                         "It refuses inputs that are not in the record (a salinity exponent), "
                         "says when a tool refused, and keeps observation, model result and "
                         "interpretation apart.",
                         "It names the one measurement that would settle the question, and what "
                         "that measurement would still not tell you."],
                        kicker="Summary"), 7.0))
    return slides


def render(slides, out, size=(W, H), fps=FPS):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-",
           "-c:v", "mpeg4", "-q:v", "3", "-g", "250", "-bf", "2", "-mbd", "rd", "-pix_fmt", "yuv420p", "-tag:v", "mp4v",
           "-movflags", "+faststart", str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nx = round(XFADE * fps)
    prev = None
    total = 0
    for im, dur in slides:
        im = im if im.size == size else im.resize(size, Image.LANCZOS)
        if prev is not None:
            for k in range(1, nx + 1):
                p.stdin.write(Image.blend(prev, im, k / nx).tobytes())
                total += 1
        hold = max(1, round(dur * fps) - nx)
        b = im.tobytes()
        for _ in range(hold):
            p.stdin.write(b)
        total += hold
        prev = im
    p.stdin.close()
    if p.wait() != 0:
        raise SystemExit(f"ffmpeg failed for {out}")
    return total / fps


def main() -> int:
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg not found")
    slides = build_slides()
    secs = render(slides, HERE / "sip_agent_demo.mp4")
    print(f"sip_agent_demo.mp4: {len(slides)} slides, {secs:.0f} s")

    # GIF for slides: question 3 only, smaller and slower frame rate.
    rows =[l.split("\t") for l in (HERE / "frames.tsv").read_text().splitlines() if l.strip()]
    q3 = [slide(HERE / "frames" / f, c, (f"▶▶ fast-forward · real {WAITS['Q3'][0]} · {WAITS['Q3'][1]}"
                                         if k == "wait" else None))
          for f, k, d, c in rows if c.startswith("Q3")]
    durs = [float(d) * (READ_STRETCH if k == "read" else 1.0) for f, k, d, c in rows if c.startswith("Q3")]
    tmp = HERE / "_q3.mp4"
    render([(card(QUESTIONS["Q3"], [], kicker="Question 3"), 2.0)] + list(zip(q3, durs)), tmp,
           size=(W, H), fps=10)
    gif = HERE / "sip_agent_demo_q3.gif"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-vf",
                    "fps=8,scale=1100:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];"
                    "[b][p]paletteuse=dither=bayer:bayer_scale=4", str(gif)], check=True)
    tmp.unlink()
    print(f"{gif.name}: {gif.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
