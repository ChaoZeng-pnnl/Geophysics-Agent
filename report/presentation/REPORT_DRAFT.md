# An AI assistant for interpreting spectral induced polarization (SIP) column experiments: design, deployment and verification

---

## Abstract

The U.S. Department of Energy Office of Environmental Management (DOE-EM) needs reliable ways to determine whether subsurface treatments are producing the changes intended to immobilize contaminants. Spectral induced polarization (SIP) can track changes in treated sediments, but shifts in pore-water chemistry can produce signals similar to those caused by mineral precipitation or changes at sediment surfaces. Pacific Northwest National Laboratory (PNNL) developed an artificial intelligence (AI) assistant, deployed for PNNL users, that uses a language model to plan analyses and explain findings, while deterministic tools fit spectra, test whether pore-water changes alone explain the observed signals, and assess how measurement uncertainty affects the interpretation. In a blind test, the assistant correctly interpreted all four synthetic columns and made no false claim of surface change. Analyses of two previously published column experiments showed that pore-water changes explained the chargeability changes at every stage of an apatite-treated column, while evidence of surface alteration in a sulfur-modified iron column depended on assumptions about unmeasured pore-water conductivity and measurement repeatability. For DOE-EM, these results provide a basis for designing more informative treatability studies by measuring pore-water conductivity alongside SIP and collecting replicate spectra. Better measurements and more consistent interpretation can help DOE-EM assess whether treatment amendments are producing the intended subsurface changes and decide which approaches warrant field evaluation.

## Summary

The U.S. Department of Energy Office of Environmental Management (DOE-EM) is evaluating amendments, such as phosphate solutions and reactive iron, that immobilize contaminants such as uranium and strontium in place, and it needs to know whether a treatment is producing the intended change below ground. Spectral induced polarization (SIP) is a candidate monitoring method because it is non-invasive, can be repeated through time, and responds to changes at mineral surfaces. Its observables, however, respond to the pore fluid as well as to the solid surface, and laboratory and legacy data rarely carry the fluid record or the uncertainties needed to tell the two apart. A signal caused by a change in pore water can therefore be read as evidence that a treatment worked. Interpretation done by hand is also slow and can differ between analysts.

This report describes an artificial intelligence (AI) assistant built for that interpretation and deployed for Pacific Northwest National Laboratory (PNNL) users. A single reasoning agent (Claude Sonnet 5.5 on Amazon Bedrock) plans the analysis and explains the results. Every number comes from one of 45 deterministic tools in three services: characterization (18 tools for quality control, spectral fitting, chargeability and repeatability), modeling (24 tools for geochemical speciation with the PHREEQC code, a pore-scale forward model, fluid-versus-surface tests, robustness and measurement design) and literature (3 tools for search over 1,652 documents). A tool that lacks a required input refuses rather than supplying a default, and the agent passes refusals and conflicts on to the user. The system runs in a private Amazon Web Services (AWS) cloud network reachable only from the PNNL network, and raw uploads are never modified.

The assistant was tested in two ways. On four synthetic columns with a hidden answer, it gave the right verdict in all four, made no false claim of surface change, and recovered a salinity exponent it was never told (0.36 against a true 0.35). On two columns digitized from a published PNNL report (Emerson et al. 2021), the same tools reached opposite verdicts, each for stated reasons. In the apatite-amended column, the change in pore water explained the chargeability at every stage. In the sulfur-modified iron column, the tools found a rise in chargeability beyond what the pore fluid explains (+3.4 to +4.4σ at day 46), but that result is conditional on an unmeasured fluid at three stages and on the chargeability repeating to within about 14–18 %. Asked the same question live, the assistant declined to assume that fluid and called the question undetermined. Both outcomes point to the same missing measurement: the pore-water conductivity at each SIP stage.

**What this means for remediation decisions.** The assistant reduces the risk of a false positive, that is, of concluding that an amendment altered the sediment when the signal came from the pore water. In the blind test it made no such claim, and on real data it reported a surface change only together with the assumptions the change depended on. It applies the same tools, tests and thresholds every time and records the assumptions behind each conclusion, which makes interpretations consistent and open to audit. Where the data cannot decide, it names the measurement that would: for these columns, pore-water conductivity at each SIP stage and replicate spectra. These are inexpensive additions to a treatability study, and they would make laboratory column results a firmer basis for deciding which amendments to take to field evaluation. The assistant does not identify minerals, which still requires solid-phase analysis, and its forward model has a single relaxation mechanism (Section 10.3).

## Acronyms

| Term | Meaning |
|---|---|
| ADAMS | Agencywide Documents Access and Management System |
| AGW | artificial groundwater |
| AI | artificial intelligence |
| ALB | Application Load Balancer |
| AOSS | Amazon OpenSearch Serverless |
| AWS | Amazon Web Services |
| BET | Brunauer–Emmett–Teller surface area |
| BIC | Bayesian information criterion |
| DOE | U.S. Department of Energy |
| DOE-EM | U.S. Department of Energy Office of Environmental Management |
| ECR | Elastic Container Registry |
| ECS | Elastic Container Service |
| EDL | electrical double layer |
| ETL | extract, transform, load |
| KK | Kramers-Kronig |
| LLM | large language model |
| MCP | Model Context Protocol |
| PNNL | Pacific Northwest National Laboratory |
| PSIP | portable SIP instrument |
| QC | quality control |
| RAG | retrieval-augmented generation |
| S3 | Amazon Simple Storage Service |
| SEM | scanning electron microscopy |
| SI | saturation index |
| SIP | spectral induced polarization |
| SMI | sulfur-modified iron |
| SQS | Amazon Simple Queue Service |
| VPC | virtual private cloud |
| XCT | X-ray computed tomography |
| XRD | X-ray diffraction |

---

## 1. Introduction and setting

The U.S. Department of Energy Office of Environmental Management (DOE-EM) is responsible for subsurface contamination at sites such as Hanford, where uranium, strontium and other contaminants persist in the deep vadose zone and groundwater. One remediation strategy is to inject an amendment that immobilizes the contaminant in place: phosphate solutions that precipitate calcium-phosphate minerals able to sequester strontium and uranium, or reactive iron materials, such as sulfur-modified iron, for redox-sensitive contaminants (Section 2.4). Before an amendment goes to the field it is tested in laboratory columns and treatability studies, and the central question is whether it produced the intended change in the sediment, and where and when.

Sampling the solid answers that question only at a few points and destroys the sample. Geophysical monitoring offers a non-invasive alternative that can be repeated through time and, in principle, carried from the column to the field. Spectral induced polarization (SIP) is a leading candidate because it is sensitive to the mineral–fluid interface where precipitation and surface alteration take place (Slater and Lesmes 2002; Atekwana and Slater 2009; Kemna et al. 2012), and it has been used to monitor phosphate and iron amendments in Pacific Northwest National Laboratory (PNNL) column experiments (Emerson et al. 2021). The difficulty, developed below, is that the same SIP observables also respond to the pore water, so a change in fluid chemistry can look like a successful treatment.

SIP measures the complex conductivity of a porous medium, σ\*(f) = σ′ + iσ″, over a band of frequencies, usually 0.01 Hz to 1 kHz in the laboratory. Fitted to a relaxation model, a spectrum gives three observables:
- a relaxation time τ, set mainly by a length scale and an ionic diffusivity;
- a chargeability m, the strength of the polarization relative to conduction;
- a shape exponent c, the breadth of the relaxation.

In column experiments that amend sediment to immobilize contaminants, for example by phosphate injection or by sulfur-modified iron, these observables are tracked through time in the hope of seeing precipitation or surface alteration as it happens.

Three things make that interpretation hard.

**The pore fluid moves the same observables.** Chargeability is a ratio of surface conduction to bulk conduction. A change in pore-water salinity shifts m even when the solid is untouched. Unless the fluid at each SIP stage is known, a rise in m cannot be assigned to the surface.

**The measurements are not on one time axis.** SIP stages are taken on days chosen for the instrument. Effluent is sampled on its own schedule, often reported in pore volumes rather than days.

**Many data come without uncertainties.** Legacy and published data are often available only as figures. Digitized spectra carry fit errors but no reading error and no between-run scatter. A verdict stated in σ is only as good as the σ.

Interpretation done by hand under these conditions is slow, and two analysts can reach different conclusions from the same data. The artificial intelligence (AI) assistant described here does not replace the analyst. It performs the standard steps the same way every time, states the assumptions behind each, and says "undetermined" when the data cannot decide.

**Its central rule** is that the language model plans and explains, while every number comes from a deterministic tool. The model chooses which fits, speciation runs and tests to call. It reads their structured outputs and writes the answer. It never computes or estimates a value itself.

**The setting.** The assistant is a deployed service running in a private Amazon Web Services (AWS) cloud network, reachable from the PNNL network at `https://geophysics.pnnl.gov/sip-frontend/`. A researcher uploads spectra and a fluid or effluent record, then asks questions in plain language. Section 5 describes the deployment.

**The rest of this report** is organized as follows:
- Section 2: the scientific background, from the physics of SIP to the interpretation problems that motivated the tool;
- Section 3: the agent;
- Section 4: its three services;
- Section 5: the cloud deployment;
- Section 6: the interpretation sequence;
- Section 7: the interface;
- Section 8: example responses;
- Section 9: two case studies, one synthetic with known truth and one from real digitized data.
- Sections 10 and 11: discussion, conclusions and next steps.

---

## 2. Scientific background

This section summarizes the physics the tools are built on and the interpretation practice they automate. It also sets out the problems specific to reacting columns that shaped the design. Readers familiar with SIP may go straight to Section 2.5. Fuller treatments are given by Kemna et al. (2012) and Binley and Slater (2020).

### 2.1 Where the complex conductivity of a sediment comes from

In a water-saturated sediment without metallic minerals, current flows along two paths in parallel.

- **Electrolytic conduction** through the connected pore water. Archie (1942) described it as σw/F, where σw is the pore-water conductivity and F the formation factor, a property of the pore geometry alone.
- **Surface conduction** in the electrical double layer (EDL) at the mineral-water interface. Waxman and Smits (1968) introduced it to explain why clay-bearing rocks conduct more than Archie's law predicts.

The EDL has two parts:
- a **Stern layer** of counter-ions bound to the charged mineral surface;
- a **diffuse layer** extending into the pore water.

In an alternating field the counter-ions migrate along the grain surface and accumulate at its ends. Ion concentrations also build up at constrictions between pores, which is membrane polarization (Marshall and Madden 1959). Both mechanisms store charge, and the stored charge relaxes when the field reverses. Schwarz (1962) gave the classic theory for a charged sphere. Leroy et al. (2008) and Revil and Florsch (2010) extended it to Stern-layer polarization in granular media.

