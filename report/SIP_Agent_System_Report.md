# A Tool-Grounded Agent for Spectral Induced Polarization Analysis

### System description, scientific method, and current status of the deployed SIP assistant

**Prepared by:** Chao Zeng (chao.zeng@pnnl.gov), Pacific Northwest National Laboratory
**Date:** 8 September 2026
**System under description:** `AGENT/Chao_TEST` — deployed at <https://geophysics.pnnl.gov/sip-frontend/>
**AWS account:** 096429910977, region `us-west-2`, deployment profile `geophysics-admin`
**Status:** development deployment (`ENV=dev`), reachable from the PNNL network only

---

## Abstract

Spectral induced polarization (SIP) is a sensitive but non-unique geophysical measurement: the same
complex-conductivity spectrum can be produced by a change in pore-fluid chemistry, by a change in
mineral surface area, by pore-geometry evolution, or by an electrode artifact. Interpreting a
laboratory column experiment therefore means combining an instrument export, an electrochemical
consistency check, an empirical relaxation model, a geochemical speciation calculation, a pore-scale
transport argument, and the relevant literature — a workflow that is routinely done by hand, is
rarely reproducible, and whose intermediate exclusions and assumptions are seldom recorded.

This report describes a deployed system that performs that workflow as a bounded, auditable
sequence of tool calls driven by a large language model. The design rests on one constraint: **the
model reasons and writes, but never produces a number.** Every quantity that reaches the user
originates in a deterministic tool — a Kramers–Kronig check, a Cole-Cole fit, a PHREEQC run, a
pore-network model — and every such tool reports its own uncertainty, its own exclusions, and its
own failure modes. Around that constraint the system adds an immutable ingest path with explicit
provenance, a curated Parquet store, three domain tool services, a code-execution sandbox for
figures, and a per-request trace.

The system is running and in use for SIP column time series. It is a development deployment, not a
validated instrument: this report is equally explicit about what has been verified, what has only
been exercised, and what remains open.

---

## 1. Motivation and design position

### 1.1 The interpretive problem

The SIP response of a saturated porous medium is conventionally split into a real part
(σ′, conduction) and an imaginary part (σ″, polarization). A rise in σ″ during a column experiment
is the observation most often reported as evidence of biogeochemical transformation — for example,
iron-sulfide formation. That inference is not safe on its own:

- σ″ scales with the mineral–water interfacial area, so a change in surface area produces the same
  signature as a change in surface mineralogy;
- σ′ and σ″ are both sensitive to pore-fluid conductivity, which changes for reasons unrelated to
  the solid phase;
- electrode polarization contaminates the low-frequency end of the spectrum, and it is exactly that
  end that carries the largest phase magnitudes;
- a Cole-Cole fit will return parameters for a spectrum that is not Kramers–Kronig consistent, and
  those parameters will look entirely reasonable.

None of these is a novel observation. The difficulty is procedural: each is easy to state and easy
to forget, especially when a time series of twenty runs is being processed by hand under time
pressure.

### 1.2 Position taken by this system

The system is built as an *assistant that executes a discipline*, not as a chatbot with domain
knowledge. Three commitments follow from that:

**No fabricated numbers.** The language model orchestrates and narrates. Numerical results come
exclusively from tool outputs. The system prompt states this, and the tool set is structured so
that there is always a tool to call rather than an inference to make.

**Separation of observation, model, and interpretation.** These are distinct stages in the
workflow (Figure 4), distinct services in the deployment (Figure 1), and distinct sections in every
answer. A saturation index is a model result; it is not evidence of precipitation. A σ″ increase is
an observation; it is not a mineral identification.

**Auditability by construction.** Raw uploads are immutable. Derived records carry the provenance
needed to reconstruct them, including which fields were *inferred* from a filename rather than
confirmed by a person. Excluded frequency bands are recorded as QC flags rather than dropped.
Fits that rest on an optimizer bound are raised as review items rather than reported as strong
polarization.

### 1.3 Relationship to the earlier prototype

The system described here is the cloud deployment. It succeeds a single-repository prototype
(`AGENT/sip_mvp`, MVP v0.1–v0.5) that established the three-pillar decomposition — planning and
knowledge, experimental characterization, mechanistic modeling — and the scientific guardrails.
The deployment keeps that decomposition but re-expresses each pillar as an independently deployable
tool service reached over the Model Context Protocol (MCP), and replaces file-based data handling
with an event-driven ingest pipeline and a curated columnar store.

---

## 2. System architecture

![Figure 1](figures/fig1_system_architecture.svg)

**Figure 1.** Deployed architecture. Solid arrows carry data or requests; dashed arrows carry
provenance only. Editable source: [`figures/fig1_system_architecture.drawio`](figures/fig1_system_architecture.drawio).

