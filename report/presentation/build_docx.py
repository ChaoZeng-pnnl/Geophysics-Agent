#!/usr/bin/env python3
"""Build the Word version of the report from REPORT_DRAFT.md.

Layout: cover page; contents (a Word TOC field, filled when Word opens the file);
running header and "Page X of Y" footer; numbered sections, each major one on a new
page; figures with captions below, tables with captions above; banded tables with a
repeated header row; the assistant's verbatim responses in shaded boxes and the user's
queries as marked lines; centred, numbered equations; a references list with hanging
indents.

Markdown handled: headings, paragraphs with **bold**, *italic*, `code`, x^b superscripts,
bullet and numbered lists (two levels; numbering restarts per list), pipe tables, block
quotes (including tables and lists inside them), images, equation lines written
`$$ expression $$ (n)`. Image paths are relative to this folder.

    python3 build_docx.py            # writes SIP_Assistant_Report.docx
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image

HERE = Path(__file__).resolve().parent
SRC = HERE / "REPORT_DRAFT.md"
OUT = HERE / "SIP_Assistant_Report.docx"

REPORT_DATE = "12 November 2026"
AUTHOR = "Chao Zeng"
ORG = "Pacific Northwest National Laboratory"
SHORT_TITLE = "AI assistant for SIP column interpretation"

BODY_FONT = "Cambria"
HEAD_FONT = "Calibri"
MONO = "Consolas"
TEXT_W_IN = 6.5
FIG_W_IN = 6.2

NAVY = RGBColor(0x1F, 0x3A, 0x5F)
NAVY_HEX = "1F3A5F"
ACCENT_HEX = "C2571A"
GREY = RGBColor(0x59, 0x5F, 0x69)
QUOTE_INK = RGBColor(0x26, 0x2B, 0x33)
BAND_HEX = "F2F5F9"
QUOTE_FILL = "F3F5F8"
QUOTE_EDGE = "8EA9C8"
RULE_HEX = "A6B4C8"

PAGE_BREAK_BEFORE = {"Summary", "References", "Appendices"}


# =========================================================================== xml helpers
def _el(tag: str, **attrs) -> OxmlElement:
    el = OxmlElement(tag)
    for k, v in attrs.items():
        el.set(qn(k.replace("_", ":", 1)), str(v))
    return el


def _set_fonts(rpr, font: str) -> None:
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = _el("w:rFonts")
        rpr.insert(0, fonts)
    for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        fonts.set(qn(a), font)
    for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if fonts.get(qn(a)) is not None:
            del fonts.attrib[qn(a)]


def _field(par, code: str, placeholder: str = "", size=None, color=None) -> None:
    def run_with(el):
        r = par.add_run()
        if size:
            r.font.size = Pt(size)
        if color is not None:
            r.font.color.rgb = color
        r._r.append(el)
        return r
    run_with(_el("w:fldChar", w_fldCharType="begin"))
    instr = _el("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {code} "
    run_with(instr)
    run_with(_el("w:fldChar", w_fldCharType="separate"))
    r = par.add_run(placeholder)
    if size:
        r.font.size = Pt(size)
    if color is not None:
        r.font.color.rgb = color
    run_with(_el("w:fldChar", w_fldCharType="end"))


def _shade_cell(cell, fill: str) -> None:
    tcpr = cell._tc.get_or_add_tcPr()
    for old in tcpr.findall(qn("w:shd")):
        tcpr.remove(old)
    tcpr.append(_el("w:shd", w_val="clear", w_color="auto", w_fill=fill))


def _par_border(par, side: str, color: str, size: int = 6, space: int = 1) -> None:
    ppr = par._p.get_or_add_pPr()
    bdr = ppr.find(qn("w:pBdr"))
    if bdr is None:
        bdr = _el("w:pBdr")
        ppr.append(bdr)
    bdr.append(_el(f"w:{side}", w_val="single", w_sz=size, w_space=space, w_color=color))


def _par_shade(par, fill: str) -> None:
    par._p.get_or_add_pPr().append(_el("w:shd", w_val="clear", w_color="auto", w_fill=fill))


def _cell_margins(table, top=50, bottom=50, left=90, right=90) -> None:
    tblpr = table._tbl.tblPr
    mar = _el("w:tblCellMar")
    for side, v in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        mar.append(_el(f"w:{side}", w_w=v, w_type="dxa"))
    tblpr.append(mar)


def _table_borders(table) -> None:
    tblpr = table._tbl.tblPr
    for old in tblpr.findall(qn("w:tblBorders")):
        tblpr.remove(old)
    b = _el("w:tblBorders")
    for side, val, sz, color in (("top", "single", 10, NAVY_HEX), ("left", "nil", 0, "auto"),
                                 ("bottom", "single", 10, NAVY_HEX), ("right", "nil", 0, "auto"),
                                 ("insideH", "single", 4, "C9D2DE"), ("insideV", "nil", 0, "auto")):
        b.append(_el(f"w:{side}", w_val=val, w_sz=sz, w_space=0, w_color=color))
    tblpr.append(b)


def _repeat_header(row) -> None:
    trpr = row._tr.get_or_add_trPr()
    trpr.append(_el("w:tblHeader"))


def _cant_split(row) -> None:
    row._tr.get_or_add_trPr().append(_el("w:cantSplit"))


# =========================================================================== numbering
class Numbering:
    """Restart numbered lists: each list gets its own w:num over the List Number abstract."""

    def __init__(self, doc: Document):
        self.part = doc.part.numbering_part.element
        style = doc.styles["List Number"]
        num_pr = style.element.pPr.find(qn("w:numPr"))
        self.base_num = int(num_pr.find(qn("w:numId")).get(qn("w:val")))
        abstract = None
        for num in self.part.findall(qn("w:num")):
            if int(num.get(qn("w:numId"))) == self.base_num:
                abstract = num.find(qn("w:abstractNumId")).get(qn("w:val"))
        self.abstract = abstract
        self.next_id = max(int(n.get(qn("w:numId"))) for n in self.part.findall(qn("w:num"))) + 1

    def new_list(self) -> int:
        num_id = self.next_id
        self.next_id += 1
        num = _el("w:num", w_numId=num_id)
        num.append(_el("w:abstractNumId", w_val=self.abstract))
        for lvl in (0, 1):
            ov = _el("w:lvlOverride", w_ilvl=lvl)
            ov.append(_el("w:startOverride", w_val=1))
            num.append(ov)
        self.part.append(num)
        return num_id

    @staticmethod
    def apply(par, num_id: int, level: int) -> None:
        ppr = par._p.get_or_add_pPr()
        np_ = _el("w:numPr")
        np_.append(_el("w:ilvl", w_val=level))
        np_.append(_el("w:numId", w_val=num_id))
        ppr.insert(0, np_)


# =========================================================================== styles
def setup_styles(doc: Document) -> None:
    st = doc.styles

    normal = st["Normal"]
    normal.font.name, normal.font.size = BODY_FONT, Pt(10.5)
    _set_fonts(normal.element.get_or_add_rPr(), BODY_FONT)
    pf = normal.paragraph_format
    pf.space_before, pf.space_after, pf.line_spacing = Pt(0), Pt(6), 1.15
    pf.widow_control = True

    spec = {  # name: (size, before, after, color, bold, italic)
        "Title": (28, 0, 4, NAVY, True, False),
        "Subtitle": (15, 0, 18, GREY, False, False),
        "Heading 1": (17, 0, 10, NAVY, True, False),
        "Heading 2": (13, 16, 5, NAVY, True, False),
        "Heading 3": (11, 12, 3, NAVY, True, False),
        "Heading 4": (10.5, 10, 2, GREY, True, True),
    }
    for name, (size, before, after, color, bold, italic) in spec.items():
        s = st[name]
        s.font.name, s.font.size, s.font.bold, s.font.italic = HEAD_FONT, Pt(size), bold, italic
        s.font.color.rgb = color
        _set_fonts(s.element.get_or_add_rPr(), HEAD_FONT)
        p = s.paragraph_format
        p.space_before, p.space_after = Pt(before), Pt(after)
        p.keep_with_next, p.line_spacing = True, 1.0
    # a rule under each chapter heading
    h1 = st["Heading 1"].element.get_or_add_pPr()
    bdr = _el("w:pBdr")
    bdr.append(_el("w:bottom", w_val="single", w_sz=8, w_space=4, w_color=RULE_HEX))
    h1.append(bdr)

    for name in ("List Bullet", "List Bullet 2", "List Number", "List Number 2"):
        s = st[name]
        s.font.name = BODY_FONT
        s.paragraph_format.space_after = Pt(3)
        s.paragraph_format.line_spacing = 1.15

    cap = st["Caption"]
    cap.font.name, cap.font.size, cap.font.bold, cap.font.italic = BODY_FONT, Pt(9.5), False, False
    cap.font.color.rgb = QUOTE_INK
    _set_fonts(cap.element.get_or_add_rPr(), BODY_FONT)
    cap.paragraph_format.space_before, cap.paragraph_format.space_after = Pt(4), Pt(10)
    cap.paragraph_format.line_spacing = 1.05

    for lvl, indent in ((1, 0.0), (2, 0.25), (3, 0.5)):
        s = st[f"TOC {lvl}"] if f"TOC {lvl}" in [x.name for x in st] else None
        if s is None:
            from docx.enum.style import WD_STYLE_TYPE
            s = st.add_style(f"TOC {lvl}", WD_STYLE_TYPE.PARAGRAPH)
            s.base_style = st["Normal"]
        s.font.name, s.font.size = HEAD_FONT, Pt(11 if lvl == 1 else 10)
        s.font.bold = lvl == 1
        _set_fonts(s.element.get_or_add_rPr(), HEAD_FONT)
        s.paragraph_format.left_indent = Inches(indent)
        s.paragraph_format.space_before = Pt(6 if lvl == 1 else 0)
        s.paragraph_format.space_after = Pt(2)


def setup_sections(doc: Document) -> None:
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Inches(1))
    sec.top_margin, sec.bottom_margin = Inches(1), Inches(0.9)
    sec.header_distance, sec.footer_distance = Inches(0.45), Inches(0.45)
    sec.different_first_page_header_footer = True     # clean cover page

    hp = sec.header.paragraphs[0]
    hp.paragraph_format.tab_stops.add_tab_stop(Inches(TEXT_W_IN), WD_TAB_ALIGNMENT.RIGHT)
    r = hp.add_run(SHORT_TITLE)
    r.font.name, r.font.size, r.font.color.rgb = HEAD_FONT, Pt(8.5), GREY
    r = hp.add_run("\t" + REPORT_DATE)
    r.font.name, r.font.size, r.font.color.rgb = HEAD_FONT, Pt(8.5), GREY
    _par_border(hp, "bottom", RULE_HEX, size=4, space=4)

    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for text, code in (("Page ", "PAGE"), (" of ", "NUMPAGES")):
        r = fp.add_run(text)
        r.font.name, r.font.size, r.font.color.rgb = HEAD_FONT, Pt(8.5), GREY
        _field(fp, code, "1", size=8.5, color=GREY)

    # ask Word to refresh the TOC and page counts on open
    settings = doc.settings.element
    settings.append(_el("w:updateFields", w_val="true"))


# =========================================================================== inline
INLINE = re.compile(
    r"(\*\*\*.+?\*\*\*|\*\*.+?\*\*|`[^`]+`|\*[^*\s][^*]*?\*|\[[^\]]+\]\([^)]+\)"
    r"|(?<=[A-Za-zσΣ)])\^(?:[0-9]+(?:\.[0-9]+)?|[a-zA-Z]))")


def add_inline(par, text: str, italic=False, bold=False, size=None, color=None, font=None) -> None:
    text = text.replace("\\_", "_").replace("\\*", "*")
    for part in INLINE.split(text):
        if not part:
            continue
        b, i, mono, sup = bold, italic, False, False
        if part.startswith("***") and part.endswith("***") and len(part) > 6:
            part, b, i = part[3:-3], True, True
        elif part.startswith("**") and part.endswith("**") and len(part) > 4:
            inner = part[2:-2]
            if INLINE.search(inner):
                add_inline(par, inner, italic=italic, bold=True, size=size, color=color, font=font)
                continue
            part, b = inner, True
        elif part.startswith("`") and part.endswith("`"):
            part, mono = part[1:-1], True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            inner = part[1:-1]
            if INLINE.search(inner):
                add_inline(par, inner, italic=not italic, bold=bold, size=size, color=color, font=font)
                continue
            part, i = inner, not italic
        elif part.startswith("[") and "](" in part:
            part = part[1:part.index("](")]
        elif part.startswith("^") and len(part) > 1:
            part, sup = part[1:], True
        run = par.add_run(part)
        run.bold, run.italic = b or None, i or None
        if sup:
            run.font.superscript = True
        if mono:
            run.font.name = MONO
            _set_fonts(run._r.get_or_add_rPr(), MONO)
            run.font.size = Pt((size or 10.5) - 1.5)
            run.font.color.rgb = RGBColor(0x2B, 0x3A, 0x55)
        else:
            if size:
                run.font.size = Pt(size)
            if font:
                run.font.name = font
                _set_fonts(run._r.get_or_add_rPr(), font)
        if color is not None and not mono:
            run.font.color.rgb = color


# =========================================================================== blocks
def split_row(line: str):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", line)]


def is_sep(line: str) -> bool:
    return bool(re.match(r"^\s*\|?\s*:?-{3,}", line)) and set(line.replace("|", "").strip()) <= set("-: ")


def add_table(doc, rows, quoted=False) -> None:
    header, body = rows[0], rows[1:]
    ncol = len(header)
    t = doc.add_table(rows=1 + len(body), cols=ncol)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    _table_borders(t)
    _cell_margins(t)
    # widths by content length (square-root weighting keeps short columns readable)
    lens = []
    for c in range(ncol):
        longest = max(len(re.sub(r"[*`]", "", r[c])) if c < len(r) else 0 for r in rows)
        lens.append(max(8.0, min(float(longest), 90.0)) ** 0.75)
    width = TEXT_W_IN - (0.5 if quoted else 0)
    widths = [Inches(width * n / sum(lens)) for n in lens]
    size = 8.5 if quoted else 9
    for ri, r in enumerate([header] + body):
        row = t.rows[ri]
        _cant_split(row)
        if ri == 0:
            _repeat_header(row)
        for ci in range(ncol):
            cell = t.cell(ri, ci)
            cell.width = widths[ci]
            par = cell.paragraphs[0]
            pf = par.paragraph_format
            pf.space_before, pf.space_after, pf.line_spacing = Pt(1), Pt(1), 1.0
            txt = r[ci] if ci < len(r) else ""
            if ri == 0:
                _shade_cell(cell, NAVY_HEX)
                add_inline(par, txt.replace("**", ""), bold=True, size=size,
                           color=RGBColor(0xFF, 0xFF, 0xFF), font=HEAD_FONT)
            else:
                if ri % 2 == 0:
                    _shade_cell(cell, BAND_HEX)
                add_inline(par, txt, size=size, font=HEAD_FONT)
    if quoted:
        tblpr = t._tbl.tblPr
        tblpr.append(_el("w:tblInd", w_w=int(0.35 * 1440), w_type="dxa"))
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(4)
    spacer.paragraph_format.line_spacing = 0.8


def add_image(doc, path: str) -> None:
    p = HERE / path
    if not p.exists():
        raise FileNotFoundError(f"image not found: {p}")
    with Image.open(p) as im:
        w, h = im.size
    width = FIG_W_IN
    if h / w > 1.0:                                   # tall images: cap height at ~7.5 in
        width = min(FIG_W_IN, 7.5 * w / h)
    par = doc.add_paragraph()
    par.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pf = par.paragraph_format
    pf.keep_with_next, pf.space_before, pf.space_after = True, Pt(8), Pt(2)
    par.add_run().add_picture(str(p), width=Inches(width))


def add_caption(doc, text: str, kind: str):
    """'**Figure 3.** rest' -> Caption paragraph with a coloured bold label."""
    m = re.match(r"^\*\*((?:Figure|Table) (?:[A-Z]\.?)?\d+[a-z]?\.)\*\*\s*(.*)$", text)
    if not m:  # e.g. '**Table 2. AWS resources** (from ...)'
        m2 = re.match(r"^\*\*((?:Figure|Table) (?:[A-Z]\.?)?\d+\.)\s*(.+?)\*\*\s*(.*)$", text)
        label, rest = (m2.group(1), f"**{m2.group(2)}** {m2.group(3)}".strip()) if m2 else ("", text)
    else:
        label, rest = m.group(1), m.group(2)
    par = doc.add_paragraph(style="Caption")
    if kind == "table":
        par.paragraph_format.keep_with_next = True
        par.paragraph_format.space_before = Pt(10)
        par.paragraph_format.space_after = Pt(4)
    if label:
        r = par.add_run(label + " ")
        r.bold = True
        r.font.color.rgb = NAVY
        r.font.name = HEAD_FONT
        _set_fonts(r._r.get_or_add_rPr(), HEAD_FONT)
    add_inline(par, rest)
    return par


def add_caption_item(doc, text: str, level: int) -> None:
    par = doc.add_paragraph(style="Caption")
    pf = par.paragraph_format
    pf.left_indent = Inches(0.25 + 0.25 * level)
    pf.first_line_indent = Inches(-0.15)
    pf.space_before, pf.space_after = Pt(0), Pt(2)
    par.add_run("•  ")
    add_inline(par, text)


def add_equation(doc, expr: str, number: str) -> None:
    par = doc.add_paragraph()
    pf = par.paragraph_format
    pf.space_before, pf.space_after = Pt(6), Pt(8)
    pf.tab_stops.add_tab_stop(Inches(TEXT_W_IN / 2), WD_TAB_ALIGNMENT.CENTER)
    pf.tab_stops.add_tab_stop(Inches(TEXT_W_IN), WD_TAB_ALIGNMENT.RIGHT)
    par.add_run("\t")
    # superscripts written as ^x or ^(...)
    for piece in re.split(r"(\^\([^)]*\)|\^[A-Za-z0-9.]+)", expr.strip()):
        if not piece:
            continue
        if piece.startswith("^"):
            r = par.add_run(piece[1:].strip("()"))
            r.font.superscript = True
        else:
            r = par.add_run(piece)
        r.font.name, r.font.size, r.italic = "Cambria Math", Pt(11.5), True
        _set_fonts(r._r.get_or_add_rPr(), "Cambria Math")
    r = par.add_run("\t" + number)
    r.font.size = Pt(10.5)


def add_query(doc, text: str) -> None:
    """A user's question: a marked, indented italic line."""
    par = doc.add_paragraph()
    pf = par.paragraph_format
    pf.left_indent, pf.right_indent = Inches(0.35), Inches(0.35)
    pf.space_before, pf.space_after, pf.keep_with_next = Pt(6), Pt(6), True
    _par_border(par, "left", ACCENT_HEX, size=18, space=8)
    r = par.add_run("User query   ")
    r.bold, r.font.size, r.font.name = True, Pt(8.5), HEAD_FONT
    r.font.color.rgb = RGBColor(0xC2, 0x57, 0x1A)
    _set_fonts(r._r.get_or_add_rPr(), HEAD_FONT)
    add_inline(par, text, italic=True, color=QUOTE_INK)