To a good approximation the measured complex conductivity is then

$$ σ*(ω) = σ′ + iσ″ ≈ σw/F + σ*surf(ω) $$ (1)

The in-phase part σ′ is dominated by the pore water. The quadrature part σ″ comes almost entirely from the interface. Across a wide range of sediments and rocks, σ″ is close to a fixed fraction of the surface conductivity (Weller et al. 2013). This is why σ″ responds to mineral surfaces at all: it is a measure of the interface, not of the bulk.

**Electronically conductive minerals** add a stronger, different mechanism. Examples are sulfides, zero-valent iron and magnetite. Charge transfer at the particle surface gives electrode polarization (Wong 1979), and their response can exceed that of a silicate surface by orders of magnitude. This distinction matters for the case studies: an amendment that produces iron sulfide is expected to behave differently from one that produces an insulating phosphate or oxyhydroxide coating.

### 2.2 Relaxation models and the three observables

A measured spectrum is summarized by fitting a relaxation model. The Cole-Cole model (Cole and Cole 1941), written for conductivity in the Pelton et al. (1978) form, is the most common:

$$ σ*(ω) = σ0 [ 1 + (m / (1 − m)) · (1 − 1 / (1 + (iωτ)^c)) ] $$ (2)

It has three parameters with physical meaning.

- **The relaxation time τ** sets the frequency of the σ″ peak, at roughly ω = 1/τ. For Stern-layer polarization, τ = L²/(2D), where L is a polarization length scale and D the diffusion coefficient of the counter-ions (Schwarz 1962). Whether L is a grain size or a pore size is debated: Titov et al. (2002) and Revil et al. (2012) discuss it. The forward model here uses the pore radius r and an effective diffusivity D_eff, so τ = r²/(2D_eff). τ alone fixes only the ratio r²/D_eff and cannot separate r from D_eff, which is the degeneracy discussed in Sections 4.3 and 9.
- **The chargeability m** is the polarization strength relative to conduction. Seigel (1959) defined it as m = (σ∞ − σ0)/σ∞, the fractional rise in conductivity from low to high frequency. Equation 2 uses that definition. σ″ at its peak, divided by σ′, is a different quantity: close to the phase angle, smaller than m, and dependent on c (Section 10.2).
- **The exponent c** (0 < c ≤ 1) describes the breadth of the relaxation, read as a distribution of length scales. c = 1 is a single Debye relaxation; sediments usually give c well below 1.

Figure 1a shows how each parameter changes the σ″ spectrum.

Related models are also used:
- the generalized Havriliak-Negami form, which adds an asymmetry exponent (Havriliak and Negami 1967);
- Debye decomposition, which fits a distribution of relaxation times without assuming its shape (Nordsiek and Weller 2008).

**When two relaxations are present,** the number of terms should be chosen by a penalized criterion such as the Bayesian information criterion (BIC) rather than by eye. σ′ and σ″ are linked by the Kramers-Kronig relations, so a spectrum in which they disagree has a measurement problem before it has an interpretation (Binley and Slater 2020).

**τ is only meaningful when the peak lies inside the measured band.** A laboratory band of 0.01 Hz to 1 kHz covers about five decades. A peak outside it leaves τ and c traded off against each other, and fitted values can look precise while being unconstrained.

![Figure 1](00_background/fig_background_observables.png)

**Figure 1.** Background illustration, not a result. Both panels are computed with the modeling service's own functions (`00_background/make_background_figure.py`).
- **(a)** Cole-Cole σ″ spectra. Raising τ moves the peak to lower frequency; a stronger polarization raises it; a smaller c flattens and broadens it. The grey band is a typical laboratory range.
- **(b)** Mean chargeability of a pore population (mean radius 10 µm) as the pore water becomes more saline while the solid stays unchanged. With a constant surface conductance Σs, m falls nearly in proportion to 1/σw. With Σs ∝ I^0.5 it falls more slowly. Over this 30-fold range of σw, a fluid change alone moves m by a factor of 5 (b = 0.5) to 28 (b = 0).

### 2.3 Why the pore fluid confounds the interpretation

Chargeability is a ratio of surface to bulk conduction, so it responds to the fluid as well as to the solid. For a spherical pore of radius r, the surface-polarization model of Revil and Florsch (2010) gives

$$ m = Σs / (σw · r/3 + Σs) $$ (3)

where Σs is the specific surface conductance. When σw rises with the solid unchanged, m falls (Figure 1b). A column in which salt is being injected and flushed therefore shows a large change in m with nothing happening to the grains.

**Two standard remedies,** and their limits:

1. **Normalized chargeability.** Multiplying m by a bulk conductivity, mn = m·σ, removes the bulk-conduction dependence to first order. mn scales with the surface term (Lesmes and Frye 2001; Slater and Lesmes 2002). The confounder budget in Section 4.3 uses the same idea with the pore-water conductivity, m·σw.
2. **Comparison at constant fluid.** Measure before and after at the same electrolyte composition. Slater et al. (2005) did this for iron-sand columns. It removes the confounder by design, but it is rarely possible during a running experiment.

**Neither remedy is complete, because Σs itself depends on salinity.** Laboratory studies find that σ″ rises with fluid salinity, less than proportionally, with an exponent that varies between materials (Lesmes and Frye 2001; Weller et al. 2011; Weller and Slater 2012). The tools write this as Σs ∝ I^b, where I is the ionic strength.
- Where the data constrain b, they fit it.
- Otherwise they report both bounds of a bracket from b = 0 (no salinity dependence) to b = 0.5.
- A conclusion is reported only where it holds at both ends.

The bracket is a modelling choice, stated as such in every answer.

**Turning a fluid measurement into ionic strength and mineral saturation** is a geochemical calculation. The tools use PHREEQC (Parkhurst and Appelo 2013).
- A positive saturation index means a mineral is thermodynamically able to precipitate, not that it did. Nucleation and kinetics decide that.
- A saturation index is therefore reported as a model result, never as evidence of precipitation.

**Deriving σw from σ′ through a fixed formation factor** is a common fallback. It assumes that every change in σ′ is a fluid change. That is exactly the assumption a fluid-versus-surface test must not make, so a fluid derived this way cannot be used as evidence about the surface (Section 8.3).

### 2.4 SIP as a monitor of mineral precipitation

SIP has been used for two decades to follow biogeochemical change in the subsurface. Atekwana and Slater (2009) review the field, often called biogeophysics. The responses depend strongly on the mineral formed.

- **Iron sulfides.** Microbially induced FeS precipitation produced large increases in σ″, and changes in the spectral shape, in columns and in the field (Williams et al. 2005; Ntarlagiannis et al. 2005; Personna et al. 2008). This is consistent with an electronically conductive phase.
- **Zero-valent iron and its corrosion products.** These were characterized in iron-sand columns, with measurements made at fixed electrolyte (Slater et al. 2005).
- **Calcite.** Precipitation of an insulating carbonate gave smaller changes in the complex conductivity, and their size and sign depended on the stage of precipitation (Wu et al. 2010).

At the Hanford Site, amendments are being evaluated for immobilizing contaminants in the deep vadose zone and groundwater.
- Phosphate amendments form calcium-phosphate (apatite-group) minerals that can sequester strontium and uranium.
- Sulfur-modified iron (SMI) is a reactive iron material studied for redox-sensitive contaminants.

Emerson et al. (2021) ran column experiments with both amendments under SIP monitoring. Those columns supply the real-data case studies in Section 9.

In these experiments the amendment changes the pore fluid at the same time as it may change the solid. Phosphate injection raises the fluid conductivity, an artificial-groundwater flush lowers it, and SMI releases iron and sulfate. The period in which precipitation is expected is therefore also the period in which the fluid confounder is largest. **This is the central interpretive problem the assistant is built to handle.**

### 2.5 The interpretation sequence and where it goes wrong

A careful interpretation of a SIP column follows a fixed sequence:
1. quality control;
2. a model fit with a justified number of terms;
3. observables that are reported only where they are resolved;
4. the pore fluid at each SIP stage;
5. a fluid-versus-surface test with uncertainties;
6. a check of how robust the conclusion is to what was not measured.

Each step is standard. In practice the steps are applied inconsistently, and several shortcuts are common. Table 1 lists the ones the tools are designed to prevent.

**Table 1. Common shortcuts in SIP column interpretation, and what the tools do instead.**

| Shortcut | Why it misleads | What the tools do |
|---|---|---|
| Reporting τ from a peak outside the band | τ and c trade off; the value is unconstrained however small its fit error | Report τ only when its peak is resolved in band |
| Using σ″ at the peak divided by σ′ as chargeability | A different, smaller quantity that also tracks c | Report Seigel m from the fitted model |
| Using the within-fit error as the uncertainty | Between-run scatter is often several times larger | Use between-run scatter where repeats exist, and report which error was used |
| Taking the nearest effluent sample as the pore water | Effluent and SIP sit on different time axes, often days against pore volumes | Reconcile the time axes and carry the mapping uncertainty |
| Filling a missing cell constant or fluid with a typical value | A plausible default produces a precise, wrong answer | Refuse, and say which input is missing |
| Reading a rise in m as precipitation | A fluid change alone can produce it | Test against the fluid-only prediction, in units of σ |
| Reading a positive saturation index as precipitation | Thermodynamic possibility is not occurrence | Report the saturation index (SI) as a model result only |

### 2.6 Language-model agents for scientific analysis

Large language models can plan a multi-step analysis and call external tools in a loop of reasoning and action (Yao et al. 2022; Schick et al. 2023). Domain agents built this way have planned and run chemistry workflows (Boiko et al. 2023; Bran et al. 2024).

**The known weakness is fabrication.** A model asked for a number or a citation can produce a plausible one that is wrong (Ji et al. 2023). Retrieval-augmented generation reduces this for text by grounding answers in retrieved documents (Lewis et al. 2020). It does not help with numbers that must be computed.

The design of this assistant follows from that weakness:
- every number comes from a deterministic, tested tool;
- the model only chooses tools and explains their results;
- a tool refuses when an input is missing, rather than letting the model fill the gap;
- literature claims are limited to retrieved, citable chunks.

The tools are exposed to the model through the Model Context Protocol (MCP), an open interface for connecting language models to tool servers. Each service can therefore be developed and tested without a model in the loop (Sections 3 and 4).

---

## 3. Agent structure

![Figure 2](01_agent_structure/fig2_workflow_top.png)

