#!/usr/bin/env python3
"""Fill the Contents, Figures and Tables lists of the PNNL report with real entries.

Word fills TOC fields only when it updates them (F9). This script writes the same
result Word would: for every heading the TOC field selects (Heading 1-3, Heading 6,
Heading-Front (TOC)) and every SEQ-numbered caption, a hyperlinked entry with a PAGEREF
page number, inside the existing fields, so Word can still refresh them with F9.

List entries use each caption's first sentence (its title). Pressing F9 in Word
rebuilds the lists from the full caption paragraphs.

Page numbers come from laying the document out with LibreOffice (headless, PDF) and
finding each heading and caption on its page; the number printed in that page's footer
is the one used. Filling the lists does not move any page that is listed: the lists sit
in their own front-matter section, the body and each appendix restart their numbering.

    python3 fill_lists.py IN.docx OUT.docx [--soffice PATH]
"""
from __future__ import annotations

import argparse
import copy
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SOFFICE_DEFAULT = "/scratch/zeng331/libreoffice/lo/opt/libreoffice26.8/program/soffice"

TOC_STYLES = {"Heading1": 1, "Heading6": 1, "Heading-FrontTOC": 1, "Heading2": 2, "Heading3": 3}


def _el(tag, **attrs):
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(qn(k.replace("_", ":", 1)), str(v))
    return e


def _style(p) -> str:
    ps = p.find(f"{W}pPr/{W}pStyle")
    return ps.get(W + "val") if ps is not None else ""


def _shown_text(p) -> str:
    """Visible text of a paragraph: w:t and w:tab, field instructions excluded."""
    out = []
    for node in p.iter(W + "t", W + "tab"):
        if node.tag == W + "tab":
            if node.getparent().tag == W + "r":
                out.append("\t")
        else:
            out.append(node.text or "")
    return "".join(out).strip()


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("‑", "-")).strip()


# --------------------------------------------------------------------------- collect
def collect(doc):
    """Entries in document order: dict(kind, level, number, title, para)."""
    body = doc.element.body
    style_ids = {s.style_id: s.name for s in doc.styles}
    front_id = next(sid for sid, n in style_ids.items() if n == "Heading-Front (TOC)")
    entries = []
    h1 = h2 = h3 = 0
    appendix = 0
    for p in body.iter(W + "p"):
        sid = _style(p)
        text = _shown_text(p)
        if sid == "Heading1":
            if not text:
                continue                      # empty paragraph that only carries a section break
            h1 += 1; h2 = h3 = 0
            entries.append(dict(kind="toc", level=1, number=f"{h1}.0", title=text, para=p))
        elif sid == "Heading2" and text:
            h2 += 1; h3 = 0
            entries.append(dict(kind="toc", level=2, number=f"{h1}.{h2}", title=text, para=p))
        elif sid == "Heading3" and text:
            h3 += 1
            entries.append(dict(kind="toc", level=3, number=f"{h1}.{h2}.{h3}", title=text, para=p))
        elif sid == "Heading6" and text:
            letter = "ABCDEFGHIJ"[appendix]; appendix += 1
            entries.append(dict(kind="toc", level=1, number=None, appendix=letter,
                                title=f"Appendix {letter} {text}", para=p))
        elif sid == front_id and text:
            entries.append(dict(kind="toc", level=1, number=None, title=text, para=p))
        else:
            instr = " ".join(t.text or "" for t in p.iter(W + "instrText"))
            m = re.search(r"SEQ (Figure|Table)\b", instr)
            if m and sid in ("Caption-Fig", "Caption-Tab"):
                entries.append(dict(kind=m.group(1), title=text, para=p))
    return entries


def add_bookmarks(entries) -> None:
    for n, e in enumerate(entries):
        name = f"_Toc9{n:05d}"
        p = e["para"]
        bid = str(900000 + n)
        start = _el("w:bookmarkStart", w_id=bid, w_name=name)
        end = _el("w:bookmarkEnd", w_id=bid)
        ppr = p.find(W + "pPr")
        if ppr is not None:
            ppr.addnext(start)
        else:
            p.insert(0, start)
        p.append(end)
        e["bookmark"] = name


