# Written report: outline built on the presentation figures

This is a plan for the written report, a PNNL technical report of about 6,000–8,000 words. It follows the seven sections of the deck (`REPORT_PLAN.md`), and every figure comes from `presentation/0x_*/`.

`REPORT_PLAN.md` covers the slides; this file covers the document. Figure numbers here are the report's own numbers, not the file names. In particular, `fig10_*` exists twice under different meanings, once for the deployment and once for the SMI case.

**Where the numbers come from:**
- **Case II (SMI):** `paper/figures/out/numbers.json` (`smi.*`). Each value there names the tool that produced it.
- **Case I (synthetic):** `synthetic/blind/SCORE.md` and `answer_key.json`.
- **The demo frames** (`f*.jpg`) are illustrations of the interface. Do not quote numbers from them where `numbers.json` has the value.

Working title: *An AI assistant for interpreting spectral induced polarization (SIP) column experiments: design, deployment and verification.*

---

## Front matter
- **Summary** (about 300 words, written last):
  - the problem: SIP column data are ambiguous between pore-fluid and surface changes, and interpretation is slow and inconsistent;
  - what was built: an assistant whose numbers all come from tools;
  - where it runs: AWS, open to the PNNL network;
  - how it was verified: a blind synthetic test (4 of 4 verdicts right) and a real digitized column;
  - what it cannot do.
- **Acronyms:** SIP, PSIP, KK, BIC, MCP, ECS, ALB, AOSS, AGW, SMI.

---

## 1. Introduction and setting (about 700 words; no figure)
1. **Why SIP interpretation of reacting columns is hard.**
   - τ, m and c respond both to the pore fluid and to the solid surface.
   - Effluent and SIP are sampled on different schedules.
   - Digitized or legacy data come without error bars.
2. **What an assistant adds, and what it must not do.**
   - The language model plans and explains; tools compute.
   - It says "undetermined" when the data cannot decide.
3. **The setting.**
   - It is a deployed service, reachable at `https://geophysics.pnnl.gov/sip-frontend/` from the PNNL network.
   - A researcher uploads data and asks questions in plain language.
   - Section 4 gives the deployment.
4. **The rest of the report** follows the order of the deck.

---

## 2. Agent structure (about 800 words)

**Figure 1:** `01_agent_structure/fig2_workflow_top.png`, the upper panel only, cropped from `fig2_workflow.png`.

> *Figure 1. The deployed assistant. A researcher's question reaches the geophysics agent, which runs a LangGraph ReAct loop on Claude Sonnet 5.5 (Amazon Bedrock). It plans, calls tools from three services (characterization, 18 tools; modeling, 24; literature, 3), runs analyses and plots in a code sandbox, and explains the results. Uploads are curated by the ETL pipeline before any tool reads them.*

**Text to write:**
- **2.1 Roles.** The language model plans and explains. Each tool does one deterministic computation and returns a schema-validated result.
- **2.2 The loop.**
  - The agent picks tools, reads their structured outputs and decides the next call.
  - The number of calls is bounded.
  - It writes its own figures in the sandbox.
- **2.3 Guardrails.**
  - No number from the model.
  - A tool refuses rather than fill in a default.
  - Held parameters are never reported as recovered.
  - Every verdict carries its uncertainty source.
  - Observation, model result and interpretation are kept apart.
- **2.4 Response depth.** Beginner, Technical or Expert changes the explanation, not the computation.

**Done:** Figure 1 is cropped to the upper panel, because the lower panel repeats Figure 7. The full version stays in `fig2_workflow.png` for slides.

---

## 3. The three services (about 1,500 words)

Each subsection gives what the service is for, its tool groups, and the rule it enforces. Table 1 summarizes all three.

### 3.1 Literature service
**Figure 2:** `02_three_services/a_literature_service.png`.

> *Figure 2. The literature corpus behind the literature service: 1,652 documents by (a) year, (b) source, (c) journal and (d) topic; (e) completeness of metadata; (f) the three search tools. Keyword search is BM25; semantic search uses Titan Text Embed v2 (1024-d); hybrid search combines them as 0.3 BM25 + 0.7 semantic and is the default. Results are citable chunks with title, authors, DOI and page. The service never supplies numbers.*

**Points:**
- How the corpus was curated: OUP, a legacy collection, Scopus, OSTI, Wiley, ADAMS.
- The corpus covers few topics in apatite/phosphate (2 documents) and Hanford/vadose zone (39). This limits what the literature can say about Case II.
- Figures and tables are pulled from the cited papers.

