# Figure plan: arXiv paper (main text, 8 figures)

**Where things are:**
- PNGs for review: `report/paper/arxiv_figures/` (PNG only).
- Scripts: `report/paper/figures/arxiv_*.py`.
- Panel data and quoted numbers: `report/paper/figures/out_arxiv/*.json`.

**Shared conventions:**
- Style in `arxiv_style.py` (palette of `plot_figures.py`, 7.2 in wide).
- Colours:
  - measured: black;
  - agent: orange;
  - paper as published: grey dashed;
  - pairs: top blue, mid orange, bottom green.
- ZnBr2 injection shaded.

**Print standards (applied to all eight):** 600 dpi at 7.2 in width; no text under 6 pt at that width; every marker and line style is in a legend; no legend or annotation sits on data or tick labels; chemical formulas and ion charges use sub- and superscripts. Fig. 1 is a print copy of the workflow schematic (`schematics.py`, `print_figure1`): its text is scaled ×1.42 and long labels are wrapped. Its two footnotes go in the caption: (1) "Every number comes from a tool; the language model plans, calls tools and explains. Colour follows the AWS service categories." (2) "At any step the answer may be 'undetermined' (an unresolved τ, an m within 2σ of zero, a verdict that holds in fewer than 90% of input variations) and is reported as such. Literature retrieval supplies the protocol behind step 2 and the citations in the answer; it never supplies a number."

