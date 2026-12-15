#!/usr/bin/env python3
"""Rebuild wateq4f_PWN_fixed.dat from the copy phreeqpython ships.

Why this exists
---------------
wateq4f_PWN.dat is the only database shipped with phreeqpython that carries
phosphorus (PO4, Hydroxyapatite, Fluorapatite), which this project's column
chemistry needs.  The shipped copy has two independent defects:

1. It does not load.  PHREEQC reports three "Expecting log k" errors and aborts;
   every later query then answers "No database is loaded".  phreeqpython's
   load_database() stores the error count and never raises, so the failure only
   surfaces much later as a confusing runtime error.

2. It cannot compute specific conductance.  PHREEQC derives conductance from
   per-species diffusion coefficients (-dw).  wateq4f_PWN.dat defines -dw for
   only 9 species, none of them major ions, so Solution.sc returns 0.0 for
   every solution -- which would silently destroy the fluid-conductivity
   provenance this project depends on.

Both are repaired here from sources inside the phreeqpython package itself:
defect 1 from this file's own duplicate entries and conventions, defect 2 by
copying -dw values from vitens.dat for reactions the two databases define
identically (compared as order-independent sets of terms, since the two files
write the same reaction in different orders).  No thermodynamic or transport constant is supplied from memory.

Run:  python3 build_fixed_database.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _package_database_dir() -> Path:
    for base in (HERE.parent / ".venv", HERE.parent.parent / ".venv"):
        hits = sorted(base.glob("lib/python*/site-packages/phreeqpython/database"))
        if hits:
            return hits[0]
    raise SystemExit("phreeqpython database directory not found; is .venv present?")


def _decode(path: Path) -> list[str]:
    # vitens.dat holds a handful of latin-1 bytes, which also makes grep treat
    # it as binary.  Decode explicitly rather than guessing.
    return path.read_bytes().decode("latin-1").replace("\r\n", "\n").split("\n")


def _species_blocks(lines: list[str], section: str) -> list[tuple[int, str, list[int]]]:
    """(header_index, reaction_text, option_line_indices) for one keyword section."""
    try:
        start = next(i for i, l in enumerate(lines) if l.strip().upper().startswith(section))
    except StopIteration:
        return []
    end = len(lines)
    for i in range(start + 1, len(lines)):
        s = lines[i].strip()
        if s and not s.startswith("#") and re.match(r"^[A-Z][A-Z_]+\s*$", s):
            end = i
            break

    blocks: list[tuple[int, str, list[int]]] = []
    cur: tuple[int, str, list[int]] | None = None
    for i in range(start + 1, end):
        s = lines[i].strip()
        if not s or s.startswith("#"):
            continue
        if "=" in s and not s.startswith("-") and not re.match(r"(?i)^log_?k", s):
            if cur:
                blocks.append(cur)
            cur = (i, re.sub(r"\s+", " ", s.split("#")[0].strip()), [])
        elif cur is not None:
            cur[2].append(i)
    if cur:
        blocks.append(cur)
    return blocks


def _canonical(reaction: str) -> tuple:
    """A reaction as an order-independent multiset of (coefficient, species) per side.

    vitens.dat writes "PO4-3 + H+ = HPO4-2" where this file writes
    "H+ + PO4-3 = HPO4-2": the same reaction. Literal matching skipped every
    phosphate species, so their conductance stayed zero and a 10 mM Na2HPO4
    solution read 888 uS/cm against roughly 1.9 mS/cm measured. Terms are split
    on " + " (with spaces), which never occurs inside a charge such as "Ca+2".
    """
    def side(text: str) -> tuple:
        terms = []
        for term in re.split(r"\s\+\s", text.strip()):
            m = re.fullmatch(r"(\d+(?:\.\d+)?)?\s*(\S+)", term.strip())
            if not m:
                return (("?", text.strip()),)
            terms.append((float(m.group(1) or 1), m.group(2)))
        return tuple(sorted(terms, key=lambda t: (t[1], t[0])))
    if "=" not in reaction:
        return (reaction,)
    left, right = reaction.split("=", 1)
    return (side(left), side(right))


def main() -> int:
    pkg = _package_database_dir()
    src, donor = pkg / "wateq4f_PWN.dat", pkg / "vitens.dat"
    for p in (src, donor):
        if not p.exists():
            raise SystemExit(f"missing {p}")

    lines = _decode(src)
    edits: list[str] = []

    # ---- Defect 1: three valueless log_k lines abort the load ----------------
    def line_of(pat: str, around: int) -> int:
        for i in range(max(0, around - 4), min(len(lines), around + 4)):
            if lines[i] is not None and re.fullmatch(pat, lines[i].strip()):
                return i
        raise SystemExit(f"anchor {pat!r} not found near line {around}")

    # H3[As+3]O3 identity alias.  The sibling aliases ([N-3]H4+, [Fe+2]+2,
    # [Mn+2]+2, a few lines below) carry no log_k at all; follow that.
    i = line_of(r"log_k", 118)
    assert "H3[As+3]O3 = H3[As+3]O3" in lines[i - 1], lines[i - 1]
    lines[i] = None
    edits.append("dropped the valueless `log_k` under H3[As+3]O3 = H3[As+3]O3 "
                 "(its sibling identity aliases define none either)")

    # [N-3]H4SO4- is the redox-uncoupled twin of NH4SO4-, defined later in this
    # same file with log_k 1.11 and an identical -gamma.  Take the value there.
    i = line_of(r"-log_k", 184)
    assert "[N-3]H4+ + SO4-2 = [N-3]H4SO4-" in lines[i - 1], lines[i - 1]
    twin = next(j for j, l in enumerate(lines)
                if l is not None and l.strip().startswith("NH4+ + SO4-2 = NH4SO4-"))
    log_k = next(l.split()[-1] for l in lines[twin:twin + 4]
                 if l is not None and re.match(r"(?i)^\s*-?log_?k\s+\S", l))
    assert log_k == "1.11", log_k
    lines[i] = f"\t-log_k\t{log_k}"
    edits.append(f"supplied log_k {log_k} for [N-3]H4SO4- from NH4SO4- at line {twin + 1} of this file")

    # [N-3]H3(g): empty -log_k followed by -analytic.  Sibling gas phases
    # (Oxg, Hdg, [C-4]H4) carry -analytic and no log_k.
    i = line_of(r"-log_k", 2057)
    assert "[N-3]H3 = [N-3]H3" in lines[i - 1], lines[i - 1]
    assert "-analytic" in lines[i + 1], lines[i + 1]
    lines[i] = None
    edits.append("dropped the valueless `-log_k` under [N-3]H3(g); the -analytic "
                 "line below it supplies the temperature dependence")

    # Ntg(g) option line missing its leading hyphen, unlike every sibling.
    i = next(j for j, l in enumerate(lines) if l is not None and re.match(r"\s+T_c\s", l))
    lines[i] = lines[i].replace("T_c", "-T_c", 1)
    edits.append("restored the leading hyphen on Ntg(g)'s `T_c` option")

    lines = [l for l in lines if l is not None]

    # ---- Defect 2: port -dw so specific conductance can be computed ---------
    donor_lines = _decode(donor)
    donor_dw: dict[str, str] = {}
    for _, reaction, opts in _species_blocks(donor_lines, "SOLUTION_SPECIES"):
        for j in opts:
            if re.match(r"\s*-dw\s", donor_lines[j]):
                donor_dw.setdefault(_canonical(reaction), donor_lines[j].split("#")[0].rstrip())
                break

    insertions: list[tuple[int, str]] = []
    ported: list[str] = []
    for header, reaction, opts in _species_blocks(lines, "SOLUTION_SPECIES"):
        if _canonical(reaction) not in donor_dw:
            continue
        if any(re.match(r"\s*-dw\s", lines[j]) for j in opts):
            continue
        anchor = opts[-1] if opts else header
        insertions.append((anchor, donor_dw[_canonical(reaction)]))
        ported.append(reaction)

    for anchor, text in sorted(insertions, reverse=True):
        lines.insert(anchor + 1, text)

    if not any(r.startswith("Na+ =") for r in ported):
        raise SystemExit("Na+ did not receive a -dw value; conductance would stay 0")
    for needed in ("HPO4-2", "H2PO4-"):
        if not any(r.split("=")[-1].strip() == needed for r in ported):
            raise SystemExit(f"{needed} did not receive a -dw value; phosphate water "
                             f"would read about half its conductance")
    edits.append(f"copied -dw (diffusion coefficients) from vitens.dat for {len(ported)} "
                 "species whose reaction this file defines identically, so PHREEQC "
                 "can compute specific conductance")

    header = [
        "# wateq4f_PWN.dat -- corrected copy.  GENERATED, do not edit by hand.",
        "# Rebuild with: python3 database/build_fixed_database.py",
        "#",
        f"# Source: {src.name} as shipped inside phreeqpython ({src.stat().st_size} bytes).",
        "# Donor for diffusion coefficients: vitens.dat from the same package.",
        "#",
        "# The shipped copy fails to load (three 'Expecting log k' errors) and cannot",
        "# compute specific conductance.  Corrections applied, each sourced from the",
        "# two files above and never supplied from outside them:",
        *[f"#   - {e}" for e in edits],
        "#",
        "# Still absent, and deliberately NOT added: pyrophosphate (P2O7).  A solution",
        "# containing it cannot be modelled with this database.",
        "#",
    ]

    out = HERE / "wateq4f_PWN_fixed.dat"
    out.write_bytes(("\n".join(header + lines)).encode("latin-1"))
    print(f"wrote {out} ({out.stat().st_size} bytes)")
    for e in edits:
        print(f"  - {e}")
    print(f"  ported -dw for: {', '.join(ported[:8])}{' ...' if len(ported) > 8 else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