def add_note(doc, text: str) -> None:
    """Small grey annotation, e.g. the list of tools an answer called."""
    par = doc.add_paragraph()
    pf = par.paragraph_format
    pf.left_indent, pf.space_after = Inches(0.35), Pt(10)
    add_inline(par, text, size=8.5, color=GREY)


def add_quote(doc, block, label: str | None = "Assistant response") -> None:
    """Verbatim assistant output: a shaded box with a blue left edge."""
    paras = []
    j = 0
    first = True

    def box(par, indent_extra=0.0, hanging=0.0):
        pf = par.paragraph_format
        pf.left_indent = Inches(0.35 + indent_extra)
        pf.right_indent = Inches(0.1)
        if hanging:
            pf.first_line_indent = Inches(-hanging)
        pf.space_before, pf.space_after, pf.line_spacing = Pt(0), Pt(0), 1.1
        _par_shade(par, QUOTE_FILL)
        _par_border(par, "left", QUOTE_EDGE, size=18, space=8)
        _par_border(par, "right", QUOTE_FILL, size=4, space=6)
        paras.append(par)

    if label:
        par = doc.add_paragraph()
        box(par)
        par.paragraph_format.space_before = Pt(4)
        par.paragraph_format.keep_with_next = True
        r = par.add_run(label.upper())
        r.bold, r.font.size, r.font.name = True, Pt(7.5), HEAD_FONT
        r.font.color.rgb = NAVY
        _set_fonts(r._r.get_or_add_rPr(), HEAD_FONT)
        first = False

    while j < len(block):
        ln = block[j].strip()
        if not ln:
            # a blank line inside a quote: a little air, still inside the box
            if paras and j + 1 < len(block):
                paras[-1].paragraph_format.space_after = Pt(5)
            j += 1
            continue
        if ln.startswith("|"):
            rows = []
            while j < len(block) and block[j].strip().startswith("|"):
                if not is_sep(block[j]):
                    rows.append(split_row(block[j]))
                j += 1
            add_table(doc, rows, quoted=True)
            continue
        m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", block[j])
        text = m.group(3) if m else ln
        bullet = bool(m) and not m.group(2)[0].isdigit()
        lead = "•\t" if bullet else (m.group(2) + "\t" if m else "")
        indent = (len(m.group(1)) // 2) if m else 0
        j += 1
        while j < len(block) and block[j].strip() and not block[j].strip().startswith("|") \
                and not re.match(r"^\s*([-*]|\d+\.)\s+", block[j]):
            text += " " + block[j].strip()
            j += 1
        par = doc.add_paragraph()
        if lead:
            box(par, indent_extra=0.2 + 0.22 * indent, hanging=0.18)
            par.paragraph_format.tab_stops.add_tab_stop(Inches(0.35 + 0.2 + 0.22 * indent))
            r = par.add_run(lead)
            r.font.size = Pt(9.5)
            r.font.color.rgb = QUOTE_INK
        else:
            box(par)
        if first:
            par.paragraph_format.space_before = Pt(4)
            first = False
        add_inline(par, text, size=9.5, color=QUOTE_INK, font=HEAD_FONT)
    if paras:
        paras[-1].paragraph_format.space_after = Pt(10)
        for p in paras[:-1]:
            p.paragraph_format.keep_with_next = True if len(paras) < 12 else None


# =========================================================================== front matter
def add_cover(doc, title: str) -> None:
    main, _, sub = title.partition(":")
    for _ in range(5):
        doc.add_paragraph()
    p = doc.add_paragraph()
    r = p.add_run("TECHNICAL REPORT")
    r.bold, r.font.size, r.font.name = True, Pt(10), HEAD_FONT
    r.font.color.rgb = RGBColor(0xC2, 0x57, 0x1A)
    p.paragraph_format.space_after = Pt(10)
    _par_border(p, "top", ACCENT_HEX, size=24, space=8)
    t = doc.add_paragraph(style="Title")
    t.add_run(main.strip())
    if sub.strip():
        s = doc.add_paragraph(style="Subtitle")
        s.add_run(sub.strip()[0].upper() + sub.strip()[1:])
    for _ in range(8):
        doc.add_paragraph()
    for text, size, bold, color in ((AUTHOR, 12, True, NAVY), (ORG, 11, False, GREY),
                                    (REPORT_DATE, 11, False, GREY)):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(text)
        r.bold, r.font.size, r.font.name, r.font.color.rgb = bold, Pt(size), HEAD_FONT, color
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(36)
    _par_border(p, "top", RULE_HEX, size=4, space=6)
    r = p.add_run("Every number in this report comes from a deterministic tool output or the "
                  "input data, never from the language model. Appendix A6 maps each to its source.")
    r.italic, r.font.size, r.font.color.rgb = True, Pt(9), GREY
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def add_contents(doc, conventions: list[str]) -> None:
    h = doc.add_paragraph(style="Heading 1")
    h.add_run("Contents")
    # keep "Contents" itself out of the TOC: it is styled as a heading but not outlined
    h._p.get_or_add_pPr().append(_el("w:outlineLvl", w_val=9))
    p = doc.add_paragraph()
    _field(p, 'TOC \\o "1-2" \\h \\z \\u',
           "Open in Word and choose Yes to update fields, or right-click here and choose "
           "Update Field, to fill in the contents.", size=10, color=GREY)
    if conventions:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(24)
        r = p.add_run("How to read this report")
        r.bold, r.font.name, r.font.size, r.font.color.rgb = True, HEAD_FONT, Pt(11), NAVY
        for text in conventions:
            par = doc.add_paragraph()
            par.paragraph_format.left_indent = Inches(0.15)
            _par_border(par, "left", QUOTE_EDGE, size=12, space=8)
            add_inline(par, text, size=9.5, color=QUOTE_INK)
        demo = doc.add_paragraph()
        demo.paragraph_format.left_indent = Inches(0.15)
        _par_border(demo, "left", QUOTE_EDGE, size=12, space=8)
        add_inline(demo, "Queries appear as marked italic lines; the assistant's verbatim "
                         "responses appear in shaded boxes labelled *Assistant response*.",
                   size=9.5, color=QUOTE_INK)


# =========================================================================== converter
def _next_nonblank(lines, i) -> str:
    while i < len(lines) and not lines[i].strip():
        i += 1
    return lines[i].strip() if i < len(lines) else ""


def convert(md: str) -> Document:
    doc = Document()
    setup_styles(doc)
    setup_sections(doc)
    numbering = Numbering(doc)
    lines = md.splitlines()

    # ---- front matter: title, the italic date line and the conventions quote
    i = 0
    title, conventions = "", []
    while i < len(lines) and not lines[i].startswith("## "):
        s = lines[i].strip()
        if s.startswith("# "):
            title = s[2:]
        elif s.startswith("*") and s.endswith("*") and not s.startswith("**"):
            conventions.append(re.sub(r"^\*Technical report, [^.]*\.\s*", "", s[1:-1]))
        elif s.startswith(">"):
            conventions.append(re.sub(r"^>\s?", "", s))
        i += 1
    add_cover(doc, title)
    add_contents(doc, [c for c in conventions if c])

    section = ""
    list_ids: dict[int, int] = {}
    prev_kind = None          # 'caption' while a figure caption may still be continuing
    first_body_heading = True

    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if not s:
            if prev_kind != "caption":
                list_ids.clear()
            prev_kind = None if prev_kind != "caption" else "caption_gap"
            i += 1
            continue
        if prev_kind == "caption_gap":
            prev_kind = None
        m = re.match(r"^(#{2,4})\s+(.*)$", s)
        if m:
            level = len(m.group(1)) - 1
            text = m.group(2).replace("`", "")
            if level == 1:
                section = text
                h = doc.add_paragraph(style="Heading 1")
                if first_body_heading or text in PAGE_BREAK_BEFORE or re.match(r"^\d+\.", text):
                    h.paragraph_format.page_break_before = True
                first_body_heading = False
            else:
                h = doc.add_paragraph(style=f"Heading {level}")
            h.add_run(text)
            list_ids.clear()
            prev_kind = None
            i += 1
            continue
        if re.match(r"^-{3,}$", s):
            i += 1
            continue
        m = re.match(r"^\$\$(.+)\$\$\s*(\(\d+\))?\s*$", s)
        if m:
            add_equation(doc, m.group(1), m.group(2) or "")
            i += 1
            continue
        m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)", s)
        if m:
            add_image(doc, m.group(2))
            i += 1
            continue
        if s.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                if not is_sep(lines[i]):
                    rows.append(split_row(lines[i]))
                i += 1
            add_table(doc, rows)
            prev_kind = None
            continue
        if s.startswith(">"):
            block = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                block.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            add_quote(doc, block)
            prev_kind = None
            continue
        m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", line)
        if m:
            indent = len(m.group(1).expandtabs(2))
            level = 1 if indent >= 2 else 0
            numbered = m.group(2)[0].isdigit()
            text = m.group(3)
            i += 1
            while i < len(lines) and lines[i].startswith("  ") and lines[i].strip() \
                    and not re.match(r"^\s*([-*]|\d+\.)\s+", lines[i]) and not lines[i].strip().startswith("|"):
                text += " " + lines[i].strip()
                i += 1
            if prev_kind == "caption":                   # bullets that belong to a caption
                add_caption_item(doc, text, level)
                continue
            if section == "References":
                par = doc.add_paragraph()
                pf = par.paragraph_format
                pf.left_indent, pf.first_line_indent = Inches(0.35), Inches(-0.35)
                pf.space_after = Pt(4)
                add_inline(par, text, size=9.5)
                continue
            if numbered:
                par = doc.add_paragraph(style="List Number" + (" 2" if level else ""))
                if level not in list_ids:
                    list_ids[level] = numbering.new_list()
                Numbering.apply(par, list_ids[level], level)
                list_ids.pop(level + 1, None)
            else:
                par = doc.add_paragraph(style="List Bullet" + (" 2" if level else ""))
            add_inline(par, text)
            continue
        # paragraph: gather until blank line or block start
        text = s
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
                r"^\s*(#|\||>|!\[|[-*]\s|\d+\.\s|-{3,}$|\$\$)", lines[i]):
            text += " " + lines[i].strip()
            i += 1
        list_ids.clear()
        if text.startswith("**Figure "):
            add_caption(doc, text, "figure")
            prev_kind = "caption"
        elif text.startswith("**Table "):
            add_caption(doc, text, "table")
            prev_kind = None
        elif re.match(r"^\*[^*].*\*$", text) and text.startswith("*Tools called"):
            add_note(doc, text[1:-1])
            prev_kind = None
        elif re.match(r"^\*[^*].*\*$", text) and section.startswith(("8.", "9.")) \
                and _next_nonblank(lines, i).startswith(">"):
            add_query(doc, text[1:-1])
            prev_kind = None
        elif re.match(r"^\*[^*].*\*$", text) and not INLINE.sub("", text[1:-1]).count("*"):
            par = doc.add_paragraph()
            add_inline(par, text[1:-1], italic=True, size=9.5, color=GREY)
            prev_kind = None
        else:
            par = doc.add_paragraph()
            add_inline(par, text)
            prev_kind = None
    return doc