### 3.2 Characterization service
**Figure 3:** `02_three_services/b_characterization_service.png`.

> *Figure 3. The characterization service: 18 tools in six groups, named as registered. Each group's rule is shown in italics. Tools read only the curated store; a frequency trim is recorded, never applied silently; τ is reported only when its peak is in band and resolved.*

**Points:**
- The KK check.
- Cole-Cole, Pelton and Havriliak-Negami fits, with BIC order selection.
- Fitting of σ″ alone for digitized spectra:
  - the resolved-τ gate;
  - `main_term_ambiguous`;
  - `error_scale` for resampled points.
- Seigel m.
- Between-run reproducibility, against within-fit error.

### 3.3 Modeling service
**Figure 4:** `02_three_services/c_modeling_service.png`.

> *Figure 4. The modeling service: 24 tools in seven groups, covering PHREEQC speciation, the pore-scale forward model (OpenPNM with EDL physics), the pore fluid and the time axis, calibration and misfit, fluid-versus-surface tests, robustness, and inversion and design. No modeling tool reads the data store; inputs come from characterization outputs or the user.*

**Points:**
- A saturation index is a model result, not evidence of precipitation.
- The relations τ = r²/2D_eff and m = Σs/(σw·r/3 + Σs).
- Misfit is in σ units.
- The m·σw budget and the fluid-only prediction, with the fitted salinity exponent b.
- A verdict counts as robust only if it holds in at least 90 % of variations.
- Degeneracies are reported.

**Table 1. Services at a glance.** For each service: purpose, tool groups (count), data it reads, the rule it enforces, and its backing engine (OpenSearch Serverless, NumPy/SciPy fits, PHREEQC, OpenPNM).

---

## 4. Cloud deployment (about 800 words)

### Figure 5: `03_cloud_setting/fig10_aws_deployment.png`

> *Figure 5. Deployment on AWS:*
> - *the five services run as ECS Fargate containers in a private VPC, behind an internal load balancer reachable only from the PNNL network;*
> - *uploads land in S3 and pass an ETL Lambda (validation, duplicate check by sha256, failed uploads sent to an SQS queue) into a Parquet store read through Glue and Athena;*
> - *the agent calls Bedrock (Claude Sonnet 5.5) and an AgentCore code sandbox; the literature tool queries OpenSearch Serverless.*

### Figure 6: `03_cloud_setting/fig2_data_ingest.png`

> *Figure 6. The ingest pipeline and its provenance model. Raw uploads are never rewritten, and every derived record carries what is needed to rebuild it.*

**Updated 2026-11-11** to match `ETL-tool/etl/pipeline.py`:
- the duplicate check uses the full sha256 across all date partitions, and runs before parsing;
- the parser registry lists PSIP, digitized spectra, x-y series and monitoring sheets;
- there is one data table per kind;
- the upload form checks the same hash first.

**Text to write:**
- **4.1 Components and why each is there.**
- **4.2 Data path and provenance.**
  - Raw data are immutable.
  - A sidecar file records the metadata the user confirmed.
  - A repeat upload is detected by content, not by file name.
- **4.3 Security and access.**
  - Internal ALB only, with HTTPS.
  - Private subnets.
  - No credentials in images.
- **4.4 Operational lessons.**
  - Idle connections are rebuilt after 60 s.
  - The RAG index is kept warm every 10 min.
  - Request latency after idle time fell from about 205–237 s to 60–66 s.
- **4.5 Cost and scaling.** This is optional; include only if figures are available.

**Table 2. AWS resources.**
- **Columns:** resource, name, size or setting, and role.
- **Source:** `infra-cdk/config.py`. For example, the agent, characterization and modeling services each get 2 vCPU and 4 GB; the frontend and RAG services get 1 vCPU and 2 GB; the Lambda gets 2,048 MB.

---

## 5. Experiment process flow (about 900 words)

**Figure 7:** `04_process_flow/fig2c_workflow_slide.png`.

> *Figure 7. How a column is interpreted. Each step names its tools, what it produces (→) and when it stops or refuses (×):*
> - *Q1 trust: τ, c and m ± 1σ;*
> - *Q3 pore fluid per stage;*
> - *Q3 fluid or surface, in σ;*
> - *Q4 robustness, at least 90 % of variations;*
> - *Q2/Q5 identifiable parameters and the next measurement;*
> - *the answer, which separates observation, model and interpretation.*