# --------------------------------------------------------------------------- pages
def render_pages(docx: Path, soffice: str) -> list[str]:
    with tempfile.TemporaryDirectory() as tmp:
        profile = Path(tmp) / "profile"
        cmd = [soffice, f"-env:UserInstallation=file://{profile}", "--headless",
               "--convert-to", "pdf", "--outdir", tmp, str(docx)]
        subprocess.run(cmd, check=True, timeout=600, capture_output=True)
        pdf = Path(tmp) / (docx.stem + ".pdf")
        if not pdf.exists():
            raise RuntimeError("LibreOffice produced no PDF")
        txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True, timeout=120,
                             capture_output=True, text=True).stdout
        keep = Path(tempfile.gettempdir()) / "fill_lists_last.pdf"
        shutil.copy(pdf, keep)
    return txt.split("\f")


def footer_number(page: str) -> str | None:
    lines = [l for l in page.splitlines() if l.strip()]
    if not lines:
        return None
    tok = lines[-1].split()[-1]
    return tok if re.fullmatch(r"[ivxlc]+|\d+|[A-Z]\.\d+", tok) else None


def locate(entries, pages) -> None:
    """Find each entry on its page. Whitespace is ignored on both sides, because text
    extraction drops or doubles the space a tab or a line wrap leaves."""
    squash = lambda s: re.sub(r"\s+", "", s.replace("\u2011", "-"))
    flat = [squash(p) for p in pages]
    cur = 0
    for e in entries:
        if e["kind"] == "toc":
            if e.get("appendix"):
                title = e["title"].split(" ", 2)[2].lstrip("– ").strip()
                key = "Appendix" + e["appendix"] + "–" + squash(title)[:35]
            elif e["number"]:
                key = e["number"] + squash(e["title"])[:35]
            else:
                key = squash(e["title"])
        else:
            label, _, rest = e["title"].partition("\t")
            # appendix captions (Figure A.1): LibreOffice draws chapter-style numbers
            # differently from Word, so match on the caption text alone
            appendix_label = re.search(r"[A-Z]\.\d+\.$", label.strip())
            key = (squash(rest)[:40] if appendix_label else squash(label) + squash(rest)[:30])
        for k in range(cur, len(flat)):
            if key in flat[k]:
                e["page_index"] = k
                cur = k
                break
        else:
            raise RuntimeError(f"not found in the laid-out document: {e['title'][:70]!r}")
        num = footer_number(pages[e["page_index"]])
        if num is None:
            raise RuntimeError(f"no page number in the footer of page {e['page_index'] + 1}")
        e["page"] = num


def appendix_pages(entries) -> None:
    """LibreOffice prints appendix pages as plain numbers; Word prints A.1 (chapter style)."""
    letter = None
    for e in entries:
        if e.get("appendix"):
            letter = e["appendix"]
        if letter and e["kind"] == "toc" and not e.get("appendix") and e["level"] == 1:
            letter = None
        if letter and re.fullmatch(r"\d+", e["page"]):
            e["page"] = f"{letter}.{e['page']}"


# --------------------------------------------------------------------------- write
def caption_title(rest: str) -> str:
    """The caption's first sentence, which is its title ("Fig. 3.48" and "et al. 2021" do
    not end a sentence: a sentence ends at a full stop followed by a capital or "(")."""
    m = re.search(r"(?<!Fig)(?<!al)\.\s+(?=[A-Z(])", rest)
    return (rest[:m.start() + 1] if m else rest).strip()


def entry_paragraph(style_id: str, parts: list[str], bookmark: str, page: str):
    p = _el("w:p")
    ppr = _el("w:pPr")
    ppr.append(_el("w:pStyle", w_val=style_id))
    tabs = _el("w:tabs")
    tabs.append(_el("w:tab", w_val="right", w_leader="dot", w_pos=9350))
    ppr.append(tabs)
    rpr = _el("w:rPr")
    rpr.append(_el("w:noProof"))
    ppr.append(rpr)
    p.append(ppr)
    h = _el("w:hyperlink", w_anchor=bookmark, w_history=1)
    p.append(h)

    def run(child=None, text=None):
        r = _el("w:r")
        rp = _el("w:rPr")
        rp.append(_el("w:noProof"))
        r.append(rp)
        if text is not None:
            t = _el("w:t")
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            t.text = text
            r.append(t)
        if child is not None:
            r.append(child)
        h.append(r)

    for k, part in enumerate(parts):
        if k:
            run(child=_el("w:tab"))
        run(text=part)
    run(child=_el("w:tab"))
    run(child=_el("w:fldChar", w_fldCharType="begin"))
    instr = _el("w:instrText")
    instr.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    instr.text = f" PAGEREF {bookmark} \\h "
    run(child=instr)
    run(child=_el("w:fldChar", w_fldCharType="separate"))
    run(text=page)
    run(child=_el("w:fldChar", w_fldCharType="end"))
    return p


