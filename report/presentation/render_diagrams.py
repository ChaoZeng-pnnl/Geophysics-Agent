#!/usr/bin/env python3
"""Render the report's vector diagrams to high-resolution PNGs for the Word report.

The diagram SVGs carry a slide-style title and subtitle ("Figure 10. ...") from the
presentation. In the report the caption does that job, and the baked-in numbers no
longer match, so the first two <text> elements (title, subtitle) are dropped before
rendering. Rendering uses rsvg-convert at 3x, then the white margin is trimmed.
The source SVGs are not modified.

    python3 render_diagrams.py
"""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops

HERE = Path(__file__).resolve().parent
FIGS = HERE.parent / "figures"
ZOOM = 3.0
MARGIN_PX = 24

# source svg -> report png
JOBS = {
    FIGS / "fig10_aws_deployment.svg": HERE / "03_cloud_setting" / "fig10_aws_deployment.png",
    FIGS / "fig2_data_ingest.svg": HERE / "03_cloud_setting" / "fig2_data_ingest.png",
    HERE / "04_process_flow" / "fig2c_workflow_slide.svg": HERE / "04_process_flow" / "fig2c_workflow_slide.png",
}


def strip_title(svg: str) -> str:
    texts = list(re.finditer(r"<text\b[^>]*>.*?</text>", svg, flags=re.S))
    if len(texts) < 2:
        raise ValueError("expected a title and a subtitle <text> element")
    title, subtitle = texts[0], texts[1]
    if 'font-weight="700"' not in title.group(0):
        raise ValueError(f"first <text> does not look like a title: {title.group(0)[:80]}")
    return svg[:title.start()] + svg[title.end():subtitle.start()] + svg[subtitle.end():]


def trim(png: Path) -> None:
    im = Image.open(png).convert("RGB")
    bg = Image.new("RGB", im.size, (255, 255, 255))
    box = ImageChops.difference(im, bg).getbbox()
    if box is None:
        raise ValueError(f"{png} rendered blank")
    l, t, r, b = box
    im.crop((max(0, l - MARGIN_PX), max(0, t - MARGIN_PX),
             min(im.width, r + MARGIN_PX), min(im.height, b + MARGIN_PX))).save(png, dpi=(300, 300))


def main() -> int:
    for src, out in JOBS.items():
        svg = strip_title(src.read_text())
        with tempfile.NamedTemporaryFile("w", suffix=".svg", delete=False) as tmp:
            tmp.write(svg)
        subprocess.run(["rsvg-convert", "-z", str(ZOOM), "-b", "white", tmp.name, "-o", str(out)],
                       check=True, timeout=120)
        Path(tmp.name).unlink()
        trim(out)
        print(f"{out.relative_to(HERE)}: {Image.open(out).size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