### 2.1 Components

| Layer | Component | Runtime | Responsibility |
|---|---|---|---|
| Ingress | Internal Application Load Balancer | ALB, TLS via ACM | Single entry point at `geophysics.pnnl.gov`; path-based routing; HTTP→HTTPS redirect |
| Presentation | `sip-frontend-dev` | ECS Fargate, Streamlit, :8501 | Upload form with metadata capture, chat, figure display, review panel |
| Orchestration | `sip-agent-dev` | ECS Fargate, FastAPI + LangGraph, :8200 | Bounded reasoning loop, tool dispatch, artifact and progress stores |
| Ingest | `sip-etl-ingest-dev` | Lambda (container image) | Parse instrument exports into the curated store |
| Domain tools | `sip-char-tool-dev` | ECS Fargate, FastMCP, :8100 | 14 characterization tools |
| Domain tools | `sip-model-tool-dev` | ECS Fargate, FastMCP, :8101 | 7 mechanistic modeling tools |
| Domain tools | `sip-rag-tool-dev` | ECS Fargate, FastMCP, :8102 | 3 literature-search tools |
| Data | `geophysics-landing-zone` | S3 | Immutable raw uploads |
| Data | `geophysics-processed-zone` | S3 + Glue (`geophysics_sip`) | Curated Parquet, queryable from Athena |
| Data | `geophysics-corpus` | OpenSearch Serverless | Literature index (vector + BM25) |
| Model | Amazon Bedrock | managed | Claude Sonnet 4 for reasoning; embeddings; AgentCore code-interpreter sandbox |
| Observability | Langfuse (self-hosted) | ECS + ALB | Per-request traces keyed on the conversation thread |

### 2.2 Why the tools are separate services

Each domain capability is a separate container behind its own ALB path and its own Service Connect
DNS name. The cost is operational (five services to deploy instead of one); the returns are
directly scientific:

- **Dependency isolation.** PHREEQC (via `phreeqpython`) and OpenPNM have heavy, opinionated
  dependency trees. Keeping them out of the orchestrator means a modeling-library upgrade cannot
  break literature search or the chat UI.
- **Independent resource sizing.** Fitting is CPU-bound (2 vCPU / 4 GB); literature search is not
  (1 vCPU / 2 GB).
- **Testability.** A tool service is a pure function of its inputs and can be tested without an
  LLM in the loop. This is what makes the "tools produce all numbers" rule enforceable rather than
  aspirational.
- **Substitutability.** The MCP boundary is a typed contract. A tool can be reimplemented, or
  called from a different orchestrator, without touching the agent.

### 2.3 Network and access

The ALB is internal and its security group admits only PNNL client ranges, principally through the
organization-shared prefix list `pl-07fb11e7fcb865e8c` ("PNNL Internal Clients"), which AWS keeps
current as campus, VPN, and on-premise ranges change. The ECS tasks take no public IP; egress runs
through the shared PNNL transit gateway rather than a NAT gateway.

Two deployment details are worth recording because they are recurring sources of confusion:

1. **The ALB does not strip path prefixes.** Each MCP service therefore serves its protocol
   endpoint at its own routed prefix (`MCP_PATH`, e.g. `/sip-char/`). A consequence is that
   `https://geophysics.pnnl.gov/sip-rag/health` returns 404 — the `/health` endpoint the target
   group checks exists only at the container root and is reachable only inside the cluster.
2. **The ACM validation CNAME must stay published.** ACM reuses it for automatic renewal, and
   renewal fails silently if it is removed.

### 2.4 Presentation view

Figure 1 is drawn for reading; Figure 6 restates the same system in the AWS-icon visual language
used for slides, where the request path matters more than the network detail.

![Figure 6](figures/fig6_presentation_architecture.svg)

**Figure 6.** The same architecture in slide format. Colour follows the AWS service categories:
green storage, orange compute, purple analytics, teal machine learning, magenta database. Editable
source: [`figures/fig6_presentation_architecture.drawio`](figures/fig6_presentation_architecture.drawio).

One structural point is worth making explicit, because the shape of the diagram invites the opposite
reading. The three tool services are **not** specialist agents under a supervisor. There is a single
reasoning loop — one agent, one model, one bounded step budget — and the services it calls are
deterministic MCP tool servers with no model of their own. That is a deliberate choice: it keeps the
"tools produce every number" rule enforceable, since no service in the diagram can generate a value
by reasoning about one.

---

## 3. Data management and provenance

![Figure 2](figures/fig2_data_ingest.svg)

**Figure 2.** Ingest pipeline and provenance model. Editable source:
[`figures/fig2_data_ingest.drawio`](figures/fig2_data_ingest.drawio).

### 3.1 Capture: metadata travels with the file