**Text to write:**
- **5.1 From the lab to the assistant.**
  - What to upload: spectra, a fluid or effluent record, and metadata such as the cell constant k = 2.85 cm.
  - What the ETL checks.
- **5.2 Each step,** with its pass and refuse conditions.
- **5.3 What "undetermined" means operationally:**
  - an unresolved τ;
  - an m within 2σ of zero;
  - a verdict that holds in fewer than 90 % of runs.

**Appendix A1:** `04_process_flow/fig2b_workflow_detail.png`, the detailed flow.

---

## 6. User interface (about 500 words)

**Figure 8:** `05_user_interface/fig8_user_interface.png`.

It was assembled from full-resolution captures (2880 px wide, taken headless on 2026-11-11):
- (a) `ui_a_welcome.png`;
- (b) `ui_c_confirm_form.png`;
- (c) `ui_e_already_ingested.png`.

`ui_b_upload_panel.png` is the empty upload panel, a spare.

> *Figure 8. The web interface:*
> - *(a) start page: the response depth (Beginner, Technical or Expert), upload, and what the three services do.*
> - *(b) the upload form for a file whose name does not follow the `YYYYMMDD_column_condition` convention. The column id and condition are entered by hand. The cell constant k and the notes travel with the file as a sidecar.*
> - *(c) a repeat upload: the file's hash matches a dataset already in the store, so nothing is uploaded and the existing series is offered.*

No file was uploaded while capturing (b). The browser was closed without pressing "Upload 1 file(s)".

**Text to write:**
- Conversation threads.
- Response depth.
- Upload with confirmed metadata.
- What the user sees while the agent works: progress and tool calls.
- Figures appear inline.
- A repeat upload offers the existing dataset.

The 1053×733 video frames (`f*.jpg`) stay for the slides only.

---

## 7. Example responses (about 900 words)

| Fig. | Asset | Shows |
|---|---|---|
| 9 | `_deck_original/slide08_example_c.png` (with `_a` and `_b` if the answer continues) | A literature answer: iron-mineral precipitation and SIP. Each claim is tied to a cited source (Slater et al. 2005, DOI shown; Hao et al. 2021). It states what the corpus lacks and that one search failed. |
| 10 | `06_example_responses/f30.jpg` | A quantitative answer. Assumptions are listed (an uncalibrated 10 µm radius; 12 % fluid error). It gives a table of observed m against the fluid-only prediction with residuals in σ, the confounder budget, and the 18-run robustness check. |
| 11 | `06_example_responses/fig11_literature_next_refusal.png` (cropped from `f37`, `f39` and the lower part of `f40`) | (a) literature tied to the analysis, quoting the source report's hedge; (b) candidate mechanisms, the one next measurement, and a tool refusal passed on honestly (the ranking is labelled as judgement); (c) a figure pulled from the cited report, shown with its source. |

**Text to write:**
- **7.1 Anatomy of an answer.**
  - The answer comes first.
  - Then inputs and assumptions, results, and limits.
  - Then what would firm it up.
- **7.2 Citations.** They come from retrieved chunks only. Quotes are short and attributed.
- **7.3 When a tool refuses:** what the user sees.

The caption for Figure 10 must say these are the demo's numbers on day-15 reference; the report's Case II analysis (section 8.2) uses the pooled exponent instead.

---

## 8. Case studies (about 2,000 words)

### 8.1 Case I: synthetic column, blind test against known truth

**Figure 12:** `07_case_studies/synthetic/fig_synthetic_verification.png`.

> *Figure 12. Verification on synthetic data:*
> - *(a) scenario C (salinity pulse, then a surface rise): fitted m against the true m, with the stages where the fluid-only test finds a change;*
> - *(b) m is exact for the shape it assumes, and biased when an unmodelled term sits above the band;*
> - *(c) verdicts against the truth before and after the fixes; where b falls outside 0–0.5 the verdict is withheld.*

**Figure 13:** `07_case_studies/synthetic/fig13_agent_figures_b_c.png`, two panels: (a) col82 and (b) col83.

> *Figure 13. The agent's own figures from the blind test:*
> - *(a) col82 (scenario B, surface only): observed m against the fluid-only prediction for b = 0 and b = 0.5. Day 20 is above the ±1σ band but inside ±2σ; days 30–60 lie well outside it;*
> - *(b) col83 (scenario C, both): with b fitted at 0.36, days 10–20 follow the fluid and days 30–60 lie above it.*

