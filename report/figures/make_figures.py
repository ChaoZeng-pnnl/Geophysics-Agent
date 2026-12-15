#!/usr/bin/env python3
"""Generate the report figures as draw.io sources and matching SVG renderings.

One declarative spec per figure produces two files:

    figX_<name>.drawio   uncompressed mxGraphModel, open/edit at app.diagrams.net
    figX_<name>.svg      standalone rendering used by the report

Both come from the same node/edge spec, so editing the spec keeps them in step.
Editing the .drawio by hand instead is fine — just re-export the SVG from
draw.io (File > Export as > SVG) rather than re-running this script, which
would overwrite the edit.

Usage:
    python3 make_figures.py [output_dir]
"""

from __future__ import annotations

import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

# --------------------------------------------------------------------------
# Palette — one fill/stroke pair per role, legible in print and on screen.
# --------------------------------------------------------------------------

PALETTE: Dict[str, Tuple[str, str, str]] = {
    #  role          fill       stroke     text
    "actor":       ("#FFF3E0", "#E65100", "#4E2600"),
    "ingress":     ("#E3F2FD", "#1565C0", "#0D3C61"),
    "compute":     ("#E8F5E9", "#2E7D32", "#14401A"),
    "tool":        ("#F3E5F5", "#6A1B9A", "#3A0D53"),
    "storage":     ("#FFF8E1", "#F9A825", "#5C3D00"),
    "external":    ("#ECEFF1", "#455A64", "#20292E"),
    "decision":    ("#FCE4EC", "#AD1457", "#5C0A2E"),
    "note":        ("#FFFFFF", "#9E9E9E", "#424242"),
    "group":       ("#FAFAFA", "#B0BEC5", "#546E7A"),
    # AWS-style service tiles (Figure 6), using the AWS category colours.
    "aws_storage":  ("#7AA116", "#7AA116", "#232F3E"),
    "aws_compute":  ("#ED7100", "#ED7100", "#232F3E"),
    "aws_analytics":("#8C4FFF", "#8C4FFF", "#232F3E"),
    "aws_ml":       ("#01A88D", "#01A88D", "#232F3E"),
    "aws_db":       ("#C925D1", "#C925D1", "#232F3E"),
    "aws_int":      ("#E7157B", "#E7157B", "#232F3E"),
    "agent_box":    ("#FFFFFF", "#D9541E", "#232F3E"),
}

FONT = "Helvetica,Arial,sans-serif"


@dataclass
class Node:
    id: str
    x: float
    y: float
    w: float
    h: float
    lines: Sequence[str]
    role: str = "compute"
    shape: str = "rect"          # rect | round | hex | cyl | diamond
    font: float = 11.0
    bold_first: bool = True
    align: str = "center"        # center | left
    bold_all: bool = False       # bold every line, not just the first
    icon: str = ""               # key into ICONS, drawn white inside the shape
    label_pos: str = "in"        # in | below | right — where the label sits


@dataclass
class Group:
    id: str
    x: float
    y: float
    w: float
    h: float
    title: str


@dataclass
class Edge:
    src: str
    src_side: str                # n | s | e | w, optional ":frac"
    dst: str
    dst_side: str
    label: str = ""
    dashed: bool = False
    label_dx: float = 0.0
    label_dy: float = 0.0
    bidir: bool = False          # arrowheads at both ends
    # Explicit corridor for edges the automatic elbow would run through a box.
    waypoints: Sequence[Tuple[float, float]] = ()


@dataclass
class Figure:
    key: str
    title: str
    subtitle: str
    width: float
    height: float
    groups: List[Group] = field(default_factory=list)
    nodes: List[Node] = field(default_factory=list)
    edges: List[Edge] = field(default_factory=list)
    notes: List[Tuple[float, float, str]] = field(default_factory=list)


# --------------------------------------------------------------------------
# Geometry helpers
# --------------------------------------------------------------------------

def _anchor(n: Node, side: str) -> Tuple[float, float, str]:
    """Return (x, y, axis) for a side spec such as 's' or 'e:0.25'."""
    base, _, frac_s = side.partition(":")
    frac = float(frac_s) if frac_s else 0.5
    if base == "n":
        return n.x + n.w * frac, n.y, "v"
    if base == "s":
        return n.x + n.w * frac, n.y + n.h, "v"
    if base == "w":
        return n.x, n.y + n.h * frac, "h"
    if base == "e":
        return n.x + n.w, n.y + n.h * frac, "h"
    raise ValueError(f"bad side {side!r}")


def _route(
    p1: Tuple[float, float, str],
    p2: Tuple[float, float, str],
    waypoints: Sequence[Tuple[float, float]] = (),
) -> List[Tuple[float, float]]:
    """Orthogonal elbow route between two anchors."""
    x1, y1, a1 = p1
    x2, y2, a2 = p2
    if waypoints:
        return [(x1, y1), *waypoints, (x2, y2)]
    if a1 == "v" and a2 == "v":
        if abs(x1 - x2) < 1.0:
            return [(x1, y1), (x1, y2)]
        mid = (y1 + y2) / 2
        return [(x1, y1), (x1, mid), (x2, mid), (x2, y2)]
    if a1 == "h" and a2 == "h":
        if abs(y1 - y2) < 1.0:
            return [(x1, y1), (x2, y1)]
        mid = (x1 + x2) / 2
        return [(x1, y1), (mid, y1), (mid, y2), (x2, y2)]
    if a1 == "h":                                  # h -> v
        return [(x1, y1), (x2, y1), (x2, y2)]
    return [(x1, y1), (x1, y2), (x2, y2)]          # v -> h


def _midpoint(pts: Sequence[Tuple[float, float]]) -> Tuple[float, float]:
    lengths = [
        abs(pts[i + 1][0] - pts[i][0]) + abs(pts[i + 1][1] - pts[i][1])
        for i in range(len(pts) - 1)
    ]
    half = sum(lengths) / 2
    for i, seg in enumerate(lengths):
        if half <= seg:
            t = half / seg if seg else 0
            return (
                pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t,
                pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t,
            )
        half -= seg
    return pts[-1]


# --------------------------------------------------------------------------
# Icon library — white line art, authored on a 24x24 grid
# --------------------------------------------------------------------------

ICONS: Dict[str, str] = {
    "folder":   '<path d="M2.5 8 h6.5 l2 2 h12.5 v10.5 h-21 Z"/>',
    "pipeline": ('<rect x="2.5" y="9" width="5.5" height="6" rx="1"/>'
                 '<rect x="16" y="9" width="5.5" height="6" rx="1"/>'
                 '<path d="M8 12 h2.2 M13.8 12 h2.2"/><circle cx="12" cy="12" r="1.9"/>'),
    "bucket":   ('<path d="M4 6.5 l2 14 h12 l2 -14"/>'
                 '<ellipse cx="12" cy="6" rx="8" ry="2.4"/>'),
    "chip":     ('<rect x="6.5" y="6.5" width="11" height="11" rx="1.8"/>'
                 '<rect x="10" y="10" width="4" height="4"/>'
                 '<path d="M9.5 3.5 v3 M14.5 3.5 v3 M9.5 17.5 v3 M14.5 17.5 v3'
                 ' M3.5 9.5 h3 M3.5 14.5 h3 M17.5 9.5 h3 M17.5 14.5 h3"/>'),
    "monitor":  ('<rect x="3" y="4.5" width="18" height="12.5" rx="1.6"/>'
                 '<path d="M12 17 v3 M8.5 20.5 h7"/>'),
    "chart":    ('<path d="M4 3.5 v17 h16.5"/>'
                 '<polyline points="6.5,16.5 10.5,10.5 14,13.5 19.5,6" fill="none"/>'),
    "flask":    ('<path d="M9.5 3 v6.2 L4.6 19.2 a1.4 1.4 0 0 0 1.2 2 h12.4 '
                 'a1.4 1.4 0 0 0 1.2 -2 L14.5 9.2 V3"/><path d="M8 3 h8"/>'),
    "network":  ('<circle cx="5.5" cy="6.5" r="2"/><circle cx="18.5" cy="5.5" r="2"/>'
                 '<circle cx="12" cy="12" r="2.2"/><circle cx="5.5" cy="18" r="2"/>'
                 '<circle cx="18.5" cy="17.5" r="2"/>'
                 '<path d="M7.2 7.6 L10 10.6 M16.6 6.5 L13.9 10.5 M7.2 16.8 L10.2 13.6'
                 ' M16.7 16.4 L13.9 13.4"/>'),
    "search":   ('<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15 L20.5 20.5"/>'),
    "sparkle":  ('<path d="M12 2.5 L14 9.8 L21.5 12 L14 14.2 L12 21.5 L10 14.2 '
                 'L2.5 12 L10 9.8 Z"/>'),
    "terminal": ('<rect x="2.8" y="4.6" width="18.4" height="14.8" rx="2"/>'
                 '<path d="M6.6 10 l3 2.2 -3 2.2 M13 14.4 h4.4"/>'),
    "database": ('<ellipse cx="12" cy="6" rx="7" ry="2.6"/>'
                 '<path d="M5 6 v12 c0 1.4 3.1 2.6 7 2.6 s7 -1.2 7 -2.6 V6"/>'),
    "user":     ('<circle cx="12" cy="8" r="4"/>'
                 '<path d="M4 20.5 c0 -4.4 3.6 -7 8 -7 s8 2.6 8 7"/>'),
    "balancer": ('<circle cx="5" cy="12" r="2.2"/><circle cx="19" cy="5" r="2"/>'
                 '<circle cx="19" cy="12" r="2"/><circle cx="19" cy="19" r="2"/>'
                 '<path d="M7.2 12 H17 M7 11 L17 5.6 M7 13 L17 18.4"/>'),
    "box":      ('<path d="M12 2.8 L20.5 7.4 V16.6 L12 21.2 L3.5 16.6 V7.4 Z"/>'
                 '<path d="M3.5 7.4 L12 12 L20.5 7.4 M12 12 V21.2"/>'),
    "logs":     ('<path d="M6 2.8 h9 l4 4 v14.4 h-13 Z"/>'
                 '<path d="M9 10.5 h7 M9 14 h7 M9 17.5 h4.5"/>'),
}