**Figure 2.** The deployed assistant. A researcher's question reaches the geophysics agent, which runs a LangGraph ReAct loop on Claude Sonnet 5.5 (Amazon Bedrock). It plans, calls tools from three services (characterization, 18 tools; modeling, 24; literature, 3), runs analyses and plots in a code sandbox, and explains the results. Uploads are curated by the extract, transform, load (ETL) pipeline before any tool reads them.

### 3.1 Roles

The system has one reasoning agent and three tool services (Figure 2). The services are not sub-agents: none contains a language model, and none can produce a number by reasoning about one. Each tool does one deterministic computation, such as a spectral fit, a PHREEQC speciation or a forward-model prediction, and returns a schema-validated result. The agent's job is to choose the tools, chain their outputs, and explain what they mean.

This split is what makes the main guardrail enforceable. Because the tool services can be tested without a model in the loop, the statement "every number comes from a tool" can be checked against tool outputs rather than taken on trust.

### 3.2 The loop

For each question the agent runs a bounded ReAct loop:
1. it selects a tool and its arguments;
2. it reads the structured output;
3. it decides the next call, or it answers.

The number of tool calls per question is capped. In the blind test of Section 9.1 a single question used between 4 and 20 calls.

The agent also has a code sandbox (Amazon Bedrock AgentCore). It loads tool results into the sandbox to tabulate and plot them. Its figures are drawn from tool outputs, not from numbers it typed.

### 3.3 Guardrails

The following rules are enforced in the tools, in the agent's instructions, or both.

- **No number from the model.** Values in an answer must trace to a tool output or to the input data.
- **Refuse rather than default.** A tool that lacks a required input (a cell constant, a pore-fluid value, a resolved τ) returns an explicit refusal, not a typical value. Section 8.3 shows what the user sees.
- **Held is not recovered.** A parameter fixed during a fit is reported as fixed, never as a result.
- **Every verdict carries its uncertainty source.** Examples are "fit error only", "between-run scatter" and "assumed 5 % fluid error".
- **Observation, model result and interpretation are kept apart.** A saturation index is a model result, not evidence of precipitation. A surface change seen in SIP is not a mineral identification.

### 3.4 Response depth

The user chooses Beginner, Technical or Expert. The setting changes the explanation (vocabulary, how much method is shown) but not the computation: the same tools run with the same inputs at every level.

---

## 4. The three services

**Table 2. Services at a glance.**

| Service | Purpose | Tools (groups) | Reads | Rule it enforces | Engine |
|---|---|---|---|---|---|
| Literature | Find and cite published evidence | 3 (keyword, semantic, hybrid search) | OpenSearch corpus, 1,652 documents | Supplies citable text and figures, never numbers for the analysis | OpenSearch Serverless; BM25 + Titan Text Embed v2 |
| Characterization | Turn measured spectra into trusted observables | 18 (6 groups) | Curated Parquet store only | τ reported only when resolved in band; trims recorded, never silent | NumPy/SciPy fits |
| Modeling | Fluid chemistry, forward model, fluid-vs-surface tests | 24 (7 groups) | Characterization outputs and user inputs; never the store | Verdicts in σ; robust only at ≥ 90 % of variations | PHREEQC, OpenPNM with EDL physics |

### 4.1 Literature service

![Figure 3](02_three_services/a_literature_service.png)

**Figure 3.** The literature corpus behind the literature service: 1,652 documents by (a) year, (b) source, (c) journal and (d) topic; (e) completeness of metadata; (f) the three search tools.
- Keyword search is BM25.
- Semantic search uses Titan Text Embed v2 (1024-d).
- Hybrid search combines them as 0.3 BM25 + 0.7 semantic, and is the default.

Results are citable chunks with title, authors, DOI and page. The service never supplies numbers.

**The corpus.** It was assembled from publisher collections (Oxford University Press, Wiley), bibliographic searches (Scopus, the DOE Office of Scientific and Technical Information), a legacy SIP collection and the U.S. Nuclear Regulatory Commission's Agencywide Documents Access and Management System (ADAMS). Each document is split into chunks indexed both for keyword and vector search. A result carries its bibliographic record, so the agent can cite it with DOI and page.

**Figures and tables.** Figures and tables are extracted with the text, so the agent can show a figure from a cited report next to its own analysis (Figure 10).

**Coverage limits the answers.** The corpus is broad on SIP and electrical methods but thin on the specific chemistries of the case studies: two documents on apatite or phosphate amendment, 39 on Hanford or the vadose zone. When the corpus is silent, the agent is instructed to say so rather than fill the gap from the model's general knowledge (Section 8.2).

### 4.2 Characterization service

![Figure 4](02_three_services/b_characterization_service.png)

**Figure 4.** The characterization service: 18 tools in six groups, named as registered. Each group's rule is shown in italics. Tools read only the curated store; a frequency trim is recorded, never applied silently; τ is reported only when its peak is in band and resolved.

**Quality control comes first.**
- A Kramers-Kronig (KK) check tests whether σ′ and σ″ are mutually consistent.
- A frequency trim, if needed, is written into the result as a quality-control (QC) flag, never applied silently.

**Fitting.**
- Cole-Cole, Pelton and Havriliak-Negami models are fitted.
- The number of relaxation terms is chosen by BIC.

**Digitized spectra.** Published figures often give only σ″ (or phase) at a nominal σ′. For these a separate σ″-only fit applies three gates:
1. **Resolved τ.** τ is reported only when its peak lies inside the band and is resolved.
2. **`main_term_ambiguous`.** This flag marks spectra where two terms trade places.
3. **`error_scale`.** This inflates errors for points resampled from a figure.

**Chargeability.**
- It is reported as Seigel m = Δσ/(σ′ + Δσ).
- σ″ at the peak divided by σ′ is a different and much smaller quantity (Section 10.2).

**Repeatability.** Where an instrument series has repeat runs, `series_reproducibility` compares the between-run scatter with the within-fit error. On the NaCl control columns the scatter is 2–24 times the single-fit error, so a within-fit error alone overstates certainty.

### 4.3 Modeling service

![Figure 5](02_three_services/c_modeling_service.png)

**Figure 5.** The modeling service: 24 tools in seven groups.
- PHREEQC speciation;
- the pore-scale forward model (OpenPNM with EDL physics);
- pore fluid and time axis;
- calibration and misfit;
- fluid-versus-surface tests;
- robustness;
- inversion and measurement design.

No modeling tool reads the data store; its inputs come from characterization outputs or from the user.

**Fluid chemistry.**
- PHREEQC converts a fluid conductivity into ionic strength and, where composition is given, saturation indices.
- A saturation index is reported as a model result, never as evidence of precipitation.

**Forward model.**
- A pore-population model predicts τ and m from a pore radius r, an effective diffusivity D_eff, a surface conductance Σs and the fluid conductivity σw:
  - τ = r²/2D_eff;
  - m = Σs / (σw·r/3 + Σs).
- Calibration fits r and Σs to a column's own data.
- Misfit is reported in units of the observation's σ.
- When r and D_eff, or Σs and r, are not separately determined, the tool says so.

**Fluid versus surface.** Two complementary tests answer the central question of Section 9.

1. **The confounder budget** removes the fluid's effect to first order. It multiplies m by σw, a surface term that is constant if only the fluid changed. If that term still changes, the verdict is `surface_change_survives`.
2. **The fluid-only prediction** starts from a reference stage and predicts each later stage's m from its fluid alone.
   - Surface conductance scales with ionic strength as Σs ∝ I^b.
   - b is either bracketed by 0 and 0.5 or fitted from the data.
   - A stage more than 2σ above the prediction indicates a surface change.

**Robustness.**
- `stage_fluid_robustness` repeats a verdict over variations in the fluid (±1σ), the exponent b and the reference stage. A verdict counts as robust only if it holds in at least 90 % of variations.
- `chargeability_error_tolerance` reports how much larger the m errors could be before the verdict flips. That is the repeatability the result requires.

---

## 5. Cloud deployment

![Figure 6](03_cloud_setting/fig10_aws_deployment.png)

**Figure 6.** Deployment on AWS.
- The five services run as Elastic Container Service (ECS) Fargate containers in a private virtual private cloud (VPC), behind an internal load balancer reachable only from the PNNL network.
- Uploads land in Amazon Simple Storage Service (S3) and pass an ETL Lambda into a Parquet store read through Glue and Athena. The Lambda validates each upload, checks for duplicates by sha256, and sends failed uploads to an Amazon Simple Queue Service (SQS) queue.
- The agent calls Bedrock (Claude Sonnet 5.5) and an AgentCore code sandbox.
- The literature tool queries OpenSearch Serverless.

### 5.1 Components

Table 3 lists the resources. Five services run as containers on ECS Fargate and find each other through a Service Connect namespace:
- the web frontend;
- the agent;
- the three tool services.

Splitting them has a cost, five services to deploy instead of one, but it keeps each tool's dependencies isolated. PHREEQC and OpenPNM in particular have heavy dependency trees, and an upgrade to either cannot break the chat interface or the literature search. It also lets each service be sized for its load and tested on its own.

**Table 3. AWS resources** (from `infra-cdk/config.py` and `infra-cdk/stacks/*`).

| Resource | Name | Size or setting | Role |
|---|---|---|---|
| Load balancer | internal Application Load Balancer (ALB) | HTTPS, `geophysics.pnnl.gov` | Single entry point; path routing to each service |
| Container service | `sip-frontend` | 1 vCPU, 2 GB | Web interface (Streamlit) |
| Container service | `sip-agent` | 2 vCPU, 4 GB | Agent loop (FastAPI + LangGraph) |
| Container service | `sip-char-tool` | 2 vCPU, 4 GB | Characterization MCP server, 18 tools |
| Container service | `sip-model-tool` | 2 vCPU, 4 GB | Modeling MCP server, 24 tools |
| Container service | `sip-rag-tool` | 1 vCPU, 2 GB | Literature MCP server, 3 tools |
| Object storage | `geophysics-landing-zone` | S3 | Raw uploads, never rewritten |
| Function | `sip-etl-ingest-dev` | container image, 2,048 MB, 300 s, 2 retries, SQS dead-letter queue | Validate, deduplicate, parse |
| Object storage | `geophysics-processed-zone` | S3, Parquet | Curated data tables |
| Catalogue and query | Glue database `geophysics_sip`, Athena | — | Tables over the curated store |
| Search | OpenSearch Serverless | 1,652 documents, Titan Text Embed v2 | Literature index |
| Model | Amazon Bedrock | Claude Sonnet 5.5 | Agent reasoning |
| Sandbox | Bedrock AgentCore code interpreter | — | Analysis and plotting |
| Registry and logs | Elastic Container Registry (ECR), CloudWatch Logs | — | Container images, service logs |