def fill_field(begin_para, entry_paras) -> None:
    """Replace the cached result of the TOC field that begins in begin_para."""
    # remove everything after the 'separate' run in the first paragraph, and the
    # paragraphs up to and including the one holding the field's 'end'
    runs = list(begin_para)
    sep = next(k for k, r in enumerate(runs)
               if r.find(f"{W}fldChar") is not None
               and r.find(f"{W}fldChar").get(W + "fldCharType") == "separate")
    end_in_first = False
    for r in runs[sep + 1:]:
        fc = r.find(f"{W}fldChar")
        if fc is not None and fc.get(W + "fldCharType") == "end":
            end_in_first = True
        begin_para.remove(r)
    if not end_in_first:
        nxt = begin_para.getnext()
        while True:
            done = any(fc.get(W + "fldCharType") == "end" for fc in nxt.iter(W + "fldChar"))
            after = nxt.getnext()
            nxt.getparent().remove(nxt)
            if done:
                break
            nxt = after
    # first entry's content goes into begin_para; the rest follow as paragraphs
    first = entry_paras[0]
    for child in list(first):
        if child.tag == W + "pPr":
            continue
        begin_para.append(child)
    anchor = begin_para
    for p in entry_paras[1:]:
        anchor.addnext(p)
        anchor = p
    end_r = _el("w:r")
    end_r.append(_el("w:fldChar", w_fldCharType="end"))
    anchor.append(end_r)


def write_lists(doc, entries) -> None:
    body = doc.element.body
    fields = {}
    for p in body.iter(W + "p"):
        instr = " ".join(t.text or "" for t in p.iter(W + "instrText"))
        if "TOC \\o" in instr:
            fields["toc"] = p
        elif 'TOC \\h \\z \\c "Figure"' in instr:
            fields["Figure"] = p
        elif 'TOC \\h \\z \\c "Table"' in instr:
            fields["Table"] = p
    if set(fields) != {"toc", "Figure", "Table"}:
        raise RuntimeError(f"template: list fields found {sorted(fields)}")
    toc_style = {1: "TOC1", 2: "TOC2", 3: "TOC3"}
    toc = []
    for e in entries:
        if e["kind"] != "toc":
            continue
        parts = [e["number"], e["title"]] if e["number"] else [e["title"]]
        toc.append(entry_paragraph(toc_style[e["level"]], parts, e["bookmark"], e["page"]))
    fill_field(fields["toc"], toc)
    for kind in ("Figure", "Table"):
        paras = []
        for e in entries:
            if e["kind"] == kind:
                label, _, rest = e["title"].partition("\t")
                paras.append(entry_paragraph("TableofFigures", [label, caption_title(rest)],
                                             e["bookmark"], e["page"]))
        fill_field(fields[kind], paras)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--soffice", default=SOFFICE_DEFAULT)
    a = ap.parse_args()
    doc = Document(str(a.src))
    entries = collect(doc)
    add_bookmarks(entries)
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "layout.docx"
        doc.save(probe)
        pages = render_pages(probe, a.soffice)
    locate(entries, pages)
    appendix_pages(entries)
    write_lists(doc, entries)
    doc.save(a.out)
    n = {k: sum(e["kind"] == k for e in entries) for k in ("toc", "Figure", "Table")}
    print(f"wrote {a.out}: {n['toc']} contents entries, {n['Figure']} figures, {n['Table']} tables "
          f"({len(pages) - 1} pages laid out)")
    for e in entries:
        print(f"  {e['page']:>5}  {e['kind']:6} {e['title'][:70]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