def _icon_svg(name: str, cx: float, cy: float, size: float, colour: str = "#FFFFFF") -> str:
    """Place an icon centred on (cx, cy), scaled from its 24-unit authoring grid."""
    body = ICONS.get(name)
    if not body:
        return ""
    k = size / 24.0
    return (f'<g transform="translate({cx - size / 2:.1f},{cy - size / 2:.1f}) scale({k:.4f})" '
            f'fill="none" stroke="{colour}" stroke-width="1.7" stroke-linecap="round" '
            f'stroke-linejoin="round">{body}</g>')


# --------------------------------------------------------------------------
# SVG renderer
# --------------------------------------------------------------------------

def _svg_shape(n: Node) -> str:
    fill, stroke, _ = PALETTE[n.role]
    if n.shape == "tile":
        return (f'<rect x="{n.x}" y="{n.y}" width="{n.w}" height="{n.h}" rx="6" ry="6" '
                f'fill="{fill}"/>'
                + _icon_svg(n.icon, n.x + n.w / 2, n.y + n.h / 2, n.w * 0.56))
    if n.shape == "agent":
        bar_top, bar_bot = n.y + 16, n.y + n.h - 16
        bars = "".join(
            f'<path d="M {n.x + dx} {bar_top} V {bar_bot}" stroke="{stroke}" stroke-width="2.4"/>'
            for dx in (13, 20, n.w - 20, n.w - 13)
        )
        return (f'<rect x="{n.x}" y="{n.y}" width="{n.w}" height="{n.h}" rx="3" ry="3" '
                f'fill="{fill}" stroke="{stroke}" stroke-width="2.6"/>' + bars
                + _icon_svg(n.icon, n.x + n.w / 2, n.y + 32, 38, stroke))
    if n.shape == "round":
        return (f'<rect x="{n.x}" y="{n.y}" width="{n.w}" height="{n.h}" rx="16" ry="16" '
                f'fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
    if n.shape == "diamond":
        cx, cy = n.x + n.w / 2, n.y + n.h / 2
        pts = f"{cx},{n.y} {n.x + n.w},{cy} {cx},{n.y + n.h} {n.x},{cy}"
        return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>'
    if n.shape == "hex":
        c = min(18.0, n.w / 5)
        pts = (f"{n.x + c},{n.y} {n.x + n.w - c},{n.y} {n.x + n.w},{n.y + n.h / 2} "
               f"{n.x + n.w - c},{n.y + n.h} {n.x + c},{n.y + n.h} {n.x},{n.y + n.h / 2}")
        return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>'
    if n.shape == "cyl":
        ry = min(12.0, n.h / 6)
        d = (f"M {n.x} {n.y + ry} A {n.w / 2} {ry} 0 0 1 {n.x + n.w} {n.y + ry} "
             f"L {n.x + n.w} {n.y + n.h - ry} A {n.w / 2} {ry} 0 0 1 {n.x} {n.y + n.h - ry} Z")
        top = (f"M {n.x} {n.y + ry} A {n.w / 2} {ry} 0 0 0 {n.x + n.w} {n.y + ry}")
        return (f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>'
                f'<path d="{top}" fill="none" stroke="{stroke}" stroke-width="1.6"/>')
    return (f'<rect x="{n.x}" y="{n.y}" width="{n.w}" height="{n.h}" rx="5" ry="5" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')


def _svg_label(n: Node) -> str:
    _, _, text_col = PALETTE[n.role]
    if n.label_pos != "in":
        text_col = "#232F3E"
    line_h = n.font * 1.32
    total = line_h * len(n.lines)
    # A cylinder's top ellipse eats the first line's space, so drop the block.
    shift = min(12.0, n.h / 6) * 0.9 if n.shape == "cyl" else 0.0
    if n.shape == "agent":
        shift += 26                      # the icon occupies the top of the box
    y0 = n.y + n.h / 2 - total / 2 + n.font * 0.92 + shift
    left = n.align == "left"
    tx = n.x + 11 if left else n.x + n.w / 2
    anchor = "start" if left else "middle"
    if n.label_pos == "below":
        tx, anchor = n.x + n.w / 2, "middle"
        y0 = n.y + n.h + 16 + n.font * 0.92
    elif n.label_pos == "right":
        tx, anchor = n.x + n.w + 13, "start"
        y0 = n.y + n.h / 2 - total / 2 + n.font * 0.92
    out = []
    for i, raw in enumerate(n.lines):
        weight = "600" if (n.bold_all or (i == 0 and n.bold_first)) else "400"
        size = n.font if (n.bold_all or i == 0 or not n.bold_first) else n.font - 1.0
        out.append(
            f'<text x="{tx}" y="{y0 + i * line_h:.1f}" font-family="{FONT}" '
            f'font-size="{size:.1f}" font-weight="{weight}" fill="{text_col}" '
            f'text-anchor="{anchor}">{escape(raw)}</text>'
        )
    return "".join(out)


def wrap(text: str, chars: int) -> List[str]:
    """Wrap a paragraph to a character width, keeping explicit line breaks."""
    out: List[str] = []
    for para in text.split("\n"):
        out.extend(textwrap.wrap(para, chars) or [""])
    return out


def render_svg(fig: Figure) -> str:
    parts: List[str] = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{fig.width}" height="{fig.height}" '
        f'viewBox="0 0 {fig.width} {fig.height}" font-family="{FONT}">'
    )
    parts.append(
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        'markerHeight="7" orient="auto-start-reverse">'
        '<path d="M 0 0 L 10 5 L 0 10 z" fill="#37474F"/></marker>'
        '<marker id="arrowrev" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="7" '
        'markerHeight="7" orient="auto">'
        '<path d="M 10 0 L 0 5 L 10 10 z" fill="#37474F"/></marker></defs>'
    )
    parts.append(f'<rect width="{fig.width}" height="{fig.height}" fill="#FFFFFF"/>')

    # Title block
    parts.append(
        f'<text x="28" y="34" font-size="17" font-weight="700" fill="#1A2327">'
        f'{escape(fig.title)}</text>'
    )
    if fig.subtitle:
        parts.append(
            f'<text x="28" y="55" font-size="11.5" fill="#546E7A">{escape(fig.subtitle)}</text>'
        )

    # Groups (behind everything)
    gf, gs, gt = PALETTE["group"]
    for g in fig.groups:
        parts.append(
            f'<rect x="{g.x}" y="{g.y}" width="{g.w}" height="{g.h}" rx="8" ry="8" '
            f'fill="{gf}" stroke="{gs}" stroke-width="1.2" stroke-dasharray="6 4"/>'
        )
        parts.append(
            f'<text x="{g.x + 12}" y="{g.y + 19}" font-size="11" font-weight="600" '
            f'letter-spacing="0.6" fill="{gt}">{escape(g.title.upper())}</text>'
        )

    index = {n.id: n for n in fig.nodes}

    # Edges
    for e in fig.edges:
        pts = _route(_anchor(index[e.src], e.src_side),
                     _anchor(index[e.dst], e.dst_side), e.waypoints)
        d = " ".join(f"{'M' if i == 0 else 'L'} {x:.1f} {y:.1f}" for i, (x, y) in enumerate(pts))
        dash = ' stroke-dasharray="6 4"' if e.dashed else ""
        start = ' marker-start="url(#arrowrev)"' if e.bidir else ""
        parts.append(
            f'<path d="{d}" fill="none" stroke="#37474F" stroke-width="1.5"{dash} '
            f'marker-end="url(#arrow)"{start}/>'
        )
        if e.label:
            mx, my = _midpoint(pts)
            mx += e.label_dx
            my += e.label_dy
            w = len(e.label) * 5.6 + 10
            parts.append(
                f'<rect x="{mx - w / 2:.1f}" y="{my - 9:.1f}" width="{w:.1f}" height="15" '
                f'rx="3" ry="3" fill="#FFFFFF" fill-opacity="0.92"/>'
                f'<text x="{mx:.1f}" y="{my + 2:.1f}" font-size="9.8" fill="#37474F" '
                f'text-anchor="middle">{escape(e.label)}</text>'
            )

    # Nodes
    for n in fig.nodes:
        parts.append(_svg_shape(n))
        parts.append(_svg_label(n))

    # Free notes
    for x, y, text in fig.notes:
        for i, line in enumerate(text.split("\n")):
            parts.append(
                f'<text x="{x}" y="{y + i * 14}" font-size="10" fill="#607D8B">'
                f'{escape(line)}</text>'
            )

    parts.append("</svg>")
    return "\n".join(parts)


