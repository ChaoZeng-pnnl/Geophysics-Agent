"""Shorten the agent's processing waits in a screen recording of the demo.

Each recording below is a silent screen capture of one demo conversation. The
output is H.264 with no audio, with a caption strip under the recording that
says what each step is.

Each wait (question sent -> answer appears) keeps its first seconds and its last
second at normal speed, so "Thinking" and the arrival of the answer are seen as
they happened. The middle is fast-forwarded and labelled with the speed-up and
the real waiting time, so the video does not misstate how long the agent took.
Everything else, including the time spent reading answers, is unchanged.

Wait boundaries and caption times were read off each recording: frame-difference
spikes at 2 fps for when the question bubble and the answer appear, contact
sheets for what is on screen, and page brightness for when a figure is enlarged.

Needs an ffmpeg with an H.264 decoder and libx264 (the system ffmpeg has
neither); pass it with --ffmpeg, e.g. the binary bundled by `imageio-ffmpeg`.

    python3 shorten_waits.py --ffmpeg <ffmpeg> --recording 2026-11-11
"""
from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONT = "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf"

KEEP_HEAD_S = 4.0     # normal speed after the question is sent
KEEP_TAIL_S = 1.0     # normal speed before the answer appears
FAST_TARGET_S = 5.0   # what the fast-forwarded middle of each wait becomes
STRIP_H = 72          # caption strip added under (or, with --caption-top, above) the recording

# Text y inside the strip. Bottom by default; top keeps the captions clear of a
# slide player's controls, which cover the bottom of an embedded video
# (presentation, 2026-11-11).
def _strip_y(top: bool) -> str:
    return f"({STRIP_H}-text_h)/2" if top else f"h-{STRIP_H}+({STRIP_H}-text_h)/2"

