#!/usr/bin/env python3
"""Figure 3: what the literature tool searches.

Reads the unified corpus record (AGENT/database/corpus_unified.jsonl, one JSON
object per document) and summarizes it: documents per year, harvest source,
journal, metadata completeness, and topic coverage. Topics are keyword matches
on title, abstract and keywords -- a description of the corpus, not a
classification -- and each pattern is written into the CSV next to its count.

Run with the Modeling-tool venv (matplotlib):
  python -I report/paper/figures/corpus_figure.py
"""
import collections
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from plot_figures import BLUE, FULL_W, INK2, MUTED, plt, save, write_csv  # noqa: E402
plt.rcParams["savefig.dpi"] = 600   # print resolution for the paper copy


def tag(ax, letter):
    """Panel letter in front of the title: long bar labels leave no room left of the axis."""
    ax.set_title(rf"$\mathbf{{{letter}}}$   " + ax.get_title(loc="left"), loc="left")

# Larger type than the results figures: this one is read for its labels.
plt.rcParams.update({"font.size": 9, "axes.labelsize": 9, "axes.titlesize": 10, "xtick.labelsize": 8.5,
                     "ytick.labelsize": 8.5})

CORPUS = HERE.parents[3] / "database" / "corpus_unified.jsonl"     # AGENT/database

TOPICS = [
    ("Induced polarization / SIP", r"induced polari|spectral induced|\bsip\b"),
    ("Electrical resistivity / ERT", r"electrical resistivity|resistivity tomograph|\bert\b"),
    ("Pore structure / X-ray CT", r"pore (size|structure|throat|network|space)|micro-?ct\b|x-ray (computed )?tomograph"),
    ("Relaxation models", r"cole.cole|debye|warburg|relaxation time"),
    ("Contaminants (U, Tc, ...)", r"uranium|technetium|contaminant"),
    ("Electrical double layer", r"stern layer|double layer|electric(al)? double"),
    ("Remediation", r"remediat"),
    ("Iron minerals / sulfides", r"\biron\b|pyrite|magnetite|zero.valent|sulfide"),
    ("Complex conductivity", r"complex (electrical )?conductiv"),
    ("Microbial / biogeophysics", r"microb|bacteri|biofilm|biogeophys"),
    ("Mineral precipitation", r"precipitat"),
    ("Hanford / vadose zone", r"hanford|vadose"),
    ("Apatite / phosphate", r"apatite|phosphat"),
]
ABBREV = {"Geophysical Journal International": "Geophys. J. Int.",
          "Journal of Applied Geophysics": "J. Appl. Geophys.", "Water Resources Research": "Water Resour. Res.",
          "Near Surface Geophysics": "Near Surf. Geophys.", "Journal of Contaminant Hydrology": "J. Contam. Hydrol.",
          "Environmental Science & Technology": "Environ. Sci. Technol.",
          "Journal of Hazardous Materials": "J. Hazard. Mater.", "Geophysical Research Letters": "Geophys. Res. Lett.",
          "Journal of Geophysical Research Solid Earth": "J. Geophys. Res. Solid Earth"}
SOURCE_NAMES = {"oup": "Oxford Univ. Press", "legacy": "legacy collection", "scopus": "Scopus",
                "osti": "OSTI (DOE reports)", "wiley": "Wiley", "adams": "ADAMS (NRC)", "orphan": "unmatched PDFs"}