**Table 3. Blind scorecard,** from `SCORE.md`.

| Column | Hidden scenario | Truth | Agent's verdict | Right? |
|---|---|---|---|---|
| col81 | A | no surface change | no change; b = 0.36 (true 0.35) | yes |
| col82 | B | change from day 20 | change; onset placed between day 10 and day 30 | verdict yes; onset one stage late (day 20 at +1.3 to +1.7σ) |
| col83 | C | change from day 30 | change from day 30 (+4.0, +7.8 and +13.3σ) | yes |
| col84 | D | no surface change | no change (12 of 12 runs) | yes |

**Text to write:**
- **Method.**
  - How the scenarios were generated (`synthetic/make_synthetic.py`).
  - They were uploaded through the normal upload path under neutral names.
  - Each column got three fixed questions in a new conversation.
  - The answer key was never uploaded.
- **Results.** As in Table 3.
- **What it shows:**
  - no false surface claims;
  - the salinity exponent is recovered;
  - the detection limit is a 15 % step at 2 % noise.
- **Limits:**
  - one run per scenario;
  - the scenarios with an unmodelled relaxation were not given to the agent;
  - the agent called the synthetic spectra "digitized".

### 8.2 Case II: real digitized data, the SMI layered column

**Figure 14:** `07_case_studies/digitized_smi/fig3_48_fits.png`, data preparation. Use it here or move it to Appendix A2.

> *Figure 14. Digitizing PNNL-30440 Fig. 3.48 (seven stages): phase and σ′ points kept (blue) and rejected (red ×), and the σ″ = σ′·tan φ spectra passed to the fitting tool.*

**Figure 15:** `07_case_studies/digitized_smi/fig10_smi_positive_control.png`.

> *Figure 15. The SMI layered column:*
> - *(a) σ″ rises at constant flow;*
> - *(b) the pore fluid is near artificial groundwater (AGW) from day 15. Effluent days 40–58.5 give 292 ± 36 µS/cm, and the bulk-derived fluid agrees;*
> - *(c) observed m against the fluid-alone prediction (Σs ∝ I^0.14);*
> - *(d) the m repeatability at which each departure would fall within 2σ, compared with the between-run scatter of the NaCl controls.*

**Numbers for the text** (`numbers.json`, `smi.*`). **Superseded 2026-11-11:** these values predate the fit corrections. The current values are in `pnnl_smi/out_20261111/` and in REPORT_DRAFT.md §8.2; `numbers.json` has been rebuilt from them.

- **Resolved τ:** days 15, 26, 27, 33 and 46. Days 3 and 55 are not resolved.
- **Seigel m:**

  | Day | m |
  |---|---|
  | 15 | 0.049 ± 0.008 |
  | 26 | 0.062 ± 0.003 |
  | 33 | 0.080 ± 0.004 |
  | 46 | 0.113 ± 0.004 |
  | 55 | 0.30 ± 0.17 (uninformative) |

- **Pore fluid:**
  - AGW window: 292 ± 36 µS/cm (n = 4).
  - First effluent sample: 1,149 µS/cm. This is not pore water at any SIP stage.
  - Bulk-derived F = 5.48 ± 0.67.
- **Fluid-only residuals,** pooled b, with AGW at every stage:

  | Day | Residual |
  |---|---|
  | 26 | +1.1σ |
  | 27 | +1.9σ |
  | 33 | +2.7σ |
  | 46 | +5.6σ |

  With the bulk-derived fluid instead, day 46 is +4.7σ.
- **Confounder budget:**
  - AGW at every stage: `surface_change_survives`, a 2.32-fold surface term.
  - Bulk-derived fluid: 2.03-fold.
- **Robustness:** 18 of 18 runs agree under both fluid choices.
- **Repeatability condition:**
  - The day-46 verdict holds up to 3.46× the fit errors (AGW) or 2.86× (bulk-derived fluid). That means m must repeat to within about 11 % (AGW) or 9 % (bulk-derived fluid).
  - The 1 mM NaCl control (col32) repeats to about 5 %, so the condition is plausible.
  - The 10 mM control (col11) repeats to about 65 %, so the condition is not guaranteed.

**Text to write:**
- **Data and digitizing,** including the uncertainty that digitizing does not capture.
- **Q1 to Q4 in turn,** following Figure 7.
- **What the agent concluded:**
  - from day 33 to day 46, m rises beyond what the fluid explains;
  - this is consistent with the source report's iron attribution, but SIP alone cannot identify the mineral;
  - the next measurement is the pore-water conductivity at this layer.
