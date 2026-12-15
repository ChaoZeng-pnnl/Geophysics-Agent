#!/usr/bin/env python3
"""Digitize scatter series from figures in PNNL-30440 (embedded raster images).

Markers are found by colour, one connected component per marker. A component
much larger than a single marker is several overlapping markers: it is split
into that many by k-means on its pixels and flagged `merged_split`. One much
smaller is partly hidden (by a line or another marker) and flagged `occluded`.
Every point keeps its pixel position and marker area, as the existing digitized
CSVs do, so any value can be checked against the image.

Axis calibration is supplied per figure as two (pixel, value) pairs per axis,
read off tick marks, with log axes calibrated in log10. Nothing is guessed: a
figure without a calibration is refused.

Run with the Modeling-tool venv (numpy, PIL, scipy):
  python -I digitize.py <figure-spec name> <image.png> <out.csv> [<overlay.png>]
"""
from __future__ import annotations

import csv
import math
import sys
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage


@dataclass
class Axis:
    p0: float           # pixel of the first calibration tick
    v0: float           # its value
    p1: float
    v1: float
    log: bool = False

    def value(self, pixel: float) -> float:
        a0, a1 = (math.log10(self.v0), math.log10(self.v1)) if self.log else (self.v0, self.v1)
        v = a0 + (pixel - self.p0) * (a1 - a0) / (self.p1 - self.p0)
        return 10 ** v if self.log else v


@dataclass
class Series:
    name: str
    mask: Callable[[np.ndarray], np.ndarray]   # rgb (H, W, 3) float -> bool
    y_axis: str = "left"


@dataclass
class FigureSpec:
    x: Axis
    y: Dict[str, Axis]
    series: List[Series]
    x_name: str
    plot_box: Tuple[int, int, int, int]                     # x0, y0, x1, y1 searched
    exclude: List[Tuple[int, int, int, int]] = field(default_factory=list)   # legends
    min_area: int = 30


def _kmeans(points: np.ndarray, k: int, iters: int = 50) -> np.ndarray:
    """Split one merged blob into k centroids (deterministic init along its long axis)."""
    order = np.argsort(points @ np.linalg.svd(points - points.mean(0))[2][0])
    centers = np.array([points[order[int((i + 0.5) * len(order) / k)]] for i in range(k)], dtype=float)
    for _ in range(iters):
        d = ((points[:, None, :] - centers[None]) ** 2).sum(-1)
        lab = d.argmin(1)
        new = np.array([points[lab == j].mean(0) if np.any(lab == j) else centers[j] for j in range(k)])
        if np.allclose(new, centers):
            break
        centers = new
    return centers


def digitize(spec: FigureSpec, image_path: str) -> List[dict]:
    rgb = np.asarray(Image.open(image_path).convert("RGB")).astype(float)
    x0, y0, x1, y1 = spec.plot_box
    rows: List[dict] = []
    for s in spec.series:
        m = s.mask(rgb)
        box = np.zeros_like(m)
        box[y0:y1, x0:x1] = True
        for ex0, ey0, ex1, ey1 in spec.exclude:
            box[ey0:ey1, ex0:ex1] = False
        m &= box
        lab, n = ndimage.label(m)
        comps = []
        for i in range(1, n + 1):
            ys, xs = np.nonzero(lab == i)
            if len(xs) >= spec.min_area:
                comps.append(np.stack([xs, ys], 1).astype(float))
        if not comps:
            raise ValueError(f"series {s.name}: no markers found")
        single = float(np.median([len(c) for c in comps]))
        for c in comps:
            area = len(c)
            k = max(1, int(round(area / single)))
            if k > 1:
                centers, method = _kmeans(c, k), "merged_split"
            else:
                centers = c.mean(0, keepdims=True)
                method = "occluded" if area < 0.7 * single else "color_centroid"
            for cx, cy in centers:
                rows.append({
                    "series": s.name, spec.x_name: spec.x.value(cx), "value": spec.y[s.y_axis].value(cy),
                    "x_pixel": round(float(cx), 2), "y_pixel": round(float(cy), 2),
                    "marker_pixels": int(area / k), "method": method,
                })
    rows.sort(key=lambda r: (r["series"], r[spec.x_name]))
    return rows


def overlay(spec: FigureSpec, image_path: str, rows: List[dict], out: str) -> None:
    img = Image.open(image_path).convert("RGB")
    d = ImageDraw.Draw(img)
    colour = {"color_centroid": (0, 0, 0), "merged_split": (200, 0, 200), "occluded": (0, 160, 0)}
    for r in rows:
        x, y = r["x_pixel"], r["y_pixel"]
        d.line([(x - 9, y), (x + 9, y)], fill=colour[r["method"]], width=2)
        d.line([(x, y - 9), (x, y + 9)], fill=colour[r["method"]], width=2)
    d.rectangle(spec.plot_box, outline=(255, 0, 0))
    for e in spec.exclude:
        d.rectangle(e, outline=(0, 0, 255))
    img.save(out)


# --------------------------------------------------------------------------
# Figure specs. Calibration pixels were read off tick marks in each image.

def _hue(r: float, g: float, b: float, tol: float = 45.0) -> Callable[[np.ndarray], np.ndarray]:
    target = np.array([r, g, b])
    return lambda rgb: np.sqrt(((rgb - target) ** 2).sum(-1)) < tol


SPECS: Dict[str, Callable[[], FigureSpec]] = {}


def _fig_3_52() -> FigureSpec:
    """Effluent conductivity and pH vs days, SMI + apatite layered column (p. 3.66).
    Ticks: day 0 at x=260, day 160 at x=1488.5; 0 at y=812, 5000 uS/cm (and pH 14)
    at y=53.5 -- the left and right axes share the frame."""
    return FigureSpec(
        x=Axis(260.0, 0.0, 1488.5, 160.0),
        y={"left": Axis(812.0, 0.0, 53.5, 5000.0), "right": Axis(812.0, 0.0, 53.5, 14.0)},
        series=[Series("solution_conductivity_uScm", _hue(237, 124, 48)),
                Series("pH", _hue(67, 114, 196), y_axis="right")],
        x_name="days", plot_box=(263, 57, 1486, 810), exclude=[(298, 80, 602, 252)],
    )


SPECS["fig3_52"] = _fig_3_52


def write_csv(rows: Sequence[dict], out: str) -> None:
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main() -> int:
    name, image, out = sys.argv[1:4]
    spec = SPECS[name]()
    rows = digitize(spec, image)
    write_csv(rows, out)
    if len(sys.argv) > 4:
        overlay(spec, image, rows, sys.argv[4])
    by = {}
    for r in rows:
        by.setdefault((r["series"], r["method"]), 0)
        by[(r["series"], r["method"])] += 1
    print(f"{len(rows)} points -> {out}")
    for k, v in sorted(by.items()):
        print(f"  {k[0]:28s} {k[1]:15s} {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