### 5.2 Data path and provenance

![Figure 7](03_cloud_setting/fig2_data_ingest.png)

**Figure 7.** The ingest pipeline and its provenance model. Raw uploads are never rewritten, and every derived record carries what is needed to rebuild it.

**Upload.** An upload is written unchanged to the landing bucket together with a small sidecar file, which holds the metadata the user confirmed in the upload form: column id, condition, cell constant and notes (Section 7).

**Ingest.** The upload triggers the ETL Lambda, which:
1. computes the full sha256 of the raw bytes and looks for it in every date partition of the curated store. A repeat writes nothing.
2. passes new bytes to the parser for their kind:
   - portable SIP instrument (PSIP) sweep exports;
   - digitized spectra;
   - digitized x-y series;
   - monitoring sheets.
3. writes one data table per kind, partitioned by date, plus a run record that points back to the raw object.

A repeat upload is detected by content, not by file name. A renamed copy of the same file is still recognised.

**Failures.** A failed ingest is retried twice and then sent to a dead-letter queue. It is never dropped silently.

### 5.3 Security and access

- The load balancer is internal, and its security group admits only PNNL client address ranges. It serves HTTPS only.
- The containers run in private subnets with no public IP address.
- No credentials are built into images. Services use their task roles.
- Uploads and conversations stay inside the account.

### 5.4 Operational lessons

Two problems appeared only after the system had run for some time.

**Idle network connections.** Connections from the agent to AWS services were silently dropped after a period of inactivity. The first request after an idle period then waited for its full timeout before retrying, and a question that should take about one minute took 205–237 s. Connections idle for more than 60 s are now rebuilt before use, and the literature index is queried every 10 minutes to keep it warm. The same request now takes 60–66 s.

**The test that catches this** must be run after the system has been idle for at least 10 minutes.

---

## 6. Experiment process flow

![Figure 8](04_process_flow/fig2c_workflow_slide.png)

**Figure 8.** How a column is interpreted. Each step names its tools, what it produces (→), and when it stops or refuses (×). The steps are:
1. Q1 trust: τ, c and m ± 1σ;
2. Q3 pore fluid per stage;
3. Q3 fluid or surface, in σ;
4. Q4 robustness, at least 90 % of variations;
5. Q2/Q5 identifiable parameters and the next measurement;
6. the answer, which separates observation, model and interpretation.

### 6.1 From the lab to the assistant

**What the researcher uploads:**
- the SIP spectra (instrument exports or digitized points);
- a record of the pore fluid, either a conductivity per stage or an effluent series against days or pore volumes;
- the metadata that cannot be inferred, above all the cell constant. For the PSIP cells used here, k = 2.85 cm, with ρ = k·R.

**What the ETL does.** It checks that required columns are present, rejects files it cannot parse, and records what it did. The researcher then asks questions in the order a reviewer would.

### 6.2 The steps

**Q1. Which observables can I trust?**
- **Tools:** the characterization service fits each stage, then reports per stage:
  - whether τ is resolved;
  - c;
  - Seigel m with its error;
  - where repeat runs exist, the between-run scatter.
- **It stops** for a stage whose relaxation peak is outside the band. τ is then not reported, and m is flagged if its error is comparable with its value.

**Q3a. What was the pore fluid at each stage?**
- **Tools:** the fluid is taken from the most direct source available:
  1. a per-stage measurement;
  2. effluent mapped onto the SIP days;
  3. σw derived from the bulk σ′ through a formation factor.
- PHREEQC converts the fluid to ionic strength.
- **It stops** when the sources disagree and nothing decides between them. It reports both and carries both forward.

**Q3b. Did the fluid or the surface change?**
- **Tools:** the confounder budget and the fluid-only prediction (Section 4.3), with residuals in σ.
- **It stops** when the two disagree or b cannot be constrained. In that case it brackets b between 0 and 0.5 and says which conclusions survive both bounds.

**Q4. How robust is it?**
- **Tools:** the verdict is repeated over the variations in Section 4.3. The tool reports the fraction that agree, and how far the m errors could grow before the verdict flips.
- **Threshold:** a verdict below 90 % is reported as unsettled.

**Q2/Q5. What does the model determine, and what should I measure next?**
- **Tools:** calibration and a forward fit report which parameters are identifiable and which trade off. A measurement ranking names the single measurement that would most reduce the uncertainty.

### 6.3 What "undetermined" means

"Undetermined" is a result, with three operational triggers:
- τ not resolved in the band;
- a departure from the fluid-only prediction within 2σ;
- a verdict that holds in fewer than 90 % of variations.

In each case the answer says which input would settle it.

The detailed flow, with every tool and branch, is in Appendix A.

---

## 7. User interface

![Figure 9](05_user_interface/fig8_user_interface.png)

**Figure 9.** The web interface.
- **(a)** Start page: the response depth (Beginner, Technical or Expert), upload, and what the three services do.
- **(b)** The upload form for a file whose name does not follow the `YYYYMMDD_column_condition` convention. The column id and condition are entered by hand. The cell constant k and the notes travel with the file as a sidecar.
- **(c)** A repeat upload. The file's hash matches a dataset already in the store, so nothing is uploaded and the existing series is offered.

**Conversations.** The interface is a chat with threads. Each thread is one conversation, and the agent remembers earlier answers within it. The case studies in Section 9 ask a column's questions one after another in a single thread.

**Upload.** The upload panel accepts one or more files.
- When a file name follows the naming convention, the column and condition are read from it.
- When it does not, the form asks for them (Figure 9b).
- The cell constant and free-text notes travel with the file.

Before uploading, the form computes the file's hash and checks it against the store. A file already ingested is not uploaded again; the existing dataset is offered instead (Figure 9c). This prevents a column from appearing twice under different names.

**While the agent works,** the interface shows its progress and lists the tool calls as they happen, so the user can see which computations an answer rests on. Figures the agent draws in its sandbox appear in the answer.

---

## 8. Example responses

The assistant's answers follow a fixed anatomy:
1. the answer first, with its qualification;
2. then the inputs and assumptions;
3. the results, as a table where there are several;
4. the limits;
5. what measurement would firm the answer up.

The examples below are quoted from saved answers. Queries are in italics. Responses are verbatim, cut only where marked `[…]`.

### 8.1 Anatomy of an answer: a negative result stated as such

The first example is the blind test's fluid-only column, col81 (Section 9.1), where nothing happened to the solid. The question was the second of three in one conversation.

*Did the solid surface change over the experiment, or only the pore fluid? If the surface changed, from which stage?*

> **The data do not show a change in the solid surface. Whether one occurred is undetermined,
> because the answer depends on how surface conductance scales with salinity (b). The only stage
> where a surface change could have started is day 5, and the data can't establish it.**
>
> […]
>
> | Test | Result |
> |---|---|
> | Fitted b (calibrated on day 0 and day 5) | b = 0.36 ± 0.007. This rejects both fixed readings, and it is within the physical 0–0.5 range. |
> | Fluid-only prediction with b = 0.36 | Days 10, 20, 30, 45 and 60 sit at +1.2, +1.6, +0.4, +0.1 and −0.1σ. Verdict: `fluid_explains`. |
>
> […]
>
> - **Day 5 is the only candidate stage.** With b fixed at 0 or 0.5, m at day 5 is far too low,
>   which would point to a surface change by day 5. But the fitted b is calibrated on exactly that
>   day 0 to day 5 step. It assumes the surface did not change across the step, so it absorbs any
>   change that happened there. I can't tell these apart with this data.

*Tools called (19): `modeling_fluid_state_from_conductivity` (×7), `load_tool_result_into_sandbox`, `analysis_engine` (×2), `modeling_column_calibration`, `modeling_confounder_budget`, `modeling_fit_forward_to_stages`, `modeling_fit_surface_salinity_exponent`, `modeling_fluid_only_chargeability` (×2), `modeling_stage_fluid_robustness`, `modeling_chargeability_error_tolerance`, `visualization_engine`.*

**Why this answer is useful.**
- The agent chose to fit b instead of using a default. The value it got, 0.36, is close to the true 0.35, which it was never told.
- With b fitted, it found that the fluid explains every stage from day 10 onwards.
- It also saw the one weakness of its own method: the stage used to calibrate b cannot also be tested by it. So the answer is "no change shown", not "no change".

### 8.2 Citations and the edge of the corpus

Literature answers cite only retrieved chunks, with DOI, and quote briefly with attribution. When the corpus does not cover a question, the answer says so.

The question below was asked on 2026-11-11 in a new conversation (`pnnl_smi/answers/20261111T230651Z/literature.md`).

*What does the literature say about how iron-mineral precipitation changes SIP chargeability and relaxation time? Cite the sources.*

> The literature I found points to a consistent direction for metallic or electronically conductive
> iron phases. Precipitation raises chargeability, and often raises τ too. I found no direct evidence
> in the corpus for non-conductive Fe(III) (oxyhydr)oxide coatings on silicate sand.
>
> […]
>
> - **Slater, Choi & Wu (2005), *Geophysics* 70(4), G87–G94, doi:10.1190/1.1990218.**
>   - They forced Fe(OH)₂, Fe(OH)₃, FeCO₃ and Fe₂(CO₃)₃ to form on Fe⁰ surfaces in sand columns.
>     Before and after measurements were made at the same electrolyte composition and activity, which
>     removes the fluid-conductivity confounder.
>
> […]
>
> - The results come from electronically conductive phases (Fe⁰, FeS, pyrite, magnetite), where the
>   polarization is partly or wholly electrode-type. They should not be carried over to insulating
>   Fe(III) oxyhydroxide coatings on silicate sand, where polarization is double-layer controlled.
>
> […]
>
> - Several corpus records have mismatched titles, authors or DOIs. I cited from the content and
>   checked DOIs against it where I could, but the references should be verified before use.

*Tools called (6): `search_hybrid` (×5), `search_keyword`.*

**Three things to notice.**
- The answer separates conductive iron phases, which the corpus covers, from insulating Fe(III) coatings, which it does not.
- It names the one study that controlled the fluid confounder.
- It flags faults in the corpus metadata itself. One such fault: two records carry the Hao et al. (2021) title with the DOI of Ma et al. (2025).

### 8.3 When a tool refuses, or two tools disagree

A refusal or a conflict between tools is passed to the user, not smoothed over. Two examples from the blind test follow.

**The salinity exponent could not be fitted** (col82, where the fluid hardly changes):