An instrument export from the PSIP system records frequency, impedance magnitude, and phase per
sweep loop, together with an acquisition header. It does **not** record several things the analysis
requires — most importantly the cell constant. The upload form therefore collects, and the user
confirms, a sidecar record: column identifier, experimental condition, replicate index, instrument,
operator, free-text comment, and the cell constant *k* in centimetres.

The sidecar (`<file>.meta.json`) is written to S3 *before* the data file, so the ingest event never
fires on a file whose metadata has not yet landed. Confirmed sidecar values override anything the
parser infers, with one deliberate exception: the acquisition timestamp of an instrument export is
taken from the header, which records it to the second, in preference to the date the form pre-fills
from the filename.

### 3.2 Ingest: event-driven and idempotent on content

An S3 event notification scoped to the `uploads/` prefix and to `.csv`/`.xlsx`/`.xls` suffixes
invokes the ingest Lambda. A parser registry dispatches on file shape: an OE PSIP frequency sweep,
or a geochemical monitoring sheet.

Idempotency is defined on **content**, not on the S3 key:

```
run_id = <acquisition timestamp from the header> + "_" + sha8(raw bytes)
```

and the date partition is likewise derived from the header. The same bytes therefore always collide
regardless of how they were named or where they were uploaded. Duplicate detection scans the whole
date partition for that `run_id` rather than checking a single reconstructed key. This design
replaced an earlier filename-derived scheme under which a malformed filename — a real case, a
dropped digit in `2024010_col11_…` — created a spurious new series that bypassed deduplication and
silently duplicated a run.

Series membership is resolved from the sidecar's `column_id` + `condition`, and only falls back to
the filename stem when those are absent. Failures raise `IngestError`; the message reaches an SQS
dead-letter queue rather than being swallowed.

### 3.3 Curated store

Two Parquet tables are written under date partitions, with Glue partition projection so nothing has
to crawl the bucket:

- `sip_runs/dt=YYYY-MM-DD/…` — one row per uploaded file: identity and provenance (`run_id`,
  `series`, `original_filename`, `raw_uri`, `sha256`), the measurement context (instrument,
  operator, column, condition, replicate, acquisition settings), the cell constant, coverage
  (`n_frequencies`, `freq_min_hz`, `freq_max_hz`, loop ids), and inline QC (`n_input_rows`,
  `n_excluded_rows`, `exclusions`, `warnings`).
- `sip_sweeps/dt=YYYY-MM-DD/…` — one row per frequency per loop, located from the run's `part_key`.

Two fields carry most of the auditability burden. `inferred_fields` is a list of every value that
was derived from a filename rather than measured or confirmed, so a reader can always distinguish
an assumed fact from a recorded one. `exclusions` records every row the parser dropped and why,
capped and flagged with `exclusions_truncated` rather than silently trimmed.

The table is intentionally flat: nested structures are carried as JSON strings so the same files can
be read by the characterization tools and by Athena without a schema shim.

### 3.4 The cell constant, and why it is treated carefully

Conductivity is undefined until the cell constant is known. The convention used throughout is the
instrument's own:

$$\rho = k\,R \quad [\Omega\,\text{cm}], \qquad \sigma = 1/\rho, \qquad
\sigma' = |\sigma|\cos\varphi, \qquad \sigma'' = |\sigma|\sin\varphi, \qquad \varphi = -\psi$$

where *ψ* is the recorded (negative) impedance phase, so σ″ is positive. For the PNNL columns
*k* = 2.85 cm.