# --------------------------------------------------------------------------
# draw.io renderer
# --------------------------------------------------------------------------

_DRAWIO_SHAPE = {
    "tile": "rounded=1;arcSize=14;",
    "agent": "rounded=0;",
    "rect": "rounded=1;arcSize=8;",
    "round": "rounded=1;arcSize=40;",
    "hex": "shape=hexagon;perimeter=hexagonPerimeter2;",
    "cyl": "shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=12;",
    "diamond": "rhombus;",
}


def _drawio_label(n: Node) -> str:
    if not n.lines:
        return ""
    if n.bold_all:
        return escape("<b>" + "<br/>".join(escape(l) for l in n.lines) + "</b>",
                      {'"': "&quot;"})
    head = f"<b>{escape(n.lines[0])}</b>" if n.bold_first else escape(n.lines[0])
    rest = "".join(f"<br/><font style=\'font-size:{n.font - 1:.0f}px\'>{escape(l)}</font>"
                   for l in n.lines[1:])
    # The value attribute holds HTML, so the markup itself is escaped once more.
    return escape(head + rest, {'"': "&quot;"})


def render_drawio(fig: Figure) -> str:
    cells: List[str] = []
    cid = 2

    def nxt() -> str:
        nonlocal cid
        cid += 1
        return str(cid)

    cells.append(
        f'<mxCell id="title" value="{escape(fig.title)}" style="text;html=1;fontSize=17;'
        f'fontStyle=1;align=left;verticalAlign=middle;" vertex="1" parent="1">'
        f'<mxGeometry x="20" y="14" width="{fig.width - 40:.0f}" height="26" as="geometry"/></mxCell>'
    )
    if fig.subtitle:
        cells.append(
            f'<mxCell id="subtitle" value="{escape(fig.subtitle)}" style="text;html=1;fontSize=11;'
            f'fontColor=#546E7A;align=left;verticalAlign=middle;" vertex="1" parent="1">'
            f'<mxGeometry x="20" y="42" width="{fig.width - 40:.0f}" height="18" as="geometry"/></mxCell>'
        )

    gf, gs, gt = PALETTE["group"]
    for g in fig.groups:
        cells.append(
            f'<mxCell id="{escape(g.id)}" value="{escape(g.title.upper())}" '
            f'style="rounded=1;arcSize=6;fillColor={gf};strokeColor={gs};dashed=1;'
            f'verticalAlign=top;align=left;spacingLeft=10;spacingTop=4;fontSize=11;fontStyle=1;'
            f'fontColor={gt};container=0;" vertex="1" parent="1">'
            f'<mxGeometry x="{g.x}" y="{g.y}" width="{g.w}" height="{g.h}" as="geometry"/></mxCell>'
        )

    for n in fig.nodes:
        fill, stroke, text_col = PALETTE[n.role]
        align = "align=left;spacingLeft=8;" if n.align == "left" else "align=center;"
        width = "strokeWidth=2.6;" if n.shape == "agent" else "strokeWidth=1.6;"
        if n.shape == "tile":
            stroke, width = "none", "strokeWidth=1;"
        style = (
            f'{_DRAWIO_SHAPE[n.shape]}whiteSpace=wrap;html=1;fillColor={fill};'
            f'strokeColor={stroke};fontColor={text_col};fontSize={n.font:.0f};'
            f'verticalAlign=middle;{align}{width}'
        )
        if n.label_pos == "below":
            style += ("verticalLabelPosition=bottom;verticalAlign=top;"
                      "labelBackgroundColor=none;fontColor=#232F3E;")
        elif n.label_pos == "right":
            style += ("labelPosition=right;verticalLabelPosition=middle;align=left;"
                      "verticalAlign=middle;spacingLeft=10;fontColor=#232F3E;")
        cells.append(
            f'<mxCell id="{escape(n.id)}" value="{_drawio_label(n)}" style="{style}" '
            f'vertex="1" parent="1">'
            f'<mxGeometry x="{n.x}" y="{n.y}" width="{n.w}" height="{n.h}" as="geometry"/></mxCell>'
        )

    index = {n.id: n for n in fig.nodes}
    for e in fig.edges:
        s, t = index[e.src], index[e.dst]
        sx, sy, _ = _anchor(s, e.src_side)
        tx, ty, _ = _anchor(t, e.dst_side)
        style = (
            "edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;strokeColor=#37474F;strokeWidth=1.5;"
            "fontSize=10;fontColor=#37474F;labelBackgroundColor=#FFFFFF;endArrow=block;endFill=1;"
            f"exitX={(sx - s.x) / s.w:.3f};exitY={(sy - s.y) / s.h:.3f};exitDx=0;exitDy=0;"
            f"entryX={(tx - t.x) / t.w:.3f};entryY={(ty - t.y) / t.h:.3f};entryDx=0;entryDy=0;"
        )
        if e.dashed:
            style += "dashed=1;"
        if e.bidir:
            style += "startArrow=block;startFill=1;"
        pts_xml = ""
        if e.waypoints:
            inner = "".join(f'<mxPoint x="{x:.0f}" y="{y:.0f}"/>' for x, y in e.waypoints)
            pts_xml = f'<Array as="points">{inner}</Array>'
        cells.append(
            f'<mxCell id="{nxt()}" value="{escape(e.label)}" style="{style}" edge="1" '
            f'parent="1" source="{escape(e.src)}" target="{escape(e.dst)}">'
            f'<mxGeometry relative="1" as="geometry">{pts_xml}</mxGeometry></mxCell>'
        )

    for i, (x, y, text) in enumerate(fig.notes):
        html = escape(escape(text).replace("\n", "<br/>"), {'"': "&quot;"})
        cells.append(
            f'<mxCell id="note{i}" value="{html}" style="text;html=1;fontSize=10;'
            f'fontColor=#607D8B;align=left;verticalAlign=top;" vertex="1" parent="1">'
            f'<mxGeometry x="{x}" y="{y - 12}" width="420" height="60" as="geometry"/></mxCell>'
        )

    body = "\n        ".join(cells)
    return (
        f'<mxfile host="make_figures.py" type="device">\n'
        f'  <diagram name="{escape(fig.title)}">\n'
        f'    <mxGraphModel dx="1400" dy="900" grid="1" gridSize="10" guides="1" tooltips="1" '
        f'connect="1" arrows="1" fold="1" page="1" pageScale="1" '
        f'pageWidth="{fig.width:.0f}" pageHeight="{fig.height:.0f}" math="0" shadow="0">\n'
        f'      <root>\n'
        f'        <mxCell id="0"/>\n'
        f'        <mxCell id="1" parent="0"/>\n'
        f'        {body}\n'
        f'      </root>\n'
        f'    </mxGraphModel>\n'
        f'  </diagram>\n'
        f'</mxfile>\n'
    )


# ==========================================================================
# Figure 1 — deployed architecture
# ==========================================================================