> **The salinity exponent could not be fitted.** Ionic strength varies by less than 2× across the
> series, so the tool refused. I used the two bounding readings (b = 0 and b = 0.5), and both give
> a surface change from day 30.

**Two tests disagreed** (col83). The agent reported the conflict and explained which test it relied on, and why:

> | Test | Result |
> |---|---|
> | Confounder budget (m·σw) | **mostly_fluid**. m varies 4.8×, but the surface term varies 2.3× (39% spread), so it is not flat. |
> | Fluid-only prediction, day-0 reference, b = 0 and b = 0.5 | **surface_change_indicated** under both. Residuals are −7σ to +9σ, with mixed signs. |
> | Fluid robustness (fluid ±1σ, 6 runs) | Fluid-only verdict is `surface_change_indicated` in 100% of runs, and the budget is `mostly_fluid` in 100%. The two methods disagree consistently. |
> | b fitted across the day 0 → day 5 step | b = 0.364 ± 0.005. This rejects both b = 0 and b = 0.5. |
> | Fluid-only prediction with b = 0.36 | Days 10 and 20 are reproduced (−0.5σ and −0.6σ). Day 30 is +4.0σ high, day 45 +7.8σ, day 60 +13.3σ. |

The budget's small-m approximation under-removes a large fluid change, which is why it read the col83 change as `mostly_fluid`. The fluid-only test with fitted b was right (Section 9.1).

**A test not run, and why** (SMI column, third question; Section 9.2). The agent had a fluid estimate for every stage, derived from the bulk σ′. It declined to use that estimate as evidence:

> The derived values come from `modeling_fluid_from_bulk_conductivity`. That method assigns every
> change in σ′ to the fluid and fixes F at its day-55 value. Using it for a fluid-versus-surface
> verdict would be circular, so I did not run the verdict tools on it.

**A recommendation labelled for what it is** (SMI column, fourth question):

> I haven't run `modeling_rank_next_measurements`. It needs a calibrated fit of pore radius, surface
> diffusivity and surface conductance for this column. No calibration exists for `smi100`, and the two
> stages with measured fluid can't support a fit. So the choice above comes from the gaps in the stage
> record, not from a formal ranking.

**A figure shown with its source.** When a retrieved chunk is a figure or table, the answer shows it with its bibliographic record and a link to the source (Figure 10). A text quotation cannot show this part of an answer.

![Figure 10](06_example_responses/fig9_literature_figure_card.png)

**Figure 10.** A figure retrieved from the literature corpus and shown in an answer: PNNL-30440 (Emerson et al. 2021) Figure 3.33, with its authors and a link to the source. From a live answer of 12 November 2026, re-rendered at print resolution with the interface's own styles and the corpus image (`06_example_responses/card_source/`).

---

## 9. Case studies

The two cases test different things.
- **The synthetic column** has a known answer, so it measures whether the assistant is right, and in particular whether it claims surface changes that did not happen.
- **The SMI layered column** is real, digitized from a PNNL report, and has no answer key. It tests whether the assistant reaches a defensible, qualified conclusion on the kind of data researchers actually have.

### 9.1 Case I: synthetic column, blind test against known truth

**Design.** Four scenarios were generated with the tools' own physics (`synthetic/make_synthetic.py`). Each has seven SIP stages over 60 days:

**Table 4. The four synthetic scenarios.**

| Scenario | What changes |
|---|---|
| A | The fluid only: a salinity pulse from 300 to 2,400 µS/cm, decaying to 400 µS/cm |
| B | The surface only: Σs rises 15 % at day 20 and reaches 1.6 times its start by day 60, at constant fluid |
| C | Both: the A-type pulse, then a surface rise from day 30 |
| D | Nothing, with three times the noise |

**What is not circular.**
- The truth uses Σs ∝ I^b with b = 0.35, and the agent is never told b.
- Spectra carry 2 % noise (6 % in D).
- Each stage's fluid value carries 5 % error.

**Procedure.**
- The scenarios were uploaded through the normal upload path under neutral names, col81–col84. Each column was one spectra series and one fluid record.
- Each column got the same three questions in a new conversation, at Technical depth:
  1. *I uploaded {col}\_spectra (SIP spectra at seven stages) and {col}\_fluid (pore-fluid conductivity measured at each stage). What's in them, and which stages are usable?*
  2. *Did the solid surface change over the experiment, or only the pore fluid? If the surface changed, from which stage?*
  3. *How robust is that conclusion?*
- The answer key was never uploaded.

![Figure 11](07_case_studies/synthetic/fig_synthetic_verification.png)

**Figure 11.** Verification of the tool chain on synthetic data.
- **(a)** Scenario C: fitted m against the true m, with the stages where the fluid-only test finds a change.
- **(b)** m is exact for the spectral shape it assumes, and biased when an unmodelled relaxation sits above the band.
- **(c)** Verdicts against the truth before and after the fixes. Where the fitted b falls outside 0–0.5, the verdict is withheld.

**Table 5. Blind scorecard** (`synthetic/blind/SCORE.md`).

| Column | Hidden scenario | Truth | Agent's verdict | Right? |
|---|---|---|---|---|
| col81 | A, fluid only | no surface change | No change shown; b fitted at 0.36 (true 0.35) | yes |
| col82 | B, surface only | change from day 20 | Change; first clear departure day 30 (+3.8σ), day 20 borderline; onset "between day 10 and day 30" | verdict yes; onset one stage late |
| col83 | C, both | change from day 30 | Change from day 30 (+4.0, +7.8, +13.3σ); early m fall explained by the fluid (b = 0.364) | yes |
| col84 | D, nothing, 3× noise | no surface change | No change; the fluid explains every stage | yes |

**Results.** All four verdicts were right, with no false surface change in A or D. In the two columns where the fluid changed enough to fit b, the agent chose to fit it, and recovered 0.36 and 0.364 against a true 0.35.

**Detection limit (col82).** In col82 the day-20 step was 15 % in Σs, and it gave residuals of +1.3 to +1.7σ, below the 2σ threshold. The agent did not claim it, and did not deny it either:

> **Day 20:** this stage is unsettled.
> […]
> The surface change is therefore detectable from day 30 at the latest, and possibly from day 20.
> The onset lies somewhere between day 10 and day 30, and the data cannot place it more precisely.

![Figure 12](07_case_studies/synthetic/fig13_agent_figures_b_c.png)

**Figure 12.** The agent's own figures from the blind test, drawn in its sandbox from tool outputs.
- **(a)** col82 (scenario B, surface only): observed m against the fluid-only prediction for b = 0 and b = 0.5. Day 20 is above the ±1σ band but inside ±2σ; days 30–60 lie well outside it.
- **(b)** col83 (scenario C, both): with b fitted at 0.36, days 10–20 follow the fluid and days 30–60 lie above it.

**Robustness depends on an input nobody measured (col84).** Scenario D is noisy, so asked how robust its "no change" verdict was, the agent made the dependence on the unmeasured fluid error explicit:

> **The conclusion is only partly robust.** It holds if the fluid conductivities are good to about
> 5%. If they are good to about 1%, the fluid-only verdict becomes unsettled, and with a different
> reference stage it can lean toward a surface change. Which of those errors applies is the main
> open question. The digitized fluid record gives no error, so I assumed 5%.
>
> […]
>
> - **What the data support:** they do not require a surface change. The fluid change accounts for
>   the chargeability behaviour, with no stage standing out.
> - **What they do not support:** they do not prove the surface was constant. A small or
>   Σs/r-neutral change would be invisible.

*Tools called (6): `modeling_chargeability_error_tolerance`, `modeling_stage_fluid_robustness` (×5).*

**What did not go perfectly.**
- **The data were misdescribed.** The agent called the synthetic spectra "digitized" and σ′ "a label from the figure". They had come in through the digitized-upload path, and the fitting tool's limitation text describes such data that way. The description was wrong; the analysis was not affected.
- **One question was lost.** col83's second question never reached the agent because of a DNS error on the test machine. Its third answer ran the fluid-versus-surface tests itself and is the one scored.
- **One run per scenario.** Answers vary from run to run; this is one draw per scenario, not a rate.
- **The harder scenarios were not given to the agent.** These are the scenarios with an unmodelled high-frequency relaxation, where the scripted tool chain itself errs (Figure 11b–c).

All eleven answers are in Appendix E.

### 9.2 Case II: real digitized data, the SMI layered column

**The column.** PNNL-30440 (Rev. 1, Section 3.4.4) reports a layered column with nine layers:
- sediment layers alternating with sediment amended with 0.1 %, 1 %, 10 % and 100 % sulfur-modified iron (SMI);
- continuous artificial groundwater (AGW) flow from day 0 to 58, before a polyphosphate injection.

Its Figure 3.48 shows SIP spectra of the sediment layer directly downstream of the 100 % SMI layer at seven stages: days 3, 15, 26, 27, 33, 46 and 55. Over that time σ″ rises by about a quarter, which the report attributes to iron released from the SMI.

**Why it is a positive control.**
- The flow schedule is documented, so no time axis has to be inferred.
- The effluent was recorded in days.
- If anywhere in the available data a surface change should be visible, it is here. The fluid stays near AGW while σ″ rises.

![Figure 13](07_case_studies/digitized_smi/fig3_48_fits.png)

**Figure 13.** Digitizing PNNL-30440 Fig. 3.48 (seven stages): phase and σ′ points kept (blue) and rejected (red ×), and the σ″ = σ′·tan φ spectra passed to the fitting tool.

**Data.**
- **Spectra.** The phase and σ′ curves were digitized (Figure 13) and converted to σ″ = σ′·tan φ.
- **Effluent.** The conductivity was digitized from Figure 3.52 of the same report.

Both were uploaded through the normal path. Digitizing adds a reading error that the fit errors do not include. This is the main reason the robustness step matters here.

![Figure 14](07_case_studies/digitized_smi/fig10_smi_positive_control.png)

**Figure 14.** The SMI layered column, from the re-run of 2026-11-11 (`pnnl_smi/out_20261111/`).
- **(a)** σ″ rises at constant flow. Day 15 is drawn dotted: its two relaxation terms both peak in band, so it has no unique main term and is left out of the analysis.
- **(b)** The pore fluid. Effluent from days 40–58.5 gives 292 ± 36 µS/cm (the AGW window). The fluid derived from bulk σ′ sits at 334–340 µS/cm on days 26–33, where no effluent was measured.
- **(c)** Observed m against the fluid-alone prediction (Σs ∝ I^0.14), with day 26 as the reference. Days 46 and 55 lie above it.
- **(d)** The m repeatability at which each departure would fall within 2σ, compared with the between-run scatter of the NaCl controls.