The internal conversion code works in the reciprocal *K* = 1/*k* = 0.351 cm⁻¹. Passing *k* where *K*
is expected is wrong by *k*² ≈ 8.1× — and it is wrong *silently*, producing plausible numbers. The
tool signatures therefore take `geometric_factor_cm` (the number the instrument shows) and perform
the reciprocal internally; `geometric_factor_cm_inv` remains available for callers that hold the
reciprocal form, and the system prompt warns against confusing them.

A run carries its own *k* from the sidecar through to the tools, and every result reports
`geometric_factor_source` — "supplied as k in cm", "run metadata (set at upload)", or "not
available". When it is not available, σ′, σ″ and ρ₀ are **not computed** and the agent is instructed
to say so and ask, rather than assume a value. The relaxation parameters τ, *m* and *c* remain valid
in that case; they simply carry no conductivity scale.

A single measured row, with *k* = 2.85, serves as the regression check on this path:

| Quantity | Value |
|---|---|
| *R* | 6589.469689 Ω |
| *ψ* | −0.050093 rad |
| ρ | 18779.989 Ω·cm |
| σ′ | 53.18137 µS/cm |
| σ″ | 2.666245 µS/cm |

---

## 4. Agent orchestration

![Figure 3](figures/fig3_agent_loop.svg)

**Figure 3.** One question, one bounded tool-calling loop. Editable source:
[`figures/fig3_agent_loop.drawio`](figures/fig3_agent_loop.drawio).

### 4.1 Control flow

A question arrives at `POST /agent/query` with a conversation `thread_id` and an expertise level
(Beginner, Technical, Expert). A LangGraph state graph carries the message history, the expertise
level, and tool metadata; the reasoning node runs a ReAct agent over Claude Sonnet 4 on Bedrock with
the full tool set attached. History is trimmed to a bounded number of recent human turns.

The loop is bounded at 150 steps (`AGENT_RECURSION_LIMIT`). That number is empirical rather than
arbitrary: LangGraph counts each model call and each tool call as a step, and a single realistic
scientific question — list the runs, QC two of them, fit both, export the arrays, load them into the
sandbox, plot, search the literature — spends 40–50 on its own. At the library default of 50, such
turns terminated with `GraphRecursionError` after the work had already been done, discarding it.
150 leaves room for a multi-run analysis while still stopping a genuine loop.

### 4.2 Tool inventory

Figures 7 to 9 give one capability sheet per service: what it reads, what its tools do, what typed
object each returns, and the constraints that hold across the whole service.

**Characterization (14 tools, `characterization__*`).** Dataset discovery (`list_datasets`,
`list_runs`, `get_run_metadata`, `get_monitoring_series`), raw-array export
(`export_sip_spectrum`), quality control (`run_kk_check`), model fitting (`fit_cole_cole_model`,
`auto_select_cole_cole_model`, `fit_pelton_cole_cole_model`, `fit_havriliak_negami_model`), feature
extraction (`extract_sip_features`), and three series-level tools (`qc_series`, `fit_series`,
`features_series`) that apply the corresponding single-run operation concurrently across a whole
time series.

The series-level tools exist for a reason that is both scientific and operational: a question about
a time series is one question, not one question per run. Looping the single-run tools over twenty
measurements costs a network round trip each and has, in practice, run past the client timeout and
lost a complete answer. These tools report `n_failed` and `failed_run_ids`, and the agent is
instructed to name failed runs rather than present the survivors as the whole series.

![Figure 7](figures/fig7_characterization_capability.svg)

**Figure 7.** Characterization service capability sheet. Editable source:
[`figures/fig7_characterization_capability.drawio`](figures/fig7_characterization_capability.drawio).

**Mechanistic modeling (7 tools, `modeling_*`).** `run_phreeqc_speciation`,
`simulate_equilibrium_precipitation`, `build_pore_network`, `estimate_sip_parameters`,
`simulate_mineral_precipitation_effect`, `interpret_sip_mechanism`, and `couple_phreeqc_to_sip`.

This service reads no stored data. Every tool is a pure function of the arguments it is given —
solution chemistry, mineral policy, pore geometry, observed SIP parameters — which is precisely what
makes agreement between its forward prediction and the measurement count as evidence rather than as
construction.

![Figure 8](figures/fig8_modeling_capability.svg)

**Figure 8.** Modeling service capability sheet. Editable source:
[`figures/fig8_modeling_capability.drawio`](figures/fig8_modeling_capability.drawio).

**Literature (3 tools).** Keyword (BM25), neural (vector), and hybrid search over the
`geophysics-corpus` index in OpenSearch Serverless. All three return `Citation` objects rather than
prose: a `chunk_id`, the chunk text, a score, and the document metadata. The `chunk_id` is what makes
a claim checkable — citation validation is done on chunk ids, not on titles the model may have
reconstructed. Figure and table chunks are indexed alongside the prose with their captions and asset
URLs, so a retrieved figure can be shown rather than only described.

![Figure 9](figures/fig9_literature_capability.svg)

**Figure 9.** Literature service capability sheet. Editable source:
[`figures/fig9_literature_capability.drawio`](figures/fig9_literature_capability.drawio).

**Sandbox (5 tools).** A Bedrock AgentCore code interpreter with persistent per-thread sessions:
`list_available_libraries`, `analysis_engine`, `visualization_engine`,
`load_tool_result_into_sandbox`, and `push_artifact_to_sandbox`.

### 4.3 The artifact boundary

The sandbox has its own filesystem, separate from the tool containers. A `metadata_path` returned by
a fitting tool points inside *that service's* container and does not exist in the sandbox. This is a
sharp edge that produced a specific failure mode: the model, unable to open the path, would fall
back to plotting the two or three scalars it happened to hold in context, producing a figure that
looked like a spectrum but was not one.

The system therefore provides `load_tool_result_into_sandbox`, which materialises a named tool's
result as a JSON file inside the sandbox, and the prompt requires that a failed load be *reported*
rather than worked around. Every fit tool writes `freq_hz`, `z_measured` and `z_fit` for exactly the
window that was fitted, so an overlay of model on data uses the fitted arrays rather than a curve
redrawn from the reported parameters.

Tool result summaries are lossy by design (large arrays do not belong in a transcript). Summaries
carry explicit truncation signals — `has_more_keys`, `has_more_items`, `omitted_items`,
`truncated` — and the agent is instructed to push the full artifact into the sandbox and inspect it
when it sees one.

### 4.4 Observability

Each request emits a Langfuse trace tagged with the expertise level and the domain, with the
conversation thread as the session id; a single query produces a `geophysics-query` trace and a
`LangGraph` trace. Traces are sent to a self-hosted Langfuse instance in the same account —
deliberately, so that scientific questions and data never leave the environment. `LANGFUSE_HOST` and
`LANGFUSE_BASE_URL` are both injected as ECS secrets because the supported client range spans a
rename, and a client that finds neither falls back to the public cloud endpoint.

A caveat that matters for anyone extending the system: callbacks registered on the outer graph
invocation do **not** reach the tools. The reasoning node constructs its own config for the inner
ReAct agent, so tool-level callbacks must be appended to the callback list built inside that node.

---

## 5. Scientific method

![Figure 4](figures/fig4_scientific_workflow.svg)

**Figure 4.** From measured impedance to a guarded interpretation. Editable source:
[`figures/fig4_scientific_workflow.drawio`](figures/fig4_scientific_workflow.drawio).

### 5.1 Quality control gates fitting

Before any model is fitted, the spectrum is checked for Kramers–Kronig consistency. The
implementation fits a linear RC-ladder basis to the measured impedance and reports the frequency
window over which the data are self-consistent, the indices of outlying points, and residual
magnitudes. A spectrum passes when there are no outliers and the valid window covers more than 90 %
of the measured decades.

The fitting tools accept `apply_kk_first` (default true) and fit only within the KK-valid window.
Two rules govern what happens next, and both are enforced in code rather than left to the model:

- The excluded band is **recorded**, as a QC flag and as a `freq_exclusion` field on the result. It
  is never silently dropped, and the agent must state which band was used whenever a trimmed
  spectrum was fitted.
- If too few valid points remain to support the requested model order, the tool raises rather than
  returning a degenerate fit — `RuntimeError` naming the number of surviving points and the number
  required.

### 5.2 Empirical description

Four relaxation models are available, deliberately overlapping so that the choice is explicit rather
than implicit.

The **Pelton parameterization** is the geophysical convention and the default for column work:

$$Z(\omega) = Z_{dc}\left[1 - \sum_{i} m_i\left(1 - \frac{1}{1+(j\omega\tau_i)^{c_i}}\right)\right]$$

with chargeability *mᵢ* ∈ (0,1), relaxation time *τᵢ*, and Cole-Cole exponent *cᵢ*; *n* = 1 gives the
classic four-parameter model and *n* = 2 admits a second polarization mechanism. DC resistivity
ρ₀ = *Z_dc*·*k* is reported only when the cell constant is known.

The **standard Cole-Cole** form is available for conductivity-domain work, the
**Havriliak–Negami** model as a two-exponent generalization for asymmetric relaxations, and
`auto_select_cole_cole_model` selects the number of terms by BIC rather than by eye — with the model
order and the criterion reported alongside the parameters.

**Spectral features** are extracted independently of any fit: peak imaginary conductivity, the
frequency at which it occurs, peak phase, and normalized chargeability. These are the quantities
that can be tracked across a time series without committing to a relaxation model.

### 5.3 Uncertainty and the bound-proximity check

Parameter standard errors are computed from the Jacobian at the solution. They are reported as
`*_std` fields with an `uncertainties_reported` flag, and when a fit cannot support them the flag is
false and the agent is required to write "no uncertainty estimate available" rather than a
placeholder interval.

Separately, each fit is checked for **bound proximity**. A shape parameter resting exactly on an
optimizer bound — *c*, *α*, *β* or chargeability at 1.000, or a resistance at 0 — is an artifact of
the optimization, not a measurement. This case is important precisely because it evades the obvious
check: a parameter sitting on its bound is *inside* the physically admissible range and will be
reported as physical. It is raised as a review item instead, and the agent must state it rather than
describe the result as strong polarization.

### 5.4 Mechanistic modeling

The modeling service computes a forward prediction that is independent of the measurement, so that
agreement between the two is evidence rather than construction.

**Aqueous geochemistry (PHREEQC via `phreeqpython`).** Solution speciation gives pH, pe, ionic
strength, and saturation indices; a separate tool equilibrates the solution against a mineral set
and reports the amounts precipitated.

**Pore geometry (OpenPNM).** A cubic network with lognormal pore and throat size distributions
yields porosity, specific surface area *S_p*, coordination number, and the pore-size percentiles the
SIP estimate needs.

**Forward SIP estimate (EDL physics).** Following Revil & Florsch (2010) and the empirical surface
conductance of Weller et al. (2010):

$$\tau = \frac{r^2}{2 D_{\text{eff}}}, \qquad
m = \frac{\Sigma_s}{\sigma_f r/3 + \Sigma_s}, \qquad
\mathrm{Du} = \frac{\Sigma_s}{\sigma_f r}$$

with *D*_eff = 1.3 × 10⁻⁹ m² s⁻¹ (surface ion diffusion), Σ_s ≈ 5 × 10⁻⁹ √(*I*/0.01) S, and the
Debye length κ⁻¹ = 0.304/√*I* nm for a monovalent electrolyte with *I* in mol L⁻¹. A Dukhin number
above ≈ 0.1 indicates a surface-polarization–dominated response. `simulate_mineral_precipitation_effect`
applies a pore-wall coating model to predict how precipitation shifts τ and *m*, and
`couple_phreeqc_to_sip` carries a precipitation amount in mol L⁻¹ through to a predicted parameter
shift.