def figure_1() -> Figure:
    f = Figure(
        key="fig1_system_architecture",
        title="Figure 1. Deployed architecture of the SIP analysis agent",
        subtitle="AWS account 096429910977, us-west-2 — one internal ALB, five ECS Fargate services, "
                 "three managed data stores",
        width=1180, height=880,
    )
    f.groups = [
        Group("g_edge", 40, 74, 1100, 96, "Ingress — geophysics.pnnl.gov"),
        Group("g_app", 40, 196, 1100, 130, "Presentation and orchestration (ECS Fargate, sip-cluster-dev)"),
        Group("g_mcp", 40, 356, 1100, 130, "Domain tool services (FastMCP over streamable HTTP)"),
        Group("g_data", 40, 516, 1100, 148, "Ingest, managed data and model services"),
        Group("g_obs", 40, 694, 1100, 110, "Observability and evidence trail"),
    ]
    f.nodes = [
        Node("user", 70, 100, 190, 54, ["Researcher (browser)", "PNNL network / VPN only"], "actor", "round"),
        Node("alb", 320, 96, 350, 62,
             ["Internal Application Load Balancer",
              "TLS (ACM) · HTTP 301 → HTTPS · SG scoped to",
              "PNNL prefix list pl-07fb11e7fcb865e8c"], "ingress"),
        Node("routes", 730, 96, 380, 62,
             ["Path-based routing",
              "/sip-frontend/*   /agent/*",
              "/sip-char/*   /sip-model/*   /sip-rag/*"], "ingress"),

        Node("frontend", 90, 226, 300, 76,
             ["Streamlit frontend", "sip-frontend-dev · :8501",
              "upload form + chat + figures"], "compute"),
        Node("agent", 520, 226, 380, 76,
             ["Agent backend (FastAPI + LangGraph)", "sip-agent-dev · :8200",
              "ReAct loop, recursion limit 150 steps"], "compute"),

        Node("char", 200, 386, 290, 76,
             ["Characterization MCP · :8100", "14 tools — QC, Cole-Cole family,",
              "features, series-level batch"], "tool"),
        Node("model", 520, 386, 290, 76,
             ["Modeling MCP · :8101", "PHREEQC speciation, OpenPNM,",
              "SIP mechanism attribution"], "tool"),
        Node("rag", 820, 386, 270, 76,
             ["Literature MCP · :8102", "keyword / neural / hybrid",
              "search over the corpus"], "tool"),

        Node("s3land", 70, 552, 190, 84,
             ["S3 landing zone", "geophysics-", "landing-zone", "immutable"], "storage", "cyl", 10.0),
        Node("etl", 285, 556, 190, 76,
             ["ETL ingest (Lambda)", "sip-etl-ingest-dev", "container image · DLQ"], "compute", "rect", 10.0),
        Node("s3proc", 500, 552, 190, 84,
             ["S3 processed zone", "geophysics-", "processed-zone", "Parquet · Athena"], "storage", "cyl", 10.0),
        Node("aoss", 715, 552, 180, 84,
             ["OpenSearch Serverless", "geophysics-corpus", "vector + BM25"], "storage", "cyl", 10.0),
        Node("bedrock", 915, 556, 215, 76,
             ["Amazon Bedrock", "Claude Sonnet 5.5 + embeddings",
              "AgentCore sandbox"], "external", "rect", 10.0),

        Node("evidence", 100, 720, 990, 62,
             ["Per-request evidence trail",
              "Langfuse traces (session = thread id)  ·  artifact and progress store  ·  "
              "human-review queue for flagged fits"], "external"),
    ]
    f.edges = [
        Edge("user", "e", "alb", "w", "HTTPS 443"),
        Edge("alb", "e", "routes", "w"),
        Edge("routes", "s:0.15", "frontend", "n:0.8", "chat UI"),
        Edge("routes", "s:0.55", "agent", "n:0.8", "/agent/query"),
        Edge("frontend", "e", "agent", "w", "Service Connect"),
        Edge("frontend", "s:0.12", "s3land", "n:0.3", "upload + sidecar"),
        Edge("s3land", "e", "etl", "w", "S3 event", label_dy=-30),
        Edge("etl", "e", "s3proc", "w", "Parquet", label_dy=-30),
        Edge("agent", "s:0.1", "char", "n:0.9"),
        Edge("agent", "s:0.5", "model", "n"),
        Edge("agent", "s:0.9", "rag", "n:0.2"),
        Edge("char", "s:0.5", "s3proc", "n:0.15", "read-only"),
        Edge("rag", "s:0.4", "aoss", "n:0.8"),
        Edge("agent", "e:0.85", "bedrock", "n:0.93", "model + sandbox",
             waypoints=[(1115, 291)]),
        Edge("agent", "s:0.05", "evidence", "w", "", dashed=True,
             waypoints=[(539, 340), (55, 340), (55, 751)]),
    ]
    f.notes = [(60, 826,
                "Solid arrows carry data or requests; dashed arrows carry provenance only.\n"
                "The ALB does not strip path prefixes, so each MCP service serves its own prefix "
                "(MCP_PATH) and its /health endpoint stays cluster-internal.")]
    return f


# ==========================================================================
# Figure 2 — ingest pipeline
# ==========================================================================

def figure_2() -> Figure:
    f = Figure(
        key="fig2_data_ingest",
        title="Figure 2. Ingest pipeline and provenance model",
        subtitle="Raw uploads are immutable; every derived record carries the provenance needed to "
                 "reconstruct it",
        width=1180, height=800,
    )
    f.groups = [
        Group("g1", 40, 76, 1100, 150, "Capture — user-confirmed metadata travels with the file"),
        Group("g2", 40, 252, 1100, 150, "Ingest — event-driven, idempotent on content"),
        Group("g3", 40, 428, 1100, 168, "Curated store — analysis-ready Parquet"),
        Group("g4", 40, 622, 1100, 108, "Consumers"),
    ]
    f.nodes = [
        Node("form", 70, 106, 250, 92,
             ["Upload form (Streamlit)", "column id · condition · replicate",
              "instrument · operator · comment", "cell constant k [cm]"], "actor"),
        Node("sidecar", 370, 106, 250, 92,
             ["Sidecar written first", "<file>.meta.json",
              "confirmed values override", "anything the parser infers"], "storage"),
        Node("raw", 670, 106, 250, 92,
             ["S3 landing zone", "uploads/<session>/<file>",
              "read-only to the pipeline —", "raw data is never rewritten"], "storage", "cyl"),
        Node("legend1", 950, 106, 170, 92,
             ["Provenance rule", "inferred_fields records",
              "every value derived from a", "filename rather than measured"], "note"),

        Node("event", 70, 282, 210, 92,
             ["S3 event notification", "prefix uploads/",
              "suffix .csv / .xlsx / .xls"], "ingress"),
        Node("lambda", 330, 282, 250, 92,
             ["Lambda sip-etl-ingest-dev", "container image · 2048 MB",
              "300 s timeout · 2 retries", "failures → SQS DLQ"], "compute"),
        Node("dedup", 630, 282, 230, 92,
             ["Idempotency", "full sha256 of the raw bytes,",
              "checked in every date partition;", "a repeat writes nothing"], "decision", "hex"),
        Node("parser", 910, 282, 210, 92,
             ["Parser registry", "PSIP sweep export",
              "digitized spectra · x-y series", "monitoring sheet"], "tool"),

        Node("runs", 80, 462, 300, 110,
             ["sip_runs/dt=YYYY-MM-DD/…parquet", "one row per uploaded file",
              "instrument, conditions, k, QC counters,", "exclusions, warnings, part_key"], "storage", "cyl"),
        Node("sweeps", 430, 462, 300, 110,
             ["data tables, one per kind", "sip_sweeps · sip_spectra",
              "digitized_series · monitoring", "dt=YYYY-MM-DD/part-<series>-<run_id>"], "storage", "cyl"),
        Node("glue", 790, 462, 300, 110,
             ["Glue database geophysics_sip", "partition projection —",
              "no crawler, queryable from Athena"], "external"),

        Node("chartool", 130, 650, 300, 62,
             ["Characterization MCP service", "reads the curated store only"], "tool"),
        Node("athena", 520, 650, 250, 62,
             ["Athena / ad-hoc SQL", "audit and bulk queries"], "external"),
        Node("agent2", 850, 650, 250, 62,
             ["Agent backend", "series discovery and listing"], "compute"),
    ]
    f.edges = [
        Edge("form", "e", "sidecar", "w"),
        Edge("sidecar", "e", "raw", "w", "then the file", label_dy=-48),
        Edge("raw", "s:0.2", "event", "n:0.6"),
        Edge("event", "e", "lambda", "w"),
        Edge("lambda", "e", "dedup", "w"),
        Edge("dedup", "e", "parser", "w", "new bytes", label_dy=-12),
        Edge("parser", "s:0.6", "runs", "n:0.75", "run row", label_dx=-120,
             waypoints=[(1036, 409), (305, 409)]),
        Edge("parser", "s:0.25", "sweeps", "n:0.85", "data", label_dx=40,
             waypoints=[(962.5, 421), (685, 421)]),
        Edge("runs", "e", "sweeps", "w", "part_key", label_dy=-56),
        Edge("sweeps", "e", "glue", "w"),
        Edge("runs", "s:0.4", "chartool", "n:0.5"),
        Edge("sweeps", "s:0.4", "athena", "n:0.3", "", dashed=True),
        Edge("glue", "s:0.6", "agent2", "n:0.5", "", dashed=True),
    ]
    f.notes = [(60, 762,
                "A malformed filename must not create a new series: series is resolved from the "
                "sidecar's column_id + condition first, and only falls back to the filename stem.\n"
                "The same bytes are ingested once, whatever date or notes a later upload carries; the "
                "upload form checks the same hash first and offers the existing dataset.")]
    return f


