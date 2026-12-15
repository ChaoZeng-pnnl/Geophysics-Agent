# Plan: a paper for geophysicists on the SIP interpretation assistant

## Context

The `Chao_TEST` stack is a deployed AI assistant. Every number it reports comes from a deterministic tool: SIP fitting, PHREEQC, a pore-scale forward model, the inverse loop, sensitivity and measurement design. It turns SIP column measurements and effluent records into defensible statements about an evolving chemical system.

The readers are geophysicists who run or interpret SIP experiments. The paper must show them how it helps their interpretation, not describe software.

Every value quoted below is in `figures/out/numbers.json` with the tool that produced it; `figures/build_numbers.py` fails if any has drifted.

## Structure decisions

1. **Standard IMRaD order.** Methods before Results.
2. **The questions are the spine.** Listed once at the end of the Introduction; each Results subsection answers one group.
3. **Three datasets, three roles.** One dataset can only show one side of an interpretation tool. Together they test it in every direction:

   | Role | Dataset | What the assistant must do |
   |---|---|---|
   | **Negative control** | NaCl columns col32, col11 (measured, replicated) | claim no surface change; the calibrated model agrees within 1σ |
   | **Positive control** | SMI layered column, Hanford layer after the 100% SMI layer (PNNL-30440 Fig 3.48) | find the surface change the report attributes to iron from the SMI, and state what it rests on |
   | **Application** | Apatite-amended column (PNNL-30440 / Emerson et al. 2021) | separate fluid from surface where the answer is mixed, and say where it cannot decide |

   Without the positive control the paper would mostly say "cannot tell"; with it, the same tools are shown to find a change when one exists.
4. **The pitfalls become a Discussion section** addressed to the reader's own practice.

**Venue:** *Computers & Geosciences*, research paper, ~6000 words, 11 figures, 4 tables (Figures 4–5 can move to the Supplement if the journal asks for fewer). Fallback: *Geophysics* (Software & Algorithms).

**Working title:** *What can SIP tell us about a reacting column? A tool-grounded assistant that separates pore-fluid and surface signals and says what it cannot determine*

## Structure

**Abstract** (~200 words): the problem; the approach; negative control, positive control and application; three headline findings (single-fit errors are not repeatability; the fluid must be supplied per stage from the protocol, not inferred; a surface-change verdict needs a stated repeatability condition); the practical recommendation (replicates and effluent at the SIP times).

**1. Introduction** (~800 words)
- SIP observables (τ, m, c) and their controls.
- Why reacting columns are ambiguous: the fluid confounder, the r²/D_eff and Σs/r degeneracy, mismatched time axes, data without uncertainties.
- Why an assistant, and why it must never generate numbers itself.
- The questions it answers:
  - **Q1** Which of my observables can I trust?
  - **Q2** Does the forward model agree with my data, and with what calibration?
  - **Q3** Did the pore fluid or the solid surface change?
  - **Q4** How robust is that conclusion to what I did not measure, and to my error bars?
  - **Q5** What do my data determine, and what should I measure next?

**2. Materials and methods** (~1700 words)
- **2.1 Datasets** (Table 1):
  - NaCl controls col32 (1 mM, 3 runs) and col11 (10 mM, 6 runs), PSIP, k = 2.85 cm.
  - SMI layered column (PNNL-30440 Sec. 3.4.4): 24-in. × 0.5-in. column, constant AGW flow at 0.025 mL/min to day 58; the Hanford layer after the 100% SMI layer imaged at days 3, 15, 26, 27, 33, 46, 55. Phase and σ′ digitized from Fig 3.48 (a, b), fitted per day as robust polynomials in log f and combined as σ″ = σ′ tan φ on 0.01–100 Hz; the derived σ″ reproduces panel (c), which was not used. Effluent conductivity digitized from Fig 3.52 (57 points).
  - Apatite column digitized from Emerson et al. 2021: 3 electrode pairs × 5 stages, effluent record, documented protocol (~3 PV polyphosphate, ~6 weeks static, AGW flush).