Note that Σ_s here is an empirical correlation, not a Bikerman–Dukhin surface conductance. That
choice is deliberate — it is calibrated on the sandy media these columns represent — but it is a
correlation, and interpretations built on it inherit its scatter.

### 5.5 Mechanism attribution

`interpret_sip_mechanism` combines the measured parameters, the geochemical state, and the pore
geometry, and scores five candidate mechanisms rather than selecting one:

1. **Fluid-σ dominated** — diagnosed when σ″/σ′ falls below a threshold (the IP signal is a small
   fraction of the bulk conductance), or when the change in fluid conductivity between time points
   is large enough to account for the observed change on its own;
2. **Surface polarization** — high Dukhin number, σ″ tracking specific surface area;
3. **Pore-geometry change** — τ shifting in a manner consistent with a change in *r*;
4. **Redox mineral formation** — supersaturation of a redox-sensitive phase together with a
   consistent parameter shift;
5. **Artifact** — low-frequency phase magnitudes characteristic of electrode polarization.

Each candidate returns a confidence level, the evidence supporting it, and the diagnostic values
used. The output is an attribution with alternatives, not a verdict.

### 5.6 At the bench: four questions a geochemist actually asks

Sections 2 to 5 describe the system as it is built. This section describes it as it is used. The
questions below are the ones that arise in a column experiment; none of them is answerable from a
single measurement, and each requires a different combination of the same tools.

