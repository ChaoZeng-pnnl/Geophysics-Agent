#!/usr/bin/env python3
"""Draw the paper's diagram figures: 2 (workflow), 4 and 5 (tool inventories).

Figure 2 reuses report/figures/make_figures.py -- its node/edge model, its
AWS-category tiles and its white line-art icons -- so it matches the
presentation architecture figure, and is written both as SVG and as an
editable .drawio. Figures 4 and 5 are read from the services' own
registration code (mcp_server.py): every registered tool must land in exactly
one group, or this script fails, so the inventory cannot drift from what is
deployed.

PNG and PDF are rendered from the SVG with rsvg-convert. Titles live in the
captions, not in the images.

Usage (any Python 3, no third-party packages):
  python3 report/paper/figures/schematics.py
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent                       # Chao_TEST
OUT = HERE / "out"
sys.path.insert(0, str(ROOT / "report" / "figures"))

import make_figures as mf  # noqa: E402
from make_figures import Edge, Figure, Node  # noqa: E402

# Extra icons, on the same 24-unit grid and stroke style as make_figures.ICONS.
mf.ICONS.update({
    "book":    ('<path d="M3 5.5 c3 -1.2 6 -1.2 9 0.8 c3 -2 6 -2 9 -0.8 v13 c-3 -1.2 -6 -1.2 -9 0.8 '
                'c-3 -2 -6 -2 -9 -0.8 Z"/><path d="M12 6.3 v13"/>'),
    "balance": ('<path d="M12 3.5 v16 M7 20 h10 M4.5 7 h15"/>'
                '<path d="M4.5 7 l-2.5 6 h5 Z M19.5 7 l-2.5 6 h5 Z"/>'),
    "shield":  ('<path d="M12 3 l7.5 3 v5.5 c0 4.6 -3.2 8.2 -7.5 9.5 c-4.3 -1.3 -7.5 -4.9 -7.5 -9.5 '
                'V6 Z"/><path d="M8.6 12.2 l2.4 2.4 l4.6 -4.8"/>'),
    "drop":    '<path d="M12 3 c3.5 4.6 6 8 6 11 a6 6 0 0 1 -12 0 c0 -3 2.5 -6.4 6 -11 Z"/>',
    "doc":     ('<path d="M6 2.8 h8.5 l4 4 v14.4 h-12.5 Z M14.5 2.8 v4 h4"/>'
                '<path d="M8.8 11.5 h6.5 M8.8 14.8 h6.5 M8.8 18 h4"/>'),
    "user":    '<circle cx="12" cy="8" r="3.8"/><path d="M4.5 20.5 c0.8 -4.3 3.8 -6.6 7.5 -6.6 s6.7 2.3 7.5 6.6"/>',
})


def _render(fig: Figure, svg: str, drawio: bool = True) -> None:
    OUT.mkdir(exist_ok=True)
    svg_path = OUT / f"{fig.key}.svg"
    svg_path.write_text(svg, encoding="utf-8")
    if drawio:
        (OUT / f"{fig.key}.drawio").write_text(mf.render_drawio(fig), encoding="utf-8")
    for fmt, extra in (("png", ["-z", "2"]), ("pdf", [])):
        subprocess.run(["rsvg-convert", "-f", fmt, *extra, "-o", str(OUT / f"{fig.key}.{fmt}"), str(svg_path)],
                       check=True, timeout=60)
    print(f"  {fig.key}")


def _strip_title(svg: str) -> str:
    """Drop the empty title/subtitle text the shared renderer always writes."""
    return re.sub(r'<text x="28" y="(34|55)"[^>]*></text>', "", svg)


# ==========================================================================
# Figure 2 -- the overall workflow
# ==========================================================================

def figure2(n_char: int, n_model: int, n_lit: int) -> Figure:
    T = 70
    f = Figure(key="fig2_workflow", title="", subtitle="", width=1320, height=900)

    f.groups = [
        mf.Group("g_sys", 20, 14, 1280, 600, "The deployed assistant"),
        mf.Group("g_flow", 20, 640, 1280, 245, "How a column is interpreted: the questions in order"),
    ]
    f.nodes = [
        # researcher and data path
        Node("user", 60, 300, T, T, ["Researcher", "question · uploads"],
             "aws_int", "tile", 11.0, True, "center", False, "user", "below"),
        Node("landing", 330, 66, T, T, ["Uploaded files", "S3 landing zone"],
             "aws_storage", "tile", 11.0, True, "center", False, "folder", "below"),
        Node("etl", 560, 66, T, T, ["ETL pipeline", "parse · validate · provenance"],
             "aws_compute", "tile", 11.0, True, "center", False, "pipeline", "below"),
        Node("store", 790, 66, T, T, ["Curated store", "Parquet · Athena"],
             "aws_storage", "tile", 11.0, True, "center", False, "bucket", "right"),
        # agent plane
        Node("frontend", 190, 275, 190, 120, ["Web frontend", "chat · upload · figures"],
             "agent_box", "agent", 12.0, True, "center", False, "monitor"),
        Node("agent", 430, 255, 230, 160, ["Geophysics agent", "LangGraph ReAct loop",
                                           "plans · calls tools · explains"],
             "agent_box", "agent", 12.5, True, "center", False, "chip"),
        Node("char", 735, 200, 240, 104, ["Characterization", f"{n_char} tools"],
             "agent_box", "agent", 12.0, True, "center", False, "chip"),
        Node("model", 735, 334, 240, 104, ["Modeling", f"{n_model} tools"],
             "agent_box", "agent", 12.0, True, "center", False, "chip"),
        Node("lit", 735, 468, 240, 104, ["Literature", f"{n_lit} tools"],
             "agent_box", "agent", 12.0, True, "center", False, "chip"),
        # backing resources
        Node("fit", 1040, 216, T, T, ["Relaxation fitting", "Cole-Cole · Kramers-Kronig"],
             "aws_ml", "tile", 11.0, True, "center", False, "chart", "right"),
        Node("phreeqc", 1040, 318, T, T, ["PHREEQC", "speciation · fluid state"],
             "aws_db", "tile", 11.0, True, "center", False, "flask", "right"),
        Node("pnm", 1040, 410, T, T, ["Pore-scale and column models", "OpenPNM · EDL · exchange transport"],
             "aws_ml", "tile", 11.0, True, "center", False, "network", "right"),
        Node("corpus", 1040, 502, T, T, ["Corpus search", "1,652 documents"],
             "aws_analytics", "tile", 11.0, True, "center", False, "search", "right"),
        # model plane
        Node("llm", 430, 470, T, T, ["Claude Sonnet 5.5", "Amazon Bedrock"],
             "aws_ml", "tile", 11.0, True, "center", False, "sparkle", "below"),
        Node("sandbox", 590, 470, T, T, ["Code sandbox", "AgentCore · analysis · plots"],
             "aws_compute", "tile", 11.0, True, "center", False, "terminal", "below"),

        # ---- the interpretation sequence --------------------------------
        Node("q1", 60, 690, T, T, ["Q1  Trust", "fit σ″ spectra; τ resolved?",
                                   "Seigel m; between-run scatter"],
             "aws_ml", "tile", 10.5, True, "center", False, "chart", "below"),
        Node("q3a", 270, 690, T, T, ["Q3  Pore fluid", "per stage: protocol, effluent",
                                     "or bulk σ′ → PHREEQC"],
             "aws_db", "tile", 10.5, True, "center", False, "drop", "below"),
        Node("q3b", 480, 690, T, T, ["Q3  Fluid or surface", "m·σw budget; fluid-only m",
                                     "with Σs ∝ Iᵇ, b fitted"],
             "aws_db", "tile", 10.5, True, "center", False, "balance", "below"),
        Node("q4", 690, 690, T, T, ["Q4  Robustness", "fluid error × b × reference;",
                                    "m repeatability needed"],
             "aws_analytics", "tile", 10.5, True, "center", False, "shield", "below"),
        Node("q25", 900, 690, T, T, ["Q2, Q5  Model", "calibrate · fit · degeneracy;",
                                     "what to measure next"],
             "aws_ml", "tile", 10.5, True, "center", False, "network", "below"),
        Node("report", 1110, 690, T, T, ["Answer", "observations · model results ·",
                                         "interpretation, with conditions"],
             "aws_int", "tile", 10.5, True, "center", False, "doc", "below"),
    ]
    f.edges = [
        Edge("user", "e", "frontend", "w", "", bidir=True),
        Edge("frontend", "n:0.3", "landing", "w", "", waypoints=[(247, 101)]),
        Edge("landing", "e", "etl", "w"),
        Edge("etl", "e", "store", "w"),
        Edge("store", "s", "char", "n:0.6", "", bidir=True),
        Edge("frontend", "e", "agent", "w", "", bidir=True),
        Edge("agent", "e:0.2", "char", "w", "", bidir=True),
        Edge("agent", "e:0.55", "model", "w", "", bidir=True),
        Edge("agent", "e:0.88", "lit", "w", "", bidir=True),
        Edge("char", "e", "fit", "w", "", bidir=True),
        Edge("model", "e:0.3", "phreeqc", "w", "", bidir=True),
        Edge("model", "e:0.75", "pnm", "w", "", bidir=True),
        Edge("lit", "e", "corpus", "w", "", bidir=True),
        Edge("agent", "s:0.15", "llm", "n", "", bidir=True),
        Edge("agent", "s:0.85", "sandbox", "n", "", bidir=True),
        Edge("q1", "e", "q3a", "w"),
        Edge("q3a", "e", "q3b", "w"),
        Edge("q3b", "e", "q4", "w"),
        Edge("q4", "e", "q25", "w"),
        Edge("q25", "e", "report", "w"),
    ]
    f.notes = [
        (60, 603, "Every number comes from a tool; the language model plans, calls tools and explains. "
                  "Colour follows the AWS service categories."),
        (60, 850, "At any step the answer may be 'undetermined' (an unresolved τ, an m within 2σ of zero, "
                  "a verdict that holds in fewer than 90% of input variations) and is reported as such.\n"
                  "Literature retrieval supplies the protocol behind step 2 and the citations in the answer; "
                  "it never supplies a number."),
    ]
    return f


# ==========================================================================
# Figures 4 and 5 -- tool inventories, read from the services' registrations
# ==========================================================================

def registered(server: Path, prefix: str) -> dict:
    src = server.read_text(encoding="utf-8")
    pat = re.compile(r'name="(' + re.escape(prefix) + r'[a-z_]+)",\s*annotations=\{"title":\s*"([^"]+)"\}')
    tools = {m.group(1)[len(prefix):]: m.group(2) for m in pat.finditer(src)}
    if not tools:
        raise ValueError(f"no tools found in {server}")
    return tools


CHAR_GROUPS = [
    ("Find and read data", "folder", "aws_storage",
     ["list_datasets", "list_runs", "get_run_metadata", "get_monitoring_series", "get_digitized_series",
      "export_sip_spectrum"],
     "From the curated store only; the cell constant comes from the upload's metadata."),
    ("Quality control", "shield", "aws_analytics", ["run_kk_check"],
     "A frequency trim is returned as a recorded exclusion, never applied silently."),
    ("Fit the complex spectrum", "chart", "aws_ml",
     ["fit_cole_cole_model", "auto_select_cole_cole_model", "fit_pelton_cole_cole_model",
      "fit_havriliak_negami_model"],
     "Parameters with ±1σ; a value resting on a bound is flagged."),
    ("Fit σ″ and judge repeatability", "chart", "aws_ml",
     ["fit_sigma_imag_spectrum", "fit_sigma_imag_series", "series_reproducibility"],
     "τ only when the peak is in band and resolved; Seigel m; between-run scatter."),
    ("Model-free features", "search", "aws_analytics", ["extract_sip_features"],
     "σ″ peak and its frequency, phase peak, normalized chargeability."),
    ("Whole series in one call", "pipeline", "aws_compute", ["qc_series", "fit_series", "features_series"],
     "Run concurrently; failed runs are named, not dropped."),
]

MODEL_GROUPS = [
    ("Aqueous geochemistry (PHREEQC)", "flask", "aws_db",
     ["run_phreeqc_speciation", "simulate_equilibrium_precipitation", "fluid_state_from_conductivity"],
     "A saturation index is a model result, never evidence of precipitation."),
    ("Pore-scale forward model", "network", "aws_ml",
     ["build_pore_network", "estimate_sip_parameters", "simulate_mineral_precipitation_effect",
      "couple_phreeqc_to_sip", "interpret_sip_mechanism"],
     "τ = r²/2D_eff, m = Σs/(σw r/3 + Σs); τ and c read off the model's own spectrum."),
    ("Calibration and misfit", "chart", "aws_ml",
     ["column_calibration", "compare_sip_prediction_to_observation", "pore_size_constraint"],
     "Misfit in σ, weighted by between-run scatter where it exists."),
    ("Pore fluid and time axis", "drop", "aws_db",
     ["fluid_from_bulk_conductivity", "build_observation_timeline", "reconcile_time_axis"],
     "A per-stage fluid from the protocol is preferred; an inferred axis is never a measurement."),
    ("Fluid or surface", "balance", "aws_db",
     ["confounder_budget", "fluid_only_chargeability", "fit_surface_salinity_exponent",
      "pool_surface_salinity_exponent"],
     "Stages with m within 2σ of zero are listed but left out of the fold-change."),
    ("Robustness", "shield", "aws_analytics",
     ["timeline_sensitivity", "stage_fluid_robustness", "chargeability_error_tolerance"],
     "A verdict is robust at ≥ 90% of variations, and carries the m repeatability it needs."),
    ("Inversion and design", "search", "aws_compute",
     ["fit_forward_to_stages", "estimate_forward_parameters", "rank_next_measurements"],
     "Degeneracies are reported; a held parameter is never reported as recovered."),
    ("Column transport and SIP coupling", "pipeline", "aws_compute",
     ["simulate_cation_exchange", "calibrate_sip_reference", "calibrate_sip_reference_spectrum",
      "predict_sip_from_column_state", "predict_sip_spectrum_from_column_state", "electrode_segment_positions",
      "predict_sip_over_electrode_segment", "fit_tau_salinity_exponent", "fit_sorbed_surface_sensitivity"],
     "σ″ follows the simulated pore water and exchange sites; QC-excluded frequencies are listed, not dropped."),
]


def inventory(key: str, service: str, tools: dict, groups, footer: str, columns) -> str:
    """Tool cards in three columns, sized for print at full page width.

    The canvas is 1200 px, so at 7.2 in a 14 px font prints at about 6 pt.
    `columns` lists the group indices for each column, in reading order.
    """
    import textwrap

    placed = [t for g in groups for t in g[3]]
    missing = sorted(set(tools) - set(placed))
    unknown = sorted(set(placed) - set(tools))
    doubled = sorted({t for t in placed if placed.count(t) > 1})
    if missing or unknown or doubled:
        raise ValueError(f"{key}: unplaced {missing}, not registered {unknown}, listed twice {doubled}")
    if sorted(i for col in columns for i in col) != list(range(len(groups))):
        raise ValueError(f"{key}: columns must place every group exactly once")

    W, margin, gap = 1200, 14, 14
    col_w = (W - 2 * margin - 2 * gap) / 3
    indent, wrap_desc, wrap_note = 44, 50, 54
    name_h, line_h, head_h, pad = 18, 17, 40, 10

    def card_height(g):
        rows = sum(name_h + line_h * len(textwrap.wrap(tools[t], wrap_desc)) + 4 for t in g[3])
        return head_h + rows + line_h * len(textwrap.wrap(g[4], wrap_note)) + pad + 6

    col_h = [sum(card_height(groups[i]) for i in col) + gap * (len(col) - 1) for col in columns]
    top = 46
    H = top + max(col_h) + 40
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H:.0f}" '
             f'viewBox="0 0 {W} {H:.0f}" font-family="{mf.FONT}">',
             f'<rect width="{W}" height="{H:.0f}" fill="#FFFFFF"/>',
             f'<text x="{margin}" y="28" font-size="19" font-weight="700" fill="#1A2327">{escape(service)} '
             f'<tspan font-weight="400" fill="#546E7A">— {len(tools)} tools</tspan></text>']
    for ci, col in enumerate(columns):
        x, y = margin + ci * (col_w + gap), top
        for gi in col:
            name, icon, role, members, note = groups[gi]
            h = card_height(groups[gi])
            fill = mf.PALETTE[role][0]
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{col_w:.1f}" height="{h:.1f}" rx="7" '
                         f'fill="#FFFFFF" stroke="#CFD8DC" stroke-width="1.2"/>')
            parts.append(f'<rect x="{x + 8:.1f}" y="{y + 7:.1f}" width="28" height="28" rx="5" fill="{fill}"/>'
                         + mf._icon_svg(icon, x + 22, y + 21, 18))
            parts.append(f'<text x="{x + indent:.1f}" y="{y + 27:.1f}" font-size="15.5" font-weight="700" '
                         f'fill="#232F3E">{escape(name)} <tspan font-weight="400" fill="#78909C">'
                         f'· {len(members)}</tspan></text>')
            ty = y + head_h
            for t in members:
                parts.append(f'<text x="{x + indent:.1f}" y="{ty + 14:.1f}" font-size="14" font-weight="600" '
                             f'font-family="DejaVu Sans Mono,Menlo,monospace" fill="#263238">{escape(t)}</text>')
                ty += name_h
                for ln in textwrap.wrap(tools[t], wrap_desc):
                    parts.append(f'<text x="{x + indent:.1f}" y="{ty + 13:.1f}" font-size="13" '
                                 f'fill="#546E7A">{escape(ln)}</text>')
                    ty += line_h
                ty += 4
            note_lines = textwrap.wrap(note, wrap_note)
            parts.append(f'<rect x="{x + indent:.1f}" y="{ty + 3:.1f}" width="3" height="{line_h * len(note_lines) - 2}" '
                         f'fill="{fill}"/>')
            for ln in note_lines:
                parts.append(f'<text x="{x + indent + 9:.1f}" y="{ty + 15:.1f}" font-size="12.5" '
                             f'font-style="italic" fill="#37474F">{escape(ln)}</text>')
                ty += line_h
            y += h + gap
    parts.append(f'<text x="{margin}" y="{H - 16:.0f}" font-size="12" fill="#607D8B">{escape(footer)}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


# ==========================================================================
# Workflow in detail -- one row per step, same icons as Figure 2
# ==========================================================================

# (title, question, icon, role, tools as (service, name), produces, stops)
DETAIL_STEPS = [
    ("Q1  Trust", "Which observables can I use?", "chart", "aws_ml",
     [("c", "run_kk_check"), ("c", "qc_series"), ("c", "fit_sigma_imag_series"), ("c", "fit_series"),
      ("c", "series_reproducibility"), ("c", "extract_sip_features")],
     ["τ, c and Seigel m per stage, each with ±1σ",
      "a resolved / not-resolved flag on every τ",
      "between-run scatter, where replicates exist"],
     ["τ is not quoted when the peak lies outside the band or its error exceeds half its value",
      "frequency trims are recorded as exclusions, never applied silently",
      "without replicates, errors are labelled single-fit"]),
    ("Q3  Pore fluid", "Which water did each stage see?", "drop", "aws_db",
     [("c", "get_digitized_series"), ("c", "get_monitoring_series"), ("m", "fluid_from_bulk_conductivity"),
      ("m", "fluid_state_from_conductivity"), ("m", "build_observation_timeline"), ("m", "reconcile_time_axis")],
     ["σw and ionic strength per stage (PHREEQC)",
      "the source of each: protocol, effluent window or bulk σ′",
      "bulk-derived fluid checked against effluent; F against the lab value"],
     ["no flow-rate time axis is inferred across a static period",
      "an inferred axis is always labelled as not a measurement",
      "a lab formation factor is a comparison, not a substitute"]),
    ("Q3  Fluid or surface", "Did the solid change, or only the water?", "balance", "aws_db",
     [("m", "confounder_budget"), ("m", "fit_surface_salinity_exponent"), ("m", "pool_surface_salinity_exponent"),
      ("m", "fluid_only_chargeability")],
     ["m·σw per stage: flat if only the water changed",
      "b in Σs ∝ Iᵇ, fitted across an injection step",
      "each stage's distance from the fluid-alone prediction, in σ"],
     ["an m within 2σ of zero is left out of the fold-change",
      "fewer than two determined stages: 'undetermined'",
      "b = 0 and b = 0.5 disagree, b unmeasured: 'depends on surface scaling'"]),
    ("Q4  Robustness", "Does the verdict survive what I did not measure?", "shield", "aws_analytics",
     [("m", "stage_fluid_robustness"), ("m", "timeline_sensitivity"), ("m", "chargeability_error_tolerance")],
     ["verdict fractions over fluid ±1σ × b × reference stage",
      "the error multiple at which each verdict flips",
      "the m repeatability the verdict needs, against near-repeat stages"],
     ["a verdict holding in fewer than 90% of runs is reported as unsettled",
      "a residual in σ is never quoted without its repeatability condition"]),
    ("Q2, Q5  Model", "What do the data determine, and what next?", "network", "aws_ml",
     [("m", "column_calibration"), ("m", "estimate_sip_parameters"), ("m", "compare_sip_prediction_to_observation"),
      ("m", "fit_forward_to_stages"), ("m", "pore_size_constraint"), ("m", "rank_next_measurements")],
     ["predicted against observed τ and m, misfit in σ",
      "pore radius, D_eff and Σs, each identifiable or not",
      "the next measurement ranked by information gained"],
     ["r²/D_eff and Σs/r degeneracies are reported, not hidden",
      "a held parameter is never reported as recovered",
      "spectra outside the model's width range are not fitted"]),
    ("Answer", "What can I say, and on what condition?", "doc", "aws_int",
     [("l", "search_hybrid"), ("l", "search_keyword"), ("l", "search_neural")],
     ["observations, model results and interpretation kept apart",
      "every number traced to the tool that produced it",
      "citations to the retrieved chunks; conditions and limits"],
     ["no number from the language model or the literature",
      "no mineral identity from SIP alone; a saturation index is not proof of precipitation"]),
]


def workflow_detail(char_tools: dict, model_tools: dict, lit_tools: set) -> str:
    import textwrap

    known = {"c": set(char_tools), "m": set(model_tools), "l": lit_tools}
    bad = [n for st in DETAIL_STEPS for svc, n in st[4] if n not in known[svc]]
    if bad:
        raise ValueError(f"workflow detail names tools that are not registered: {bad}")

    W, margin = 1250, 14
    tile, x_step = 58, margin + 76
    cols = [("Asks", x_step, 230), ("Tools", x_step + 244, 300), ("Produces", x_step + 558, 290),
            ("Stops or refuses when", x_step + 862, W - margin - (x_step + 862))]
    line_h, gap, head = 17, 26, 34
    wrap_c = {"Produces": 45, "Stops or refuses when": 43}
    prefix = {"c": "characterization__", "m": "modeling_", "l": ""}

    def bullets(items, width):
        out = []
        for it in items:
            lines = textwrap.wrap(it, width)
            out.append(lines)
        return out

    rows = []
    for st in DETAIL_STEPS:
        prod = bullets(st[5], wrap_c["Produces"])
        stop = bullets(st[6], wrap_c["Stops or refuses when"])
        n_lines = max(2 + len(textwrap.wrap(st[1], 30)), len(st[4]),
                      sum(len(b) for b in prod) + len(prod) * 0.3, sum(len(b) for b in stop) + len(stop) * 0.3)
        rows.append((st, prod, stop, max(tile + 8, n_lines * line_h + 2)))
    H = head + sum(r[3] for r in rows) + gap * (len(rows) - 1) + 40

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H:.0f}" viewBox="0 0 {W} {H:.0f}" '
           f'font-family="{mf.FONT}">', f'<rect width="{W}" height="{H:.0f}" fill="#FFFFFF"/>',
           '<defs><marker id="dn" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
           'orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="#37474F"/></marker></defs>']
    for name, x, w in cols:
        out.append(f'<text x="{x}" y="22" font-size="13" font-weight="700" letter-spacing="0.6" fill="#546E7A">'
                   f'{escape(name.upper())}</text>')
    y = head
    for i, (st, prod, stop, h) in enumerate(rows):
        title, question, icon, role, tools = st[:5]
        fill = mf.PALETTE[role][0]
        out.append(f'<rect x="{margin + 66}" y="{y - 6:.1f}" width="{W - margin * 2 - 66}" height="{h + 8:.1f}" rx="8" '
                   f'fill="{"#FAFAFA" if i % 2 == 0 else "#FFFFFF"}" stroke="#E0E4E7" stroke-width="1"/>')
        out.append(f'<rect x="{margin}" y="{y:.1f}" width="{tile}" height="{tile}" rx="6" fill="{fill}"/>'
                   + mf._icon_svg(icon, margin + tile / 2, y + tile / 2, tile * 0.56))
        if i < len(rows) - 1:
            out.append(f'<path d="M {margin + tile / 2} {y + tile + 4:.1f} V {y + h + gap - 4:.1f}" stroke="#37474F" '
                       f'stroke-width="1.5" fill="none" marker-end="url(#dn)"/>')
        # Asks
        x, w = cols[0][1], cols[0][2]
        out.append(f'<text x="{x}" y="{y + 16:.1f}" font-size="15" font-weight="700" fill="#232F3E">{escape(title)}</text>')
        for k, ln in enumerate(textwrap.wrap(question, 30)):
            out.append(f'<text x="{x}" y="{y + 36 + k * line_h:.1f}" font-size="13" font-style="italic" '
                       f'fill="#37474F">{escape(ln)}</text>')
        # Tools
        x = cols[1][1]
        for k, (svc, n) in enumerate(tools):
            out.append(f'<text x="{x}" y="{y + 14 + k * line_h:.1f}" font-size="12.5" font-weight="600" '
                       f'font-family="DejaVu Sans Mono,Menlo,monospace" fill="#263238">{escape(n)}</text>')
        # Produces / stops, as bullets
        for (name, cx, cw), items, colour in ((cols[2], prod, fill), (cols[3], stop, "#90A4AE")):
            ty = y + 14
            for lines in items:
                out.append(f'<circle cx="{cx + 3}" cy="{ty - 4:.1f}" r="2.6" fill="{colour}"/>')
                for ln in lines:
                    out.append(f'<text x="{cx + 12}" y="{ty:.1f}" font-size="13" fill="#37474F">{escape(ln)}</text>')
                    ty += line_h
                ty += line_h * 0.3
        y += h + gap
    out.append(f'<text x="{margin}" y="{H - 14:.0f}" font-size="12" fill="#607D8B">Tool names as registered in the '
               f'three services; the build fails if any is renamed or removed. Steps run top to bottom: the forward '
               f'fit (Q2, Q5) needs the per-stage fluid from Q3.</text>')
    out.append("</svg>")
    return "\n".join(out)


# ==========================================================================
# Workflow, slide version -- 16:9, four short lines per step
# ==========================================================================

SLIDE_STEPS = [
    ("Q1  Trust", "Which numbers can I use?", "chart", "aws_ml",
     [("c", "fit_sigma_imag_series"), ("c", "series_reproducibility")],
     "τ, c, m ± 1σ; is τ resolved?", "τ outside the band is not quoted"),
    ("Q3  Pore fluid", "Which water did each stage see?", "drop", "aws_db",
     [("m", "fluid_from_bulk_conductivity"), ("m", "fluid_state_from_conductivity")],
     "σw and ionic strength per stage", "no time axis across a static period"),
    ("Q3  Fluid or surface", "Did the solid change, or only the water?", "balance", "aws_db",
     [("m", "confounder_budget"), ("m", "fluid_only_chargeability")],
     "each stage against the fluid alone, in σ", "an m within 2σ of zero is left out"),
    ("Q4  Robustness", "Does it survive what I did not measure?", "shield", "aws_analytics",
     [("m", "stage_fluid_robustness"), ("m", "chargeability_error_tolerance")],
     "verdict fractions; m repeatability needed", "below 90% of runs: unsettled"),
    ("Q2, Q5  Model", "What is determined, and what next?", "network", "aws_ml",
     [("m", "fit_forward_to_stages"), ("m", "rank_next_measurements")],
     "identifiable parameters; next measurement", "degeneracies reported, not hidden"),
    ("Answer", "What can I say, on what condition?", "doc", "aws_int",
     [("l", "search_hybrid")],
     "observations · model results · interpretation", "no number from the language model"),
]


def workflow_slide(char_tools: dict, model_tools: dict, lit_tools: set) -> str:
    import textwrap

    known = {"c": set(char_tools), "m": set(model_tools), "l": lit_tools}
    bad = [n for st in SLIDE_STEPS for svc, n in st[4] if n not in known[svc]]
    if bad:
        raise ValueError(f"workflow slide names tools that are not registered: {bad}")

    W, H, n = 1600, 900, len(SLIDE_STEPS)
    margin, tile = 36, 128
    col = (W - 2 * margin) / n
    top = 168
    # A fixed grid, so every column's blocks line up whatever their length.
    y_title, y_q, y_rule, y_tools, y_bullets = top + tile + 54, top + tile + 94, top + tile + 162, \
        top + tile + 196, top + tile + 282
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'font-family="{mf.FONT}">', f'<rect width="{W}" height="{H}" fill="#FFFFFF"/>',
           '<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" '
           'orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="#37474F"/></marker></defs>',
           f'<text x="{margin}" y="72" font-size="40" font-weight="700" fill="#1A2327">How a column is '
           f'interpreted</text>',
           f'<text x="{margin}" y="116" font-size="23" fill="#546E7A">Every number comes from a tool; '
           f'any step can stop with "undetermined"</text>']
    for i, (title, q, icon, role, tools, produces, stops) in enumerate(SLIDE_STEPS):
        cx = margin + col * (i + 0.5)
        fill = mf.PALETTE[role][0]
        out.append(f'<rect x="{cx - tile / 2:.1f}" y="{top}" width="{tile}" height="{tile}" rx="12" fill="{fill}"/>'
                   + mf._icon_svg(icon, cx, top + tile / 2, tile * 0.56))
        if i < n - 1:
            out.append(f'<path d="M {cx + tile / 2 + 8:.1f} {top + tile / 2} H {cx + col - tile / 2 - 10:.1f}" '
                       f'stroke="#37474F" stroke-width="2.8" marker-end="url(#ar)"/>')
        out.append(f'<text x="{cx:.1f}" y="{y_title}" font-size="27" font-weight="700" fill="#232F3E" '
                   f'text-anchor="middle">{escape(title)}</text>')
        for k, ln in enumerate(textwrap.wrap(q, 21)):
            out.append(f'<text x="{cx:.1f}" y="{y_q + k * 27}" font-size="21" font-style="italic" fill="#37474F" '
                       f'text-anchor="middle">{escape(ln)}</text>')
        out.append(f'<line x1="{cx - col / 2 + 16:.1f}" y1="{y_rule}" x2="{cx + col / 2 - 16:.1f}" y2="{y_rule}" '
                   f'stroke="#E0E4E7" stroke-width="1.8"/>')
        for k, (svc, t) in enumerate(tools):
            size = 15.5 if len(t) <= 24 else 14
            out.append(f'<text x="{cx:.1f}" y="{y_tools + k * 28}" font-size="{size}" font-weight="600" '
                       f'text-anchor="middle" font-family="DejaVu Sans Mono,Menlo,monospace" fill="#263238">'
                       f'{escape(t)}</text>')
        for y, label, text, colour in ((y_bullets, "→", produces, fill), (y_bullets + 112, "✕", stops, "#90A4AE")):
            out.append(f'<text x="{cx - col / 2 + 20:.1f}" y="{y}" font-size="23" font-weight="700" '
                       f'fill="{colour}">{label}</text>')
            for ln in textwrap.wrap(text, 21):
                out.append(f'<text x="{cx - col / 2 + 48:.1f}" y="{y}" font-size="20.5" fill="#37474F">'
                           f'{escape(ln)}</text>')
                y += 27
    out.append(f'<text x="{margin + 20}" y="{H - 34}" font-size="20" fill="#607D8B">'
               f'<tspan font-weight="700">→</tspan>  produces'
               f'<tspan dx="40" font-weight="700">✕</tspan>  stops or refuses when</text>')
    out.append("</svg>")
    return "\n".join(out)


# Print copy of the workflow figure for the paper (report/paper/arxiv_figures/fig1_system_workflow.png): at the
# 7.2 in page width the screen version's 9.5-12.5 px text is 3.7-4.9 pt. Fonts scale by PRINT_SCALE (6 pt and up),
# long labels wrap, and the two footnotes move to the caption (PRINT_CAPTION_NOTES).
PRINT_SCALE = 1.42
PRINT_WRAP = {
    "fit": ["Relaxation fitting", "Cole-Cole ·", "Kramers-Kronig"],
    "phreeqc": ["PHREEQC", "speciation ·", "fluid state"],
    "pnm": ["Pore-scale and", "column models", "OpenPNM · EDL ·", "exchange transport"],
    "corpus": ["Corpus search", "1,652 documents"],
    "agent": ["Geophysics agent", "LangGraph ReAct", "plans · calls tools", "· explains"],
    "frontend": ["Web frontend", "chat · upload ·", "figures"],
    "sandbox": ["Code sandbox", "AgentCore ·", "analysis · plots"],
    "etl": ["ETL pipeline", "parse · validate ·", "provenance"],
    "q1": ["Q1  Trust", "fit σ″ spectra;", "τ resolved? Seigel m;", "between-run scatter"],
    "q3a": ["Q3  Pore fluid", "per stage: protocol,", "effluent or bulk σ′", "→ PHREEQC"],
    "q3b": ["Q3  Fluid or surface", "m·σw budget;", "fluid-only m with", "Σs ∝ Iᵇ, b fitted"],
    "q4": ["Q4  Robustness", "fluid error × b ×", "reference; m", "repeatability needed"],
    "q25": ["Q2, Q5  Model", "calibrate · fit ·", "degeneracy; what", "to measure next"],
    "report": ["Answer", "observations ·", "model results ·", "interpretation"],
}
PRINT_CAPTION_NOTES = None   # filled from the screen figure's notes


def print_figure1(f: Figure, out_png: Path, width_in: float = 7.2, dpi: int = 600) -> None:
    global PRINT_CAPTION_NOTES
    import copy
    g = copy.deepcopy(f)
    PRINT_CAPTION_NOTES = [t for _, _, t in g.notes]
    g.notes = []
    for n in g.nodes:
        n.font = n.font * PRINT_SCALE
        if n.id in PRINT_WRAP:
            n.lines = PRINT_WRAP[n.id]
    svg = _strip_title(mf.render_svg(g))
    svg = svg.replace('font-size="11" font-weight="600" letter-spacing="0.6"',
                      f'font-size="{11 * PRINT_SCALE:.1f}" font-weight="600" letter-spacing="0.6"')
    svg_path = out_png.with_suffix(".svg")
    svg_path.write_text(svg, encoding="utf-8")
    zoom = width_in * dpi / g.width
    subprocess.run(["rsvg-convert", "-f", "png", "-z", f"{zoom:.4f}", "-o", str(out_png), str(svg_path)],
                   check=True, timeout=60)
    svg_path.unlink()
    print(f"  {out_png.name} ({width_in} in at {dpi} dpi)")


def main() -> int:
    print("drawing:")
    char = registered(ROOT / "Characterization-tool" / "mcp_server.py", "characterization__")
    model = registered(ROOT / "Modeling-tool" / "mcp_server.py", "modeling_")
    lit = set(re.findall(r'name="(search_[a-z]+)"', (ROOT / "rag-tool" / "mcp_server.py").read_text()))
    f2 = figure2(len(char), len(model), len(lit))
    _render(f2, _strip_title(mf.render_svg(f2)))
    print_figure1(f2, HERE.parent / "arxiv_figures" / "fig1_system_workflow.png")

    svg = inventory("fig4_characterization_tools", "Characterization service", char, CHAR_GROUPS,
                    "Names and descriptions as registered (Characterization-tool/mcp_server.py). Results are schema-validated; "
                    "inputs are store ids, or a supplied spectrum.",
                    columns=[[0, 4], [1, 2], [3, 5]])
    _render(Figure("fig4_characterization_tools", "", "", 0, 0), svg, drawio=False)

    svg = inventory("fig5_modeling_tools", "Modeling service", model, MODEL_GROUPS,
                    "Names and descriptions as registered (Modeling-tool/mcp_server.py), plus three read-only reference "
                    "resources. No modeling tool reads the data store.",
                    columns=[[0, 1, 5], [2, 3, 6], [4, 7]])
    _render(Figure("fig5_modeling_tools", "", "", 0, 0), svg, drawio=False)

    _render(Figure("fig2b_workflow_detail", "", "", 0, 0), workflow_detail(char, model, lit), drawio=False)
    _render(Figure("fig2c_workflow_slide", "", "", 0, 0), workflow_slide(char, model, lit), drawio=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