- **2.2 Assistant design** (Figures 2, 4, 5; literature retrieval in Figure 3): the language model plans and explains; tools compute; inputs and outputs are schema-validated; guardrails: refuse rather than default, pass whole argument blocks, compare like with like, never report a held parameter as recovered, attach the uncertainty source and its condition to every verdict.
- **2.3 Interpretation methods** (Table 2 maps each to its tool):
  - Cole-Cole/Pelton fitting and identifiability gates; σ″ fitted with one or two Cole-Cole terms, two kept when BIC prefers them by > 10 and m taken from the main (larger in-band) relaxation; Seigel chargeability; between-run reproducibility.
  - PHREEQC fluid state from conductivity (database corrected for phosphate and bicarbonate conductance, Supplement S4).
  - Pore fluid per stage: from the protocol and effluent windows, or from bulk σ′ with the formation factor anchored on a stage of known water. Time-axis reconciliation only for constant flow.
  - Pore-population forward model (τ_peak and c read off its own spectrum); misfit in σ units.
  - The m·σ_w budget (stages whose m is within 2σ of zero are listed but left out of the fold-change) and the fluid-only prediction with Σs ∝ I^b, b fitted across an injection and pooled over pairs that share a sediment, flagged when outside the 0–0.5 double-layer range; each stage's fluid error, and the reference stage's, carried into every prediction.
  - Robustness: bootstrap of an inferred time axis; for supplied fluids, a grid over each stage's fluid error × b × reference stage.
  - **Chargeability error tolerance:** the error multiple at which each departure from the fluid falls within 2σ, given as the relative repeatability of m it requires, with an empirical multiple from near-repeat stages.
  - Forward fit with degeneracy reporting and independent constraints; Fisher-information measurement ranking.
- **2.4 Verification:** 575 unit tests across five services; 106 mutation tests, each removing one guardrail; a synthetic column with known truth (Section 3.0); a live workflow regression of 37 checks on the deployed agent's structured tool inputs and outputs; a 10-check probe of the deployed tools.

**3. Results** (~2200 words), one subsection per question
- **3.0 Verification on a column with known truth** (Figure: `fig_synthetic_verification`): four scenarios (fluid only, surface only, both, nothing with 3× noise), seven stages each, spectra carrying an unmodelled relaxation above the band at 0–1× the main one, fluid measured with 5% error. Before the fixes: 3 of 4 verdicts right even with matched spectra (a 10% fluid error read as a surface change, 4 false stages), b biased to 0.65–0.81 by the unmodelled term. After: matched spectra 4/4 right, 0 false or missed stages, b = 0.36 (true 0.35); with an unmodelled term above the band b lies outside 0–0.5 every time and the verdict is withheld rather than wrong. The test found both defects; neither showed on the real data alone.
- **3.1 Q1, trustworthy observables:**
  - every real spectrum but one carries a second relaxation (BIC: 14 of 15 apatite, 7 of 7 SMI); a single Cole-Cole fit absorbed it and inflated Seigel m (up to 10× at some stages); with two terms τ is resolved in 12 of 15 apatite spectra (8 with one term) and 5 of 7 SMI spectra;
  - single-fit errors understate repeatability 2.0–24× on the controls; for m alone, between-run scatter is 5.2% of m (col32) and 65% (col11);
  - σ″peak/σ′ is 10–41× smaller than Seigel m and tracks c;
  - a fold-change over stages takes its extremes at face value: one m within its error of zero (SMI day 3, 0.024 ± 0.029) turned a 2.3× surface rise into "mostly fluid" until such stages were left out.