![Figure 5](figures/fig5_geochemist_view.svg)

**Figure 5.** Four questions, the evidence assembled for each, what is returned, and what is
deliberately withheld. Editable source: [`figures/fig5_geochemist_view.drawio`](figures/fig5_geochemist_view.drawio).

**"Is iron sulfide forming in column 11?"** — The system assembles PHREEQC saturation indices for
the candidate phases together with pH, pe and ionic strength; the σ″-peak and chargeability trends
across the whole series; the pore-network surface conductance and Dukhin number; and comparable
systems from the literature. What comes back is five scored mechanisms with the diagnostic numbers
behind each, not a single answer. What does not come back is a mineral identification. Pyrite in
particular is routinely supersaturated and kinetically inhibited on the timescale of a column
experiment, so SI > 0 is reported as thermodynamic favourability and the missing step — XRD, SEM, or
equivalent solid-phase confirmation — is named.

**"Is the σ″ rise mineralogy, or just ionic strength?"** — This is the question the guardrails exist
for. Fluid conductivity is not mentioned as a caveat; it is scored as one of the five candidates,
using the σ″/σ′ ratio, the fluid conductivity at both time points, the ionic strength from PHREEQC,
and the Dukhin number. If a change in fluid conductivity alone could account for the observation,
the system says so rather than attributing the change to the solid phase.

**"Can I trust the low-frequency end of this spectrum?"** — Every run gets a linear Kramers–Kronig
check before anything is fitted. The answer names the KK-valid band and the excluded band, and the
exclusion is recorded as a QC flag on the run rather than applied invisibly. When too few valid
points survive to support the requested model order, the tool refuses and reports the point count
instead of returning a degenerate fit.

**"How did the column evolve over three weeks?"** — The series-level tools run QC, fitting and
feature extraction across every run concurrently, and the geochemical monitoring series is joined on
time. Results carry 1σ intervals from the Jacobian, or an explicit statement that no uncertainty
estimate is available; runs that failed are named rather than dropped; and plots are drawn from the
stored fitted arrays rather than redrawn from the reported parameters.

Two things are worth stating about what this changes in practice. First, the benefit is not
primarily speed. It is that the checks which are easy to skip under time pressure — the KK gate, the
fluid-conductivity confounder, the bound-proximity check, naming an excluded band — happen on every
run whether or not anyone remembers them. Second, columns three and four of Figure 5 are a single
deliverable. A result whose limits are stated separately, or later, is read as a result without
limits.

