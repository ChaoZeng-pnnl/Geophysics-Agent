# Plan: arXiv paper on the cloud-based agentic system for geophysical analysis

## Scope

- **Subject:** the deployed SIP assistant, a cloud agent in which the language model plans, calls tools and explains, and every number comes from a tool.
- **Validation:** the case study compares the agent's final model with the published model of Strobel et al. (2025) and with the measured data.
- **Structure and figures:** the system and supporting sections follow `report/paper/figures/out/` (figures 2–11 and the synthetic verification) and `paper_plan.md`. The case-study figures are new.
- **Case study scope:** only the final comparison (agent, the paper's model, the experimental data) and its analysis. No intermediate model versions or development history.

**arXiv categories:** primary `physics.geo-ph`, cross-list `cs.AI` and `cs.MA`.
**Length:** about 8,000 words, 12–13 figures, 5 tables, plus a Supplement.

**Working title:** *Numbers from tools, words from the model: a cloud-based agentic system for spectral induced polarization analysis, validated against an independent reactive-transport model*

## Contributions (end of the Introduction)

1. **A deployed cloud architecture.** It consists of:
   - a web frontend;
   - event-driven ingest with immutable raw data and recorded provenance;
   - a curated Parquet/Athena store;
   - a LangGraph ReAct agent on Claude Sonnet 5.5 (Amazon Bedrock) with an AgentCore code sandbox;
   - three tool services behind MCP contracts: characterization, modeling and literature.
2. **A guardrail design.**
   - The model never produces a number.
   - Tool inputs and outputs are schema-validated.
   - "Undetermined" is a valid answer.
   - Exclusions are recorded, never silent.
3. **A verification method for an agentic system.**
   - unit tests per service;
   - mutation tests that each remove one guardrail;
   - a synthetic column with known truth;
   - a live regression on the deployed agent's structured tool calls.
4. **Validation on open data against an independent published model.**
   - The agent was kept blind to the paper's posterior and given only the experimental conditions and the measured column properties.
   - It reproduces the measured σ″ spectra of the ZnBr2 experiment over 0.1–50 Hz better than the published model, and it is checked on data left out of its fit.

## Structure

### Abstract (~250 words)

Cover, in order:
- the problem: non-unique SIP and manual, unrecorded interpretation;
- the system: cloud agent, tool services, guardrails;
- verification;
- the case-study result;
- the lesson for scientific agents: judge them as models, on data, against an independent reference.

Headline result (RMSE in µS/cm):

| Pair | Agent | Paper as published | Paper refitted per frequency |
|---|---|---|---|
| top | 0.076 | 0.213 | 0.198 |
| mid | 0.086 | 0.236 | 0.131 |
| bottom | 0.117 | 0.149 | 0.140 |

### 1. Introduction (~1,000 words)

- Interpreting a geophysical experiment chains heterogeneous computations, usually by hand and without a record. SIP is the example: σ″ responds to the pore fluid, the surface and the geometry.
- LLM agents for science and their failure modes: fabricated numbers, silent defaults, unverifiable reasoning, evaluation by plausibility.
- The position taken: words from the model, numbers from tools; typed, separately deployed, testable services; the right to say "undetermined".
- Why an agent should be validated like a model: on measured data, against an independent reference, with held-out data.
- Contributions.

### 2. Background and related work (~900 words)

- **2.1 SIP in reacting porous media:**
  - complex conductivity;
  - relaxation models and relaxation-time distributions;
  - the fluid confounder;
  - SIP as a monitor of sorption and precipitation (Strobel et al. 2025, "Are we there yet?").
- **2.2 LLM agents for science:** tool-augmented agents, ReAct, MCP, agents in chemistry, materials and Earth science; how they are evaluated.
- **2.3 Cloud scientific workflows and provenance.**
- **Gap:** no deployed agent for geophysical lab data has been validated against an independent mechanistic model on open data.

### 3. System design (~1,800 words). Figures 2, 2b, 3, 4, 5

- **3.1 Design principles**, each with the mechanism that enforces it:
  1. no model-generated numbers;
  2. observation, model result and interpretation kept separate;
  3. fail loudly (refusals, bound flags, QC flags);
  4. immutable raw data with recorded provenance;
  5. small, deterministic, single-purpose tools;
  6. schema-validated contracts.
- **3.2 Deployed architecture** (Fig. 2, top panel; Table 1): the flow researcher → web frontend → agent, with Bedrock and the code sandbox. Uploads go to S3, then the ETL pipeline, then the curated store. Three tool services with their engines:
  - relaxation fitting (Cole-Cole, Kramers-Kronig);
  - PHREEQC;
  - the pore-scale model (OpenPNM);
  - corpus search over 1,652 documents.

  Also explain why each capability is its own service: dependency isolation, sizing, testability, substitutability.
- **3.3 Data path and provenance:**
  - metadata captured at upload;
  - content-hash idempotent ingest;
  - inferred fields marked as inferred;
  - per-run sidecars (geometric factor, timestamps).
- **3.4 The agent loop and the interpretation sequence** (Fig. 2, bottom panel; Fig. 2b): Q1 trust, then Q3 pore fluid, Q3 fluid or surface, Q4 robustness, Q2/Q5 model, then the answer with its conditions. It also covers:
  - where the agent stops with "undetermined";
  - the artifact boundary;
  - bounded iterations;
  - how refusals and disagreements between tools reach the user.
- **3.5 Tool services** (Figs. 3, 4, 5; Table 2):
  - **literature corpus:** by year, source and topic; three search tools;
  - **characterization tools:** grouped by job, with the guardrail each group enforces;
  - **modeling tools:** geochemistry, forward model, calibration, pore fluid, fluid or surface, robustness, inversion and design, and column–SIP coupling.
  - Regenerate Fig. 5 and the counts from the registries on the release commit.
- **3.6 Interface and an example answer:** upload, then a conversation, then an answer with an evidence figure, citations and conditions. Use a frame from the demo video in the figure; the video itself goes in the Supplement.

### 4. Verification (~900 words). Figure 6 (`fig_synthetic_verification`)

- **4.1 Unit and contract tests** per service, including missing columns and invalid inputs.
- **4.2 Mutation tests:** each removes one guardrail and must make a test fail.
- **4.3 Synthetic column with known truth** (Fig. 6):
  - four scenarios: fluid only, surface only, both, nothing;
  - verdicts before and after the fixes;
  - both defects were found only through known truth.
- **4.4 Live regression on the deployed agent:** structured checks on tool inputs and outputs of real conversations, and a probe of the deployed tools.
- **4.5 Acceptance rule:** a modeling change is kept only if it improves held-out evaluation.

### 5. Case study: comparison with an independent published model (~2,300 words). Figures 7–10

Report only the final agent model, the paper's model and the experimental data. Mention model development in at most one sentence ("the coupling tools were extended where the comparison showed a gap, under the acceptance rule of Section 4.5"). The details stay in the repository record (`VALIDATION_SUMMARY.md`), not in the paper.

- **5.1 Experiment and data** (Fig. 7; Table 3):
  - Strobel et al. (2025), Zenodo 12788754 (MIT license);
  - ZnBr2 injection into column OM01;
  - 48 h injection, then flush;
  - three electrode pairs (top, mid, bottom);
  - 215 sweeps per pair at 41 frequencies;
  - outflow bromide, Ca + Mg and EC.
  - **Data preparation** in the standard format, with no adapter:
    - pairs split from the raw export;
    - instrument clock corrected from the filenames;
    - geometric factors from the archive;
    - the provenance manifest holds a SHA-256 of each raw file.
  - **Checks against the paper's data:**
    - Δσ″ at 1 Hz matches the paper's series with slope 1.000;
    - outflow ions match to a median relative difference of about 1e-10.
- **5.2 The two models compared** (Table 4):
  - **Paper's model:** Bayesian reactive transport with cation exchange. σ″ change = a·c_tracer + p·s_Zn, at 1 Hz only. Scored two ways:
    - as published (frequency-independent);
    - with its structure refitted at each frequency (generous to the paper).
  - **Agent's model**, built from the deployed tool library:
    - **Transport:** 1-D advection–dispersion with cation exchange (Me, Zn) and Zn precipitation, fitted jointly to outflow chemistry and SIP.
    - **Electrical:** a spectral pore-scale model, i.e. a lognormal distribution of pore radii, each a Debye relaxation with τ = r²/(2D).
      - Calibrated on each pair's pre-injection spectrum.
      - Surface conductance scales with ionic strength and the Zn share of the exchange sites.
      - Relaxation times shorten with pore-water salinity (one exponent per pair) and with Zn on the sites, and lag the fluid by a fitted time.
- **5.3 Protocol:**
  - The agent saw experimental conditions and measured column properties only, never the paper's posterior.
  - **Fitted:** 6 frequencies of 0.1–31.6 Hz, all three pairs, ZnBr2 outflow chemistry.
  - **Held out:**
    - the other frequencies up to 50 Hz (bottom pair 5 Hz);
    - the flush window 48–62 h, in a separate fit that leaves it out;
    - the NaBr and CaBr2 experiments on the same column (column parameters held, species constants refitted).
  - **Logged exclusions:** frequencies above 50 Hz (top, mid) and above 5 Hz (bottom) are recorded as QC exclusions.
  - **Convergence:** two starting points reach the same optimum.
  - **Disclosures:** Δσ″ uses the pre-injection mean as baseline; the paper's 1 Hz choice was inferred from its data.
- **5.4 Results:**
  - **Fig. 8, data and both models against time:** Δσ″ at 0.1, 1 and 10 Hz for the three pairs, the paper's model shown at 1 Hz; outflow Br and Ca + Mg against both models.
  - **Fig. 9, full spectra:** measured, agent and paper (published and refitted) at 10 h (Zn front), 30 h (plateau) and 80 h (after the flush) for each pair. The paper's model cannot change spectral shape; the agent's can.
  - **Table 5, final comparison:** RMSE over the band, at 1 Hz, on held-out frequencies, in the held-out flush window, and for the transfer to NaBr and CaBr2; outflow RMSE (Me 0.44, Br 0.92 mmol/L).
  - **Fig. 10, held-out evidence:**
    - (a) RMSE against frequency, agent vs paper, with the fitted frequencies marked;
    - (b) the flush window: agent trained without it, 0.130 / 0.205 / 0.234 against the paper refitted 0.176 / 0.192 / 0.256;
    - (c) transfer to NaBr and CaBr2.
- **5.5 Analysis:**
  - **What the agent's model shows:**
    - The spectral change comes from salinity shortening relaxation times plus exchange-site composition.
    - Zn on the sites lowers surface conductance (κ = −0.29) and shortens τ further.
    - Relaxation times follow the fluid with a lag of about 3 h.
    - The τ salinity exponent differs between the pairs (1.7–1.8 at top and mid, about 0.55 at bottom). It is fitted, not predicted, and points to a property of each electrode volume.
  - **Where both models fail:** the flush window, and the bottom pair's spectral shape (flat at 0.1–1 Hz, rising above).
  - **Identifiability:** kd_Zn at its bound; K_Me flat over 0.003–0.05.
  - **What can and cannot be claimed:**
    - no mineral identity from SIP;
    - the exchange-site interpretation is conditional on the transport model;
    - one experiment and one column.
  - **What the comparison says about the paper's question:** SIP does carry sorption information. Reading it needs the full spectrum and an explicit fluid model, not a single-frequency linear proxy.
- **5.6 How the case was run:** state which steps ran in the deployed agent and which as scripts calling the same tool functions (see Open items).

### 6. Supporting evidence from other datasets (~800 words). Figures 11–13

These show that the same system says "no change", "change" and "undetermined" when each is correct. Brief; details in the Supplement or the companion paper.

- **NaCl controls, negative control** (Figs. 11 and 12 = `fig6_trustworthy_observables`, `fig7_calibration_controls`):
  - single-fit errors understate repeatability;
  - calibrated, the model agrees within 1σ;
  - no surface change claimed.
- **SMI layered column, positive control** (Fig. 13 = `fig10_smi_positive_control`): a surface change, robust in 18/18 variations, conditional on m repeating to about 10 %.
- **Apatite column, application** (Supplement, from `fig8_apatite_protocol` and `fig9_fluid_or_surface`): the fluid explains every stage on the protocol; pair 2 is unsettled.
- **Identifiability and next measurement** (Supplement, from `fig11_identifiability_next_measurement`).

### 7. Discussion (~1,100 words)

- **7.1 What made the agent trustworthy:**
  - the tool boundary;
  - refusals and "undetermined";
  - recorded exclusions;
  - mutation-guarded guardrails;
  - held-out acceptance.
- **7.2 Agents as model builders:** the comparison exposed tools the system lacked, and the acceptance rule decided which additions counted. Discuss the risk of overfitting one case and how the held-out data limit it.
- **7.3 Cloud operations lessons:**
  - idle-connection hangs;
  - model end-of-life migrations;
  - tracing-stack version drift;
  - cost and latency per conversation.
- **7.4 Limitations:**
  - one open case with an independent model;
  - physics developed with the case in view;
  - all three pairs fitted;
  - single-mechanism forward models;
  - a corpus thin on some chemistries;
  - an internal development deployment;
  - LLM nondeterminism.
- **7.5 Generalisation:** to other geophysical lab methods (ERT, NMR, seismic). The architecture, contracts and verification transfer; the physics tools do not.

### 8. Conclusions (~300 words)

### Code and data availability, acknowledgements, references

### Supplement

- **S1:** tool inventory.
- **S2:** schemas.
- **S3:** mutation list.
- **S4:** regression scorecards.
- **S5:** case data-preparation checks.
- **S6:** robustness of the case fit (multi-start, parameter profiles).
- **S7:** the apatite and identifiability figures.
- **S8:** agent transcript.
- **S9:** demo video.

## Figures

The authoritative figure list, numbering, panels, data sources and work order are in `arxiv_figure_plan.md`. Its numbering:

| Figures | Content | Section |
|---|---|---|
| 1 | Concept | 1 |
| 2–7 | System: deployment and sequence, workflow detail, corpus, characterization tools, modeling tools, the assistant in use | 3 |
| 8 | Synthetic verification | 4 |
| 9–12 | Case study: setup and protocol, data and models in time, full spectra, held-out evidence | 5 |
| 13–15 | Supporting datasets: negative control (two figures) and positive control | 6 |
| S1–S5 | Supplement | — |

The figure numbers given in the Structure section above predate this list; renumber them when drafting.

## Tables

1. **System components:** layer, service, runtime, responsibility.
2. **Tool inventory summary:** per service, the count, job groups and guardrail; generated from the registries.
3. **Case data:** experiments, pairs, frequencies, sweeps, outflow samples; fitted against held out.
4. **The two models:** structure, inputs, what is fitted, frequency coverage, number of parameters.
5. **Final comparison:**
   - RMSE per pair for the agent, the paper as published and the paper refitted: band, 1 Hz, held-out frequencies, held-out flush window;
   - transfer RMSE;
   - outflow RMSE;
   - final parameters with identifiability notes.

## Open items

1. **The deployed agent's role in the case.** The fits ran as scripts calling the Modeling-tool functions, not through the deployed agent. Either:
   - (a) register a joint column–SIP fitting tool and run the case end to end through the agent; or
   - (b) run a live session in which the agent ingests the data, calibrates, predicts with the final parameters given as input, and reports the comparison.
2. **Deploy the new tools.** The column–SIP coupling tools are on branch `validation/strobel2025-sip-coupling` and not yet deployed: redeploy, then run the live regression.
3. **Counts.** Regenerate tool and test counts and Figs. 2 and 5 on the release commit. Extend `build_numbers.py` to the case-study numbers so no number is typed by hand.
4. **Cost and latency** per conversation, from Langfuse; the temperature setting and repeated-run spread.
5. **Release.** A public repository or Zenodo DOI, the license check for the derived Strobel data (MIT), a credential scan, and the PNNL release review.
6. **Authors and affiliations;** whether to share the comparison with Strobel et al. before posting.
7. **Coordination with `paper_plan.md`:** which results stay exclusive to the *Computers & Geosciences* paper.