| # | File | Section | Script | Data |
|---|---|---|---|---|
| 1 | `fig1_system_workflow.png` | System | `schematics.py` (tool counts now read from the registries: 18 / 33 / 3) | — |
| 2 | `fig2_literature_corpus.png` | Literature service | `corpus_figure.py` (copied from `out/fig3_literature_corpus.png`) | corpus |
| 3 | `fig3_characterization_service.png` | Characterization service | `arxiv_characterization.py` (Characterization-tool venv) | ZnBr2 OM01, all 645 sweeps |
| 4 | `fig4_modeling_service.png` | Modeling service | `arxiv_modeling.py` (validation-script env); panels g–i from `arxiv_network.py` (Modeling-tool venv) | ZnBr2 OM01 sweeps and outflow |
| 5 | `fig5_case_setup.png` | Case study: data | `arxiv_case_study.py` | as above |
| 6 | `fig6_case_time_series.png` | Case study: comparison in time | `arxiv_case_study.py` | final fit; paper posterior |
| 7 | `fig7_case_spectra.png` | Case study: comparison in frequency | `arxiv_case_study.py` | final fit; paper posterior |
| 8 | `fig8_case_evaluation.png` | Case study: held-out evaluation | `arxiv_case_study.py` | flush-window fit, transfer runs |
| 9 | `fig9_user_interface.png` | Frontend | `ui_figure.py` (a, c, d fresh 2880-px captures of the live app, 2026-12-15, one question on the ingested series col32: Kramers-Kronig check, σ″ and Pelton fits per run, τ and m through time; the agent's own figure in d; b the earlier 2880-px upload-form capture) | — |

**Moved to the Supplement:** the workflow detail and slide (`out/fig2b`, `fig2c`); the tool inventories (`out/fig4`, `fig5`); the synthetic verification (`out/fig_synthetic_verification`); the NaCl, SMI and apatite figures (`out/fig6`–`fig11`).

## Panels

**Fig. 1 — the deployed assistant and the interpretation sequence.** As before, with the counts from the registries. The pore-scale engine now reads "Pore-scale and column models: OpenPNM · EDL · exchange transport".

**Fig. 2 — the literature corpus.** Panels:
- (a) documents by year;
- (b) by source;
- (c) by journal;
- (d) topics;
- (e) metadata present;
- (f) the three search tools.

**Fig. 3 — the characterization service on real data** (tools as deployed; only the store read is replaced by the CSV read):
- (a) `run_kk_check`: KK residuals against frequency, pre-injection sweep and 30 h sweep;
- (b) the KK check on every sweep of every pair through time, with the pass count;
- (c) `auto_select_cole_cole_model`: phase spectra with the BIC-selected number of Cole-Cole terms; inset ΔBIC against number of terms;
- (d) `fit_sigma_imag_spectrum`: σ″ fitted with one or two terms, and whether τ is resolved;
- (e) the series: σ″ at 1 Hz for every sweep, open symbols where τ is not resolved;
- (f) repeatability: within-fit error against the scatter of the pre-injection repeat sweeps.

**Fig. 4 — the modeling service on real data** (transport and coupling parameters from the final case-study fit):
- (a) `fluid_from_bulk_conductivity`: pore fluid per sweep and pair, against the effluent conductivity computed from the ion analyses. All 9 plateau checks are consistent.
- (b) PHREEQC `fluid_state_from_conductivity` with the ion recipe and the meter factor (1.36, from 4 pre-injection samples): ionic strength against the full analyses, held-out median error 5 %.
- (c) `simulate_cation_exchange`: outflow Br⁻ and Ca²⁺+Mg²⁺, model against measured.
- (d) the Zn share of exchange sites at the three electrodes, i.e. the column state handed to the SIP model.
- (e) `calibrate_sip_reference_spectrum`: pre-injection σ″ with the calibrated relaxation-time distribution and its RMSE per pair; frequencies above the QC band marked (logged, not fitted).
- (f) `predict_sip_spectrum_from_column_state`: the change spectrum for a fluid change alone, Zn on the sites alone, and both. Fluid and surface leave different spectral signatures.
- (g) `build_pore_network(n_layers=1, solve_conduction=True)`: a 16×16 2D OpenPNM network with the solved potential (1 V across x); pores sized by radius. The pore scale is illustrative.
- (h) the network formation factor against throat/pore diameter ratio. The throat size is tuned by bisection to the column's apparent F (2.33 top/mid, 1.90 bottom, from panel a).
- (i) relaxation times τ = r²/(2D) of the network pores against the distribution calibrated from the measured σ″, both weighted by their σ″ contribution (∝ 1/r). The calibrated peak is at 10^−1.2 s, inside the measured band (52 % of its weight), next to the network pores (about 10^−0.7 s). The network pore size is illustrative: the data have no grain-size distribution.

**Fig. 5 — case study, experiment and data:**
- (a) column OM01 and the electrode pairs;
- (b) the measurement timeline: 215 sweeps per pair, 32 outflow samples;
- (c) the measured change spectra of the mid pair at nine times, within the QC band (0.1–50 Hz), coloured by time; the change is in shape, not only level;
- (d) outflow chemistry, measured against the agent and the paper (posterior median), with RMSE: Br⁻ 0.92 / 1.15, Ca²⁺+Mg²⁺ 0.44 / 0.62 mmol/L (agent / paper).

**Fig. 6 — case study, Δσ″ through time:** 3 pairs × 3 frequencies (0.1, 1 and 10 Hz; bottom pair 3.16 Hz, its QC limit is 5 Hz). Shows measured, agent and the paper as published, with the RMSE per panel (agent lower in 7 of 9). The published model is frequency-independent (calibrated at 1 Hz); the caption says so.

**Fig. 7 — case study, change spectra:** 3 pairs × 3 times (10 h Zn front at top, 30 h saline plateau, 80 h after flush). Shows measured ±1 SD, the fitted frequencies marked, agent, and the paper as published. Each panel header gives the RMSE of the ±1 h mean spectrum for the agent and the paper, lower in bold; the agent is lower or equal in all 9 (bot 80 h tied at 0.04).

**Fig. 8 — case study, evaluation:**
- (a) RMSE against frequency, agent against the paper as published, with fitted frequencies marked;
- (b) the flush window 48–62 h: agent fitted without it, against the paper as published (fitted on all times);
- (c) the other experiments on the same column: the agent predicts NaBr and CaBr2 outflow from the ZnBr2 column parameters, while the paper fitted those data.

## Numbers the figures show (from `out_arxiv/case_study.json`)

Band RMSE, µS/cm:

| Pair | Agent | Paper as published |
|---|---|---|
| top | 0.076 | 0.213 |
| mid | 0.086 | 0.236 |
| bottom | 0.117 | 0.149 |

Flush window 48–62 h (agent fitted without it), µS/cm:

| Pair | Agent | Paper as published |
|---|---|---|
| top | 0.130 | 0.207 |
| mid | 0.205 | 0.289 |
| bottom | 0.234 | 0.248 |

Outflow, ZnBr2 (mmol/L):

| Ion | Agent | Paper |
|---|---|---|
| Br | 0.92 | 1.15 |
| Ca + Mg | 0.44 | 0.62 |

Other experiments, outflow RMSE in mmol/L (agent predicted; paper fitted):

| Ion | Agent | Paper |
|---|---|---|
| NaBr Na | 0.32 | 0.33 |
| NaBr Me | 0.21 | 0.23 |
| NaBr Br | 0.60 | 0.70 |
| CaBr2 Ca | 0.25 | 0.28 |
| CaBr2 Mg | 0.15 | 0.30 |
| CaBr2 Br | 0.95 | 0.77 |

## To do

- Register the case-study numbers in `numbers.json` with drift checks in `build_numbers.py`.
- Decide whether one supplementary figure collects the NaCl, SMI and apatite evidence.