---

## 6. Scientific guardrails

The following are enforced in the system prompt and, wherever it is possible to do so, in the tools
themselves. They are listed in full because they are the substance of the system's claim to be a
scientific instrument rather than a convenience.

| Guardrail | Rationale |
|---|---|
| Never infer mineral identity from SIP data alone | σ″ responds to interfacial area and surface chemistry, not to mineral identity |
| A saturation index is not proof of precipitation | SI > 0 is thermodynamic favourability; kinetics may forbid it on the experimental timescale (pyrite being the standard case) |
| Always consider fluid conductivity as a confounder | σ′ and σ″ both respond to it, and it changes for reasons unrelated to the solid phase |
| Solid-phase confirmation is required for definitive identification | XRD, SEM, or equivalent — geophysics alone cannot close the argument |
| Separate observation, model result, and interpretation | These have different epistemic status and must not be merged in a summary |
| Report uncertainty; never a placeholder interval | An unquantified uncertainty must be stated as unquantified |
| A bound-resting parameter is an artifact, not a measurement | It passes the admissibility check and would otherwise be reported as a strong result |
| Name the frequency band when a trimmed spectrum was fitted | A fit over a trimmed spectrum is not a fit over the measured range |
| An absent result is not a negative result | PHREEQC returning no saturation indices means none were computed — not that the minerals are undersaturated |
| Name failed runs in a series | Presenting the survivors as the series overstates coverage |
| Cite author and year for literature-based claims | Retrieval-grounded claims must be checkable |

The "absent is not negative" rule deserves emphasis. It is the guardrail most often violated by
language models operating over scientific tools, and its failure mode is the most damaging: silence
from a model is converted into a positive finding of absence, which reads exactly like a result.

---

## 7. Current status

### 7.1 What is deployed and working

- The full path from upload through ingest, characterization, modeling, literature search, and
  figure generation is deployed and has been exercised end to end against real column data.
- Twenty-one runs across three series (`col11_10mMNaCl`, `col2_10mMNaCl`, `col32_1mMNaCl`) are in
  the curated store, backfilled with *k* = 2.85 cm on 4 September 2026. Two test series
  (`e2e-check`, `logfix-check`) deliberately carry no cell constant, and serve as the check that
  the "no *k*" path reports rather than assumes.
- Langfuse tracing is confirmed end to end: one query produces two traces retrievable by session id.

### 7.2 Automated tests

Static count of test functions in the repository, by service:

| Service | Test files | Test functions |
|---|---|---|
| Characterization-tool | 5 | 46 |
| ETL-tool | 3 | 31 |
| Agentic-systems | 3 | 16 |
| frontend | 2 | 16 |
| Modeling-tool | 0 | 0 |
| **Total** | **13** | **109** |

The ETL suite was last confirmed green on 4 September 2026 (33 tests collected under that service's
virtual environment; the count differs from the static figure because of parameterization). The
figures above are counted from source, not from a test run made for this report.

### 7.3 Gaps and limitations

These are stated plainly because they bound what the system's output can be used for.

**No tests on the modeling service.** The service with the most physics in it — PHREEQC coupling,
pore-network construction, the τ and *m* estimators, the five-mechanism attribution — has no
automated test suite. Its outputs have been checked by inspection, not by regression. This is the
single largest gap in the system.

**No end-to-end scientific regression.** The earlier prototype's evaluation rule — that every major
change be assessed against a RAG retrieval set, a SIP fitting benchmark, a PHREEQC benchmark, and a
full-workflow regression — has not been carried into the deployment. Retrieval and modeling changes
are currently accepted on the evidence of a live run, which is exactly what that rule exists to
forbid.

**Empirical surface conductance.** Σ_s comes from a correlation fitted to sandy media. It is not a
first-principles quantity, and mechanism attribution that turns on the Dukhin number inherits its
uncertainty. No propagated uncertainty is reported for the forward SIP estimate.

**Development environment only.** `ENV=dev`; the CDK configuration defines a production environment
for the shared infrastructure only. There is no authentication layer beyond network-level access
control: anyone who can reach the ALB can use the system and read all uploaded data.

**No reactive transport, no Bayesian calibration, no propagated uncertainty quantification.**
Deferred deliberately from the prototype scope, and still deferred.

**Interpretations are hypotheses.** Mechanism attribution combines an empirical forward model with a
thermodynamic calculation and a measured spectrum. Agreement among them is supporting evidence.
It is not solid-phase confirmation, and no output of this system should be reported as a mineral
identification.

---

## 8. Recommended next steps

In priority order, weighted by how much each closes a stated gap.

