#!/usr/bin/env python3
"""Build the PNNL-format report by filling the PNNL LDRD Word template with REPORT_DRAFT.md.

The template (report/PNNL-template/LDRD Report Template - FY26.docx) is opened as-is:
its cover, disclaimer, title page, acknowledgments, contents/figures/tables fields,
section breaks, footers and back page are kept. This script only
  * fills the Abstract, Summary and Acronyms pages (replacing the instruction text),
  * adds the authors to the title page (the cover already carries them),
  * replaces the sample body (Introduction ... References) with the report body,
  * replaces the sample appendix with Appendices A-F, one section each (A.1 page numbers),
using the template's own styles: Heading 1/2 (auto-numbered 1.0, 1.1), Heading 6
("Appendix A"), Body Text, List Bullet, List Number, Caption-Fig / Caption-Tab with SEQ
fields (so Word's Figures and Tables lists work), Figure, TableText, the
PNNL_Single_Header_Row_Footnote table style, Equation, Acronyms and reference.

    python3 build_pnnl_docx.py       # writes SIP_Assistant_Report_PNNL.docx
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image

from build_docx import (_el, _field, _next_nonblank, _sort_children, _ORDER, add_inline,
                        is_sep, split_row, INLINE)

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / "PNNL-template" / "LDRD Report Template - FY26.docx"
SRC = HERE / "REPORT_DRAFT.md"
OUT = HERE / "SIP_Assistant_Report_PNNL.docx"

TEXT_W_IN = 6.5
GREY = RGBColor(0x59, 0x5F, 0x69)
QUOTE_INK = RGBColor(0x26, 0x2B, 0x33)
TABLE_STYLE = "PNNL_Single_Header_Row_Footnote"

# Corrections to text the template already holds (cover and its bound data store).
TEXT_FIXES = {"Johathan N Thomle": "Jonathan N Thomle"}

# Appended to the template's acknowledgment.
ACK_ADDITION = ("Claude Code (Anthropic) was used to assist with editing and reviewing "
                "this report.")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


# =========================================================================== template anchors
def _text(el) -> str:
    return "".join(t.text or "" for t in el.iter(W + "t")).strip()


def _style(el) -> str:
    ps = el.find(f"{W}pPr/{W}pStyle")
    return ps.get(W + "val") if ps is not None else ""


def _has_sect(el) -> bool:
    return el.find(f".//{W}sectPr") is not None


def find_after_heading(body, heading: str):
    """The block content control right after a front-matter heading."""
    kids = list(body)
    for k, el in enumerate(kids):
        if el.tag == W + "p" and _text(el) == heading:
            nxt = kids[k + 1]
            if nxt.tag != W + "sdt":
                raise RuntimeError(f"template: no content control after '{heading}'")
            return nxt
    raise RuntimeError(f"template: heading '{heading}' not found")


def cover_values(body) -> dict:
    vals = {}
    for sdt in body.iter(W + "sdt"):
        alias = sdt.find(f"{W}sdtPr/{W}alias")
        if alias is None:
            continue
        name = alias.get(W + "val")
        if name in vals:
            continue
        content = sdt.find(W + "sdtContent")
        lines, cur = [], ""
        for node in content.iter(W + "t", W + "br"):
            if node.tag == W + "br":
                lines.append(cur)
                cur = ""
            else:
                cur += node.text or ""
        lines.append(cur)
        vals[name] = [l.strip() for l in lines if l.strip()]
    return vals


# =========================================================================== emitter
class Emitter:
    """Creates paragraphs/tables with python-docx and moves them before an anchor."""

    def __init__(self, doc):
        self.doc = doc
        self.anchor = None
        self.created = []
        self.fig = 0
        self.tab = 0
        self.appendix = None          # letter while inside an appendix
        self.app_fig = 0
        self.app_tab = 0
        num_pr = doc.styles["List Number"].element.pPr.find(qn("w:numPr"))
        base = num_pr.find(qn("w:numId")).get(qn("w:val"))
        self.numbering = doc.part.numbering_part.element
        self.list_abstract = None
        for num in self.numbering.findall(qn("w:num")):
            if num.get(qn("w:numId")) == base:
                self.list_abstract = num.find(qn("w:abstractNumId")).get(qn("w:val"))
        self.next_num = max(int(n.get(qn("w:numId"))) for n in self.numbering.findall(qn("w:num"))) + 1

    def _place(self, el):
        self.anchor.addprevious(el)
        self.created.append(el)
        return el

    def par(self, style="Body Text"):
        p = self.doc.add_paragraph(style=style)
        self._place(p._p)
        return p

    def text(self, text, style="Body Text", **kw):
        p = self.par(style)
        add_inline(p, text, **kw)
        return p

    def new_list(self) -> int:
        nid = self.next_num
        self.next_num += 1
        num = _el("w:num", w_numId=nid)
        num.append(_el("w:abstractNumId", w_val=self.list_abstract))
        ov = _el("w:lvlOverride", w_ilvl=0)
        ov.append(_el("w:startOverride", w_val=1))
        num.append(ov)
        self.numbering.findall(qn("w:num"))[-1].addnext(num)   # nums precede numIdMacAtCleanup
        return nid

    def numbered(self, text, num_id, level=0):
        p = self.par("List Number")
        ppr = p._p.get_or_add_pPr()
        np_ = _el("w:numPr")
        np_.append(_el("w:ilvl", w_val=0))
        np_.append(_el("w:numId", w_val=num_id))
        ppr.append(np_)
        if level:
            p.paragraph_format.left_indent = Inches(0.75)
        add_inline(p, text)

    # ---- captions with SEQ fields so Word's Figures/Tables lists pick them up
    def caption(self, kind: str, text: str):
        style = "Caption-Fig" if kind == "Figure" else "Caption-Tab"
        p = self.par(style)
        if kind == "Figure":
            p.paragraph_format.keep_with_next = None
        else:
            p.paragraph_format.keep_with_next = True
        p.add_run(f"{kind} ")
        if self.appendix:
            n = self.app_fig if kind == "Figure" else self.app_tab
            _field(p, "STYLEREF 6 \\s", self.appendix)
            p.add_run(".")
            _field(p, f"SEQ {kind} \\* ARABIC \\s 6", str(n))
        else:
            n = self.fig if kind == "Figure" else self.tab
            _field(p, f"SEQ {kind} \\* ARABIC", str(n))
        p.add_run(".\t")
        add_inline(p, text)
        return p

    def caption_item(self, text):
        p = self.par("Caption-Fig")
        pf = p.paragraph_format
        pf.left_indent, pf.first_line_indent = Inches(0.95), Inches(-0.2)
        pf.space_before, pf.space_after = Pt(0), Pt(2)
        p.add_run("•\t")
        pf.tab_stops.add_tab_stop(Inches(0.95))
        add_inline(p, text)

    def figure(self, path: str):
        src = HERE / path
        if not src.exists():
            raise FileNotFoundError(f"image not found: {src}")
        with Image.open(src) as im:
            w, h = im.size
        width = TEXT_W_IN if h / w <= 1.0 else min(TEXT_W_IN, 7.6 * w / h)
        p = self.par("Figure")
        p.add_run().add_picture(str(src), width=Inches(width))

    def table(self, rows, indent_in=0.0, size=None):
        header, body = rows[0], rows[1:]
        ncol = len(header)
        t = self.doc.add_table(rows=1 + len(body), cols=ncol)
        self._place(t._tbl)
        t.style = self.doc.styles[TABLE_STYLE]
        t.alignment = WD_TABLE_ALIGNMENT.LEFT if indent_in else WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        tblpr = t._tbl.tblPr
        look = tblpr.find(qn("w:tblLook"))
        if look is not None:
            tblpr.remove(look)
        tblpr.append(_el("w:tblLook", w_val="04A0", w_firstRow=1, w_lastRow=0, w_firstColumn=0,
                         w_lastColumn=0, w_noHBand=0, w_noVBand=1))
        if indent_in:
            tblpr.append(_el("w:tblInd", w_w=int(indent_in * 1440), w_type="dxa"))
        width = TEXT_W_IN - indent_in
        lens = []
        for c in range(ncol):
            longest = max(len(re.sub(r"[*`]", "", r[c])) if c < len(r) else 0 for r in rows)
            lens.append(max(8.0, min(float(longest), 90.0)) ** 0.75)
        widths = [Inches(width * n / sum(lens)) for n in lens]
        for ri, r in enumerate([header] + body):
            row = t.rows[ri]
            row._tr.get_or_add_trPr().append(_el("w:cantSplit"))
            if ri == 0:
                row._tr.get_or_add_trPr().append(_el("w:tblHeader"))
            for ci in range(ncol):
                cell = t.cell(ri, ci)
                cell.width = widths[ci]
                p = cell.paragraphs[0]
                p.style = self.doc.styles["TableText"]
                txt = r[ci] if ci < len(r) else ""
                add_inline(p, txt.replace("**", "") if ri == 0 else txt, bold=(ri == 0),
                           size=size)
        return t

    def equation(self, expr: str, number: str):
        p = self.par("Equation")
        pf = p.paragraph_format
        pf.tab_stops.add_tab_stop(Inches(TEXT_W_IN / 2), WD_TAB_ALIGNMENT.CENTER)
        pf.tab_stops.add_tab_stop(Inches(TEXT_W_IN), WD_TAB_ALIGNMENT.RIGHT)
        p.add_run("\t")
        for piece in re.split(r"(\^\([^)]*\)|\^[A-Za-z0-9.]+)", expr.strip()):
            if not piece:
                continue
            r = p.add_run(piece[1:].strip("()") if piece.startswith("^") else piece)
            r.font.superscript = piece.startswith("^") or None
            r.italic = True
        p.add_run("\t" + number)

    def quote(self, block):
        """Verbatim assistant output: indented, smaller, with a grey rule on the left."""
        first = True
        paras = []
        j = 0
        while j < len(block):
            ln = block[j].strip()
            if not ln:
                if paras:
                    paras[-1].paragraph_format.space_after = Pt(4)
                j += 1
                continue
            if ln.startswith("|"):
                rows = []
                while j < len(block) and block[j].strip().startswith("|"):
                    if not is_sep(block[j]):
                        rows.append(split_row(block[j]))
                    j += 1
                self.table(rows, indent_in=0.5, size=9)
                continue
            m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", block[j])
            text = m.group(3) if m else ln
            lead = ("•" if m and not m.group(2)[0].isdigit() else (m.group(2) if m else ""))
            level = (len(m.group(1)) // 2) if m else 0
            j += 1
            while j < len(block) and block[j].strip() and not block[j].strip().startswith("|") \
                    and not re.match(r"^\s*([-*]|\d+\.)\s+", block[j]):
                text += " " + block[j].strip()
                j += 1
            p = self.par("Body Text")
            pf = p.paragraph_format
            left = 0.5 + (0.25 + 0.25 * level if lead else 0)
            pf.left_indent, pf.right_indent = Inches(left), Inches(0.3)
            pf.space_before = Pt(6) if first else Pt(0)
            pf.space_after = Pt(0)
            if lead:
                pf.first_line_indent = Inches(-0.2)
                pf.tab_stops.add_tab_stop(Inches(left))
                r = p.add_run(lead + "\t")
                r.font.size = Pt(10)
            bdr = _el("w:pBdr")
            bdr.append(_el("w:left", w_val="single", w_sz=12, w_space=8, w_color="A6A6A6"))
            p._p.get_or_add_pPr().append(bdr)
            add_inline(p, text, size=10, color=QUOTE_INK)
            paras.append(p)
            first = False
        if paras:
            paras[-1].paragraph_format.space_after = Pt(8)

    def heading(self, text: str, level: int):
        p = self.par(f"Heading {level}")
        p.add_run(text)
        return p

    def appendix_heading(self, template_h6, title: str):
        h = copy.deepcopy(template_h6)
        for bm in list(h.iter(W + "bookmarkStart")) + list(h.iter(W + "bookmarkEnd")):
            bm.getparent().remove(bm)
        runs = h.findall(W + "r")
        for r in runs[1:]:
            h.remove(r)
        for t in runs[0].findall(W + "t"):
            t.text = f"– {title}"
        lrpb = runs[0].find(W + "lastRenderedPageBreak")
        if lrpb is not None:
            runs[0].remove(lrpb)
        self._place(h)

    def section_break(self, sect_par):
        self._place(copy.deepcopy(sect_par))


# =========================================================================== markdown blocks
def split_sections(md: str) -> dict:
    """Top-level '## ' sections in order: [(title, [lines])]."""
    out, cur, title = [], [], None
    for line in md.splitlines():
        if line.startswith("## "):
            if title is not None:
                out.append((title, cur))
            title, cur = line[3:].strip(), []
        elif title is not None:
            cur.append(line)
    if title is not None:
        out.append((title, cur))
    return out


def render(em: Emitter, lines: list[str], *, references=False, appendix_cb=None) -> None:
    i = 0
    list_id = None
    prev = None
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if not s:
            if prev != "caption":
                list_id = None
            prev = None if prev != "caption" else "caption_gap"
            i += 1
            continue
        if prev == "caption_gap":
            prev = None
        m = re.match(r"^###\s+Appendix ([A-Z])\.\s+(.*)$", s)
        if m and appendix_cb:
            appendix_cb(m.group(1), m.group(2))
            i += 1
            continue
        m = re.match(r"^(#{3,4})\s+(.*)$", s)
        if m:
            em.heading(re.sub(r"^\d+(\.\d+)*\s+", "", m.group(2)), 2 if len(m.group(1)) == 3 else 3)
            i += 1
            list_id = None
            continue
        if re.match(r"^-{3,}$", s):
            i += 1
            continue
        m = re.match(r"^\$\$(.+)\$\$\s*(\(\d+\))?\s*$", s)
        if m:
            em.equation(m.group(1), m.group(2) or "")
            i += 1
            continue
        m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)", s)
        if m:
            em.figure(m.group(2))
            i += 1
            continue
        if s.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                if not is_sep(lines[i]):
                    rows.append(split_row(lines[i]))
                i += 1
            em.table(rows)
            em.par("Body Text").paragraph_format.space_before = Pt(0)
            prev = None
            continue
        if s.startswith(">"):
            block = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                block.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            em.quote(block)
            prev = None
            continue
        m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", line)
        if m:
            level = 1 if len(m.group(1).expandtabs(2)) >= 2 else 0
            numbered = m.group(2)[0].isdigit()
            text = m.group(3)
            i += 1
            while i < len(lines) and lines[i].startswith("  ") and lines[i].strip() \
                    and not re.match(r"^\s*([-*]|\d+\.)\s+", lines[i]) and not lines[i].strip().startswith("|"):
                text += " " + lines[i].strip()
                i += 1
            if prev == "caption":
                em.caption_item(text)
            elif references:
                em.text(text, "reference")
            elif numbered:
                if list_id is None or level == 0 and list_id is None:
                    list_id = em.new_list()
                em.numbered(text, list_id, level)
            else:
                em.text(text, "List Bullet 2" if level else "List Bullet")
            continue
        text = s
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
                r"^\s*(#|\||>|!\[|[-*]\s|\d+\.\s|-{3,}$|\$\$)", lines[i]):
            text += " " + lines[i].strip()
            i += 1
        list_id = None
        mcap = re.match(r"^\*\*(Figure|Table) ([A-Z]\.)?\d+\.\*\*\s*(.*)$", text) or \
            re.match(r"^\*\*(Table|Figure) ([A-Z]\.)?\d+\.\s*(.+?)\*\*\s*(.*)$", text)
        if mcap:
            kind = mcap.group(1)
            rest = mcap.group(3) if mcap.lastindex == 3 else f"**{mcap.group(3)}** {mcap.group(4)}".strip()
            rest = re.sub(r"^\*\*(.+?)\*\*", r"\1", rest) if kind == "Table" else rest
            if kind == "Figure":
                if em.appendix:
                    em.app_fig += 1
                else:
                    em.fig += 1
            else:
                if em.appendix:
                    em.app_tab += 1
                else:
                    em.tab += 1
            em.caption(kind, rest)
            prev = "caption" if kind == "Figure" else None
            continue
        italic_line = re.match(r"^\*[^*].*\*$", text) and not INLINE.sub("", text[1:-1]).count("*")
        if italic_line and text.startswith("*Tools called"):
            em.text(text[1:-1], size=9, color=GREY).paragraph_format.left_indent = Inches(0.5)
        elif italic_line and _next_nonblank(lines, i).startswith(">"):
            p = em.par("Body Text")
            p.paragraph_format.left_indent = Inches(0.5)
            p.paragraph_format.keep_with_next = True
            r = p.add_run("Query: ")
            r.bold = True
            add_inline(p, text[1:-1], italic=True)
        elif italic_line:
            em.text(text[1:-1], italic=True, size=10, color=GREY)
        else:
            em.text(text)
        prev = None


# =========================================================================== build
def build() -> Document:
    md = SRC.read_text()
    sections = split_sections(md)
    titles = [t for t, _ in sections]
    get = dict(sections)
    doc = Document(str(TEMPLATE))
    body = doc.element.body
    em = Emitter(doc)
    vals = cover_values(body)

    # ---- title page: authors (the cover has them; the title page did not)
    kids = list(body)
    date_sdts = [el for el in kids if el.tag == W + "sdt"
                 and el.find(f"{W}sdtPr/{W}alias") is not None
                 and el.find(f"{W}sdtPr/{W}alias").get(W + "val") == "PNNL_Publish Date"]
    if not date_sdts:
        raise RuntimeError("template: title-page date control not found")
    k = kids.index(date_sdts[0])
    target = kids[k + 2]
    if target.tag != W + "p" or _text(target):
        raise RuntimeError("template: expected an empty paragraph for the title-page authors")
    authors = vals.get("PNNL_Authors", [])
    if not authors:
        raise RuntimeError("template: the cover has no authors")
    from docx.text.paragraph import Paragraph
    tp = Paragraph(target, doc)
    for n, a in enumerate(authors):
        r = tp.add_run(a)
        if n < len(authors) - 1:
            r.add_break()

    # ---- corrections to the cover text and the custom-XML store it is bound to
    for t in body.iter(W + "t"):
        for bad, good in TEXT_FIXES.items():
            if t.text and bad in t.text:
                t.text = t.text.replace(bad, good)
    for part in doc.part.package.iter_parts():
        if str(part.partname).startswith("/customXml/item") and hasattr(part, "_blob"):
            blob = part._blob
            for bad, good in TEXT_FIXES.items():
                blob = blob.replace(bad.encode(), good.encode())
            part._blob = blob
    authors = [a.replace(bad, good) for a in authors for bad, good in TEXT_FIXES.items()]
    for t in tp._p.iter(W + "t"):
        for bad, good in TEXT_FIXES.items():
            t.text = (t.text or "").replace(bad, good)

    # ---- acknowledgment: keep the template's text, add the tool acknowledgment
    kids = list(body)
    ack_h = next(k for k, el in enumerate(kids) if el.tag == W + "p" and _text(el) == "Acknowledgments")
    ack_p = kids[ack_h + 1]
    if "Laboratory Directed Research" not in _text(ack_p):
        raise RuntimeError("template: acknowledgment paragraph not where expected")
    em.anchor = ack_p.getnext()
    em.text(ACK_ADDITION)

    # ---- front matter pages
    for heading, md_title, style in (("Abstract", "Abstract", None),
                                     ("Summary", "Summary", None),
                                     ("Acronyms and Abbreviations", "Acronyms", "acronyms")):
        sdt = find_after_heading(body, heading)
        em.anchor = sdt
        if style == "acronyms":
            for line in get[md_title]:
                if line.strip().startswith("|") and not is_sep(line):
                    term, meaning = split_row(line)[:2]
                    if term == "Term":
                        continue
                    p = em.par("Acronyms")
                    add_inline(p, f"{term}\t{meaning}")
        else:
            render(em, get[md_title])
        body.remove(sdt)

    # ---- body: replace the sample chapters (Introduction ... References)
    kids = list(body)
    start = next(k for k, el in enumerate(kids) if el.tag == W + "p"
                 and _style(el) == "Heading1" and _text(el) == "Introduction")
    end = next(k for k in range(start, len(kids)) if kids[k].tag == W + "p" and _has_sect(kids[k]))
    for el in kids[start:end]:
        body.remove(el)
    em.anchor = kids[end]

    conventions = []
    for line in md.splitlines()[:8]:
        s = line.strip()
        if s.startswith(">"):
            conventions.append(re.sub(r"^>\s?", "", s))
    chapters = [t for t in titles if re.match(r"^\d+\.", t)] + ["References"]
    for t in chapters:
        em.heading(re.sub(r"^\d+\.\s+", "", t), 1)
        render(em, get[t], references=(t == "References"))
        if t.startswith("1.") and conventions:
            for c in conventions:
                em.text(c)

    # ---- appendices: one section per appendix, reusing the template's appendix section
    kids = list(body)
    h6 = next(el for el in kids if el.tag == W + "p" and _style(el) == "Heading6")
    k6 = kids.index(h6)
    app_end = next(k for k in range(k6, len(kids)) if kids[k].tag == W + "p" and _has_sect(kids[k]))
    sect_par = kids[app_end]
    template_h6 = copy.deepcopy(h6)
    for el in kids[k6:app_end]:
        body.remove(el)
    em.anchor = sect_par
    started = []

    def appendix_cb(letter, title):
        if started:
            em.section_break(sect_par)
        started.append(letter)
        em.appendix = letter
        em.app_fig = em.app_tab = 0
        em.appendix_heading(template_h6, title)

    render(em, get["Appendices"], appendix_cb=appendix_cb)
    # an empty paragraph carrying the section break should not hold text
    return doc


def finish(doc) -> None:
    for el in doc.element.body.iter(W + "pPr"):
        pass
    # sort the property elements this script created into schema order
    created_roots = []
    for p in doc.element.body.iter(W + "p", W + "tbl"):
        created_roots.append(p)
    for name, order in _ORDER.items():
        for root in created_roots:
            for el in root.findall(f"./{W}{name}") + root.findall(f".//{W}{name}"):
                if el.tag == W + "rPr" and any(not c.tag.startswith(W) for c in el):
                    continue                                    # leave Office extensions alone
                _sort_children(el, order.split())
    for ppr in doc.element.body.iter(W + "pPr"):
        bdrs = ppr.findall(W + "pBdr")
        for extra in bdrs[1:]:
            for side in list(extra):
                bdrs[0].append(side)
            ppr.remove(extra)
    settings = doc.settings.element
    if settings.find(qn("w:updateFields")) is None:
        upd = _el("w:updateFields", w_val="true")
        for name in ("hdrShapeDefaults", "footnotePr", "endnotePr", "compat", "docVars", "rsids"):
            nxt = settings.find(qn(f"w:{name}"))
            if nxt is not None:
                nxt.addprevious(upd)
                break
        else:
            settings.append(upd)


def main() -> int:
    if not TEMPLATE.exists():
        raise FileNotFoundError(TEMPLATE)
    doc = build()
    finish(doc)
    doc.save(OUT)
    print(f"wrote {OUT}")
    # fill the Contents / Figures / Tables lists with page numbers (needs LibreOffice)
    from fill_lists import SOFFICE_DEFAULT
    if Path(SOFFICE_DEFAULT).exists():
        import subprocess
        subprocess.run([sys.executable, str(HERE / "fill_lists.py"), str(OUT), str(OUT)],
                       check=True, timeout=1200)
    else:
        print("LibreOffice not found: Contents/Figures/Tables left for Word to fill (F9)",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