def main() -> int:
    if not CORPUS.exists():
        raise FileNotFoundError(f"corpus record not found: {CORPUS}")
    docs = [json.loads(line) for line in CORPUS.open(encoding="utf-8") if line.strip()]
    n = len(docs)
    print(f"{n} documents in {CORPUS}")

    # Two columns: bar panels carry long labels, which three columns cannot fit at this type size.
    fig, ax = plt.subplot_mosaic([["a", "b"], ["d", "e"], ["c", "f"]], figsize=(FULL_W, 8.6),
                                 layout="constrained", height_ratios=[1, 1.45, 1.0])
    fig.get_layout_engine().set(h_pad=0.08, w_pad=0.08, hspace=0.05, wspace=0.08)
    a, b, c, d, e, f = (ax[k] for k in "abcdef")

    # (a) documents per year
    years = collections.Counter(int(x["year"]) for x in docs if str(x["year"]).isdigit())
    undated = n - sum(years.values())
    early = sum(v for y, v in years.items() if y < 1980)
    span = list(range(1980, max(years) + 1))
    a.bar(span, [years.get(y, 0) for y in span], width=0.8, color=BLUE)
    a.set_xlim(1979, max(years) + 1)
    a.set_xlabel("Publication year")
    a.set_ylabel("Documents")
    a.set_title("By year", loc="left")
    a.text(0.03, 0.97, f"{n:,} documents\n{early} before 1980\n{undated} undated", transform=a.transAxes,
           fontsize=8, color=INK2, va="top")
    a.grid(axis="x", visible=False)
    tag(a, "a")
    write_csv("fig3a_corpus_years", ["year", "documents"],
              [["before 1980", early], ["undated", undated]] + [[y, years.get(y, 0)] for y in span])

    def hbar(ax, rows, title, letter, xlabel="Documents"):
        labels, vals = zip(*rows)
        ys = range(len(rows))
        ax.barh(ys, vals, color=BLUE, height=0.7)
        ax.set_yticks(list(ys), labels, fontsize=8.5)
        ax.invert_yaxis()
        ax.grid(axis="y", visible=False)
        ax.set_xlabel(xlabel)
        ax.set_title(title, loc="left")
        for y, v in zip(ys, vals):
            if v > 0.6 * max(vals):      # long bar: value inside its end, clear of the next panel
                ax.text(v, y, f"{v:g} ", va="center", ha="right", fontsize=7.5, color="white")
            else:
                ax.text(v, y, f" {v:g}", va="center", fontsize=7.5, color=INK2)
        ax.set_xlim(0, max(vals) * 1.32)
        tag(ax, letter)

    # (b) harvest source (a document can have several)
    src = collections.Counter(s for x in docs for s in x["_sources"]).most_common()
    hbar(b, [(SOURCE_NAMES.get(k, k), v) for k, v in src], "By harvest source", "b")
    write_csv("fig3b_corpus_sources", ["source", "documents"], src)

    # (c) metadata completeness
    fields = [("DOI", lambda x: bool(x["doi"])), ("year", lambda x: str(x["year"]).isdigit()),
              ("keywords", lambda x: bool(x["keywords"])), ("abstract", lambda x: len(x["abstract"]) > 50),
              ("journal", lambda x: bool(x["journal"]))]
    comp = [(k, round(100 * sum(fn(x) for x in docs) / n, 1)) for k, fn in fields]
    hbar(c, comp, "Metadata present", "e", "% of documents")
    c.set_xlim(0, 120)
    write_csv("fig3e_corpus_metadata", ["field", "percent_present"], comp)

    # (d) journals
    jr = collections.Counter(x["journal"] or "(no journal: reports, theses)" for x in docs)
    top = [(k, v) for k, v in jr.most_common() if not k.startswith("(")][:9]
    other = n - sum(v for _, v in top) - jr["(no journal: reports, theses)"]
    rows = top + [("other journals", other), ("no journal: reports, theses", jr["(no journal: reports, theses)"])]
    rows = [(ABBREV.get(k, k), v) for k, v in rows]
    hbar(d, rows, "By journal", "c")
    write_csv("fig3c_corpus_journals", ["journal", "documents"], rows)

    # (e) topics
    text = [(x["title"] + " " + x["abstract"] + " " + " ".join(x["keywords"])).lower() for x in docs]
    tcount = sorted(((name, sum(bool(re.search(pat, t)) for t in text), pat) for name, pat in TOPICS),
                    key=lambda r: -r[1])
    hbar(e, [(name, v) for name, v, _ in tcount], "Topics (keyword match)", "d")
    write_csv("fig3d_corpus_topics", ["topic", "documents", "pattern_on_title_abstract_keywords"], tcount)

    # (f) how the agent searches it
    f.axis("off")
    f.set_title("How the agent searches it", loc="left")
    lines = [
        ("search_keyword", "BM25 on content, title,\nauthors, keywords"),
        ("search_neural", "Titan Text Embed v2,\n1024-d cosine"),
        ("search_hybrid", "0.3 BM25 + 0.7 neural,\nmin-max normalized (default)"),
    ]
    y = 0.95
    for name, desc in lines:
        f.text(0.0, y, name, fontsize=8.5, fontweight="bold", family="DejaVu Sans Mono", va="top")
        f.text(0.0, y - 0.1, desc, fontsize=8, color=INK2, va="top")
        y -= 0.3
    f.text(0.0, y + 0.02, "Text, figure and table chunks in OpenSearch\nServerless. Returns citable chunks with\n"
                          "title, authors, DOI, page; never numbers.", fontsize=7.5, color=MUTED, va="top")
    tag(f, "f")

    save(fig, "fig3_literature_corpus")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