# ==========================================================================
# Figure 3 — agent reasoning loop
# ==========================================================================

def figure_3() -> Figure:
    f = Figure(
        key="fig3_agent_loop",
        title="Figure 3. Agent orchestration — one question, one bounded tool-calling loop",
        subtitle="LangGraph state graph over a ReAct agent; every numerical claim in the answer "
                 "originates in a tool result",
        width=1180, height=780,
    )
    f.groups = [
        Group("g_in", 40, 76, 400, 190, "Request"),
        Group("g_loop", 470, 76, 670, 470, "Bounded reasoning loop"),
        Group("g_tools", 40, 300, 400, 246, "Callable capability set"),
        Group("g_out", 40, 574, 1100, 132, "Response and evidence trail"),
    ]
    f.nodes = [
        Node("q", 70, 106, 340, 62,
             ["POST /agent/query", "question · thread_id · expertise level"], "actor"),
        Node("state", 70, 190, 340, 62,
             ["LangGraph state", "messages · expertise · tool metadata"], "compute"),

        Node("prompt", 510, 106, 590, 76,
             ["System prompt — role, tool contract, guardrails",
              "cell-constant convention · series-level tool preference ·",
              "artifact handling · scientific guardrails · response format"], "compute"),
        Node("llm", 600, 216, 410, 74,
             ["Reasoning model", "Claude Sonnet 5.5 on Amazon Bedrock",
              "history trimmed to recent human turns"], "external"),
        Node("decide", 620, 328, 370, 76,
             ["Tool call needed?", "recursion limit 150 steps"], "decision", "hex"),
        Node("observe", 600, 440, 410, 76,
             ["Observation", "tool result summarised into the transcript;",
              "truncation signals trigger artifact inspection"], "compute"),

        Node("t_char", 70, 330, 340, 56,
             ["Characterization tools", "QC · fitting · features · series batch"], "tool"),
        Node("t_model", 70, 398, 340, 56,
             ["Modeling tools", "PHREEQC · OpenPNM · mechanism"], "tool"),
        Node("t_rag", 70, 466, 340, 30, ["Literature search (keyword / neural / hybrid)"], "tool"),
        Node("t_sbx", 70, 506, 340, 30, ["Sandbox — analysis and visualization engines"], "tool"),

        Node("answer", 90, 610, 320, 76,
             ["Final message to the user", "tool calls hidden; every figure and",
              "number traced to a tool result"], "actor"),
        Node("figs", 450, 610, 300, 76,
             ["Figures", "rendered in the sandbox,",
              "captioned with run or series"], "compute"),
        Node("trace", 790, 610, 300, 76,
             ["Langfuse trace + review items", "per-request spans, tags,",
              "flagged fits surfaced to the user"], "external"),
    ]
    f.edges = [
        Edge("q", "s", "state", "n"),
        Edge("state", "e", "llm", "w", "invoke"),
        Edge("prompt", "s:0.35", "llm", "n:0.35"),
        Edge("llm", "s", "decide", "n"),
        Edge("decide", "w", "t_char", "e:0.4", "call"),
        Edge("t_char", "e:0.8", "observe", "w:0.2", "", dashed=True,
             waypoints=[(490, 375), (490, 455)]),
        Edge("t_model", "e", "observe", "w:0.4", "", dashed=True,
             waypoints=[(512, 426), (512, 470)]),
        Edge("t_rag", "e", "observe", "w:0.6", "", dashed=True,
             waypoints=[(534, 481), (534, 486)]),
        Edge("t_sbx", "e", "observe", "w:0.8", "", dashed=True,
             waypoints=[(556, 521), (556, 501)]),
        Edge("observe", "e", "llm", "e", "next step",
             waypoints=[(1062, 478), (1062, 253)]),
        Edge("decide", "w:0.85", "answer", "n:0.5", "no",
             waypoints=[(452, 393), (452, 592), (250, 592)]),
        Edge("answer", "e", "figs", "w"),
        Edge("figs", "e", "trace", "w"),
    ]
    f.notes = [(60, 742,
                "The step budget is deliberate: a single multi-run question spends 40–50 steps, and the "
                "library default of 50 discarded completed work.\n"
                "Series-level tools (qc_series, fit_series, features_series) exist so that a time series "
                "is one call rather than one call per run.")]
    return f


# ==========================================================================
# Figure 4 — scientific workflow
# ==========================================================================

def figure_4() -> Figure:
    f = Figure(
        key="fig4_scientific_workflow",
        title="Figure 4. Analysis workflow from measured impedance to a guarded interpretation",
        subtitle="Quality control gates model fitting; mechanistic attribution is separated from "
                 "observation and reported with its confounders",
        width=1180, height=840,
    )
    f.groups = [
        Group("g_obs", 40, 76, 1100, 200, "Observation — measured quantities"),
        Group("g_fit", 40, 306, 1100, 156, "Empirical description — fitted parameters"),
        Group("g_mech", 40, 492, 1100, 156, "Mechanistic modelling — independent, forward"),
        Group("g_int", 40, 678, 1100, 100, "Interpretation — explicitly labelled as such"),
    ]
    f.nodes = [
        Node("spec", 70, 108, 250, 84,
             ["Measured spectrum", "f, |Z|, phase ψ per loop",
              "cell constant k [cm] from upload"], "storage"),
        Node("cond", 360, 108, 250, 84,
             ["Conductivity conversion", "ρ = k·R,  σ = 1/ρ",
              "σ′ = |σ|cos φ, σ″ = |σ|sin φ,  φ = −ψ"], "compute"),
        Node("kk", 650, 108, 250, 84,
             ["Kramers–Kronig check", "RC-ladder basis fit;",
              "valid window + outlier flags"], "compute"),
        Node("gate", 940, 108, 180, 84,
             ["Pass?", "> 90 % of decades", "and no outliers"], "decision", "hex"),
        Node("excl", 650, 210, 470, 50,
             ["Excluded band recorded as a QC flag — never dropped silently"], "note"),

        Node("cc", 80, 340, 250, 90,
             ["Cole–Cole family fit", "standard · Pelton · Havriliak–Negami",
              "order selected by BIC"], "compute"),
        Node("pelton", 370, 340, 300, 90,
             ["Pelton parameterisation",
              "Z(ω) = Z_dc[1 − Σ mᵢ(1 − 1/(1+(jωτᵢ)^cᵢ))]",
              "ρ₀ = Z_dc·k reported only when k is known"], "compute"),
        Node("feat", 710, 340, 200, 90,
             ["Spectral features", "σ″ peak, peak frequency,",
              "phase peak, normalised χ"], "compute"),
        Node("unc", 950, 340, 170, 90,
             ["Uncertainty", "Jacobian standard",
              "errors; bound-proximity", "review items"], "decision"),

        Node("phreeqc", 80, 526, 280, 90,
             ["PHREEQC speciation", "pH, pe, ionic strength,",
              "saturation indices; equilibrium",
              "precipitation simulation"], "tool"),
        Node("pnm", 400, 526, 280, 90,
             ["Pore-network model (OpenPNM)", "porosity, specific surface,",
              "pore/throat size distribution"], "tool"),
        Node("edl", 720, 526, 400, 90,
             ["Forward SIP estimate (EDL physics)",
              "τ = r²/(2 D_eff),   m = Σs /(σ_f r/3 + Σs)",
              "Dukhin number Du = Σs /(σ_f r)"], "tool"),

        Node("attr", 90, 700, 480, 60,
             ["Mechanism attribution over five candidates",
              "fluid-σ · surface polarisation · pore geometry · redox mineral · artifact"], "compute"),
        Node("guard", 610, 700, 500, 60,
             ["Guarded reporting",
              "no mineral ID from SIP alone · SI ≠ precipitation · σ_fluid as confounder · "
              "absent ≠ negative"], "actor"),
    ]
    f.edges = [
        Edge("spec", "e", "cond", "w"),
        Edge("cond", "e", "kk", "w"),
        Edge("kk", "e", "gate", "w"),
        Edge("gate", "s:0.5", "cc", "n:0.5", "trimmed window"),
        Edge("cc", "e", "pelton", "w"),
        Edge("pelton", "e", "feat", "w"),
        Edge("feat", "e", "unc", "w"),
        Edge("cc", "w:0.9", "attr", "n:0.05", "τ, m, c",
             waypoints=[(58, 421), (58, 688), (114, 688)]),
        Edge("feat", "s:0.5", "edl", "n:0.15", "σ″ peak", dashed=True),
        Edge("phreeqc", "e", "pnm", "w"),
        Edge("pnm", "e", "edl", "w"),
        Edge("edl", "s:0.4", "attr", "n:0.8"),
        Edge("phreeqc", "s:0.8", "attr", "n:0.32", "SI, pe, I"),
        Edge("attr", "e", "guard", "w"),
        Edge("unc", "e", "guard", "e", "intervals", waypoints=[(1155, 385), (1155, 730)]),
    ]
    f.notes = [(60, 812,
                "A parameter resting exactly on an optimizer bound (c, α, β or m at 1.000, "
                "resistance at 0) is admissible but not a measurement — it is raised as a review item.")]
    return f


