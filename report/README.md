# Report — SIP analysis agent

A scientific/technical report describing the deployed SIP agent system in `Chao_TEST/`, with
draw.io figures.

```
report/
├── presentation/                   deck (REPORT_PLAN.md) and written report (REPORT_OUTLINE.md), by section: 01_agent_structure …
│                                   07_case_studies, _deck_original (Report Structure.pptx); copies of
│                                   figures generated elsewhere
├── paper/                          paper plan, figure scripts (figures/), demo videos (video/)
├── synthetic/                      synthetic column, ground truth, benchmark; blind/ = blind agent test
├── pnnl_smi/                       SMI layered column digitized from PNNL-30440 (real-data case)
├── digitized/, apatite_protocol/   apatite column digitized data and evaluation
├── regression/                     live workflow regression runs
├── SIP_Agent_System_Report.md      the report
├── figures/
│   ├── make_figures.py             generator — one spec per figure, emits .drawio + .svg
│   ├── fig1_system_architecture.*  deployed architecture (AWS)
│   ├── fig2_data_ingest.*          ingest pipeline and provenance model
│   ├── fig3_agent_loop.*           agent orchestration / bounded tool-calling loop
│   ├── fig4_scientific_workflow.*  impedance → guarded interpretation
│   ├── fig5_geochemist_view.*      four bench questions and what comes back
│   ├── fig6_presentation_architecture.*   slide-format architecture, AWS-icon style
│   ├── fig7_characterization_capability.* Characterization MCP — 14 tools
│   ├── fig8_modeling_capability.*         Modeling MCP — 7 tools
│   ├── fig9_literature_capability.*       Literature MCP — 3 tools
│   └── fig10_aws_deployment.*             AWS deployment: VPC, ALB, five Fargate services, ingest, managed services
└── README.md
```

Each figure exists in three forms:

| Extension | Use |
|---|---|
| `.drawio` | Editable source. Uncompressed mxGraph XML — opens at <https://app.diagrams.net>, or in VS Code with the Draw.io Integration extension. |
| `.svg` | Vector rendering embedded in the report. |
| `.png` | 150 dpi raster, for slides and for tools that will not take SVG. |

## Regenerating the figures

```bash
python3 figures/make_figures.py
```

The generator holds a declarative node/edge spec per figure and writes both the `.drawio` and the
`.svg` from it, so the two never drift. PNGs are rendered separately:

```bash
cd figures && for f in *.svg; do rsvg-convert -f png -d 150 -p 150 "$f" -o "${f%.svg}.png"; done
```

If a figure is edited by hand in draw.io, export the SVG from draw.io (File → Export as → SVG)
rather than re-running the generator — it would overwrite the edit.

One caveat for Figure 6: the service icons are drawn only in the SVG and PNG. The `.drawio` keeps
the layout, colour coding and text, and leaves the tiles as plain coloured squares — replace them
with shapes from draw.io's own AWS library (Shapes… → Networking → AWS 19/AWS 17) if you want the
official icons in the editable version.

## Rendering the report

The Markdown embeds the SVGs by relative path, so it renders as-is on GitHub or in any Markdown
viewer. For a PDF (equations are LaTeX-delimited):

```bash
pandoc SIP_Agent_System_Report.md -o SIP_Agent_System_Report.pdf --pdf-engine=xelatex --toc
```

## Scope note

The report describes the system as deployed on 8 September 2026 (AWS account 096429910977,
`ENV=dev`). Section 7 states explicitly what has been verified, what has only been exercised, and
what is missing — in particular that the modeling service has no automated tests and that the
prototype's benchmark evaluation gate has not been carried into the deployment. Update that section
before reusing the report, rather than the summary at the top.