*Numbers in this section come from the re-run of 11 November 2026 in `pnnl_smi/out_20261111/`, made with the corrected fits described under Q1. `paper/figures/out/numbers.json` has been rebuilt from the same run.*

**Q1: trust.**
- Each stage was fitted with one or two Cole-Cole terms, chosen by BIC. All seven stages kept two.
- Seigel m is taken from the main term:

  | Day | m | Status |
  |---|---|---|
  | 3 | — | Not usable: the peak lies far above the band |
  | 15 | 0.016 ± 0.009 | Not usable: both terms peak in band, so the main term is not unique (`main_term_ambiguous`) |
  | 26 | 0.062 ± 0.005 | Usable |
  | 27 | 0.070 ± 0.006 | Usable |
  | 33 | 0.080 ± 0.008 | Usable |
  | 46 | 0.113 ± 0.007 | Usable |
  | 55 | 0.111 ± 0.011 | Usable |

- Day 15 is left out of every later step, and the exclusion is recorded in the evaluation output.
- The digitized points were resampled from a smoothing fit and carry about 10 independent values per stage, so all errors are scaled up by about 1.8. They are still lower bounds, because digitizing error is not included.

**Two fit corrections** made on 2026-11-10 change this table from earlier versions of the analysis:
- **Day 15:** an earlier rule picked the 22 Hz term, giving m = 0.049. That term is off the trend of every later stage. The tool now takes the lower-frequency term and flags the stage.
- **Day 55:** a near-flat term had absorbed most of σ″, giving m = 0.30 ± 0.17. A floor of c ≥ 0.10 removes it, giving m = 0.111 ± 0.011.

The assistant's live answers use the same corrected tool and report the same values.

**Q3a: pore fluid.**
- The effluent over days 40–58.5 gives 292 ± 36 µS/cm (n = 4), the AGW window.
- The first effluent sample, 1,149 µS/cm on day 37, precedes the AGW window and is not used as a stage's fluid.
- **No fluid was measured on days 26–33.** Two versions are therefore carried forward:
  - **AGW:** every stage from day 26 at the AGW window. This reads the report's "constant AGW flow" as a constant fluid.
  - **Bulk-derived:** the fluid computed from each stage's bulk σ′ with an apparent formation factor F = 5.48 ± 0.67, anchored at day 46. This gives 340 µS/cm on day 26, 334 µS/cm on days 27–33 and 292 µS/cm on days 46–55, plus 1,082 µS/cm on day 3. It assumes that every change in σ′ is a change in the fluid.

**Q3b: fluid or surface.** The reference stage is day 26, the first usable stage. The fluid-only prediction uses the Hanford exponent b = 0.14 ± 0.13, pooled from the apatite column. The residuals are:

**Table 6. SMI column: departure of the observed chargeability from the fluid-only prediction, in σ** (reference day 26, b = 0.14), for the two pore-fluid versions.

| Day | AGW | Bulk-derived |
|---|---|---|
| 27 | +0.7σ | +0.7σ |
| 33 | +1.5σ | +1.4σ |
| 46 | **+4.4σ** | **+3.4σ** |
| 55 | **+3.5σ** | **+2.8σ** |

- The result is the same with b bracketed at 0 and 0.5: day 46 is +4.0σ (AGW) or +3.0–3.4σ (bulk-derived).
- The confounder budget agrees: `surface_change_survives`. The surface term rises 1.84-fold (AGW) or 1.59-fold (bulk-derived).
- Day 46 and day 55 agree with each other to 0.17σ, so the late excess is seen at two independent stages.

**Q4: robustness.**
- **Variations of the inputs.** These cover each stage's fluid ±1σ, b of 0, 0.14 and 0.5, and a reference of day 26 or day 27.
  - The fluid-only verdict holds in 18 of 18 runs under either fluid version.
  - The ±1σ runs carry each stage's fluid error scaled with the shifted fluid (Section 10.4).
  - The budget holds in every run.
- **Error tolerance.** The day-46 departure survives until the m errors are 3.0 times larger (AGW) or 2.3 times larger (bulk-derived). That means m must repeat to within about 18 % (AGW) or 14 % (bulk-derived).
- **The NaCl controls bracket this condition:**
  - the 1 mM column (col32) repeats to about 5 %, which would satisfy it;
  - the 10 mM column (col11) repeats to about 65 %, which would erase it.

**Conclusion.** From day 33 to day 46, and again at day 55, m rises beyond what the pore fluid explains. The departure is +3.4 to +4.4σ at day 46, under either fluid version. Two conditions apply, and the data cannot check either:
1. the fluid on days 26–33 was near AGW, as the report's constant flow implies, or the bulk-derived values hold;
2. m repeats to within about 14–18 %.

The result is consistent with the source report's attribution to iron released from the SMI. But SIP alone does not identify a mineral.

**The next measurement** is the pore-water conductivity in this layer at each SIP session. It would remove condition 1. The second sediment layer downstream (Figure 3.49 of the same report) would test condition 2.

**What the agent concluded when asked (2026-11-11).** The four questions of the demo were asked again in one new conversation at Technical depth. The answers are saved in `pnnl_smi/answers/20261111T230651Z/`. The agent's conclusion differs from the analysis above:

*Did the solid surface change between day 15 and day 55, or only the pore fluid?*

> **This data can't say whether the solid surface changed between day 15 and day 55. The question is
> undetermined over the interval where m changes.** The only comparison that can be made is day 46 →
> day 55, and it shows nothing.

*Tools called (7): `analysis_engine`, `modeling_column_calibration`, `modeling_fluid_state_from_conductivity` (×2), `modeling_confounder_budget`, `load_tool_result_into_sandbox`, `visualization_engine`.*

**Its reasons, all stated in the answer:**
- No fluid was measured for days 26–33. The effluent record starts at day 37, and its first point is 1,149 µS/cm.
- The bulk-derived fluid assumes the very thing being tested (Section 8.3).
- The column has no calibration, so the fluid-only prediction could not be run.
- It fitted two relaxation terms per stage and took m from the main term. Day 15 is then ambiguous, with m = 0.016 ± 0.009, and day 55 becomes usable, with m = 0.111 ± 0.011.

It recommended the same next measurement as above, the pore-water conductivity in this layer at each SIP session.

**How this differs from the agent's answer.** The agent and the analysis above use the same fits and the same tools. They differ on the fluid for days 26–33.
- The analysis states its assumption, AGW at every stage or the bulk-derived fluid, and tests the result under both.
- The agent declined to assume either, and so declined to run the fluid-only test. It called the question undetermined and named the same missing measurement.

Both readings are defensible. The report presents the analysis as the result, conditional on condition 1, and the agent's answer as the stricter reading. The demo recording (+4.3σ at day 46, with day 15 as the reference and the earlier fits) is cited only as an illustration of the interface.

**A data-store finding from the same run.** The agent reported that each SMI series is stored twice, as two runs on 9 and 10 November with identical SHA-256 hashes, and that it used the later one. The cause has been traced.
- The second upload landed at 08:10 local time on 10 November.
- The ETL version that checks the full hash across every date partition was deployed at 08:22 the same day.
- The earlier version checked only within one date partition, so a copy uploaded on a different day got through.

Later repeats are refused (Section 5.2), and the upload form now checks the hash before anything is sent (Section 7). The two stored copies are identical, so no result depends on which one was used.

### 9.3 A counterpart: the apatite column, where the fluid explains the change

The SMI case asks whether the tools can find a surface change. The apatite-amended column from the same report series asks the opposite question: can they decline to claim a change when the fluid accounts for it?

The column was digitized from Emerson et al. (2021). It has three electrode pairs, each measured at five stages: before injection, and on days 7, 12, 30 or 40, and 70.

![Figure 15](07_case_studies/apatite/fig9_fluid_or_surface.png)

**Figure 15.** The apatite column on its documented protocol.
- **(a)** The salinity exponent b fitted per pair across the injection. Pair 2's value is too uncertain to use (σ_b > 0.2). The pooled value, 0.14 ± 0.13, comes from pair 3.
- **(b)** Residuals of observed m from the fluid-only prediction with that b, for the protocol fluid and the bulk-derived fluid. Every stage of every pair lies within ±2σ.
- **(c)** The fraction of input variations giving each verdict, against the 90 % bar.

**Results** (from `apatite_protocol/out/evaluation.json`):
- **Every stage fits the fluid.** With the documented flow schedule, the measured fluid at each stage and the pooled b, the fluid explains every stage of every pair, including day 70.
- **Pairs 1 and 3 are robust.** The fluid explains them in 27 of 27 variations, and the confounder budget reads `mostly_fluid` in 27 of 27.
- **Pair 2 is not settled.** The fluid explains it in only 18 of 27 variations, below the 90 % bar, and the budget splits 18 to 9. It is reported as undetermined, not as a change.
- **An earlier time axis failed.** An earlier analysis inferred the time axis by assuming constant flow, and it did not reach a robust verdict for any pair. The documented schedule includes a static period that constant flow cannot represent.

Together with Case II, this shows the same tools reaching opposite verdicts on two real columns, each for stated reasons:
- **SMI:** a surface change, where m rises while the fluid is roughly constant;
- **apatite:** no change, where the fluid moved enough to explain m.

---

## 10. Discussion

### 10.1 What the two cases show together

Taken together, the two cases show the assistant behaving correctly in three situations:

**Table 7. How the assistant behaved in the three situations tested.**

| Situation | What the assistant did |
|---|---|
| Nothing happened to the surface (synthetic A and D) | Made no false claims |
| Something happened (synthetic B and C) | Found it, and placed its onset no earlier than the data allow |
| Real data (SMI) | The scripted analysis found a surface change conditional on two stated assumptions; asked live, the assistant declined to assume the unmeasured fluid and called it undetermined |

In both cases the quality of the conclusion was limited by inputs the experiments had not recorded:
- the fluid error;
- per-stage σ′;
- replicate runs.

It was not limited by the analysis. Much of the assistant's value is in making those gaps explicit.

### 10.2 Lessons for the lab

The analyses point to a short list of practices that would make SIP column data decisive.

- **Record the flow rate, and sample effluent at the SIP times.** This avoids reconstructing the time axis.
- **Measure the pore-fluid conductivity with its error.** In the noisy synthetic column (col84), the robustness of a "no change" verdict depended entirely on whether the fluid was good to 5 % or to 1 %.
- **Run replicates.** The repeatability of m was the deciding condition in the SMI case.
- **Obtain an independent pore size,** for example from X-ray computed tomography (XCT). It breaks the degeneracy between radius and diffusivity in the forward model.
- **Confirm minerals on the solid phase,** for example by X-ray diffraction (XRD). SIP can show that the surface changed, not what it changed to.