# ==========================================================================
# Figure 5 — the geochemist's view
# ==========================================================================

def figure_5() -> Figure:
    """Four questions a geochemist actually asks, and what the system returns.

    Laid out as a matrix rather than a flow: the fourth column is as much of the
    deliverable as the third, and putting it on the page keeps it from being
    read as a caveat appended after the result.
    """
    cols = [
        # x,    w,   wrap width, heading
        (60, 250, 42, "The question at the bench"),
        (326, 296, 51, "Evidence the system assembles"),
        (638, 268, 46, "What comes back"),
        (922, 218, 37, "What it will not say"),
    ]
    rows = [
        (
            "Is iron sulfide forming in column 11?",
            "PHREEQC speciation → SI for mackinawite, "
            "pyrite, siderite, plus pH, pe and ionic strength.\n"
            "σ″ peak and chargeability trends from "
            "fit_series over the whole time series.\n"
            "Pore-network Σs and Dukhin number.\n"
            "Corpus search for comparable systems.",

            "Five candidate mechanisms, each scored with "
            "its confidence and the diagnostic numbers "
            "behind it — not a single verdict.\n"
            "SI values with the mineral set that was "
            "actually included in the run.\n"
            "Literature cited by author and year.",

            "That a mineral has been identified.\n"
            "SI > 0 is thermodynamic favourability: "
            "pyrite is routinely supersaturated and "
            "kinetically inhibited over a column "
            "experiment.\n"
            "XRD or SEM is named as the missing step.",
        ),
        (
            "Is the σ″ rise mineralogy, or just ionic strength?",
            "σ″/σ′ ratio at the current time point.\n"
            "Fluid conductivity at both time points, and "
            "the relative change between them.\n"
            "Ionic strength and speciation from PHREEQC.\n"
            "Du = Σs /(σ_f r) from the pore network.",

            "Fluid conductivity scored explicitly as one "
            "of the five candidates, with the numbers "
            "that decided for or against it.\n"
            "Du > 0.1 reported when the response is "
            "surface-polarisation dominated.",

            "That the solid phase changed, while a "
            "fluid-conductivity change alone could "
            "account for the observation.\n"
            "The confounder is scored, not mentioned "
            "in passing.",
        ),
        (
            "Can I trust the low-frequency end of this spectrum?",
            "Linear Kramers–Kronig check per run: an "
            "RC-ladder basis fit, the self-consistent "
            "frequency window, outlier indices and "
            "residual magnitudes.\n"
            "Bound-proximity check on every fitted "
            "parameter.",

            "The KK-valid band, and the excluded band "
            "named in the answer and recorded as a QC "
            "flag on the run.\n"
            "A refusal to fit — with the point count — "
            "when too few valid points survive to "
            "support the model order.",

            "That a fit over a trimmed spectrum covers "
            "the measured range.\n"
            "Nothing is dropped silently: an exclusion "
            "is a recorded flag, never an invisible "
            "edit.",
        ),
        (
            "How did the column evolve over three weeks?",
            "qc_series, fit_series and features_series "
            "across every run of the series, run "
            "concurrently — one question, one call.\n"
            "Geochemical monitoring series joined on "
            "time.",

            "m, τ, c and σ″-peak per run with 1σ from "
            "the Jacobian, or an explicit \"no "
            "uncertainty estimate available\".\n"
            "n_failed and the run ids that failed.\n"
            "Plots drawn from the stored fitted arrays, "
            "not redrawn from the parameters.",

            "That a parameter resting on an optimizer "
            "bound is strong polarization — it is "
            "raised as a review item.\n"
            "That the surviving runs are the whole "
            "series.",
        ),
    ]

    # Row height follows the tallest cell, so no row carries dead space.
    wrapped = [
        [wrap(question, cols[0][2])] + [wrap(t, cols[c][2]) for c, t in enumerate(rest, start=1)]
        for question, *rest in rows
    ]
    row_h = [max(len(w[0]) * 15.4, max(len(c) for c in w[1:]) * 13.2) + 32
             for w in wrapped]
    row_y, cursor = [], 136.0
    for h in row_h:
        row_y.append(cursor)
        cursor += h + 16
    grid_bottom = cursor - 16

    f = Figure(
        key="fig5_geochemist_view",
        title="Figure 5. What the system does for a geochemist",
        subtitle="Four questions from a column experiment — the evidence assembled for each, what "
                 "is returned, and what is deliberately withheld",
        width=1180, height=grid_bottom + 152,
    )
    f.groups = [Group("g_q", 40, 78, 1120, grid_bottom - 62, "")]

    roles = ["actor", "tool", "compute", "decision"]
    for (x, w, _, heading), role in zip(cols, roles):
        f.nodes.append(Node(f"h_{x}", x, 96, w, 30, [heading], role, "rect", 11.0))

    for r, cells in enumerate(wrapped):
        y, h = row_y[r], row_h[r]
        f.nodes.append(Node(f"q{r}", cols[0][0], y, cols[0][1], h,
                            cells[0], "actor", "rect", 11.5, False, "left", bold_all=True))
        for c in (1, 2, 3):
            x, w, _, _ = cols[c]
            f.nodes.append(Node(f"c{r}{c}", x, y, w, h,
                                cells[c], roles[c], "rect", 10.0, False, "left"))
        f.edges.append(Edge(f"q{r}", "e", f"c{r}1", "w"))
        f.edges.append(Edge(f"c{r}1", "e", f"c{r}2", "w"))
        f.edges.append(Edge(f"c{r}2", "e", f"c{r}3", "w"))

    f.nodes.append(Node("keep", 60, grid_bottom + 18, 1080, 68,
                        ["What you keep once the session is over",
                         "Provenance — every run traceable to its raw bytes (sha256), the cell "
                         "constant that was used, and which fields were inferred from a filename "
                         "rather than confirmed.",
                         "Reproducibility — the Langfuse trace records every tool call behind the "
                         "answer.   Locality — data, model and traces stay inside the PNNL account."],
                        "external", "rect", 10.5, True))
    f.notes = [(60, grid_bottom + 114,
                "Columns three and four are one deliverable. A result whose limits are stated "
                "separately, or later, is read as a result without limits.")]
    return f


# ==========================================================================
# Figure 6 — presentation view, AWS-icon style
# ==========================================================================