- **3.2 Q2, model and calibration on the controls:** generic defaults miss by +239σ / −17σ; calibrated r 2.77 and 13.7 µm, reduced χ² 0.98 and 0.63; the model's c (0.92) is far from the measured 0.56 and 0.39, below its floor of ~0.45, which points to more than one mechanism. The SMI spectra (main-term c = 0.24–0.34) are outside the model's range, so no forward fit is attempted there.
- **3.3 Q3, fluid or surface, on all three datasets:**
  - *Negative control:* the calibrated controls agree within 1σ (col32 τ −0.46σ, m −0.34σ); no surface change is claimed.
  - *Positive control (SMI):* the fluid is close to AGW from day 15 — measured 292 ± 36 µS/cm (days 40–58.5), and 292–340 µS/cm from bulk σ′ with F = 5.48 ± 0.67. The day-37 sample (1149 µS/cm) is 3.4–3.9× the bulk-derived fluid on either side, so it is a transient, not the pore water at any SIP stage. Against the fluid alone (b = 0.14 ± 0.13, with each stage's fluid error carried), m rises 0.049 → 0.113 from day 15 to day 46 at constant fluid; days 33 and 46 sit +2.7σ and +4.7 to +5.6σ above the fluid alone in both fluid versions, days 26–27 within 2σ; the budget agrees (surface term 2.0–2.3×). Day 55 is undetermined (m 0.30 ± 0.17, τ unresolved); day 3 is consistent with its own, saltier fluid.
  - *Application (apatite) on its protocol:* the constant-flow axis inferred earlier (F = 8.43) does not apply across a static period; the protocol route gives apparent F 8.6–10.7 per pair, and every bulk-over-effluent check above 1. b fitted across the injection: 0.13 ± 0.22 (pair 1), 0.58 ± 1.81 (pair 2), 0.14 ± 0.13 (pair 3), all within the double-layer range; pooled over the one precise enough, 0.14 ± 0.13. With it, and each stage's fluid error carried, the fluid explains every stage of every pair, day 70 included. The day-70 "candidate surface changes" of the single-term analysis (pair 1 +1.6σ / +3.4σ, pair 2 −3.0σ) came from m inflated by the unmodelled second relaxation.
- **3.4 Q4, robustness:**
  - Old inferred axis: no apatite verdict holds in 90% of bootstrap samples (flow 0.020–0.070 PV/day with effluent error); under it pairs 2 and 3 are left with one determined stage each, so their budgets are undetermined.
  - Protocol fluid, 27 input variations: the fluid explains pairs 1 and 3 in 27/27, pair 2 in 18/27 (the other 9 at the high end of the AGW range) — pair 2 unsettled.
  - SMI: surface change in 18/18 runs (fluid ± 1σ × b ∈ {0, 0.14, 0.5} × reference day 15 or 26) in both fluid versions.
  - SMI error tolerance: day 33 falls within 2σ at 1.5× the fit errors; the verdict turns at 3.46× (AGW) and 2.86× (bulk), i.e. it holds while m repeats to better than 11% / 9%. Near-repeat stages (days 26/27, 46/55) imply 1.60×, where it holds; col32's repeatability (5%) would keep it, col11's (65%) would erase it. The defensible claim is "by day 46, conditional on m repeating to ~10%" — stricter than before the two-term fit (~20%), because the corrected m values are smaller.
- **3.5 Q5, determination and next measurement:** the exact degeneracy without a constraint; an independent radius at ±20% makes r, D_eff and Σs identifiable; the ranking for apatite pairs 1–2 puts an independent pore radius first.
- **3.6 End to end:** a researcher's question on the apatite column, the 22 tool calls the deployed assistant chose (protocol route, b fitted, D_eff held), and its answer, including what it declines to say.

**4. Discussion** (~1000 words)
- **4.1 What changes in the lab:** replicates first — they are what turns the SMI result from conditional to settled (a replicate layer, Fig 3.49, exists for that column); record the flow schedule; sample effluent at the SIP times (the SMI record starts at day 37); extend the band above 100 Hz; add an XCT pore size.
- **4.2 Interpretation pitfalls, with or without AI** (Table 4):
  - σ″peak/σ′ is not chargeability;
  - the population-mean τ is not the spectrum's τ;
  - within-fit error is not repeatability, and a residual in σ means nothing without it;
  - a fold-change takes an undetermined stage at face value;
  - one Cole-Cole term fitted to a spectrum with two relaxations inflates m, by a factor that changes with salinity, so it does not cancel between stages;
  - a measured fluid treated as exact: once m is precise, ordinary fluid scatter reads as a surface change;
  - a constant-flow time axis across a static period;
  - nearest-sample effluent matching;
  - a calibration applied in part produces convincing false findings;
  - rounding can hide a degeneracy.
- **4.3 Limits:** single-mechanism forward model; NaCl-equivalent ionic strength; effluent taken as pore water; digitizing error (the SMI σ′ panel was rescaled ×5 to the figure's axis; m and τ do not depend on it); one SMI layer without replicates; the literature corpus holds only 2 of 1,652 documents on apatite or phosphate, so retrieval can say little about the application's chemistry; no reactive transport or Bayesian calibration.
- **4.4 Reliability of AI assistance:** defects found only by live use or a new dataset (the budget's undetermined-stage defect surfaced on the positive control), and why a live regression on structured tool outputs plus mutation tests are the safeguard.

**5. Conclusions** (~250 words)

**Code and data availability, author contributions, references. Supplement:** extended tool inventory; PHREEQC database correction; digitizing and spectrum construction for Fig 3.48; mutation list; regression scorecards; full transcript.

## Figures

| # | Figure | Answers | Source |
|---|---|---|---|
| 1 | **The problem and the data:** (a) amended-column schematic (injection, flush, effluent, electrode pairs); (b) controls on τ, m and c; (c) the three datasets and their roles | Intro | Drawn by hand |
| 2 | **Overall workflow** (drawn): (top) the deployed assistant: researcher, web frontend, upload → ETL → curated store, the agent on Claude Sonnet 5.5 (Bedrock) with a code sandbox, and the three tool services with their backing engines (relaxation fitting, PHREEQC, pore-scale model, corpus search); (bottom) the interpretation sequence Q1 → Q3 pore fluid → Q3 fluid or surface → Q4 robustness → Q2/Q5 model → answer with conditions, and where it stops with 'undetermined' | Methods | `figures/schematics.py` (icons and tiles from `report/figures/make_figures.py`); `.drawio` editable |
| 2b | **The workflow in detail** (drawn, same icons as Figure 2): one row per step, Q1 → Q3 pore fluid → Q3 fluid or surface → Q4 → Q2/Q5 → answer, each with the question it asks, the tools it calls, what it produces, and when it stops or refuses. Can be Figure 2b or a Supplement figure | Methods | `figures/schematics.py`; tool names checked against the three registries |
| 3 | **The literature corpus:** (a) documents by year; (b) by harvest source; (c) by journal; (d) topics by keyword match (only 2 on apatite or phosphate); (e) metadata present; (f) the three search tools | Methods | `figures/corpus_figure.py` on `AGENT/database/corpus_unified.jsonl` |
| 4 | **Characterization tools** (18), three compact columns, grouped by job, each with its registered description and the guardrail the group enforces | Methods | `figures/schematics.py`, read from `Characterization-tool/mcp_server.py` |
| 5 | **Modeling tools** (24), grouped by job (geochemistry, forward model, calibration, pore fluid, fluid or surface, robustness, inversion and design) | Methods | `figures/schematics.py`, read from `Modeling-tool/mcp_server.py` |
| 6 | **Trustworthy observables:** (a) resolved against off-band σ″(f); (b) σ″peak/σ′ against Seigel m as a function of c; (c) within-fit against between-run error; (d) τ_mean against τ_peak as the spread grows | Q1 | `sigma_imag_fitting.py`, `series_reproducibility.py`, `openpnm_tools.py` |
| 7 | **Calibration on the controls:** (a) predicted against observed τ and m in σ (defaults, half-applied, full); (b) the model's c against spread, with its floor and the measured c | Q2 | `calibration.py`, `sip_misfit.py`, `openpnm_tools.py` |
| 8 | **The apatite column on its protocol:** (a) schedule and the pore fluid each version assigns per stage; (b) apparent F per pair against the inferred 8.43 and lab 3.75; (c) the six bulk-over-effluent checks; (d) Seigel m and (e) resolved τ by stage | Q1, Q3 | `bulk_fluid.py`, `inverse.py`; `apatite_protocol/evaluate.py` |
| 9 | **Apatite: fluid or surface, with Σs(I) measured:** (a) b per pair (pooled over pair 3: 0.14 ± 0.13; pairs 1–2 too uncertain); (b) residual of every tested stage with the pooled b; (c) verdict robustness, old mapping (bootstrap, with its undetermined budgets) against protocol (27 variations) | Q3–Q4 | `fluid_correction.py`, `evaluate.py` |
| 10 | **Positive control, the SMI layer:** (a) σ″(f) rising at constant flow; (b) the pore fluid — effluent, AGW window, bulk-derived fluid per stage, the day-37 transient; (c) observed m against the fluid-only prediction (pooled b), both fluid versions; (d) the m repeatability each stage's departure requires, against the controls' between-run scatter and the near-repeat estimate | Q1, Q3–Q4 | `pnnl_smi/evaluate.py`; `stage_fluid_robustness`, `chargeability_error_tolerance` |
| — | **Verification on a synthetic column** (`fig_synthetic_verification`, number to choose: first Results figure or Supplement): (a) one scenario walked through the chain against the truth; (b) fitted/true m as an unmodelled term above the band grows; (c) verdict against truth for 4 scenarios × 4 levels, before and after the fixes | Q1–Q4 | `report/synthetic/*`, `figures/synthetic_figure.py` |
| 11 | **What is determined and what to measure:** (a) the degeneracy valley closed by a radius constraint (synthetic, known truth); (b) measurement ranking for apatite pairs 1–2 | Q5 | `estimate_forward_parameters`, `constraints.py`, `design.py` |
| S1–S6 | Annotated transcript; regression scorecards; mutation coverage; PHREEQC database correction; Fig 3.48 polynomial fits (`pnnl_smi/out/fig3_48_fits.png`); full agent trace | Supplement | `report/regression/runs/*`, `report/mutation_check.py`, `build_fixed_database.py`, `pnnl_smi/build_spectra.py` |

## Tables

1. **Datasets:** column, amendment, fluid record, runs or stages, frequency band, role (negative control, positive control, application).
2. **Methods → tools → guardrail:** each method in 2.3 with its tool and what it refuses to claim.
3. **Results by question:** Q1–Q5 across the three datasets, with each verdict's robustness and its condition.
4. **Interpretation pitfalls:** symptom, consequence, how the assistant prevents it, guarding test. Sources: commits `eeebd9b`, `23372ae`, `298ac49`, `53d5fd2`, `235096f`, `c738a0b`, `aabec3a`, `434fdb0`.

## Status

- **Done:** figure scripts for figures 2–11 (`figures/schematics.py` for 2, 4, 5; `corpus_figure.py` for 3; `char_data.py`, `model_data.py`, `plot_figures.py` for 6–11), each data panel's values in `figures/out/csv/`; the numbers manifest (`figures/out/numbers.json`, 87 values) with 17 drift checks; `synthetic_figure.py` for the verification figure. The two-term σ″ fit, fluid-error propagation and b plausibility check are not yet deployed.
- **To do:** the manuscript text (by the authors); Figure 1 by hand; the release (public repository, Zenodo DOI, license, credential scan); data statements.

## Open items

- **Confirm the ×5 σ′ rescaling** of the Fig 3.48 (b) digitization, or re-export it. m, τ and the verdicts do not depend on it; F_app (5.48) and the bulk-derived fluid do.
- **Digitize Fig 3.49** (second Hanford layer after the SMI layer, days 3, 4, 10, 13, 31, 33, 40): the independent replicate that would settle the ~20% repeatability condition.
- **col11's m scatter (65% of m)** is ten times col32's; worth understanding before it is quoted as "the controls".
- The SMI analysis (`report/pnnl_smi`) is not yet committed, and its data is not yet uploaded through the frontend.
- Reuse terms for data digitized from PNNL-30440 / Emerson et al. 2021 (DOI 10.2172/1835069); data statement for col32 and col11.
- Authors, affiliations, and the PNNL release review.
- Whether an XCT pore-size distribution exists for any column (would make Figure 11a real data).
- Whether col2_10mMNaCl (7 runs) should join the controls.

## Verification

- `figures/build_numbers.py` passes all 17 checks, among them: F = 8.4305 (old axis); old-mapping budgets all mostly fluid (m folds 7.91 / 3.61 / 8.14); col32 τ −0.46σ, m −0.34σ; calibrations 2.774 and 13.74 µm; pooled b 0.140 ± 0.129 (pair 3); τ resolved 12 of 15; SMI 18/18 robust in both fluid versions; SMI flip at 3.46× / 2.86× (11% / 9%); empirical 1.60×.
- A check script confirms every numeral in the manuscript is in `numbers.json`.
- On the release commit: all unit tests, 106/106 mutations, the live regression, the deployed-tool probe; cite that commit.