# waits: (question sent, answer appears), in seconds of the recording.
# captions: (start, end, text) on the recording's own timeline. A caption should
# stop where a fast-forward starts; the fast-forward has its own label.
RECORDINGS = {
    # Questions: contents; which pore water; literature causes (the first list).
    "2026-11-10": {
        "src": "Recording 2026-11-10 100100.mp4",
        "out": "sip_agent_demo_live.mp4",
        "waits": [(49.5, 110.0), (140.5, 296.0), (327.5, 421.5)],
        "captions": [
            (0.0, 8.5, "Source: PNNL-30440 (Emerson et al., 2021), sediment column with an SMI amendment"),
            (8.5, 13.5, "Fig. 3.48: imaginary conductivity spectra of the column, digitized for the agent"),
            (13.5, 21.5, "Fig. 3.52: effluent conductivity and pH, also digitized"),
            (21.5, 29.5, "Upload the digitized spectra (fig3_48_spectra.csv)"),
            (29.5, 32.0, "Already ingested: the existing dataset is reused, no second copy"),
            (32.0, 37.5, "Upload the effluent record (fig3_52_effluent.csv)"),
            (37.5, 40.5, "Also already ingested: reuse it"),
            (40.5, 44.5, "Both datasets are now listed in the sidebar"),
            (44.5, 53.5, "Q1: What is in the data, and which stages are usable?"),
            (109.0, 128.0, "Answer: what each dataset holds, with the spectra of all 7 stages (unresolved ones in red)"),
            (128.0, 137.0, "Figure enlarged: measured points and the fitted curve per stage"),
            (137.0, 144.5, "Q2: Given the flow rate, which pore water did each stage see?"),
            (295.0, 320.0, "Answer: effluent conductivity against day, with each stage's derived pore water"),
            (320.0, 324.5, "Figure enlarged: derived pore water against the measured effluent"),
            (324.5, 331.5, "Q3: What could cause it according to the literature, and what would settle it?"),
            (420.5, 436.0, "Answer: candidate causes from the literature, and the measurement that would decide"),
            (436.0, 460.0, "Figures and tables from the cited reports, tagged to their source"),
            (460.0, 9999.0, "References: the cited sources, numbered as in the answer"),
        ],
    },
    # Questions: the redesigned five (AGW stated, fluid-only test, literature mechanisms).
    "2026-11-11": {
        "src": "Recording 2026-11-11.mp4",
        "out": "sip_agent_demo_2026-11-11.mp4",
        "waits": [(51.0, 136.5), (167.5, 224.5), (255.5, 364.5), (397.5, 474.5), (534.5, 568.0)],
        "captions": [
            (0.0, 2.0, "SIP Agent: an assistant for spectral induced polarization"),
            (2.0, 10.0, "Source: PNNL-30440 (Emerson et al., 2021), sediment column with an SMI amendment"),
            (10.0, 18.0, "Fig. 3.48: imaginary conductivity spectra of the column, digitized for the agent"),
            (18.0, 22.5, "Fig. 3.52: effluent conductivity and pH, also digitized"),
            (22.5, 32.0, "Upload the digitized spectra (fig3_48_spectra.csv)"),
            (32.0, 35.5, "Already ingested: the existing dataset is reused, no second copy"),
            (35.5, 42.0, "Upload the effluent record (fig3_52_effluent.csv)"),
            (42.0, 44.5, "Also already ingested: reuse it"),
            (44.5, 50.5, "Both datasets are now listed in the sidebar"),
            (50.5, 55.0, "Q1: What is in the data, and which stages are usable?"),
            (135.5, 156.5, "Answer: Cole-Cole fits of all 7 stages; 5 usable, day 3 unresolved, day 15 ambiguous"),
            (156.5, 161.0, "Figure enlarged: measured points and fitted curves per stage"),
            (161.0, 167.0, "Answer: no Kramers-Kronig check is possible on digitized σ″ alone, and it says so"),
            (167.0, 171.5, "Q2: Does the effluent agree with AGW (~350 µS/cm), and which water did each stage see?"),
            (223.5, 255.0, "Answer: effluent matches AGW at days 41-58; water before day 37 is derived, not measured"),
            (255.0, 259.5, "Q3: With AGW water, can the fluid explain the chargeability rise from day 26 to day 46?"),
            (363.5, 397.0, "Answer: No. The day 26-33 water would have to be about 2x AGW to explain it"),
            (397.0, 401.5, "Q4: According to the literature, what could raise chargeability at constant pore fluid?"),
            (473.5, 501.5, "Answer: candidate mechanisms from the literature, each checked against these spectra"),
            (501.5, 505.0, "Figure enlarged: m, τ and c against day for each stage"),
            (505.0, 519.5, "Figures and tables from the cited reports, tagged to their source"),
            (519.5, 534.0, "References: the cited sources, numbered as in the answer"),
            (534.0, 538.5, "Q5: So what is the most defensible interpretation, and what would confirm it?"),
            (567.0, 581.0, "Answer: a surface change is the leading hypothesis, if the water stayed near AGW"),
            (581.0, 9999.0, "What would confirm it: pore water at days 26-33, replicate spectra, solid-phase analysis"),
        ],
    },
    # The same recording cut for a talk (~2:15). Waits shrink to 3 s, and the
    # opening, the upload and the scrolling of each answer play faster; each
    # question is still typed and sent at normal speed, and one caption per
    # answer carries its point. Captions are longer here so that, played faster,
    # each still stays on screen for 5 s or more.
    "2026-11-11-short": {
        "src": "Recording 2026-11-11.mp4",
        "out": "sip_agent_demo_2026-11-11_short.mp4",
        "waits": [(51.0, 136.5), (167.5, 224.5), (255.5, 364.5), (397.5, 474.5), (534.5, 568.0)],
        "keep_head_s": 3.0,
        "keep_tail_s": 0.5,
        "fast_target_s": 3.0,
        "speedups": [
            (0.0, 47.5, 2.0),        # report pages and upload
            (136.0, 164.5, 2.5),     # Q1 answer
            (224.0, 252.5, 2.5),     # Q2 answer
            (364.0, 394.5, 2.5),     # Q3 answer
            (474.0, 531.5, 3.0),     # Q4 answer, figures and references
            (567.5, 9999.0, 2.0),    # Q5 answer
        ],
        "captions": [
            (0.0, 10.0, "Source: PNNL-30440 (Emerson et al., 2021), sediment column with an SMI amendment"),
            (10.0, 22.5, "Figs. 3.48 and 3.52: SIP spectra and effluent conductivity, digitized for the agent"),
            (22.5, 47.5, "Upload both files: each is recognised as already ingested, so no second copy"),
            (47.5, 54.0, "Q1: What is in the data, and which stages are usable?"),
            (136.0, 164.5, "Cole-Cole fits: 5 of 7 stages usable; no Kramers-Kronig check possible on digitized σ″"),
            (164.5, 170.5, "Q2: Does the effluent agree with AGW (~350 µS/cm), and which water did each stage see?"),
            (224.0, 252.5, "Effluent matches AGW at days 41-58; water before day 37 is derived, not measured"),
            (252.5, 258.5, "Q3: With AGW water, can the fluid explain the chargeability rise from day 26 to day 46?"),
            (364.0, 394.5, "No. The day 26-33 water would have to be about 2x AGW to explain it"),
            (394.5, 400.5, "Q4: According to the literature, what could raise chargeability at constant pore fluid?"),
            (474.0, 531.5, "Literature mechanisms checked against these spectra, with cited figures and references"),
            (531.5, 537.5, "Q5: So what is the most defensible interpretation, and what would confirm it?"),
            (567.5, 581.0, "A surface change is the leading hypothesis, if the water stayed near AGW"),
            (581.0, 9999.0, "What would confirm it: pore water at days 26-33, replicate spectra, solid-phase analysis"),
        ],
    },
}


def _label(seconds: float) -> str:
    m, s = divmod(int(round(seconds)), 60)
    return f"{m} min {s:02d} s" if m else f"{s} s"