def figure_6() -> Figure:
    """Slide-format restatement of Figure 1, in the AWS-icon visual language.

    Same system, presentation typography: a data row along the top, the agent in
    the middle, the tool services stacked to its right, and each service's
    backing resource as a coloured tile. Note that the icons are drawn only in
    the SVG/PNG; the .drawio keeps the layout, colour coding and text, and
    leaves the tiles as plain coloured squares for the editor to swap for
    shapes from draw.io's own AWS library.
    """
    f = Figure(
        key="fig6_presentation_architecture",
        title="Figure 6. Requests flow from the Streamlit frontend through the geophysics agent",
        subtitle="Each MCP tool service is backed by its own data source or solver; uploads reach "
                 "the agent only after the ETL pipeline has curated them",
        width=1300, height=890,
    )

    T = 76  # tile edge
    f.nodes = [
        # --- data row ---------------------------------------------------
        Node("landing", 330, 96, T, T, ["Uploaded files", "(S3 landing zone)"],
             "aws_storage", "tile", 11.5, True, "center", False, "folder", "below"),
        Node("etl", 560, 96, T, T, ["ETL Pipeline", "(Lambda)"],
             "aws_compute", "tile", 11.5, True, "center", False, "pipeline", "below"),
        Node("store", 790, 96, T, T, ["Data Storage", "Parquet · Athena"],
             "aws_storage", "tile", 11.5, True, "center", False, "bucket", "right"),

        # --- agent plane ------------------------------------------------
        Node("frontend", 60, 520, 210, 120,
             ["Streamlit Frontend", "upload · chat · figures"],
             "agent_box", "agent", 12.5, True, "center", False, "monitor"),
        Node("agent", 340, 505, 250, 150,
             ["Geophysics Agent", "LangGraph ReAct loop", "Claude Sonnet 5.5"],
             "agent_box", "agent", 13.0, True, "center", False, "chip"),

        Node("char", 660, 285, 250, 118,
             ["Characterization", "QC · fitting · features"],
             "agent_box", "agent", 12.5, True, "center", False, "chip"),
        Node("model", 660, 455, 250, 118,
             ["Modeling", "geochemistry · pore scale"],
             "agent_box", "agent", 12.5, True, "center", False, "chip"),
        Node("lit", 660, 625, 250, 118,
             ["Literature", "corpus retrieval"],
             "agent_box", "agent", 12.5, True, "center", False, "chip"),

        # --- backing resources -----------------------------------------
        Node("fit", 1010, 306, T, T, ["Cole-Cole &", "Kramers-Kronig"],
             "aws_ml", "tile", 11.5, True, "center", False, "chart", "right"),
        Node("phreeqc", 1010, 430, T, T, ["PHREEQC", "speciation"],
             "aws_db", "tile", 11.5, True, "center", False, "flask", "right"),
        Node("pnm", 1010, 540, T, T, ["OpenPNM", "pore network"],
             "aws_ml", "tile", 11.5, True, "center", False, "network", "right"),
        Node("corpus", 1010, 646, T, T, ["Corpus Search", "OpenSearch"],
             "aws_analytics", "tile", 11.5, True, "center", False, "search", "right"),

        # --- model plane ------------------------------------------------
        Node("bedrock", 339, 720, T, T, ["Amazon Bedrock", "Claude Sonnet 5.5"],
             "aws_ml", "tile", 11.5, True, "center", False, "sparkle", "below"),
        Node("sandbox", 514, 720, T, T, ["Code Sandbox", "AgentCore"],
             "aws_compute", "tile", 11.5, True, "center", False, "terminal", "below"),
    ]

    f.edges = [
        Edge("frontend", "n", "landing", "w", "", waypoints=[(165, 134)]),
        Edge("landing", "e", "etl", "w"),
        Edge("etl", "e", "store", "w"),
        Edge("store", "s", "char", "n:0.67", "", bidir=True),

        Edge("frontend", "e", "agent", "w", "", bidir=True),
        Edge("agent", "e:0.25", "char", "w", "", bidir=True),
        Edge("agent", "e:0.55", "model", "w", "", bidir=True),
        Edge("agent", "e:0.85", "lit", "w", "", bidir=True),

        Edge("char", "e", "fit", "w", "", bidir=True),
        Edge("model", "e:0.3", "phreeqc", "w", "", bidir=True),
        Edge("model", "e:0.7", "pnm", "w", "", bidir=True),
        Edge("lit", "e", "corpus", "w", "", bidir=True),

        Edge("agent", "s:0.15", "bedrock", "n", "", bidir=True),
        Edge("agent", "s:0.85", "sandbox", "n", "", bidir=True),
    ]
    f.notes = [(60, 862,
                "Colour follows the AWS service categories: green storage, orange compute, "
                "purple analytics, teal machine learning, magenta database.")]
    return f


# ==========================================================================
# Figures 7-9 — one capability sheet per MCP tool service
# ==========================================================================

def _capability_figure(
    key: str,
    title: str,
    subtitle: str,
    reads: Sequence[str],
    groups: Sequence[Tuple[Sequence[str], Sequence[str]]],
    band: Sequence[str],
    reads_heading: str = "Reads",
) -> Figure:
    """Shared skeleton for the three tool-service sheets.

    Left: what the service reads. Middle: its tools, grouped by what they do.
    Right: the typed result each group returns. Bottom: the constraints that
    hold for every tool in the service. `groups` pairs the tool-group lines with
    the return-object lines, so the two columns cannot drift out of step.
    """
    x_read, w_read = 56, 232
    x_tool, w_tool = 336, 452
    x_ret, w_ret = 838, 302
    top, gap = 116.0, 14.0

    tool_lines = [g[0] for g in groups]
    ret_lines = [g[1] for g in groups]
    heights = [max(len(a), len(b)) * 15.4 + 30 for a, b in groups]

    ys, cursor = [], top
    for h in heights:
        ys.append(cursor)
        cursor += h + gap
    bottom = cursor - gap
    band_y = bottom + 34

    f = Figure(key=key, title=title, subtitle=subtitle,
               width=1196, height=band_y + 32 + len(band) * 15.4 + 40)

    read_h = bottom - top
    f.nodes.append(Node("reads", x_read, top, w_read, read_h,
                        [reads_heading, *reads], "storage", "rect", 11.5, True, "left"))

    for i, (tl, rl) in enumerate(zip(tool_lines, ret_lines)):
        f.nodes.append(Node(f"g{i}", x_tool, ys[i], w_tool, heights[i],
                            list(tl), "tool", "rect", 11.5, True, "left"))
        f.nodes.append(Node(f"r{i}", x_ret, ys[i], w_ret, heights[i],
                            list(rl), "compute", "rect", 11.0, True, "left"))
        frac = (ys[i] + heights[i] / 2 - top) / read_h
        f.edges.append(Edge("reads", f"e:{frac:.3f}", f"g{i}", "w"))
        f.edges.append(Edge(f"g{i}", "e", f"r{i}", "w"))

    f.nodes.append(Node("band", x_read, band_y, 1140 - x_read + 56,
                        24 + len(band) * 15.4, list(band), "actor", "rect", 11.0, True, "left"))
    return f


def figure_7() -> Figure:
    return _capability_figure(
        key="fig7_characterization_capability",
        title="Figure 7. Characterization MCP service — 14 tools",
        subtitle="Dataset discovery, quality control, relaxation-model fitting and spectral "
                 "features, over the curated store only",
        reads=[
            "Curated store",
            "s3://geophysics-processed-zone",
            "",
            "Addressed by series and run_id.",
            "",
            "Cell constant k comes from the",
            "run's upload metadata. Without it,",
            "σ′, σ″ and ρ₀ are not computed —",
            "and every result says so.",
        ],
        groups=[
            (["Discovery — 4 tools",
              "list_datasets  ·  list_runs",
              "get_run_metadata  ·  get_monitoring_series"],
             ["Listings",
              "series, runs, frequency coverage,",
              "QC counters, recorded exclusions"]),

            (["Raw export — 1 tool",
              "export_sip_spectrum"],
             ["SipSpectrumExport",
              "freq, impedance, phase, σ′ and σ″ arrays"]),

            (["Quality control — 1 tool",
              "run_kk_check  —  linear Kramers-Kronig test"],
             ["KkCheckResult",
              "valid window, outliers, residuals, passed"]),

            (["Model fitting — 4 tools",
              "Cole-Cole  ·  Pelton  ·  Havriliak-Negami",
              "auto_select — model order chosen by BIC"],
             ["ColeColeResult  ·  PeltonColeColeResult",
              "m, τ and c with ±1σ, fit metrics,",
              "bound flags, frequency exclusion"]),

            (["Spectral features — 1 tool",
              "extract_sip_features  —  model-free quantities"],
             ["SipFeatures",
              "σ″ peak and its frequency, phase peak,",
              "normalised chargeability"]),

            (["Series level — 3 tools",
              "qc_series  ·  fit_series  ·  features_series",
              "A whole time series in one call, run concurrently"],
             ["One entry per run",
              "plus n_failed and failed_run_ids"]),
        ],
        band=[
            "Nothing is dropped quietly",
            "A KK trim is returned as a FrequencyExclusion; a parameter resting on an optimizer "
            "bound is returned as a BoundFlag; a fit that cannot support standard errors says so.",
        ],
    )


def figure_8() -> Figure:
    return _capability_figure(
        key="fig8_modeling_capability",
        title="Figure 8. Modeling MCP service — 7 tools",
        subtitle="A forward prediction built independently of the measurement: aqueous "
                 "geochemistry, pore-scale geometry, and the coupling between them",
        reads_heading="Takes as arguments",
        reads=[
            "No stored data — every tool is a",
            "pure function of what it is given.",
            "",
            "Solution chemistry, pH, pe",
            "Mineral set and policy",
            "Pore size and porosity",
            "Observed τ, m and σ″ peak",
        ],
        groups=[
            (["Aqueous geochemistry — 2 tools",
              "run_phreeqc_speciation",
              "simulate_equilibrium_precipitation"],
             ["PhreeqcSpeciationResult",
              "pH, pe, ionic strength;",
              "SI per mineral, supersaturated list,",
              "amounts precipitated"]),

            (["Pore-scale geometry — 2 tools",
              "build_pore_network  (OpenPNM)",
              "estimate_sip_parameters  (EDL physics)"],
             ["PoreNetworkStats · SipParameterEstimate",
              "porosity, specific surface, pore radii;",
              "predicted τ and m, Dukhin number"]),

            (["Precipitation effect — 1 tool",
              "simulate_mineral_precipitation_effect",
              "A pore-wall coating model"],
             ["PrecipitationPoreEffect",
              "porosity and surface-area change,",
              "τ shift in decades, Δm"]),

            (["Coupling and attribution — 2 tools",
              "couple_phreeqc_to_sip  —  forward model",
              "interpret_sip_mechanism  —  five candidates"],
             ["SipMechanismInterpretation",
              "dominant and secondary mechanisms,",
              "score and evidence for each,",
              "confidence, limitations"]),
        ],
        band=[
            "The physics, and what it rests on",
            "τ = r²/(2 D_eff)   ·   m = Σs /(σ_f r/3 + Σs)   ·   Du = Σs /(σ_f r), surface-polarisation dominated above ≈ 0.1",
            "Σs is an empirical correlation for sandy media, so attribution inherits its scatter. "
            "A saturation index is a model result, never evidence of precipitation.",
        ],
    )