# =========================================================================== schema order
# Word rejects property elements out of schema order; the helpers above append freely,
# so every property container is re-sorted into the ECMA-376 sequence before saving.
_ORDER = {
    "pPr": "pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr "
           "suppressLineNumbers pBdr shd tabs suppressAutoHyphens kinsoku wordWrap "
           "overflowPunct topLinePunct autoSpaceDE autoSpaceDN bidi adjustRightInd snapToGrid "
           "spacing ind contextualSpacing mirrorIndents suppressOverlap jc textDirection "
           "textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange",
    "rPr": "rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss "
           "imprint noProof snapToGrid vanish webHidden color spacing w kern position sz szCs "
           "highlight u effect bdr shd fitText vertAlign rtl cs em lang eastAsianLayout "
           "specVanish oMath",
    "tblPr": "tblStyle tblpPr tblOverlap bidiVisual tblStyleRowBandSize tblStyleColBandSize "
             "tblW jc tblCellSpacing tblInd tblBorders shd tblLayout tblCellMar tblLook "
             "tblCaption tblDescription",
    "tcPr": "cnfStyle tcW gridSpan hMerge vMerge tcBorders shd noWrap tcMar textDirection "
            "tcFitText vAlign hideMark",
    "pBdr": "top left bottom right between bar",
}
_SETTINGS_AFTER_UPDATE = ("hdrShapeDefaults", "footnotePr", "endnotePr", "compat", "docVars",
                          "rsids", "mathPr", "attachedSchema", "themeFontLang",
                          "clrSchemeMapping", "doNotIncludeSubdocsInStats",
                          "doNotAutoCompressPictures", "forceUpgrade", "captions",
                          "readModeInkLockDown", "smartTagType", "schemaLibrary",
                          "shapeDefaults", "doNotEmbedSmartTags", "decimalSymbol",
                          "listSeparator")