1. **Test the modeling service.** Fixture-based tests for PHREEQC speciation against published
   saturation indices, for pore-network geometry against analytical cases, and for the τ/*m*
   estimators against worked examples from Revil & Florsch (2010). This is the highest-value item
   by a clear margin.
2. **Restore the evaluation gate.** Port the prototype's four benchmark suites — RAG retrieval, SIP
   fitting, PHREEQC, full-workflow regression — into the deployment, and require them to run before
   a retrieval or modeling change is accepted.
3. **Propagate uncertainty through the forward model.** Carry the scatter in Σ_s and in the pore-size
   distribution through to intervals on predicted τ and *m*, so that agreement between prediction
   and measurement can be assessed rather than asserted.
4. **Formalize the time-lapse path.** Trends in *m*, τ, *c*, σ″ peak, peak frequency, fluid
   conductivity, and saturation indices are the primary scientific output for column experiments and
   should be a first-class series-level tool rather than an emergent behaviour of the agent.
5. **Add authentication** before any use beyond the current development group.
6. **Add a redox-consistency validator** ahead of PHREEQC, to flag reduced sulfur supplied under
   oxidizing pe and to downgrade FeS-based conclusions accordingly — carried over from the
   prototype's v0.5 plan and not yet implemented in the deployment.

---

## Appendix A — Endpoints

| Path | Service | Notes |
|---|---|---|
| `/sip-frontend/*` | Streamlit UI | Primary user entry point |
| `/agent`, `/agent/*` | Agent backend | `POST /agent/query`, `GET /agent/health`, progress endpoint |
| `/sip-char/*` | Characterization MCP | MCP protocol endpoint; `/health` is cluster-internal |
| `/sip-model/*` | Modeling MCP | as above |
| `/sip-rag/*` | Literature MCP | as above |

Inside the cluster, services address one another over Service Connect: `http://sip-char-tool:8100/sip-char/`,
`http://sip-model-tool:8101/sip-model/`, `http://sip-rag-tool:8102/sip-rag/`, `http://sip-agent:8200`.

## Appendix B — Notation

| Symbol | Meaning | Units |
|---|---|---|
| *R*, *Z* | measured resistance / complex impedance | Ω |
| *ψ* | recorded impedance phase (negative) | rad |
| *φ* | polarization phase, *φ* = −*ψ* | rad |
| *k* | cell constant, ρ = *k R* | cm |
| *K* | reciprocal cell constant, *K* = 1/*k* | cm⁻¹ |
| ρ, ρ₀ | resistivity, DC resistivity | Ω·cm |
| σ′, σ″ | real and imaginary conductivity | S/cm (reported µS/cm) |
| *m* | chargeability | — |
| *τ* | relaxation time | s |
| *c*, *α*, *β* | Cole-Cole / Havriliak–Negami exponents | — |
| Σ_s | specific surface conductance | S |
| *I* | ionic strength | mol L⁻¹ |
| Du | Dukhin number | — |
| *S_p* | specific surface area | m²/m³ |
| SI | saturation index | — |

## Appendix C — Figure sources

All figures are maintained as draw.io (diagrams.net) documents. Each `.drawio` file is uncompressed
mxGraph XML and opens directly at <https://app.diagrams.net> or in the VS Code Draw.io Integration
extension. The `.svg` and `.png` renderings in `figures/` are generated from the same declarative
specification by `figures/make_figures.py`:

```bash
python3 figures/make_figures.py
```

If a figure is edited by hand in draw.io, export the SVG from draw.io (File → Export as → SVG)
rather than re-running the generator, which would overwrite the edit.

## Appendix D — Selected references

- Pelton, W. H., Ward, S. H., Hallof, P. G., Sill, W. R., & Nelson, P. H. (1978). Mineral
  discrimination and removal of inductive coupling with multifrequency IP. *Geophysics*, 43(3),
  588–609.
- Revil, A., & Florsch, N. (2010). Determination of permeability from spectral induced polarization
  in granular media. *Geophysical Journal International*, 181(3), 1480–1498.
- Weller, A., Slater, L., Nordsiek, S., & Ntarlagiannis, D. (2010). On the estimation of specific
  surface per unit pore volume from induced polarization: A robust empirical relation fits multiple
  data sets. *Geophysics*, 75(4), WA105–WA112.
- Parkhurst, D. L., & Appelo, C. A. J. (2013). *Description of input and examples for PHREEQC
  version 3*. U.S. Geological Survey Techniques and Methods 6-A43.
- Gostick, J., et al. (2016). OpenPNM: A pore network modeling package. *Computing in Science &
  Engineering*, 18(4), 60–74.
- Boukamp, B. A. (1995). A linear Kronig–Kramers transform test for immittance data validation.
  *Journal of the Electrochemical Society*, 142(6), 1885–1894.