def figure_9() -> Figure:
    return _capability_figure(
        key="fig9_literature_capability",
        title="Figure 9. Literature MCP service — 3 tools",
        subtitle="Retrieval over the geophysics corpus, returning citable chunks rather than prose",
        reads=[
            "OpenSearch Serverless",
            "collection geophysics-corpus",
            "",
            "Text, figure and table chunks,",
            "embedded server-side.",
            "",
            "Filters shared by all three tools:",
            "chunk_type, year range, size",
        ],
        groups=[
            (["search_keyword  —  BM25",
              "Content, title, authors, keywords.",
              "Exact terms and author lookups."],
             ["list[Citation]",
              "chunk_id  ·  content  ·  score",
              "Citations are validated on chunk ids,",
              "not on titles."]),

            (["search_neural  —  semantic",
              "Titan Text Embed v2, 1024-d cosine.",
              "Conceptual questions."],
             ["ChunkMetadata",
              "title, authors, doi, journal,",
              "year, page, chunk_type"]),

            (["search_hybrid  —  recommended default",
              "0.3 keyword + 0.7 neural, min-max normalised.",
              "Precision with semantic recall."],
             ["Figure and table chunks",
              "captions and asset URLs, so a",
              "retrieved figure can be shown"]),
        ],
        band=[
            "How retrieval is used downstream",
            "Claims cite author and year, resting on the chunk_id that produced them. Retrieval "
            "quality is unmeasured in this deployment — see §7.3.",
        ],
    )


# ==========================================================================
# Figure 10 — AWS deployment, AWS-icon style
# ==========================================================================

def figure_10() -> Figure:
    """Where each piece runs, from infra-cdk/stacks/* and infra-cdk/config.py.

    Same visual language as Figure 6. Figure 6 shows how a request flows;
    this one shows the deployment: the private VPC, the internal load balancer,
    the five Fargate services joined by Service Connect, the ingest path, and
    the managed AWS services each container calls.
    """
    f = Figure(
        key="fig10_aws_deployment",
        title="Figure 10. The assistant runs as five containers in a private AWS VPC",
        subtitle="Reachable only from the PNNL network; uploads pass the ETL Lambda before any "
                 "tool can read them; every model call and sandbox run stays inside the account",
        width=1460, height=975,
    )
    T = 76
    f.groups = [
        Group("pnnl", 28, 365, 180, 200, "PNNL network"),
        Group("aws", 236, 70, 1196, 860, "AWS account · VPC, private subnets"),
        Group("ecs", 436, 288, 590, 430, "ECS Fargate cluster"),
    ]
    f.nodes = [
        # --- user and entry --------------------------------------------
        Node("user", 80, 420, T, T, ["Researcher", "web browser"],
             "aws_int", "tile", 11.5, True, "center", False, "user", "below"),
        Node("alb", 300, 420, T, T, ["Internal ALB", "HTTPS", "geophysics.pnnl.gov"],
             "aws_analytics", "tile", 11.5, True, "center", False, "balancer", "below"),

        # --- ingest row ------------------------------------------------
        Node("landing", 474, 104, T, T, ["S3 landing zone", "raw uploads, kept"],
             "aws_storage", "tile", 11.5, True, "center", False, "folder", "below"),
        Node("etl", 680, 104, T, T, ["ETL (Lambda)", "validate · dedupe by sha256",
                                     "failures → SQS queue"],
             "aws_compute", "tile", 11.5, True, "center", False, "pipeline", "below"),
        Node("processed", 885, 104, T, T, ["S3 processed zone", "Parquet + provenance"],
             "aws_storage", "tile", 11.5, True, "center", False, "bucket", "below"),
        Node("athena", 1090, 104, T, T, ["Glue · Athena", "SQL over the Parquet"],
             "aws_analytics", "tile", 11.5, True, "center", False, "database", "below"),

        # --- the five services -----------------------------------------
        Node("frontend", 460, 320, 260, 118, ["sip-frontend", "Streamlit · upload · chat"],
             "agent_box", "agent", 12.5, True, "center", False, "monitor"),
        Node("agent", 460, 520, 260, 150,
             ["sip-agent", "LangGraph ReAct loop", "plans · calls tools · explains"],
             "agent_box", "agent", 12.5, True, "center", False, "chip"),
        Node("char", 770, 320, 230, 104, ["sip-char-tool", "18 tools"],
             "agent_box", "agent", 12.0, True, "center", False, "chart"),
        Node("model", 770, 450, 230, 104, ["sip-model-tool", "24 tools · PHREEQC · OpenPNM"],
             "agent_box", "agent", 12.0, True, "center", False, "flask"),
        Node("rag", 770, 580, 230, 104, ["sip-rag-tool", "3 tools · kept warm"],
             "agent_box", "agent", 12.0, True, "center", False, "search"),

        # --- managed services ------------------------------------------
        Node("aoss", 1100, 594, T, T, ["OpenSearch Serverless", "1,652 documents",
                                       "Titan embeddings"],
             "aws_analytics", "tile", 11.5, True, "center", False, "search", "right"),
        Node("bedrock", 474, 770, T, T, ["Amazon Bedrock", "Claude Sonnet 5.5"],
             "aws_ml", "tile", 11.5, True, "center", False, "sparkle", "below"),
        Node("sandbox", 630, 770, T, T, ["AgentCore", "code sandbox"],
             "aws_compute", "tile", 11.5, True, "center", False, "terminal", "below"),
        Node("ecr", 885, 770, T, T, ["Amazon ECR", "container images"],
             "aws_compute", "tile", 11.5, True, "center", False, "box", "below"),
        Node("logs", 1090, 770, T, T, ["CloudWatch Logs", "every service"],
             "aws_int", "tile", 11.5, True, "center", False, "logs", "below"),
    ]
    f.edges = [
        Edge("user", "e", "alb", "w", "", bidir=True),
        Edge("alb", "e", "frontend", "w", "/sip-frontend", bidir=True, label_dy=-4),
        # Into the tiles from the side: their labels sit below them.
        Edge("frontend", "n:0.92", "landing", "w", "upload",
             waypoints=[(699.2, 262), (452, 262), (452, 142)]),
        Edge("landing", "e", "etl", "w"),
        Edge("etl", "e", "processed", "w"),
        Edge("processed", "e", "athena", "w", "", bidir=True),
        Edge("processed", "e:0.85", "char", "n:0.66", "read",
             waypoints=[(1050, 168.6), (1050, 300), (921.8, 300)]),
        Edge("frontend", "s", "agent", "n", "", bidir=True),
        Edge("agent", "e:0.2", "char", "w", "", bidir=True),
        Edge("agent", "e:0.5", "model", "w", "", bidir=True),
        Edge("agent", "e:0.8", "rag", "w", "", bidir=True),
        Edge("rag", "e", "aoss", "w", "", bidir=True),
        Edge("agent", "s:0.2", "bedrock", "n", "", bidir=True),
        Edge("agent", "s:0.8", "sandbox", "n", "", bidir=True),
    ]
    f.notes = [(40, 955,
                "Services reach each other by name over ECS Service Connect; the agent calls "
                "the three tool services over MCP. Images come from ECR, and logs from every "
                "service and the Lambda go to CloudWatch.")]
    return f


# --------------------------------------------------------------------------

FIGURES = [figure_1, figure_2, figure_3, figure_4, figure_5, figure_6,
           figure_7, figure_8, figure_9, figure_10]


def main(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for builder in FIGURES:
        fig = builder()
        svg_path = out_dir / f"{fig.key}.svg"
        dio_path = out_dir / f"{fig.key}.drawio"
        svg_path.write_text(render_svg(fig), encoding="utf-8")
        dio_path.write_text(render_drawio(fig), encoding="utf-8")
        print(f"wrote {svg_path.name} and {dio_path.name}")


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
    main(target)