- **Video:** the demo (`sip_agent_demo_2026-11-11_short_top.mp4`, 2:15) as a supplementary item.

**Decision:**
- The recorded demo (Figure 10, day-15 reference, b = 0 and 0.5) and this section (pooled b = 0.14) give different residuals for day 46: +4.3σ and +5.6σ. Both are right for their own assumptions.
- The report should present the pooled-b analysis as the result, and the demo as an illustration of the interface only.

### 8.3 Optional: the apatite column (mixed case)
Paper figures 8–9 (`paper/figures/out/fig8_apatite_protocol.png`, `fig9_fluid_or_surface.png`) show where the agent cannot decide. Include this as a short subsection or Appendix A3 if space allows. It is the counterpart to Case II.

---

## 9. Discussion (about 800 words; no new figure)
- **9.1 What the two cases show together:**
  - no false claims on known truth;
  - a qualified positive result on real data;
  - "undetermined" where the data cannot decide.
- **9.2 Lessons for the lab:**
  - record the flow rate;
  - sample the effluent at SIP times;
  - run replicates (repeatability of m is the deciding condition);
  - an independent pore size (XCT);
  - solid-phase confirmation (XRD).
- **9.3 Limitations:**
  - a single-mechanism forward model;
  - NaCl-equivalent ionic strength;
  - effluent taken as pore water;
  - digitizing error not propagated;
  - answers vary run to run;
  - no XRD tool yet, so the deck's slide 4 must not claim one.
- **9.4 Reliability of the system:**
  - tests;
  - mutation checks;
  - live regression.
  - Give counts only from a fresh run on the release commit.

## 10. Conclusions and next steps (about 300 words)

## Appendices
- **A1:** detailed process flow (`fig2b_workflow_detail.png`).
- **A2:** digitizing QC (Figure 14), if moved here.
- **A3:** apatite column (optional).
- **A4:** full tool inventory, one row per tool. Generate it from the three `mcp_server.py` files rather than by hand.
- **A5:** blind-test questions and the agent's verbatim answers (`synthetic/blind/answers/`).

---

## Figure and table list

| Report | File (under `presentation/`) | Status |
|---|---|---|
| Fig. 1 | `01_agent_structure/fig2_workflow_top.png` | ready (cropped) |
| Fig. 2 | `02_three_services/a_literature_service.png` | ready |
| Fig. 3 | `02_three_services/b_characterization_service.png` | ready |
| Fig. 4 | `02_three_services/c_modeling_service.png` | ready |
| Fig. 5 | `03_cloud_setting/fig10_aws_deployment.png` | ready |
| Fig. 6 | `03_cloud_setting/fig2_data_ingest.png` | ready (updated 2026-11-11) |
| Fig. 7 | `04_process_flow/fig2c_workflow_slide.png` | ready |
| Fig. 8 | `05_user_interface/fig8_user_interface.png` | ready (full-resolution captures) |
| Fig. 9 | `_deck_original/slide08_example_c.png` (+ a, b) | ready |
| Fig. 10 | `06_example_responses/f30.jpg` | ready (low resolution) |
| Fig. 11 | `06_example_responses/fig11_literature_next_refusal.png` | ready (from video frames, so soft in print) |
| Fig. 12 | `07_case_studies/synthetic/fig_synthetic_verification.png` | ready |
| Fig. 13 | `07_case_studies/synthetic/fig13_agent_figures_b_c.png` | ready |
| Fig. 14 | `07_case_studies/digitized_smi/fig3_48_fits.png` | ready (or move to Appendix A2) |
| Fig. 15 | `07_case_studies/digitized_smi/fig10_smi_positive_control.png` | ready |
| Table 1 | services at a glance | to write |
| Table 2 | AWS resources | to write, from `infra-cdk/config.py` |
| Table 3 | blind scorecard | ready (`SCORE.md`) |

## Order of work
1. ~~Figures 1, 6, 8, 11 and 13~~: done, 2026-11-11.
2. Draft sections 8 (cases) and 5 (process flow) first. They carry the evidence.
3. Then sections 2–4 and 6–7.
4. Discussion, introduction, and the summary last.
5. Before release:
   - check every number against `numbers.json` or `SCORE.md`;
   - rerun the tests and the mutation set on the release commit;
   - run the credential scan;
   - complete the PNNL information release review.