Several common interpretation shortcuts are also unsafe whether or not an assistant is used:
- **σ″ at the peak divided by σ′ is not chargeability.** It is 5–11 times smaller than Seigel m on the apatite column (`numbers.json`, `apatite.seigel_over_peak_ratio_range`), and it tracks the spectral breadth.
- **Within-fit error is not repeatability.**
- **The nearest effluent sample is not the pore water at a SIP stage.**

### 10.3 Limitations

- **The forward model has a single mechanism.** It cannot produce spectra as broad as those measured: c is about 0.35 in the synthetic columns and 0.23–0.34 in the usable SMI stages, below the model floor of about 0.45. Forward fits are therefore not used for the verdicts in Section 9.
- **Ionic strength is NaCl-equivalent.** This understates it where calcium or phosphate is present.
- **Effluent is taken as the pore water.**
- **Digitizing error is not propagated** into the fit errors.
- **Answers vary from run to run.** The blind test is one draw per scenario, and the live SMI answer differs from the demo recording made the same day.
- **The SMI layer has no replicates and no measured fluid for days 26–33.** Its result is conditional on both (Section 9.2).
- **There is no XRD or other solid-phase tool.** The assistant cannot confirm a mineral, and this report does not claim it can.

### 10.4 Reliability of the system

The tool services have unit tests. A mutation check plants known faults in the scientific tools and confirms that the tests catch them. A live regression asks the deployed system fixed questions and checks what it actually computed, not only that it answered.

Several defects were found only by live use and fixed:
- a hung sandbox;
- a lost follow-up question;
- citations numbered twice.

This is why the live regression, run on structured tool outputs, is the main safeguard.

**Results of 11–12 November 2026.** These were run on the working tree of branch `fix/model-id-and-phreeqc-amounts`, which includes the uncommitted fit corrections the case studies depend on.

**Table 8. Verification results of 11–12 November 2026.**

| Check | Result |
|---|---|
| Unit tests | 642 passed, 0 failed: agent 118, characterization 153, ETL 46, modeling 303, frontend 22. The literature service's tests were not run, because its environment lacks the test runner. |
| Mutation check | 131 of 131 planted faults caught by the tests. 130 were caught in the full run. The fault added for the robustness fix below, together with an older fault whose anchor that fix moved, was checked separately. |
| Live regression on the deployed system | 46 of 46 checks, after one tool fault was fixed and redeployed (below). |

**What the live regression found.** The first run passed 41 of 46 checks. All five failures were in the apatite case, and they had two causes.
- **A tool fault.** `modeling_stage_fluid_robustness` shifted each stage's fluid by ±1σ but passed on the unshifted error. When a stage's fluid error was more than half its value (150 ± 87 µS/cm), the −1σ run was rejected with a misleading message.
  - The shifted fluid now keeps its relative error. Two tests and a mutation guard the fix, and the modeling service was redeployed on 11 November.
  - This change moved one case-study number. In Section 9.2, the SMI bulk-derived robustness went from 17 to 18 of 18. No verdict changed.
- **A shorter route.** In that run the agent did not fit the salinity exponent across the injection. In the re-run it did (b = 0.26).

**The re-run after the fix** passed 45 of 46. The one failure was in the regression harness, not the agent:
- the agent passed day 30's chargeability, 0.004404, rounded to 0.0044;
- the check's fixed 0.1 % tolerance rejected that.

The check now compares each value at the precision the agent wrote it, and the saved run re-scores at 46 of 46 (`regression/runs/20261112T005515Z/RESCORE.md`).

---

## 11. Conclusions and next steps

For DOE-EM, the question is not whether a language model can be applied to SIP data but whether doing so improves decisions about amendments. This work points to three ways it does.

**It reduces the risk of a false positive.** In amended columns, the main way SIP misleads is that a change in pore water looks like a treatment effect. The assistant tests the fluid-only explanation before it claims a surface change. In the blind test it made no false claim of surface change in four columns. On the apatite column, the tools found that the change in pore water was enough to explain the chargeability, so SIP alone gave no evidence of a surface change there.

**It makes the uncertainty behind a conclusion visible.** Every verdict comes with its assumptions, the source of its uncertainty, and a check of how it holds up against what was not measured. The sulfur-modified iron column is the example: the scripted analysis found a surface change only if an unmeasured fluid and a repeatability were assumed, and the assistant, asked live, reported the question as undetermined rather than the change as established.

**It turns an ambiguous result into a specific measurement.** Where the data could not decide, the assistant named the measurement that would. Across both real columns this was the same short list: pore-fluid conductivity with its error at each SIP stage, replicate spectra, and solid-phase confirmation. These are inexpensive to add to a treatability study, and they would make column results a firmer basis for choosing which amendments to take to the field.

These properties rest on the design. One reasoning agent plans the analysis and explains it, while 45 deterministic tools in three services compute every number, refuse when an input is missing, and return results the agent cannot alter. The assistant runs in a private AWS network and is used by uploading data and asking questions in plain language.

The evidence is still limited. The blind test is one draw per scenario on four synthetic columns, the real data are two digitized columns, and the effect on decisions has not been measured against analysts working without the assistant.

**Next steps:**
- in new column experiments, per-stage pore-water sampling and replicate spectra, plus solid-phase analysis (XRD, scanning electron microscopy [SEM], Brunauer–Emmett–Teller [BET] surface area) for mineral identification;
- a second relaxation mechanism in the forward model, so that broad measured spectra can be fitted;
- propagation of digitizing error into the fits;
- repeated blind runs, so that accuracy is reported as a rate rather than as single draws;
- a comparison with independent analysts interpreting the same data, to measure the effect on consistency;
- a solid-phase data path, so that the assistant can use mineralogy when it exists.

---

## References

*Bibliographic details were compiled for this report and should be checked against the originals before release.*

- Archie, G. E. 1942. "The Electrical Resistivity Log as an Aid in Determining Some Reservoir Characteristics." *Transactions of the AIME* 146: 54–62.
- Atekwana, E. A., and L. D. Slater. 2009. "Biogeophysics: A New Frontier in Earth Science Research." *Reviews of Geophysics* 47: RG4004.
- Binley, A., and L. Slater. 2020. *Resistivity and Induced Polarization: Theory and Applications to the Near-Surface Earth*. Cambridge: Cambridge University Press.
- Boiko, D. A., R. MacKnight, B. Kline, and G. Gomes. 2023. "Autonomous Chemical Research with Large Language Models." *Nature* 624: 570–578.
- Bran, A. M., S. Cox, O. Schilter, C. Baldassari, A. D. White, and P. Schwaller. 2024. "Augmenting Large Language Models with Chemistry Tools." *Nature Machine Intelligence* 6: 525–535.
- Cole, K. S., and R. H. Cole. 1941. "Dispersion and Absorption in Dielectrics I. Alternating Current Characteristics." *Journal of Chemical Physics* 9: 341–351.
- Emerson, Hilary P., James E. Szecsody, Amanda R. Lawter, Christopher D. Halter, Adam R. Mangel, Eleda H. Fernald, Charles T. Resch, et al. 2021. *Spectral Induced Polarization-Biogeochemical Relationships for Remediation Amendment Monitoring*. PNNL-30440 Rev. 1. Richland, WA: Pacific Northwest National Laboratory. https://doi.org/10.2172/1835069.
- Havriliak, S., and S. Negami. 1967. "A Complex Plane Representation of Dielectric and Mechanical Relaxation Processes in Some Polymers." *Polymer* 8: 161–210.
- Ji, Ziwei, Nayeon Lee, Rita Frieske, Tiezheng Yu, Dan Su, Yan Xu, Etsuko Ishii, Ye Jin Bang, Andrea Madotto, and Pascale Fung. 2023. "Survey of Hallucination in Natural Language Generation." *ACM Computing Surveys* 55 (12): 1–38.
- Kemna, Andreas, Andrew Binley, Giorgio Cassiani, Ernst Niederleithinger, André Revil, Lee Slater, Kenneth H. Williams, et al. 2012. "An Overview of the Spectral Induced Polarization Method for Near-Surface Applications." *Near Surface Geophysics* 10 (6): 453–468.
- Leroy, P., A. Revil, A. Kemna, P. Cosenza, and A. Ghorbani. 2008. "Complex Conductivity of Water-Saturated Packs of Glass Beads." *Journal of Colloid and Interface Science* 321: 103–117.
- Lesmes, D. P., and K. M. Frye. 2001. "Influence of Pore Fluid Chemistry on the Complex Conductivity and Induced Polarization Responses of Berea Sandstone." *Journal of Geophysical Research* 106 (B3): 4079–4090.
- Lewis, Patrick, Ethan Perez, Aleksandra Piktus, Fabio Petroni, Vladimir Karpukhin, Naman Goyal, Heinrich Küttler, et al. 2020. "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks." *Advances in Neural Information Processing Systems* 33: 9459–9474.
- Marshall, D. J., and T. R. Madden. 1959. "Induced Polarization, a Study of Its Causes." *Geophysics* 24 (4): 790–816.
- Nordsiek, S., and A. Weller. 2008. "A New Approach to Fitting Induced-Polarization Spectra." *Geophysics* 73 (6): F235–F245.
- Ntarlagiannis, D., K. H. Williams, L. Slater, and S. Hubbard. 2005. "Low-Frequency Electrical Response to Microbial Induced Sulfide Precipitation." *Journal of Geophysical Research* 110: G02009.
- Parkhurst, D. L., and C. A. J. Appelo. 2013. *Description of Input and Examples for PHREEQC Version 3*. U.S. Geological Survey Techniques and Methods, book 6, chap. A43. Reston, VA: U.S. Geological Survey.
- Pelton, W. H., S. H. Ward, P. G. Hallof, W. R. Sill, and P. H. Nelson. 1978. "Mineral Discrimination and Removal of Inductive Coupling with Multifrequency IP." *Geophysics* 43 (3): 588–609.
- Personna, Y. R., D. Ntarlagiannis, L. Slater, N. Yee, M. O'Brien, and S. Hubbard. 2008. "Spectral Induced Polarization and Electrodic Potential Monitoring of Microbially Mediated Iron Sulfide Transformations." *Journal of Geophysical Research* 113: G02020.
- Revil, A., and N. Florsch. 2010. "Determination of Permeability from Spectral Induced Polarization in Granular Media." *Geophysical Journal International* 181: 1480–1498.
- Revil, A., K. Koch, and K. Holliger. 2012. "Is It the Grain Size or the Characteristic Pore Size That Controls the Induced Polarization Relaxation Time of Clean Sands and Sandstones?" *Water Resources Research* 48: W05602.
- Schick, Timo, Jane Dwivedi-Yu, Roberto Dessì, Roberta Raileanu, Maria Lomeli, Eric Hambro, Luke Zettlemoyer, Nicola Cancedda, and Thomas Scialom. 2023. "Toolformer: Language Models Can Teach Themselves to Use Tools." *Advances in Neural Information Processing Systems* 36: 68539–68551.
- Schwarz, G. 1962. "A Theory of the Low-Frequency Dielectric Dispersion of Colloidal Particles in Electrolyte Solution." *Journal of Physical Chemistry* 66 (12): 2636–2642.
- Seigel, H. O. 1959. "Mathematical Formulation and Type Curves for Induced Polarization." *Geophysics* 24 (3): 547–565.
- Slater, L., and D. Lesmes. 2002. "IP Interpretation in Environmental Investigations." *Geophysics* 67 (1): 77–88.
- Slater, L., J. Choi, and Y. Wu. 2005. "Electrical Properties of Iron-Sand Columns: Implications for Induced Polarization Investigation and Performance Monitoring of Iron-Wall Barriers." *Geophysics* 70 (4): G87–G94.
- Titov, K., V. Komarov, V. Tarasov, and A. Levitski. 2002. "Theoretical and Experimental Study of Time Domain-Induced Polarization in Water-Saturated Sands." *Journal of Applied Geophysics* 50: 417–433.
- Waxman, M. H., and L. J. M. Smits. 1968. "Electrical Conductivities in Oil-Bearing Shaly Sands." *SPE Journal* 8 (2): 107–122.
- Weller, A., K. Breede, L. Slater, and S. Nordsiek. 2011. "Effect of Changing Water Salinity on Complex Conductivity Spectra of Sandstones." *Geophysics* 76 (5): F315–F327.
- Weller, A., and L. Slater. 2012. "Salinity Dependence of Complex Conductivity of Unconsolidated and Consolidated Materials: Comparisons with Electrical Double Layer Models." *Geophysics* 77 (5): D185–D198.
- Weller, A., L. Slater, and S. Nordsiek. 2013. "On the Relationship between Induced Polarization and Surface Conductivity: Implications for Petrophysical Interpretation of Electrical Measurements." *Geophysics* 78 (5): D315–D325.
- Williams, Kenneth H., Dimitrios Ntarlagiannis, Lee D. Slater, Alice Dohnalkova, Susan S. Hubbard, and Jillian F. Banfield. 2005. "Geophysical Imaging of Stimulated Microbial Biomineralization." *Environmental Science & Technology* 39 (19): 7592–7600.
- Wong, J. 1979. "An Electrochemical Model of the Induced-Polarization Phenomenon in Disseminated Sulfide Ores." *Geophysics* 44 (7): 1245–1265.
- Wu, Y., S. Hubbard, K. H. Williams, and J. Ajo-Franklin. 2010. "On the Complex Conductivity Signatures of Calcite Precipitation." *Journal of Geophysical Research* 115: G00G04.
- Yao, Shunyu, Jeffrey Zhao, Dian Yu, Nan Du, Izhak Shafran, Karthik Narasimhan, and Yuan Cao. 2022. "ReAct: Synergizing Reasoning and Acting in Language Models." arXiv preprint arXiv:2210.03629.