def _sort_children(el, order: list[str]) -> None:
    rank = {name: k for k, name in enumerate(order)}
    kids = list(el)
    def key(c):
        local = c.tag.split("}")[-1]
        return rank.get(local, len(rank))
    kids_sorted = sorted(kids, key=key)       # stable: duplicates keep their order
    if kids_sorted != kids:
        for c in kids:
            el.remove(c)
        for c in kids_sorted:
            el.append(c)


def normalize(doc: Document) -> None:
    parts = [doc.element, doc.styles.element]
    for sec in doc.sections:
        for hf in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer):
            parts.append(hf._element)
    for root in parts:
        for name, order in _ORDER.items():
            for el in root.iter(qn(f"w:{name}")):
                _sort_children(el, order.split())
        # one pBdr per paragraph: merge duplicates created by repeated border calls
        for ppr in root.iter(qn("w:pPr")):
            bdrs = ppr.findall(qn("w:pBdr"))
            for extra in bdrs[1:]:
                for side in list(extra):
                    bdrs[0].append(side)
                ppr.remove(extra)
            if bdrs:
                _sort_children(bdrs[0], _ORDER["pBdr"].split())
    settings = doc.settings.element
    zoom = settings.find(qn("w:zoom"))
    if zoom is not None and zoom.get(qn("w:percent")) is None:
        zoom.set(qn("w:percent"), "100")
    upd = settings.find(qn("w:updateFields"))
    if upd is not None:
        settings.remove(upd)
        for name in _SETTINGS_AFTER_UPDATE:
            nxt = settings.find(qn(f"w:{name}"))
            if nxt is not None:
                nxt.addprevious(upd)
                break
        else:
            settings.append(upd)


def main() -> int:
    md = SRC.read_text()
    if "[TO DO" in md:
        print("warning: the draft still holds [TO DO] markers", file=sys.stderr)
    doc = convert(md)
    normalize(doc)
    core = doc.core_properties
    core.title = "An AI assistant for interpreting SIP column experiments"
    core.subject = "Design, deployment and verification"
    core.author = AUTHOR
    doc.save(OUT)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