def _captions(captions, tmp: Path, top: bool = False) -> str:
    """drawtext filters for the captions, each shown only in its interval.

    The text goes through a file, so colons, commas and quotes in a caption need
    no escaping inside the filter graph.
    """
    chain = []
    for i, (a, b, text) in enumerate(captions):
        f = tmp / f"caption{i:02d}.txt"
        f.write_text(text, encoding="utf-8")
        chain.append(
            f"drawtext=fontfile={FONT}:textfile={f}:fontcolor=white:fontsize=26"
            f":x=(w-text_w)/2:y={_strip_y(top)}"
            f":enable='between(t,{a},{b})'"
        )
    return ",".join(chain)


def build_filter(rec: dict, duration: float, tmp: Path, top: bool = False) -> tuple[str, list[str]]:
    """Return the filter graph and a human-readable plan of the cut."""
    head_s = rec.get("keep_head_s", KEEP_HEAD_S)
    tail_s = rec.get("keep_tail_s", KEEP_TAIL_S)
    target_s = rec.get("fast_target_s", FAST_TARGET_S)

    # (start, end, speed, real wait): speed None = normal, real wait > 0 = an agent wait
    # (labelled), real wait 0 with a speed = a plain speed-up of reading time.
    waits: list[tuple[float, float, float | None, float]] = []
    t = 0.0
    for sent, answered in rec["waits"]:
        fast_start, fast_end = sent + head_s, answered - tail_s
        waits.append((t, fast_start, None, 0.0))
        waits.append((fast_start, fast_end, (fast_end - fast_start) / target_s, answered - sent))
        t = fast_end
    waits.append((t, duration, None, 0.0))

    # Split the normal-speed pieces where a speed-up applies. Speed-ups never touch
    # the waits, so the real-wait label stays the only statement of agent time.
    segments: list[tuple[float, float, float | None, float]] = []
    for a, b, speed, real in waits:
        if speed is not None:
            segments.append((a, b, speed, real))
            continue
        cut = a
        for sa, sb, sp in sorted(rec.get("speedups", [])):
            lo, hi = max(sa, cut), min(sb, b)
            if lo >= hi:
                continue
            if lo > cut:
                segments.append((cut, lo, None, 0.0))
            segments.append((lo, hi, sp, 0.0))
            cut = hi
        if cut < b:
            segments.append((cut, b, None, 0.0))

    # Captions are drawn on the recording's own timeline, before it is cut.
    # The frame is padded to an even height, as yuv420p needs.
    head = (f"[0:v]pad=iw:ih+{STRIP_H}:0:{STRIP_H if top else 0}:color=0x0f172a,"
            f"{_captions(rec['captions'], tmp, top)},"
            f"split={len(segments)}" + "".join(f"[s{i}]" for i in range(len(segments))))
    parts, labels, plan = [head], [], []
    for i, (a, b, speed, real) in enumerate(segments):
        chain = f"[s{i}]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS"
        if speed and not real:
            chain += f",setpts=PTS/{speed:.4f},fps=30"
            plan.append(f"{a:7.1f}-{b:7.1f} s  reading {speed:3.1f}x -> {(b - a) / speed:4.1f} s")
        elif speed:
            chain += f",setpts=PTS/{speed:.4f},fps=30"
            label = tmp / f"fast{i:02d}.txt"
            label.write_text(f"Agent working  >>  {speed:.0f}x speed  (real wait {_label(real)})",
                             encoding="utf-8")
            chain += (
                f",drawtext=fontfile={FONT}:textfile={label}:fontcolor=0xfacc15:fontsize=26"
                f":x=(w-text_w)/2:y={_strip_y(top)}"
            )
            plan.append(f"{a:7.1f}-{b:7.1f} s  fast {speed:5.1f}x -> {(b - a) / speed:4.1f} s"
                        f"  (wait {real:.0f} s)")
        else:
            plan.append(f"{a:7.1f}-{b:7.1f} s  normal")
        parts.append(f"{chain}[v{i}]")
        labels.append(f"[v{i}]")
    graph = ";".join(parts) + ";" + "".join(labels) + f"concat=n={len(labels)}:v=1:a=0[out]"
    return graph, plan


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ffmpeg", required=True, help="ffmpeg with H.264 decode and libx264")
    ap.add_argument("--recording", choices=sorted(RECORDINGS), default="2026-11-11")
    ap.add_argument("--caption-top", action="store_true",
                    help="put the caption strip above the recording (output gets a _top suffix)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    rec = RECORDINGS[args.recording]
    src, out = HERE / rec["src"], HERE / rec["out"]
    if args.caption_top:
        out = out.with_name(out.stem + "_top" + out.suffix)

    probe = subprocess.run([args.ffmpeg, "-hide_banner", "-i", str(src)],
                           capture_output=True, text=True, timeout=60).stderr
    hh, mm, ss = probe.split("Duration: ", 1)[1].split(",", 1)[0].split(":")
    duration = int(hh) * 3600 + int(mm) * 60 + float(ss)

    with tempfile.TemporaryDirectory() as tmp:
        graph, plan = build_filter(rec, duration, Path(tmp), args.caption_top)
        print("\n".join(plan))
        if args.dry_run:
            return
        subprocess.run(
            [args.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
             "-filter_complex", graph, "-map", "[out]", "-an",
             "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
             "-r", "30", "-movflags", "+faststart", str(out)],
            check=True, timeout=1800,
        )
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