## Appendices

### Appendix A. Detailed process flow

![Figure A.1](04_process_flow/fig2b_workflow_detail.png)

**Figure A.1.** The interpretation sequence with every tool and branch.

### Appendix B. Digitizing quality control for the SMI column

Figure 13 (Section 9.2) shows which digitized points were kept and which were rejected.
- The spectra were digitized from PNNL-30440 Figure 3.48 with `pnnl_smi/digitize.py`.
- Every point is tagged with its method: colour centroid, split from overlapping markers, or interpolated from a smoothing fit.
- The fit tool scales up the errors of interpolated points (Section 4.2).

### Appendix C. Apatite column

The apatite column is described in Section 9.3. The protocol figure is `07_case_studies/apatite/fig8_apatite_protocol.png`, and the full evaluation is in `apatite_protocol/`.

### Appendix D. Tool inventory

Generated from the three `mcp_server.py` files. Tool names are as registered.

**Table D.1. The 45 registered tools.**

| Service | Tool | What it does |
|---|---|---|
| Characterization | `characterization__list_datasets` | List ingested SIP series |
| Characterization | `characterization__list_runs` | List the measurements in a series |
| Characterization | `characterization__get_run_metadata` | Get one measurement's metadata and acquisition conditions |
| Characterization | `characterization__get_monitoring_series` | Get a geochemical monitoring time series |
| Characterization | `characterization__get_digitized_series` | Get the curves of a series digitized from a figure |
| Characterization | `characterization__export_sip_spectrum` | Export raw SIP spectrum arrays to JSON for plotting |
| Characterization | `characterization__run_kk_check` | Run Kramers-Kronig consistency check |
| Characterization | `characterization__fit_cole_cole_model` | Fit fixed-order Cole-Cole model |
| Characterization | `characterization__auto_select_cole_cole_model` | Auto-select Cole-Cole model order via BIC |
| Characterization | `characterization__fit_pelton_cole_cole_model` | Fit Pelton Cole-Cole model (geophysical parameterization) |
| Characterization | `characterization__fit_havriliak_negami_model` | Fit Havriliak-Negami model (two-exponent generalization) |
| Characterization | `characterization__fit_sigma_imag_spectrum` | Fit a Cole-Cole relaxation to a supplied sigma'' spectrum |
| Characterization | `characterization__series_reproducibility` | Run-to-run scatter of fitted tau and m |
| Characterization | `characterization__fit_sigma_imag_series` | Fit every stage of a digitized sigma'' series |
| Characterization | `characterization__extract_sip_features` | Extract scalar SIP spectral features |
| Characterization | `characterization__qc_series` | Kramers-Kronig check every run of a series |
| Characterization | `characterization__fit_series` | Fit a Pelton Cole-Cole model to every run of a series |
| Characterization | `characterization__features_series` | Extract spectral features for every run of a series |
| Modeling | `modeling_run_phreeqc_speciation` | Run PHREEQC solution speciation and return saturation indices |
| Modeling | `modeling_simulate_equilibrium_precipitation` | Equilibrate solution against minerals; report amounts precipitated |
| Modeling | `modeling_build_pore_network` | Build cubic pore network and compute SIP-relevant geometry (OpenPNM) |
| Modeling | `modeling_estimate_sip_parameters` | Estimate Cole-Cole τ and chargeability from pore size + EDL physics |
| Modeling | `modeling_simulate_mineral_precipitation_effect` | Estimate how pore-wall coating by a mineral changes SIP response |
| Modeling | `modeling_interpret_sip_mechanism` | Mechanistic attribution: couple pore geometry + PHREEQC to explain SIP |
| Modeling | `modeling_compare_sip_prediction_to_observation` | Misfit: predicted vs fitted τ and m, as residuals in σ |
| Modeling | `modeling_fluid_state_from_conductivity` | Measured conductivity → pore-fluid σ and ionic strength |
| Modeling | `modeling_build_observation_timeline` | Put SIP observations and effluent chemistry on one time axis |
| Modeling | `modeling_fluid_from_bulk_conductivity` | Pore-fluid conductivity from bulk sigma', anchored on a known stage |
| Modeling | `modeling_rank_next_measurements` | Which next measurement most reduces the parameter errors |
| Modeling | `modeling_timeline_sensitivity` | How fluid-versus-surface verdicts depend on the inferred time axis |
| Modeling | `modeling_fit_surface_salinity_exponent` | Fit how surface conductance scales with salinity |
| Modeling | `modeling_fluid_only_chargeability` | Chargeability the pore fluid alone predicts, stage by stage |
| Modeling | `modeling_pool_surface_salinity_exponent` | Pool exponent fits that share a sediment into one b |
| Modeling | `modeling_stage_fluid_robustness` | Do the verdicts survive the stage fluids' error, b and the reference stage |
| Modeling | `modeling_chargeability_error_tolerance` | How much larger the chargeability errors can be before the verdict turns |
| Modeling | `modeling_pore_size_constraint` | Measured pore-size distribution as a fit constraint |
| Modeling | `modeling_column_calibration` | Measured forward-model calibration for a named column |
| Modeling | `modeling_reconcile_time_axis` | Recover pore-volumes-per-day by matching two decay curves |
| Modeling | `modeling_confounder_budget` | Split a chargeability change into pore fluid and surface |
| Modeling | `modeling_fit_forward_to_stages` | Build the timeline and fit the forward model in one call |
| Modeling | `modeling_estimate_forward_parameters` | Fit forward-model parameters to a timeline; report what is identifiable |
| Modeling | `modeling_couple_phreeqc_to_sip` | Forward model: precipitation amount (mol/L) → predicted SIP τ and m shift |
| Literature | `search_keyword` | Keyword search (BM25) over the corpus |
| Literature | `search_neural` | Semantic search (Titan Text Embed v2, 1024-d) |
| Literature | `search_hybrid` | Hybrid search, 0.3 BM25 + 0.7 semantic (default) |

### Appendix E. Blind-test questions and the agent's answers

- **The questions.** The three questions asked of each synthetic column are given in Section 9.1.
- **The answers.** The agent's eleven answers are supplied verbatim as a supplement, in `synthetic/blind/answers/col8{1..4}_q{1..3}.md`. The tool calls behind each answer are in the matching `*_tools.json`.
- **The missing answer.** col83's second question was lost to a network error on the test machine.
- **Other answers quoted.** The live SMI and literature answers quoted in Sections 8 and 9.2 are in `pnnl_smi/answers/20261111T230651Z/`.

### Appendix F. Where the numbers come from

**Table F.1. Where each quantity in the report comes from.**

| Quantity | Source |
|---|---|
| Synthetic verdicts and residuals | `synthetic/blind/SCORE.md`, `synthetic/blind/answers/` |
| SMI fits and evaluation | `pnnl_smi/out_20261111/`, re-run on 11 November 2026 with the corrected fits |
| Apatite evaluation | `apatite_protocol/out/evaluation.json`, re-run on 11 November 2026 |
| Control-column values in Section 10 | `paper/figures/out/numbers.json`, built by `paper/figures/build_numbers.py`, which checks each value against the run records |
| Test counts | the test, mutation and live-regression runs of 11 November 2026 (Section 10.4) |
